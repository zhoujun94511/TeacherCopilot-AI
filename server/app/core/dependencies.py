import uuid
from dataclasses import dataclass
from datetime import UTC
from typing import Any, cast

import jwt
from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.models.auth import Device, User
from app.models.workspace import ClassMember, Classroom, Workspace, WorkspaceMember

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    user: User
    device: Device


@dataclass(frozen=True)
class WorkspaceContext:
    user: User
    device: Device
    workspace: Workspace
    membership: WorkspaceMember


async def get_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> AuthContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError("AUTH_TOKEN_MISSING", "未提供有效的认证凭据", status_code=401)
    try:
        token_str: str = str(cast(Any, credentials).credentials)
        payload = decode_access_token(token_str)
        user_id = uuid.UUID(payload["sub"])
        device_id = uuid.UUID(payload["did"])
        iat = int(payload.get("iat", 0))
    except jwt.ExpiredSignatureError as exc:
        raise AppError("AUTH_TOKEN_EXPIRED", "登录已过期，请刷新或重新登录", status_code=401) from exc
    except Exception as exc:
        raise AppError("AUTH_TOKEN_INVALID", "认证凭据无效", status_code=401) from exc

    row = (
        await db.execute(
            select(User, Device)
            .outerjoin(Device, (Device.id == device_id) & (Device.user_id == User.id))
            .where(User.id == user_id)
        )
    ).first()
    user = cast(User | None, row[0] if row is not None else None)
    if user is None or not user.is_active:
        raise AppError("AUTH_USER_INACTIVE", "账号不可用或已禁用", status_code=401)

    if user.password_changed_at is not None:
        changed_ts = int(
            user.password_changed_at.replace(tzinfo=UTC).timestamp()
            if user.password_changed_at.tzinfo is None
            else user.password_changed_at.timestamp()
        )
        if iat < changed_ts:
            raise AppError("AUTH_TOKEN_REVOKED", "密码已变更，请重新登录", status_code=401)

    device = cast(Device | None, row[1] if row is not None else None)
    if device is None or device.user_id != user.id or device.is_revoked:
        raise AppError("AUTH_TOKEN_REVOKED", "设备会话已注销，请重新登录", status_code=401)

    return AuthContext(user=user, device=device)


async def get_workspace_context(
    x_workspace_id: str | None = Header(default=None, alias="X-Workspace-Id"),
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceContext:
    """Fail-closed Workspace resolution: never fall back to a default workspace."""
    if not x_workspace_id:
        raise AppError("WORKSPACE_HEADER_REQUIRED", "缺少 X-Workspace-Id 请求头", status_code=400)
    try:
        ws_id = uuid.UUID(x_workspace_id)
    except ValueError as exc:
        raise AppError("WORKSPACE_ACCESS_DENIED", "无效的工作空间标识", status_code=403) from exc

    stmt = (
        select(Workspace, WorkspaceMember)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(
            Workspace.id == ws_id,
            Workspace.archived_at.is_(None),
            WorkspaceMember.user_id == auth.user.id,
            WorkspaceMember.status == "active",
        )
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        raise AppError("WORKSPACE_ACCESS_DENIED", "您无权访问该工作空间", status_code=403)

    workspace, membership = row
    return WorkspaceContext(
        user=auth.user,
        device=auth.device,
        workspace=workspace,
        membership=membership,
    )


async def ensure_class_access(
    db: AsyncSession,
    ws_ctx: WorkspaceContext,
    class_id: uuid.UUID,
    require_write: bool = False,
) -> Classroom:
    """Fail-closed Class authorization: never fall back to a default class."""
    cls = cast(Classroom | None, await db_get(db, Classroom, class_id))
    if cls is None or cls.deleted_at is not None or cls.workspace_id != ws_ctx.workspace.id:
        raise AppError("CLASS_ACCESS_DENIED", "班级不存在或无权访问", status_code=403)

    if ws_ctx.membership.role in ("owner", "admin"):
        return cls

    stmt = select(ClassMember).where(
        ClassMember.workspace_id == ws_ctx.workspace.id,
        ClassMember.class_id == cls.id,
        ClassMember.user_id == ws_ctx.user.id,
    )
    member = cast(ClassMember | None, await db_scalar_one_or_none(db, stmt))
    if member is None:
        raise AppError("CLASS_ACCESS_DENIED", "您未被授权访问该班级", status_code=403)
    if require_write and (ws_ctx.membership.role == "viewer" or member.role == "viewer"):
        raise AppError("PERMISSION_DENIED", "当前角色仅有只读权限", status_code=403)
    return cls


async def get_authorized_class_ids(
    db: AsyncSession,
    ws_ctx: WorkspaceContext,
) -> set[uuid.UUID] | None:
    """Returns None for workspace owner/admin (unrestricted), or explicit set of authorized class IDs."""
    if ws_ctx.membership.role in ("owner", "admin"):
        return None
    rows = (
        await db.execute(
            select(ClassMember.class_id).where(
                ClassMember.workspace_id == ws_ctx.workspace.id,
                ClassMember.user_id == ws_ctx.user.id,
            )
        )
    ).scalars().all()
    return set(rows)
