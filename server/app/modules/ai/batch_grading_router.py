import logging
import re
import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.models.workspace import ClassMember
from app.modules.ai.grading_helpers import (
    compute_exam_stats,
    dispatch_grading_task,
    upsert_exam_score_atomic,
    upsert_homework_submission_atomic,
)
from app.modules.ai.schemas import BatchAdoptRequest
from app.modules.ai.tasks_router import compute_task_triage_info
from app.modules.file_notification.helpers import ensure_file_read_access

router = APIRouter()
logger = logging.getLogger(__name__)


class BatchCreateGradingRequest(BaseModel):
    class_id: uuid.UUID
    exam_id: uuid.UUID
    file_ids: list[uuid.UUID] = Field(min_length=1, max_length=60)
    provider_id: uuid.UUID | None = None
    answer_key: str | None = Field(default="", max_length=8000)
    idempotency_key: str | None = Field(default=None, max_length=96)


class AssignTaskStudentRequest(BaseModel):
    student_id: uuid.UUID


class _StudentTextMatcher:
    """Pre-sorted and pre-compiled student matcher avoiding O(files * students) regex compilation."""

    def __init__(self, students: list[Student]) -> None:
        self._sno_patterns: list[tuple[re.Pattern[str], Student]] = []
        for stu in sorted(students, key=lambda s: -len((s.student_no or "").strip())):
            sno = (stu.student_no or "").strip()
            if sno:
                self._sno_patterns.append((re.compile(rf"(?<!\d){re.escape(sno)}(?!\d)"), stu))
        self._by_name: list[Student] = [
            stu for stu in sorted(students, key=lambda s: -len(s.name)) if stu.name and len(stu.name) >= 2
        ]

    def match(self, text: str) -> Student | None:
        if not text:
            return None
        norm = text.strip()
        for pat, stu in self._sno_patterns:
            if pat.search(norm):
                return stu
        for stu in self._by_name:
            if stu.name in norm:
                return stu
        return None


def match_student_from_text(text: str, students: list[Student]) -> Student | None:
    return _StudentTextMatcher(students).match(text)


async def _reuse_existing_batch_tasks(
    db: AsyncSession,
    ws_id: uuid.UUID,
    req: BatchCreateGradingRequest,
    derived_idem_keys: list[str],
    request: Request,
    *,
    cause: Exception | None = None,
) -> dict[str, Any] | None:
    existing_tasks = (
        await db.execute(
            select(AITask).where(
                AITask.workspace_id == ws_id,
                AITask.idempotency_key.in_(derived_idem_keys),
            )
        )
    ).scalars().all()
    if not existing_tasks:
        return None
    for et in existing_tasks:
        if et.class_id != req.class_id or et.source_id != req.exam_id:
            err = AppError("IDEMPOTENCY_CONFLICT", "批量幂等键与目标班级或考试不匹配", status_code=409)
            if cause is not None:
                raise err from cause
            raise err
    if len(existing_tasks) != len(derived_idem_keys):
        err = AppError("IDEMPOTENCY_CONFLICT", "批量幂等键对应的任务数量与原请求不一致", status_code=409)
        if cause is not None:
            raise err from cause
        raise err

    stu_ids = {t.student_id for t in existing_tasks if t.student_id}
    stu_name_map = (
        {
            sid: sname
            for sid, sname in (
                await db.execute(
                    select(Student.id, Student.name).where(
                        Student.id.in_(stu_ids),
                        Student.workspace_id == ws_id,
                        Student.deleted_at.is_(None),
                    )
                )
            ).all()
        }
        if stu_ids
        else {}
    )
    by_key = {t.idempotency_key: t for t in existing_tasks}
    reused_items = []
    reused_matched = 0
    for key in derived_idem_keys:
        t = by_key.get(key)
        if t is None:
            continue
        if t.student_id:
            reused_matched += 1
        payload = t.input_payload or {}
        reused_items.append(
            {
                "task_id": str(t.id),
                "file_id": payload.get("file_id"),
                "filename": payload.get("filename"),
                "student_id": str(t.student_id) if t.student_id else None,
                "student_name": stu_name_map.get(t.student_id) if t.student_id else None,
                "needs_student_match": t.student_id is None,
            }
        )
    return ok_response(
        {
            "created_count": len(reused_items),
            "matched_count": reused_matched,
            "unmatched_count": len(reused_items) - reused_matched,
            "reused": True,
            "items": reused_items,
        },
        "幂等命中已有批量批改任务",
        getattr(request.state, "request_id", ""),
    )


@router.post("/tasks/batch-create")
async def batch_create_grading_tasks(
    req: BatchCreateGradingRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Batch enqueue scanned exam papers with automatic student_no/name header matching."""
    await enforce_actor_rate_limit(
        request,
        scope="ai_batch_create",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=10,
        workspace_limit=30,
        window_seconds=60,
    )
    await ensure_class_access(db, ws_ctx, req.class_id, require_write=True)
    exam = await db_get(db, Exam, req.exam_id)
    if exam is None or exam.deleted_at is not None or exam.workspace_id != ws_ctx.workspace.id or exam.class_id != req.class_id:
        raise AppError("RESOURCE_NOT_FOUND", "关联考试不存在于该班级", status_code=404)

    ws_id = ws_ctx.workspace.id
    batch_idem = (req.idempotency_key or "").strip() or None
    derived_idem_keys = [f"{batch_idem}:{idx}" for idx in range(len(req.file_ids))] if batch_idem else []

    if derived_idem_keys:
        reused_resp = await _reuse_existing_batch_tasks(db, ws_id, req, derived_idem_keys, request)
        if reused_resp is not None:
            return reused_resp

    if req.provider_id:
        provider: AIProvider | None = await db_get(db, AIProvider, req.provider_id)
        if provider is None or provider.workspace_id != ws_ctx.workspace.id:
            raise AppError("RESOURCE_NOT_FOUND", "指定 AI 供应商不存在", status_code=404)
        if not provider.is_active:
            raise AppError("INVALID_OPERATION", "指定的 AI 模型供应商已停用，请先启用或切换其他模型", status_code=400)
    else:
        provider = await db_scalar_one_or_none(
            db,
            select(AIProvider)
            .where(AIProvider.workspace_id == ws_ctx.workspace.id, AIProvider.is_active.is_(True))
            .order_by(AIProvider.is_default.desc(), AIProvider.created_at.desc())
            .limit(1),
        )

    students = list(
        (
            await db.execute(
                select(Student).where(
                    Student.class_id == req.class_id,
                    Student.workspace_id == ws_ctx.workspace.id,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalars().all()
    )
    file_rows = {
        f.id: f
        for f in (
            await db.execute(
                select(FileAsset).where(
                    FileAsset.id.in_(req.file_ids),
                    FileAsset.workspace_id == ws_ctx.workspace.id,
                    FileAsset.deleted_at.is_(None),
                )
            )
        ).scalars().all()
    }
    if len(file_rows) != len(set(req.file_ids)):
        raise AppError("RESOURCE_NOT_FOUND", "部分上传试卷文件不存在或无权访问", status_code=404)
    for fobj in file_rows.values():
        await ensure_file_read_access(db, ws_ctx, fobj)

    matcher = _StudentTextMatcher(students)
    answer_key_clean = (req.answer_key or "").strip()

    created_items: list[dict[str, Any]] = []
    created_ids: list[str] = []
    new_tasks: list[AITask] = []
    new_logs: list[AITaskLog] = []
    matched_count = 0

    for idx, fid in enumerate(req.file_ids):
        fobj = file_rows[fid]
        # Fast pre-compiled filename match in HTTP path; OCR header matching runs asynchronously in Worker
        matched = matcher.match(fobj.original_filename or "")
        if matched is not None:
            matched_count += 1

        task_id = uuid.uuid4()
        task = AITask(
            id=task_id,
            workspace_id=ws_ctx.workspace.id,
            class_id=req.class_id,
            task_type="exam_grading",
            idempotency_key=derived_idem_keys[idx] if derived_idem_keys else None,
            source_type="exam",
            source_id=exam.id,
            student_id=matched.id if matched else None,
            provider_id=provider.id if provider else None,
            status="queued",
            input_payload={
                "file_id": str(fobj.id),
                "filename": fobj.original_filename,
                "answer_key": answer_key_clean,
                "needs_student_match": matched is None,
            },
            created_by=ws_ctx.user.id,
        )
        new_tasks.append(task)
        new_logs.append(
            AITaskLog(
                workspace_id=ws_ctx.workspace.id,
                task_id=task_id,
                level="info" if matched else "warning",
                stage="queued",
                message=(
                    f"批量连拍入队，已自动匹配学生：{matched.name}"
                    if matched
                    else "批量连拍入队，未自动识别到学生姓名/学号，待教师手动指定"
                ),
            )
        )
        created_ids.append(str(task_id))
        created_items.append(
            {
                "task_id": str(task_id),
                "file_id": str(fobj.id),
                "filename": fobj.original_filename,
                "student_id": str(matched.id) if matched else None,
                "student_name": matched.name if matched else None,
                "needs_student_match": matched is None,
            }
        )

    db.add_all(new_tasks)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        if derived_idem_keys:
            reused_resp = await _reuse_existing_batch_tasks(
                db, ws_id, req, derived_idem_keys, request, cause=exc
            )
            if reused_resp is not None:
                return reused_resp
        raise
    db.add_all(new_logs)
    await db.commit()

    for tid in created_ids:
        await dispatch_grading_task(tid, background_tasks)

    return ok_response(
        {
            "created_count": len(created_items),
            "matched_count": matched_count,
            "unmatched_count": len(created_items) - matched_count,
            "reused": False,
            "items": created_items,
        },
        "批量批改任务已入队",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/tasks/{task_id}/assign-student")
async def assign_task_student(
    task_id: uuid.UUID,
    req: AssignTaskStudentRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Bind or correct the student for an unmatched batch-scanned grading task."""
    task = await db_scalar_one_or_none(db, select(AITask).where(AITask.id == task_id).with_for_update())
    if task is None or task.workspace_id != ws_ctx.workspace.id or task.class_id is None:
        raise AppError("RESOURCE_NOT_FOUND", "AI 任务不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, task.class_id, require_write=True)
    if task.adopted_at is not None:
        raise AppError("AI_TASK_ALREADY_ADOPTED", "已采纳的任务不允许变更学生", status_code=409)

    stu = await db_get(db, Student, req.student_id)
    if stu is None or stu.deleted_at is not None or stu.class_id != task.class_id or stu.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在于该班级", status_code=404)

    task.student_id = stu.id
    payload = dict(task.input_payload or {})
    payload["needs_student_match"] = False
    task.input_payload = payload
    await db.commit()
    return ok_response(
        {"task_id": str(task.id), "student_id": str(stu.id), "student_name": stu.name},
        "已绑定批改学生",
        getattr(request.state, "request_id", ""),
    )


@router.post("/tasks/batch-adopt")
async def batch_adopt_grading_tasks(
    req: BatchAdoptRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """One-click batch adoption for high-confidence (green-tier) grading tasks."""
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权批量采纳 AI 任务", status_code=403)
    stmt = select(AITask).where(
        AITask.workspace_id == ws_ctx.workspace.id,
        AITask.status == "review_required",
        AITask.adopted_at.is_(None),
    )
    if ws_ctx.membership.role not in ("owner", "admin"):
        auth_class_ids = (
            await db.execute(
                select(ClassMember.class_id).where(
                    ClassMember.workspace_id == ws_ctx.workspace.id,
                    ClassMember.user_id == ws_ctx.user.id,
                    ClassMember.role != "viewer",
                )
            )
        ).scalars().all()
        stmt = stmt.where(
            AITask.class_id.in_(auth_class_ids)
            | (AITask.class_id.is_(None) & (AITask.created_by == ws_ctx.user.id))
        )
    if req.task_ids:
        stmt = stmt.where(AITask.id.in_(req.task_ids))
    if req.exam_id:
        stmt = stmt.where(AITask.source_type == "exam", AITask.source_id == req.exam_id)

    tasks = (
        await db.execute(stmt.order_by(AITask.id.asc()).limit(100).with_for_update())
    ).scalars().all()
    if not tasks:
        return ok_response(
            {"adopted_count": 0, "adopted_ids": [], "skipped_ids": [], "exam_stats": None},
            "当前没有可批量采纳的待复核任务",
            getattr(request.state, "request_id", ""),
        )

    res_rows = (
        await db.execute(select(AITaskResult).where(AITaskResult.task_id.in_([t.id for t in tasks])))
    ).scalars().all()
    res_map = {r.task_id: r for r in res_rows}

    adopted_ids: list[str] = []
    skipped_ids: list[str] = []
    touched_exam_id: uuid.UUID | None = req.exam_id
    now = utcnow()

    stu_ids = {t.student_id for t in tasks if t.student_id}
    stu_map = (
        {
            s.id: s
            for s in (
                await db.execute(
                    select(Student).where(
                        Student.id.in_(stu_ids),
                        Student.workspace_id == ws_ctx.workspace.id,
                        Student.deleted_at.is_(None),
                    )
                )
            ).scalars().all()
        }
        if stu_ids
        else {}
    )
    exam_ids = sorted({t.source_id for t in tasks if t.source_type == "exam" and t.source_id})
    exam_map = (
        {
            e.id: e
            for e in (
                await db.execute(
                    select(Exam)
                    .where(
                        Exam.id.in_(exam_ids),
                        Exam.workspace_id == ws_ctx.workspace.id,
                        Exam.deleted_at.is_(None),
                    )
                    .order_by(Exam.id.asc())
                    .with_for_update()
                )
            ).scalars().all()
        }
        if exam_ids
        else {}
    )
    target_exam_student_ids = {t.student_id for t in tasks if t.source_type == "exam" and t.student_id}
    score_map = (
        {
            (s.exam_id, s.student_id): s
            for s in (
                await db.execute(
                    select(ExamScore)
                    .where(
                        ExamScore.exam_id.in_(exam_ids),
                        ExamScore.student_id.in_(target_exam_student_ids),
                    )
                    .order_by(ExamScore.id.asc())
                    .with_for_update()
                )
            ).scalars().all()
        }
        if exam_ids and target_exam_student_ids
        else {}
    )
    hw_ids = sorted({t.source_id for t in tasks if t.source_type == "homework" and t.source_id})
    hw_map = (
        {
            h.id: h
            for h in (
                await db.execute(
                    select(Homework)
                    .where(
                        Homework.id.in_(hw_ids),
                        Homework.workspace_id == ws_ctx.workspace.id,
                        Homework.deleted_at.is_(None),
                    )
                    .order_by(Homework.id.asc())
                    .with_for_update()
                )
            ).scalars().all()
        }
        if hw_ids
        else {}
    )
    target_hw_student_ids = {t.student_id for t in tasks if t.source_type == "homework" and t.student_id}
    sub_map = (
        {
            (s.homework_id, s.student_id): s
            for s in (
                await db.execute(
                    select(HomeworkSubmission)
                    .where(
                        HomeworkSubmission.homework_id.in_(hw_ids),
                        HomeworkSubmission.workspace_id == ws_ctx.workspace.id,
                        HomeworkSubmission.student_id.in_(target_hw_student_ids),
                    )
                    .order_by(HomeworkSubmission.id.asc())
                    .with_for_update()
                )
            ).scalars().all()
        }
        if hw_ids and target_hw_student_ids
        else {}
    )

    for task in tasks:
        res = res_map.get(task.id)
        tier, _, _ = compute_task_triage_info(task, res)
        if res is None or res.total_score is None:
            skipped_ids.append(str(task.id))
            continue
        if task.source_type in ("exam", "homework") and (task.student_id is None or task.source_id is None):
            skipped_ids.append(str(task.id))
            continue
        if req.only_green and tier != "green":
            skipped_ids.append(str(task.id))
            continue

        stu_obj = stu_map.get(task.student_id) if task.student_id else None
        if task.source_type in ("exam", "homework") and (
            stu_obj is None or (task.class_id is not None and stu_obj.class_id != task.class_id)
        ):
            skipped_ids.append(str(task.id))
            continue

        if task.source_type == "exam" and task.source_id and task.student_id:
            exam = exam_map.get(task.source_id)
            if (
                exam is None
                or (task.class_id is not None and exam.class_id != task.class_id)
                or (stu_obj is not None and stu_obj.class_id != exam.class_id)
                or res.total_score < Decimal("0")
                or res.total_score > exam.full_score
            ):
                skipped_ids.append(str(task.id))
                continue
            touched_exam_id = exam.id
            score_row = await upsert_exam_score_atomic(
                db,
                workspace_id=ws_ctx.workspace.id,
                class_id=exam.class_id,
                exam_id=exam.id,
                student_id=task.student_id,
                score=res.total_score,
                comment=res.overall_comment,
                source="ai_adopted",
                recorded_by=ws_ctx.user.id,
                existing_row=score_map.get((exam.id, task.student_id)),
            )
            score_map[(exam.id, task.student_id)] = score_row
        elif task.source_type == "homework" and task.source_id and task.student_id:
            hw = hw_map.get(task.source_id)
            if (
                hw is None
                or (task.class_id is not None and hw.class_id != task.class_id)
                or (stu_obj is not None and stu_obj.class_id != hw.class_id)
                or res.total_score < Decimal("0")
                or res.total_score > Decimal("9999.99")
            ):
                skipped_ids.append(str(task.id))
                continue
            sub_row = await upsert_homework_submission_atomic(
                db,
                workspace_id=ws_ctx.workspace.id,
                homework_id=task.source_id,
                student_id=task.student_id,
                status="graded",
                score=res.total_score,
                feedback=res.overall_comment,
                now=now,
                existing_row=sub_map.get((task.source_id, task.student_id)),
            )
            sub_map[(task.source_id, task.student_id)] = sub_row

        task.adopted_at = now
        task.adopted_by = ws_ctx.user.id
        task.status = "completed"
        adopted_ids.append(str(task.id))

    if adopted_ids:
        db.add(
            AuditLog(
                workspace_id=ws_ctx.workspace.id,
                actor_id=ws_ctx.user.id,
                device_id=ws_ctx.device.id,
                action="ai.batch_adopt_grading",
                entity_type="ai_task",
                entity_id=adopted_ids[0],
                details={"adopted_count": len(adopted_ids), "skipped_count": len(skipped_ids), "adopted_ids": adopted_ids[:20]},
                request_id=getattr(request.state, "request_id", ""),
            )
        )
    await db.commit()

    exam_stats = await compute_exam_stats(db, touched_exam_id) if touched_exam_id else None
    return ok_response(
        {
            "adopted_count": len(adopted_ids),
            "adopted_ids": adopted_ids,
            "skipped_ids": skipped_ids,
            "exam_stats": exam_stats,
        },
        f"已一键采纳 {len(adopted_ids)} 份高置信试卷并写入正式成绩",
        getattr(request.state, "request_id", ""),
    )
