"""Periodic Celery maintenance sweep: recover stale processing AI tasks & prune expired revoked refresh tokens."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, or_, select

from app.core.database import get_engine, get_session_factory, reset_engine
from app.models.ai import AITask, AITaskLog
from app.models.auth import RefreshToken
from app.models.base import utcnow
from app.workers.ai_task_helpers import notify_ai_task_failed
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


async def run_maintenance_sweep(
    session_factory: Any = None,
    *,
    stale_seconds: int = 240,
) -> dict[str, int]:
    """Recover stale processing AI tasks (> stale_seconds) and delete expired revoked RefreshTokens."""
    factory = session_factory or get_session_factory()
    now = utcnow()
    stale_cutoff = now - timedelta(seconds=stale_seconds)

    recovered_tasks = 0
    pruned_tokens = 0

    async with factory() as db:
        stale_tasks = (
            await db.execute(
                select(AITask)
                .where(
                    AITask.status == "processing",
                    AITask.adopted_at.is_(None),
                    AITask.updated_at < stale_cutoff,
                )
                .limit(200)
                .with_for_update()
            )
        ).scalars().all()

        for task in stale_tasks:
            err_msg = "任务长时间未响应，已被定时巡检回收，请点击重试"
            task.status = "failed"
            task.error_code = "AI_TASK_STALE_TIMEOUT"
            task.error_message = err_msg
            db.add(
                AITaskLog(
                    workspace_id=task.workspace_id,
                    task_id=task.id,
                    level="error",
                    stage="failed",
                    message=f"定时巡检发现任务超过 {stale_seconds}s 仍停留在 processing，已自动标记失败",
                )
            )
            notify_ai_task_failed(db, task, err_msg)
            recovered_tasks += 1

        expired_grace_cutoff = now - timedelta(hours=24)
        prune_res = await db.execute(
            delete(RefreshToken).where(
                or_(
                    RefreshToken.expires_at < expired_grace_cutoff,
                    (RefreshToken.expires_at < now) & RefreshToken.revoked_at.is_not(None),
                )
            )
        )
        pruned_tokens = int(getattr(prune_res, "rowcount", 0) or 0)

        # H4: Optional retention-based PII purge for soft-deleted students & expired AI conversations
        from app.core.config import get_settings
        from app.models.ai import AIConversation, AIMessage
        from app.models.core_business import Student
        from app.modules.student.anonymize import anonymize_student_records

        settings = get_settings()
        purged_students = 0
        purged_ai_conversations = 0
        if settings.student_purge_after_days > 0:
            stu_cutoff = now - timedelta(days=settings.student_purge_after_days)
            stale_students = (
                await db.execute(
                    select(Student)
                    .where(
                        Student.deleted_at.is_not(None),
                        Student.deleted_at < stu_cutoff,
                        Student.name != "已注销学生",
                    )
                    .limit(200)
                )
            ).scalars().all()
            for stu in stale_students:
                await anonymize_student_records(db, stu.workspace_id, stu)
                purged_students += 1

        if settings.ai_conversation_retention_days > 0:
            ai_cutoff = now - timedelta(days=settings.ai_conversation_retention_days)
            old_conv_ids = list(
                (
                    await db.execute(
                        select(AIConversation.id)
                        .where(AIConversation.updated_at < ai_cutoff)
                        .limit(200)
                    )
                ).scalars().all()
            )
            if old_conv_ids:
                await db.execute(delete(AIMessage).where(AIMessage.conversation_id.in_(old_conv_ids)))
                del_conv = await db.execute(delete(AIConversation).where(AIConversation.id.in_(old_conv_ids)))
                purged_ai_conversations = int(getattr(del_conv, "rowcount", 0) or 0)

        await db.commit()

    if recovered_tasks or pruned_tokens or purged_students or purged_ai_conversations:
        logger.info(
            "Maintenance sweep completed: recovered_tasks=%s pruned_tokens=%s purged_students=%s purged_ai_conversations=%s",
            recovered_tasks,
            pruned_tokens,
            purged_students,
            purged_ai_conversations,
        )
    return {
        "recovered_tasks": recovered_tasks,
        "pruned_tokens": pruned_tokens,
        "purged_students": purged_students,
        "purged_ai_conversations": purged_ai_conversations,
    }


@celery_app.task(name="ai.maintenance_sweep")
def maintenance_sweep_task() -> dict[str, int]:
    """Celery Beat periodic entry point for system maintenance sweep."""

    async def _run_isolated() -> dict[str, int]:
        reset_engine()
        try:
            return await run_maintenance_sweep()
        finally:
            try:
                await get_engine().dispose()
            finally:
                reset_engine()

    return asyncio.run(_run_isolated())
