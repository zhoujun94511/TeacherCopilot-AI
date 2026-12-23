"""Shared helpers for emitting in-app business event notifications and file isolation checks."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import String, cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_authorized_class_ids
from app.core.exceptions import AppError
from app.models.ai import AITask
from app.models.files_notifications import FileAsset, Notification
from app.models.workspace import ClassMember, WorkspaceMember


def add_notification(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    category: str,
    title: str,
    body: str,
) -> Notification:
    """Stage a single Notification row on the active session."""
    row = Notification(
        workspace_id=workspace_id,
        user_id=user_id,
        category=(category or "system")[:32],
        title=title.strip()[:160],
        body=body.strip(),
    )
    db.add(row)
    return row


def notify_users(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_ids: Iterable[uuid.UUID],
    category: str,
    title: str,
    body: str,
    exclude_user_id: uuid.UUID | None = None,
) -> int:
    """Stage deduplicated Notification rows for multiple recipients."""
    seen: set[uuid.UUID] = set()
    created = 0
    for uid in user_ids:
        if uid is None or uid == exclude_user_id or uid in seen:
            continue
        seen.add(uid)
        add_notification(
            db,
            workspace_id=workspace_id,
            user_id=uid,
            category=category,
            title=title,
            body=body,
        )
        created += 1
    return created


async def get_class_leave_approver_user_ids(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    class_id: uuid.UUID,
) -> list[uuid.UUID]:
    """Return user IDs of workspace owners/admins and class homeroom/leave-approver teachers."""
    ws_admins = (
        await db.execute(
            select(WorkspaceMember.user_id).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.status == "active",
                WorkspaceMember.role.in_(("owner", "admin")),
            )
        )
    ).scalars().all()
    cls_approvers = (
        await db.execute(
            select(ClassMember.user_id)
            .join(
                WorkspaceMember,
                (WorkspaceMember.workspace_id == ClassMember.workspace_id)
                & (WorkspaceMember.user_id == ClassMember.user_id),
            )
            .where(
                ClassMember.workspace_id == workspace_id,
                ClassMember.class_id == class_id,
                WorkspaceMember.status == "active",
                or_(ClassMember.role == "homeroom_teacher", ClassMember.can_approve_leave.is_(True)),
            )
        )
    ).scalars().all()
    return list(dict.fromkeys([*ws_admins, *cls_approvers]))


def _extract_crop_task_id(workspace_id: uuid.UUID, object_key: str) -> uuid.UUID | None:
    prefix = f"ws/{workspace_id}/crops/"
    if not object_key.startswith(prefix):
        return None
    rest = object_key[len(prefix) :].split("/", 1)[0]
    try:
        return uuid.UUID(rest)
    except (ValueError, TypeError):
        return None


async def ensure_file_read_access(
    db: AsyncSession,
    ws_ctx: WorkspaceContext,
    asset: FileAsset,
) -> None:
    """Enforce cross-class and private file isolation for non-admin workspace members."""
    if ws_ctx.membership.role in ("owner", "admin"):
        return

    crop_task_id = _extract_crop_task_id(ws_ctx.workspace.id, asset.object_key)
    if crop_task_id is not None:
        task = await db_get(db, AITask, crop_task_id)
        if task is not None and task.workspace_id == ws_ctx.workspace.id:
            if task.class_id is not None:
                await ensure_class_access(db, ws_ctx, task.class_id, require_write=False)
                return
            if task.created_by == ws_ctx.user.id:
                return
            raise AppError("PERMISSION_DENIED", "无权访问该试卷切图文件", status_code=403)
        if asset.uploaded_by == ws_ctx.user.id:
            return
        raise AppError("PERMISSION_DENIED", "无权访问该私有文件", status_code=403)

    if asset.uploaded_by == ws_ctx.user.id:
        return

    file_id_str = str(asset.id)
    linked_rows = (
        await db.execute(
            select(AITask.class_id, AITask.created_by, AITask.input_payload).where(
                AITask.workspace_id == ws_ctx.workspace.id,
                cast(AITask.input_payload, String).contains(file_id_str),
            )
        )
    ).all()
    matched_tasks = [
        (cls_id, creator_id)
        for cls_id, creator_id, payload in linked_rows
        if isinstance(payload, dict) and str(payload.get("file_id") or "") == file_id_str
    ]
    if matched_tasks:
        auth_class_ids = set(await get_authorized_class_ids(db, ws_ctx) or [])
        for cls_id, creator_id in matched_tasks:
            if cls_id is not None and cls_id in auth_class_ids:
                return
            if cls_id is None and creator_id == ws_ctx.user.id:
                return
        raise AppError("PERMISSION_DENIED", "无权访问其他班级的教学文件", status_code=403)

    raise AppError("PERMISSION_DENIED", "无权访问他人上传的私有文件", status_code=403)
