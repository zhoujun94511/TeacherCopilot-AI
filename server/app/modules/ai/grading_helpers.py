"""Shared helpers for AI grading task triage, async dispatch, atomic adoption, and crop hydration."""

from __future__ import annotations

import asyncio
import base64
import logging
import uuid
import weakref
from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import db_get, db_scalar_one_or_none, get_session_factory
from app.core.dependencies import WorkspaceContext, ensure_class_access
from app.core.exceptions import AppError
from app.models.ai import AITask
from app.models.core_business import Exam, ExamScore, Student
from app.models.extended_business import HomeworkSubmission
from app.models.files_notifications import FileAsset
from app.storage.object_store import get_object_store

logger = logging.getLogger(__name__)

_INPROCESS_GRADING_MAX_CONCURRENCY = 2
_inprocess_semaphores: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary()
)


def get_inprocess_grading_semaphore() -> asyncio.Semaphore:
    """Return a per-event-loop bounded semaphore (max 2) for in-process BackgroundTasks grading."""
    loop = asyncio.get_running_loop()
    if loop.is_closed():
        raise RuntimeError("Event loop is closed")
    sem = _inprocess_semaphores.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(_INPROCESS_GRADING_MAX_CONCURRENCY)
        _inprocess_semaphores[loop] = sem
    return sem


async def run_inprocess_grading_task(task_id: str) -> dict[str, Any]:
    """Execute grading task in-process behind a bounded concurrency semaphore."""
    from app.workers.ai_tasks import execute_ai_task

    async with get_inprocess_grading_semaphore():
        return await execute_ai_task(task_id)


async def dispatch_grading_task(task_id: str, background_tasks: BackgroundTasks) -> bool:
    """Dispatch a grading task via Celery off the event loop, or bounded in-process BackgroundTasks."""
    dispatched = False
    settings = get_settings()
    if settings.celery_dispatch_enabled:
        try:
            from app.workers.ai_tasks import run_grading_task

            async_res = await asyncio.to_thread(run_grading_task.delay, task_id)
            celery_id = str(getattr(async_res, "id", "") or "").strip()
            if celery_id:
                try:
                    tid = uuid.UUID(task_id)
                    async with get_session_factory()() as sess:
                        await sess.execute(
                            update(AITask).where(AITask.id == tid).values(celery_task_id=celery_id)
                        )
                        await sess.commit()
                except Exception as exc:
                    logger.warning("Failed to persist celery_task_id for task %s: %s", task_id, exc)
            dispatched = True
        except Exception as exc:
            logger.warning(
                "Celery dispatch failed for task %s, falling back to BackgroundTasks: %s",
                task_id,
                exc,
            )
            dispatched = False
    if not dispatched and settings.app_env != "test":
        background_tasks.add_task(run_inprocess_grading_task, task_id)
        dispatched = True
    return dispatched


async def revoke_celery_task_best_effort(celery_task_id: str | None) -> bool:
    """Best-effort revoke of a queued/running Celery task without blocking the event loop."""
    cid = (celery_task_id or "").strip()
    if not cid:
        return False
    try:
        from app.workers.celery_app import celery_app

        await asyncio.to_thread(celery_app.control.revoke, cid, terminate=False)
        return True
    except Exception as exc:
        logger.warning("Best-effort Celery revoke failed for %s: %s", cid, exc)
        return False


def build_task_list_payload(
    rows: list[AITask],
    res_map: dict[uuid.UUID, tuple[Decimal | None, Decimal | None, int, dict[str, Any] | None]],
    stu_map: dict[uuid.UUID, str],
    exam_map: dict[uuid.UUID, str],
    hw_map: dict[uuid.UUID, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Serialize AITask list rows with triage tier summary."""
    items: list[dict[str, Any]] = []
    tier_counts = {"green": 0, "yellow": 0, "red": 0, "completed": 0, "processing": 0}
    for t in rows:
        res_tuple = res_map.get(t.id)
        if res_tuple is not None:
            r_total, r_full, r_low, r_raw = res_tuple
            tier, has_qw, q_count = compute_triage_info(
                t,
                raw_ai_output=r_raw,
                total_score=r_total,
                low_confidence_count=r_low,
                has_result=True,
            )
        else:
            r_total, r_full, r_low = None, None, 0
            tier, has_qw, q_count = compute_triage_info(t, has_result=False)
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        items.append(
            {
                "id": str(t.id),
                "class_id": str(t.class_id) if t.class_id else None,
                "task_type": t.task_type,
                "status": t.status,
                "triage_tier": tier,
                "has_quality_warning": has_qw,
                "question_count": q_count,
                "model_name": t.model_name,
                "student_id": str(t.student_id) if t.student_id else None,
                "student_name": stu_map.get(t.student_id) if t.student_id else None,
                "source_type": t.source_type,
                "source_id": str(t.source_id) if t.source_id else None,
                "exam_title": exam_map.get(t.source_id) if (t.source_type == "exam" and t.source_id) else None,
                "homework_title": (hw_map or {}).get(t.source_id) if (t.source_type == "homework" and t.source_id) else None,
                "file_id": (t.input_payload or {}).get("file_id"),
                "total_score": float(r_total) if r_total is not None else None,
                "full_score": float(r_full) if r_full is not None else None,
                "low_confidence_count": r_low,
                "error_message": t.error_message,
                "adopted_at": t.adopted_at.isoformat() if t.adopted_at else None,
                "created_at": t.created_at.isoformat(),
            }
        )
    return items, tier_counts


async def ensure_task_access(
    db: AsyncSession, ws_ctx: WorkspaceContext, task: AITask, *, require_write: bool
) -> None:
    if task.class_id:
        await ensure_class_access(db, ws_ctx, task.class_id, require_write=require_write)
    elif require_write and ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权操作 AI 任务", status_code=403)
    elif ws_ctx.membership.role not in ("owner", "admin") and task.created_by != ws_ctx.user.id:
        raise AppError("PERMISSION_DENIED", "无权访问他人工作空间级 AI 任务", status_code=403)


def compute_triage_info(
    task: AITask,
    *,
    raw_ai_output: dict[str, Any] | None = None,
    total_score: Decimal | None = None,
    low_confidence_count: int = 0,
    has_result: bool = False,
) -> tuple[str, bool, int]:
    """Classify task into green/yellow/red/completed/processing without needing teacher_edited_output."""
    raw = raw_ai_output or {}
    ocr_quality = (raw.get("ocr") or {}).get("quality") or {}
    warnings = list(ocr_quality.get("warnings") or [])
    has_severe_warning = any(("模糊" in str(w) or "偏暗" in str(w)) for w in warnings)
    questions = raw.get("questions") or []
    q_count = len(questions) if isinstance(questions, list) else 0

    if task.status == "completed":
        return "completed", bool(warnings), q_count
    if task.status == "failed":
        return "red", bool(warnings), q_count
    if task.status != "review_required" or not has_result or total_score is None:
        return "processing", bool(warnings), q_count

    low_cnt = int(low_confidence_count or 0)
    if task.source_type in ("exam", "homework") and task.student_id is None:
        return "yellow", bool(warnings), q_count
    if low_cnt == 0 and not has_severe_warning:
        return "green", bool(warnings), q_count
    if low_cnt <= 2:
        return "yellow", bool(warnings), q_count
    return "red", bool(warnings), q_count


async def compute_exam_stats(db: AsyncSession, exam_id: uuid.UUID) -> dict[str, Any] | None:
    exam = await db_get(db, Exam, exam_id)
    if exam is None or exam.deleted_at is not None:
        return None
    all_scores = (
        await db.execute(
            select(ExamScore.score)
            .join(Student, Student.id == ExamScore.student_id)
            .where(ExamScore.exam_id == exam.id, Student.deleted_at.is_(None))
        )
    ).scalars().all()
    vals = [float(s) for s in all_scores]
    if not vals:
        return None
    cnt = len(vals)
    avg = round(sum(vals) / cnt, 2)
    pass_rate = round(sum(1 for v in vals if v >= float(exam.pass_score)) * 100.0 / cnt, 1)
    exc_rate = round(sum(1 for v in vals if v >= float(exam.excellent_score)) * 100.0 / cnt, 1)
    return {
        "exam_id": str(exam.id),
        "exam_title": exam.title,
        "count": cnt,
        "average": avg,
        "highest": max(vals),
        "lowest": min(vals),
        "pass_rate": pass_rate,
        "excellent_rate": exc_rate,
    }


def hydrate_edited_output_crops(
    raw_output: dict[str, Any] | None,
    edited_output: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Merge read-only crop metadata from raw_ai_output onto a copy of teacher_edited_output for detail views."""
    if not isinstance(edited_output, dict):
        return edited_output
    raw_qs = raw_output.get("questions") if isinstance(raw_output, dict) else None
    edited_qs = edited_output.get("questions")
    if not isinstance(raw_qs, list) or not isinstance(edited_qs, list):
        return edited_output

    raw_crops_by_no: dict[str, dict[str, Any]] = {}
    for q in raw_qs:
        if not isinstance(q, dict) or q.get("no") is None:
            continue
        meta: dict[str, Any] = {}
        if q.get("crop_file_id"):
            meta["crop_file_id"] = q["crop_file_id"]
        if q.get("crop_data_url"):
            meta["crop_data_url"] = q["crop_data_url"]
        if meta:
            raw_crops_by_no[str(q["no"])] = meta

    if not raw_crops_by_no:
        return edited_output

    hydrated_qs: list[Any] = []
    for q in edited_qs:
        if isinstance(q, dict) and q.get("no") is not None:
            item = dict(q)
            crop_meta = raw_crops_by_no.get(str(q["no"]))
            if crop_meta:
                for k, v in crop_meta.items():
                    if not item.get(k):
                        item[k] = v
            hydrated_qs.append(item)
        else:
            hydrated_qs.append(q)

    return {**edited_output, "questions": hydrated_qs}


async def hydrate_task_detail_crops(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    raw_output: dict[str, Any] | None,
    edited_output: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Hydrate per-question crop_data_url on demand from object storage for detail APIs (never mutates DB)."""
    merged_edited = hydrate_edited_output_crops(raw_output, edited_output)
    crop_uuids: set[uuid.UUID] = set()
    for out in (raw_output, merged_edited):
        if not isinstance(out, dict):
            continue
        qs = out.get("questions")
        if not isinstance(qs, list):
            continue
        for q in qs:
            if not isinstance(q, dict):
                continue
            fid_raw = q.get("crop_file_id")
            if fid_raw and not q.get("crop_data_url"):
                try:
                    crop_uuids.add(uuid.UUID(str(fid_raw)))
                except (ValueError, TypeError):
                    continue

    if not crop_uuids:
        return raw_output, merged_edited

    asset_rows = (
        await db.execute(
            select(FileAsset.id, FileAsset.bucket, FileAsset.object_key, FileAsset.mime_type).where(
                FileAsset.id.in_(crop_uuids),
                FileAsset.workspace_id == workspace_id,
                FileAsset.deleted_at.is_(None),
            )
        )
    ).all()
    # Release DB connection before parallel object storage I/O
    await db.rollback()
    if not asset_rows:
        return raw_output, merged_edited

    store = get_object_store()

    async def _load_crop(fid_str: str, bucket: str, key: str, mime: str) -> tuple[str, str | None]:
        try:
            raw_bytes = await asyncio.to_thread(store.get_bytes, bucket, key)
            if not raw_bytes:
                return fid_str, None
            safe_mime = mime if (mime and mime.startswith("image/")) else "image/jpeg"
            b64 = base64.b64encode(raw_bytes).decode("ascii")
            return fid_str, f"data:{safe_mime};base64,{b64}"
        except Exception:
            return fid_str, None

    loaded_pairs = await asyncio.gather(
        *(_load_crop(str(fid), bkt, key, mime) for fid, bkt, key, mime in asset_rows)
    )
    crop_urls = {fid_str: url for fid_str, url in loaded_pairs if url}
    if not crop_urls:
        return raw_output, merged_edited

    def _inject(output: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(output, dict):
            return output
        questions = output.get("questions")
        if not isinstance(questions, list):
            return output
        new_qs: list[Any] = []
        changed = False
        for item in questions:
            if isinstance(item, dict) and item.get("crop_file_id") and not item.get("crop_data_url"):
                crop_url = crop_urls.get(str(item["crop_file_id"]))
                if crop_url:
                    q_copy = dict(item)
                    q_copy["crop_data_url"] = crop_url
                    new_qs.append(q_copy)
                    changed = True
                    continue
            new_qs.append(item)
        return {**output, "questions": new_qs} if changed else output

    return _inject(raw_output), _inject(merged_edited)


async def upsert_exam_score_atomic(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    class_id: uuid.UUID,
    exam_id: uuid.UUID,
    student_id: uuid.UUID,
    score: Decimal,
    comment: str | None,
    source: str,
    recorded_by: uuid.UUID,
    existing_row: ExamScore | None = None,
) -> ExamScore:
    """Atomically upsert ExamScore with savepoint IntegrityError recovery (PostgreSQL & SQLite safe)."""
    row = existing_row
    if row is None:
        try:
            async with db.begin_nested():
                row = ExamScore(
                    workspace_id=workspace_id,
                    class_id=class_id,
                    exam_id=exam_id,
                    student_id=student_id,
                    score=score,
                    comment=comment,
                    source=source,
                    recorded_by=recorded_by,
                    version=1,
                )
                db.add(row)
                await db.flush()
            return row
        except IntegrityError:
            row = await db_scalar_one_or_none(
                db,
                select(ExamScore)
                .where(ExamScore.exam_id == exam_id, ExamScore.student_id == student_id)
                .with_for_update(),
            )
            if row is None:
                raise
    row.score = score
    row.comment = comment
    row.source = source
    row.recorded_by = recorded_by
    row.version = (row.version or 1) + 1
    return row


async def upsert_homework_submission_atomic(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    homework_id: uuid.UUID,
    student_id: uuid.UUID,
    status: str,
    score: Decimal,
    feedback: str | None,
    now: datetime,
    existing_row: HomeworkSubmission | None = None,
) -> HomeworkSubmission:
    """Atomically upsert HomeworkSubmission with savepoint IntegrityError recovery."""
    row = existing_row
    if row is None:
        try:
            async with db.begin_nested():
                row = HomeworkSubmission(
                    workspace_id=workspace_id,
                    homework_id=homework_id,
                    student_id=student_id,
                    status=status,
                    score=score,
                    feedback=feedback,
                    submitted_at=now,
                    version=1,
                )
                db.add(row)
                await db.flush()
            return row
        except IntegrityError:
            row = await db_scalar_one_or_none(
                db,
                select(HomeworkSubmission)
                .where(
                    HomeworkSubmission.homework_id == homework_id,
                    HomeworkSubmission.student_id == student_id,
                )
                .with_for_update(),
            )
            if row is None:
                raise
    row.status = status
    row.score = score
    if feedback:
        row.feedback = feedback
    row.version = (row.version or 1) + 1
    return row
