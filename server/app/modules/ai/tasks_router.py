import asyncio
import logging
import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.guardrails import parse_and_normalize_grading_json, validate_image_filenames
from app.ai.ocr_adapter import PaddleOCRAdapter
from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.core.rate_limit import enforce_actor_rate_limit
from app.models.ai import AIProvider, AITask, AITaskLog, AITaskResult
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.core_business import Exam, ExamScore, Student
from app.models.extended_business import Homework, HomeworkSubmission
from app.models.files_notifications import FileAsset
from app.modules.ai.grading_helpers import (
    build_task_list_payload,
    compute_exam_stats,
    compute_triage_info,
    dispatch_grading_task,
    ensure_task_access,
    hydrate_task_detail_crops,
    revoke_celery_task_best_effort,
    upsert_exam_score_atomic,
    upsert_homework_submission_atomic,
)
from app.modules.ai.schemas import (
    CreateAITaskRequest,
    QualityCheckRequest,
    RecordRawResultRequest,
    TeacherReviewRequest,
)
from app.modules.file_notification.helpers import ensure_file_read_access
from app.storage.object_store import get_object_store

router = APIRouter()
logger = logging.getLogger(__name__)


def compute_task_triage_info(task: AITask, res: AITaskResult | None) -> tuple[str, bool, int]:
    return compute_triage_info(
        task,
        raw_ai_output=res.raw_ai_output if res else None,
        total_score=res.total_score if res else None,
        low_confidence_count=res.low_confidence_count if res else 0,
        has_result=res is not None,
    )


_compute_exam_stats = compute_exam_stats
_ensure_task_access = ensure_task_access



@router.get("/tasks")
async def list_ai_tasks(
    request: Request,
    class_id: uuid.UUID | None = Query(default=None),
    exam_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None, max_length=32),
    task_type: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    from app.models.workspace import ClassMember

    stmt = select(AITask).where(AITask.workspace_id == ws_ctx.workspace.id)
    if class_id is not None:
        await ensure_class_access(db, ws_ctx, class_id, require_write=False)
        stmt = stmt.where(AITask.class_id == class_id)
    elif ws_ctx.membership.role not in ("owner", "admin"):
        allowed_cls_ids = list(
            (
                await db.execute(
                    select(ClassMember.class_id).where(
                        ClassMember.workspace_id == ws_ctx.workspace.id,
                        ClassMember.user_id == ws_ctx.user.id,
                    )
                )
            ).scalars().all()
        )
        personal_cond = and_(AITask.class_id.is_(None), AITask.created_by == ws_ctx.user.id)
        if allowed_cls_ids:
            stmt = stmt.where(or_(personal_cond, AITask.class_id.in_(allowed_cls_ids)))
        else:
            stmt = stmt.where(personal_cond)
    if exam_id is not None:
        stmt = stmt.where(AITask.source_type == "exam", AITask.source_id == exam_id)
    if status is not None and status.strip():
        stmt = stmt.where(AITask.status == status.strip())
    if task_type is not None and task_type.strip():
        stmt = stmt.where(AITask.task_type == task_type.strip())

    rows = list((await db.execute(stmt.order_by(AITask.created_at.desc()).offset(offset).limit(limit))).scalars().all())
    task_ids = [t.id for t in rows]
    res_map: dict[uuid.UUID, tuple[Decimal | None, Decimal | None, int, dict[str, Any] | None]] = {}
    if task_ids:
        res_rows = (
            await db.execute(
                select(
                    AITaskResult.task_id,
                    AITaskResult.total_score,
                    AITaskResult.full_score,
                    AITaskResult.low_confidence_count,
                    AITaskResult.raw_ai_output,
                ).where(AITaskResult.task_id.in_(task_ids))
            )
        ).all()
        res_map = {r[0]: (r[1], r[2], int(r[3] or 0), r[4]) for r in res_rows}

    stu_ids = {t.student_id for t in rows if t.student_id}
    stu_map: dict[uuid.UUID, str] = {}
    if stu_ids:
        stu_rows = (
            await db.execute(
                select(Student.id, Student.name).where(
                    Student.id.in_(stu_ids),
                    Student.workspace_id == ws_ctx.workspace.id,
                    Student.deleted_at.is_(None),
                )
            )
        ).all()
        stu_map = {sid: sname for sid, sname in stu_rows}

    exam_ids = {t.source_id for t in rows if t.source_type == "exam" and t.source_id}
    exam_map: dict[uuid.UUID, str] = {}
    if exam_ids:
        exam_rows = (
            await db.execute(
                select(Exam.id, Exam.title).where(
                    Exam.id.in_(exam_ids),
                    Exam.workspace_id == ws_ctx.workspace.id,
                    Exam.deleted_at.is_(None),
                )
            )
        ).all()
        exam_map = {eid: etitle for eid, etitle in exam_rows}

    hw_ids = {t.source_id for t in rows if t.source_type == "homework" and t.source_id}
    hw_map: dict[uuid.UUID, str] = {}
    if hw_ids:
        hw_rows = (
            await db.execute(
                select(Homework.id, Homework.title).where(
                    Homework.id.in_(hw_ids),
                    Homework.workspace_id == ws_ctx.workspace.id,
                    Homework.deleted_at.is_(None),
                )
            )
        ).all()
        hw_map = {hid: htitle for hid, htitle in hw_rows}

    items, tier_counts = build_task_list_payload(rows, res_map, stu_map, exam_map, hw_map)
    return ok_response(
        {"items": items, "summary": tier_counts},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/tasks")
async def create_ai_task(
    req: CreateAITaskRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await enforce_actor_rate_limit(
        request,
        scope="ai_task_create",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=30,
        workspace_limit=120,
        window_seconds=60,
    )
    await ensure_class_access(db, ws_ctx, req.class_id, require_write=True)
    if req.image_filenames:
        validate_image_filenames(req.image_filenames)

    if req.idempotency_key:
        existing = await db_scalar_one_or_none(
            db,
            select(AITask).where(
                AITask.workspace_id == ws_ctx.workspace.id,
                AITask.idempotency_key == req.idempotency_key,
            ),
        )
        if existing is not None:
            if existing.class_id != req.class_id:
                raise AppError("IDEMPOTENCY_CONFLICT", "幂等键与目标班级不匹配", status_code=409)
            return ok_response(
                {"id": str(existing.id), "status": existing.status, "reused": True},
                "幂等命中已有 AI 任务",
                getattr(request.state, "request_id", ""),
            )

    if req.student_id:
        stu = await db_get(db, Student, req.student_id)
        if stu is None or stu.deleted_at is not None or stu.class_id != req.class_id or stu.workspace_id != ws_ctx.workspace.id:
            raise AppError("RESOURCE_NOT_FOUND", "学生不存在于该班级", status_code=404)

    if req.source_id is not None:
        if req.source_type == "exam":
            exam_obj = await db_get(db, Exam, req.source_id)
            if (
                exam_obj is None
                or exam_obj.deleted_at is not None
                or exam_obj.workspace_id != ws_ctx.workspace.id
                or exam_obj.class_id != req.class_id
            ):
                raise AppError("RESOURCE_NOT_FOUND", "关联考试不存在于该班级", status_code=404)
        elif req.source_type == "homework":
            hw_obj = await db_get(db, Homework, req.source_id)
            if (
                hw_obj is None
                or hw_obj.deleted_at is not None
                or hw_obj.workspace_id != ws_ctx.workspace.id
                or hw_obj.class_id != req.class_id
            ):
                raise AppError("RESOURCE_NOT_FOUND", "关联作业不存在于该班级", status_code=404)
        else:
            raise AppError("VALIDATION_ERROR", "指定 source_id 时必须提供有效的 source_type", status_code=422)

    provider: AIProvider | None = None
    if req.provider_id:
        provider = await db_get(db, AIProvider, req.provider_id)
        if provider is None or provider.workspace_id != ws_ctx.workspace.id:
            raise AppError("RESOURCE_NOT_FOUND", "模型供应商不存在", status_code=404)
        if not provider.is_active:
            raise AppError("INVALID_OPERATION", "指定的 AI 模型供应商已停用，请先启用或切换其他模型", status_code=400)

    normalized_payload = dict(req.input_payload)
    raw_file_id = normalized_payload.get("file_id")
    if raw_file_id:
        try:
            parsed_fid: uuid.UUID | None = uuid.UUID(str(raw_file_id).strip())
        except (ValueError, TypeError):
            parsed_fid = None
        if parsed_fid is not None:
            file_asset = await db_get(db, FileAsset, parsed_fid)
            if file_asset is None or file_asset.deleted_at is not None or file_asset.workspace_id != ws_ctx.workspace.id:
                raise AppError("RESOURCE_NOT_FOUND", "文件不存在或无权访问", status_code=404)
            await ensure_file_read_access(db, ws_ctx, file_asset)
            normalized_payload["file_id"] = str(file_asset.id)

    ws_id = ws_ctx.workspace.id
    task = AITask(
        workspace_id=ws_id,
        class_id=req.class_id,
        created_by=ws_ctx.user.id,
        task_type=req.task_type,
        idempotency_key=req.idempotency_key,
        source_type=req.source_type,
        source_id=req.source_id,
        student_id=req.student_id,
        status="queued",
        provider_id=provider.id if provider else None,
        model_name=provider.model_name if provider else "unassigned",
        input_payload={**normalized_payload, "image_filenames": req.image_filenames},
    )
    db.add(task)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        if req.idempotency_key:
            existing = await db_scalar_one_or_none(
                db,
                select(AITask).where(
                    AITask.workspace_id == ws_id,
                    AITask.idempotency_key == req.idempotency_key,
                ),
            )
            if existing is not None:
                if existing.class_id != req.class_id:
                    raise AppError("IDEMPOTENCY_CONFLICT", "幂等键与目标班级不匹配", status_code=409) from exc
                return ok_response(
                    {"id": str(existing.id), "status": existing.status, "reused": True},
                    "幂等命中已有 AI 任务",
                    getattr(request.state, "request_id", ""),
                )
        raise
    db.add(
        AITaskLog(
            workspace_id=ws_ctx.workspace.id,
            task_id=task.id,
            level="info",
            stage="queued",
            message="任务已持久化入队，等待 Worker 调度",
        )
    )
    await db.commit()
    dispatched = await dispatch_grading_task(str(task.id), background_tasks)
    return ok_response(
        {"id": str(task.id), "status": task.status, "reused": False, "dispatched": dispatched},
        "AI 任务已创建",
        getattr(request.state, "request_id", ""),
    )


@router.post("/tasks/{task_id}/retry")
async def retry_ai_task(
    task_id: uuid.UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    task = await db_scalar_one_or_none(db, select(AITask).where(AITask.id == task_id).with_for_update())
    if task is None or task.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "AI 任务不存在", status_code=404)
    await _ensure_task_access(db, ws_ctx, task, require_write=True)
    if task.status in ("completed", "queued"):
        raise AppError("INVALID_STATE_TRANSITION", "已完成或排队中的任务不允许重试", status_code=409)
    if task.status == "processing":
        from datetime import UTC

        stale_cutoff = utcnow().timestamp() - 240
        upd_ts = 0.0
        if task.updated_at is not None:
            upd = task.updated_at if task.updated_at.tzinfo else task.updated_at.replace(tzinfo=UTC)
            upd_ts = upd.timestamp()
        if upd_ts > stale_cutoff:
            raise AppError("INVALID_STATE_TRANSITION", "执行中的任务尚未超时，暂不允许重试", status_code=409)

    task.status = "queued"
    task.retry_count = (task.retry_count or 0) + 1
    task.error_code = None
    task.error_message = None
    db.add(
        AITaskLog(
            workspace_id=ws_ctx.workspace.id,
            task_id=task.id,
            level="info",
            stage="queued",
            message=f"教师触发第 {task.retry_count} 次重试入队",
        )
    )
    await db.commit()

    dispatched = await dispatch_grading_task(str(task.id), background_tasks)
    return ok_response(
        {"id": str(task.id), "status": task.status, "retry_count": task.retry_count, "dispatched": dispatched},
        "AI 任务已重新入队",
        getattr(request.state, "request_id", ""),
    )


@router.post("/tasks/{task_id}/cancel")
async def cancel_ai_task(
    task_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    task = await db_scalar_one_or_none(db, select(AITask).where(AITask.id == task_id).with_for_update())
    if task is None or task.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "AI 任务不存在", status_code=404)
    await _ensure_task_access(db, ws_ctx, task, require_write=True)
    if task.status == "completed":
        raise AppError("INVALID_STATE_TRANSITION", "已采纳完成的任务不允许取消", status_code=409)

    celery_id = task.celery_task_id
    task.status = "cancelled"
    db.add(
        AITaskLog(
            workspace_id=ws_ctx.workspace.id,
            task_id=task.id,
            level="warning",
            stage="cancelled",
            message="教师已取消该 AI 任务",
        )
    )
    await db.commit()
    revoked = await revoke_celery_task_best_effort(celery_id)
    return ok_response(
        {"id": str(task.id), "status": task.status, "celery_revoked": revoked},
        "AI 任务已取消",
        getattr(request.state, "request_id", ""),
    )


@router.post("/tasks/{task_id}/ingest-result")
async def ingest_worker_result(
    task_id: uuid.UUID,
    req: RecordRawResultRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Parse & persist raw AI grading output into `review_required` state (NEVER auto-adopts to official grades)."""
    task = await db_scalar_one_or_none(db, select(AITask).where(AITask.id == task_id).with_for_update())
    if task is None or task.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "AI 任务不存在", status_code=404)
    await _ensure_task_access(db, ws_ctx, task, require_write=True)
    if task.status in ("cancelled", "completed") or task.adopted_at is not None:
        raise AppError("INVALID_STATE_TRANSITION", "已取消或已采纳完成的任务不允许写入新批改结果", status_code=409)

    try:
        normalized = parse_and_normalize_grading_json(req.raw_model_text)
    except ValueError as exc:
        raise AppError("VALIDATION_ERROR", f"AI 批改输出格式无效：{exc}", status_code=422) from exc
    existing_res = await db_scalar_one_or_none(db, select(AITaskResult).where(AITaskResult.task_id == task.id))
    if existing_res is None:
        res = AITaskResult(
            workspace_id=ws_ctx.workspace.id,
            task_id=task.id,
            raw_ai_output=normalized,
            total_score=Decimal(str(normalized["total_score"])),
            full_score=Decimal(str(normalized["full_score"])),
            overall_comment=normalized["overall_comment"],
            low_confidence_count=normalized["low_confidence_count"],
            partial_salvaged=normalized["partial_salvaged"],
        )
        db.add(res)
    else:
        res = existing_res
        res.raw_ai_output = normalized
        res.teacher_edited_output = None
        res.total_score = Decimal(str(normalized["total_score"]))
        res.full_score = Decimal(str(normalized["full_score"]))
        res.overall_comment = normalized["overall_comment"]
        res.low_confidence_count = normalized["low_confidence_count"]
        res.partial_salvaged = normalized["partial_salvaged"]

    task.status = "review_required"
    db.add(
        AITaskLog(
            workspace_id=ws_ctx.workspace.id,
            task_id=task.id,
            level="info",
            stage="review_required",
            message=f"模型输出已结构化，低置信度题目 {normalized['low_confidence_count']} 道，等待教师复核",
        )
    )
    await db.commit()
    return ok_response(
        {
            "task_id": str(task.id),
            "status": task.status,
            "total_score": normalized["total_score"],
            "low_confidence_count": normalized["low_confidence_count"],
            "partial_salvaged": normalized["partial_salvaged"],
        },
        "已进入教师复核阶段",
        getattr(request.state, "request_id", ""),
    )


@router.put("/tasks/{task_id}/review")
async def teacher_review_task(
    task_id: uuid.UUID,
    req: TeacherReviewRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Teacher edits grading result without overwriting immutable `raw_ai_output`."""
    task = await db_scalar_one_or_none(db, select(AITask).where(AITask.id == task_id).with_for_update())
    if task is None or task.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "AI 任务不存在", status_code=404)
    await _ensure_task_access(db, ws_ctx, task, require_write=True)
    if task.status in ("cancelled", "completed") or task.adopted_at is not None:
        raise AppError("INVALID_STATE_TRANSITION", "已取消或已采纳完成的任务不允许修改复核结果", status_code=409)

    res = await db_scalar_one_or_none(db, select(AITaskResult).where(AITaskResult.task_id == task.id))
    if res is None:
        raise AppError("RESOURCE_NOT_FOUND", "尚未生成 AI 批改结果", status_code=404)

    # Never duplicate large inline Base64 crop_data_url into teacher_edited_output; preserve lightweight refs only
    preserved_meta_keys = ("question", "result", "math_verify", "crop_file_id")
    existing_q_map: dict[str, dict[str, Any]] = {}
    for src in (res.raw_ai_output, res.teacher_edited_output):
        if isinstance(src, dict) and isinstance(src.get("questions"), list):
            for q in src["questions"]:
                if isinstance(q, dict) and q.get("no") is not None:
                    base = existing_q_map.setdefault(str(q["no"]), {})
                    for mk in preserved_meta_keys:
                        if mk in q and q[mk] is not None:
                            base[mk] = q[mk]

    if "questions" in req.model_fields_set:
        merged_questions: list[dict[str, Any]] = []
        for q in req.questions:
            item = {k: v for k, v in q.items() if k != "crop_data_url"}
            prev_meta = existing_q_map.get(str(item["no"])) if item.get("no") is not None else None
            if prev_meta:
                for mk in preserved_meta_keys:
                    if (mk not in item or item[mk] is None) and mk in prev_meta:
                        item[mk] = prev_meta[mk]
            merged_questions.append(item)
    else:
        prior_src = res.teacher_edited_output if isinstance(res.teacher_edited_output, dict) and isinstance(res.teacher_edited_output.get("questions"), list) else res.raw_ai_output
        prior_qs = prior_src.get("questions") if isinstance(prior_src, dict) and isinstance(prior_src.get("questions"), list) else []
        merged_questions = [
            {k: v for k, v in q.items() if k != "crop_data_url"}
            for q in prior_qs
            if isinstance(q, dict)
        ]

    effective_comment = req.overall_comment if req.overall_comment is not None else (res.overall_comment or "")
    res.teacher_edited_output = {
        "total_score": float(req.total_score),
        "overall_comment": effective_comment,
        "questions": merged_questions,
    }
    res.total_score = req.total_score
    if req.overall_comment is not None:
        res.overall_comment = req.overall_comment
    await db.commit()
    return ok_response(
        {"task_id": str(task.id), "total_score": float(req.total_score)},
        "教师复核修改已保存",
        getattr(request.state, "request_id", ""),
    )


@router.post("/tasks/{task_id}/adopt")
async def adopt_grading_task(
    task_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Human-in-the-loop adoption: idempotently writes verified score into official `exam_scores`."""
    task = await db_scalar_one_or_none(
        db,
        select(AITask).where(AITask.id == task_id).with_for_update(),
    )
    if task is None or task.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "AI 任务不存在", status_code=404)
    await _ensure_task_access(db, ws_ctx, task, require_write=True)
    if task.adopted_at is not None:
        raise AppError("AI_TASK_ALREADY_ADOPTED", "该批改任务已采纳，禁止重复写入成绩", status_code=409)
    if task.status != "review_required":
        raise AppError("VALIDATION_ERROR", "仅处于待复核状态的任务可采纳", status_code=400)

    res = await db_scalar_one_or_none(db, select(AITaskResult).where(AITaskResult.task_id == task.id))
    if res is None or res.total_score is None:
        raise AppError("RESOURCE_NOT_FOUND", "缺少有效批改分数", status_code=404)
    stu_obj: Student | None = None
    if task.source_type in ("exam", "homework"):
        if task.student_id is None:
            raise AppError("STUDENT_NOT_ASSIGNED", "请先为该批改任务绑定学生后再采纳成绩", status_code=422)
        if task.source_id is None:
            raise AppError("VALIDATION_ERROR", "缺少关联考试或作业 ID，无法采纳成绩", status_code=422)
        stu_obj = await db_get(db, Student, task.student_id)
        if (
            stu_obj is None
            or stu_obj.deleted_at is not None
            or stu_obj.workspace_id != ws_ctx.workspace.id
            or (task.class_id is not None and stu_obj.class_id != task.class_id)
        ):
            raise AppError("RESOURCE_NOT_FOUND", "关联学生不存在或已归档", status_code=404)

    now = utcnow()
    if task.source_type == "exam" and task.source_id and task.student_id:
        # Lock parent Exam FOR UPDATE before child ExamScore to preserve global lock order (BE-P0-03)
        exam = await db_scalar_one_or_none(
            db,
            select(Exam).where(Exam.id == task.source_id).with_for_update(),
        )
        if exam is None or exam.deleted_at is not None or exam.workspace_id != ws_ctx.workspace.id:
            raise AppError("RESOURCE_NOT_FOUND", "关联考试不存在", status_code=404)
        if (task.class_id and exam.class_id != task.class_id) or (stu_obj is not None and stu_obj.class_id != exam.class_id):
            raise AppError("VALIDATION_ERROR", "考试与任务或学生所属班级不匹配", status_code=422)
        if res.total_score < Decimal("0") or res.total_score > exam.full_score:
            raise AppError("VALIDATION_ERROR", f"批改总分须在 0 至 {exam.full_score} 分之间", status_code=422)
        score_row = await db_scalar_one_or_none(
            db,
            select(ExamScore)
            .where(ExamScore.exam_id == exam.id, ExamScore.student_id == task.student_id)
            .with_for_update(),
        )
        await upsert_exam_score_atomic(
            db,
            workspace_id=ws_ctx.workspace.id,
            class_id=exam.class_id,
            exam_id=exam.id,
            student_id=task.student_id,
            score=res.total_score,
            comment=res.overall_comment,
            source="ai_adopted",
            recorded_by=ws_ctx.user.id,
            existing_row=score_row,
        )
    elif task.source_type == "homework" and task.source_id and task.student_id:
        # Lock parent Homework FOR UPDATE before child HomeworkSubmission (BE-P0-03)
        hw = await db_scalar_one_or_none(
            db,
            select(Homework).where(Homework.id == task.source_id).with_for_update(),
        )
        if (
            hw is None
            or hw.deleted_at is not None
            or hw.workspace_id != ws_ctx.workspace.id
            or (task.class_id and hw.class_id != task.class_id)
            or (stu_obj is not None and stu_obj.class_id != hw.class_id)
        ):
            raise AppError("RESOURCE_NOT_FOUND", "关联作业不存在", status_code=404)
        if res.total_score < Decimal("0") or res.total_score > Decimal("9999.99"):
            raise AppError("VALIDATION_ERROR", "批改总分超出合法范围", status_code=422)
        sub_row = await db_scalar_one_or_none(
            db,
            select(HomeworkSubmission)
            .where(HomeworkSubmission.homework_id == task.source_id, HomeworkSubmission.student_id == task.student_id)
            .with_for_update(),
        )
        await upsert_homework_submission_atomic(
            db,
            workspace_id=ws_ctx.workspace.id,
            homework_id=task.source_id,
            student_id=task.student_id,
            status="graded",
            score=res.total_score,
            feedback=res.overall_comment,
            now=now,
            existing_row=sub_row,
        )

    task.adopted_at = now
    task.adopted_by = ws_ctx.user.id
    task.status = "completed"
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="ai.adopt_grading",
            entity_type="ai_task",
            entity_id=str(task.id),
            details={"total_score": float(res.total_score)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()

    # Compute deterministic updated class exam analytics right after adoption
    exam_stats: dict[str, Any] | None = None
    if task.source_type == "exam" and task.source_id:
        exam_stats = await _compute_exam_stats(db, task.source_id)

    return ok_response(
        {
            "task_id": str(task.id),
            "status": task.status,
            "adopted_score": float(res.total_score),
            "exam_stats": exam_stats,
        },
        "已采纳并写入正式成绩",
        getattr(request.state, "request_id", ""),
    )


@router.post("/grading/quality-check")
async def check_exam_photo_quality(
    req: QualityCheckRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Pre-grading millisecond quality check on an uploaded exam photo to catch blur/dark shadows early."""
    await enforce_actor_rate_limit(
        request,
        scope="ai_quality_check",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=60,
        workspace_limit=600,
        window_seconds=60,
    )
    file_obj: FileAsset | None = await db_get(db, FileAsset, req.file_id)
    if file_obj is None or file_obj.deleted_at is not None or file_obj.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "试卷图片不存在或无权访问", status_code=404)
    await ensure_file_read_access(db, ws_ctx, file_obj)
    bucket = file_obj.bucket
    object_key = file_obj.object_key
    orig_filename = file_obj.original_filename
    # Release DB connection before MinIO / OCR I/O
    await db.rollback()

    store = get_object_store()
    image_bytes = await asyncio.to_thread(store.get_bytes, bucket, object_key)
    if image_bytes is None:
        raise AppError("RESOURCE_NOT_FOUND", "试卷图片存储对象缺失", status_code=404)
    qc = await PaddleOCRAdapter().check_image_quality(image_bytes, filename=orig_filename)
    return ok_response(qc, "画质检测完成", getattr(request.state, "request_id", ""))


@router.get("/tasks/{task_id}")
async def get_ai_task_detail(
    task_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    task = await db_get(db, AITask, task_id)
    if task is None or task.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "AI 任务不存在", status_code=404)
    await _ensure_task_access(db, ws_ctx, task, require_write=False)

    res = await db_scalar_one_or_none(db, select(AITaskResult).where(AITaskResult.task_id == task.id))
    logs = (await db.execute(select(AITaskLog).where(AITaskLog.task_id == task.id).order_by(AITaskLog.created_at.asc())
        )
    ).scalars().all()
    stu_name = None
    if task.student_id:
        s_obj = await db_get(db, Student, task.student_id)
        if s_obj is not None and s_obj.workspace_id == ws_ctx.workspace.id and s_obj.deleted_at is None:
            stu_name = s_obj.name
    exam_title = None
    if task.source_type == "exam" and task.source_id:
        e_obj = await db_get(db, Exam, task.source_id)
        if e_obj is not None and e_obj.workspace_id == ws_ctx.workspace.id and e_obj.deleted_at is None:
            exam_title = e_obj.title
    homework_title = None
    if task.source_type == "homework" and task.source_id:
        h_obj = await db_get(db, Homework, task.source_id)
        if h_obj is not None and h_obj.workspace_id == ws_ctx.workspace.id and h_obj.deleted_at is None:
            homework_title = h_obj.title

    ws_id = ws_ctx.workspace.id
    tier, has_qw, q_count = compute_task_triage_info(task, res)
    payload_data: dict[str, Any] = {
        "id": str(task.id),
        "class_id": str(task.class_id) if task.class_id else None,
        "task_type": task.task_type,
        "status": task.status,
        "triage_tier": tier,
        "has_quality_warning": has_qw,
        "question_count": q_count,
        "model_name": task.model_name,
        "student_id": str(task.student_id) if task.student_id else None,
        "student_name": stu_name,
        "source_type": task.source_type,
        "source_id": str(task.source_id) if task.source_id else None,
        "exam_title": exam_title,
        "homework_title": homework_title,
        "file_id": (task.input_payload or {}).get("file_id"),
        "answer_key": (task.input_payload or {}).get("answer_key"),
        "error_message": task.error_message,
        "adopted_at": task.adopted_at.isoformat() if task.adopted_at else None,
        "result": (
            {
                "total_score": float(res.total_score) if res.total_score is not None else None,
                "full_score": float(res.full_score) if res.full_score is not None else None,
                "overall_comment": res.overall_comment,
                "low_confidence_count": res.low_confidence_count,
                "partial_salvaged": res.partial_salvaged,
                "raw_ai_output": res.raw_ai_output,
                "teacher_edited_output": res.teacher_edited_output,
            }
            if res
            else None
        ),
        "logs": [
            {"stage": lg.stage, "level": lg.level, "message": lg.message, "created_at": lg.created_at.isoformat()}
            for lg in logs
        ],
    }
    if payload_data["result"] is not None:
        raw_hydrated, edited_hydrated = await hydrate_task_detail_crops(
            db,
            ws_id,
            payload_data["result"]["raw_ai_output"],
            payload_data["result"]["teacher_edited_output"],
        )
        payload_data["result"]["raw_ai_output"] = raw_hydrated
        payload_data["result"]["teacher_edited_output"] = edited_hydrated

    return ok_response(
        payload_data,
        "success",
        getattr(request.state, "request_id", ""),
    )


