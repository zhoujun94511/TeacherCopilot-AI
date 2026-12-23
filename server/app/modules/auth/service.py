import asyncio
import re
import uuid
from datetime import UTC, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import db_get, db_scalar_one_or_none
from app.core.exceptions import AppError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.audit import AuditLog
from app.models.auth import Device, RefreshToken, User
from app.models.base import utcnow
from app.models.workspace import Workspace, WorkspaceMember
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    DeviceItem,
    LoginRequest,
    RegisterRequest,
    TokenPairResponse,
    UserProfile,
    WorkspaceSummary,
)


def _validate_password_strength(password: str) -> None:
    if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise AppError(
            "AUTH_PASSWORD_WEAK",
            "密码长度至少 8 位，且必须同时包含字母和数字",
            status_code=422,
        )


async def upsert_device(
    db: AsyncSession,
    user_id: uuid.UUID,
    device_identifier: str,
    platform: str,
    device_name: str | None = None,
    app_version: str | None = None,
) -> Device:
    stmt = select(Device).where(
        Device.user_id == user_id,
        Device.device_identifier == device_identifier,
    )
    device = await db_scalar_one_or_none(db, stmt)
    now = utcnow()
    if device is None:
        from sqlalchemy.exc import IntegrityError

        try:
            async with db.begin_nested():
                device = Device(
                    user_id=user_id,
                    device_identifier=device_identifier,
                    platform=platform,
                    device_name=device_name,
                    app_version=app_version,
                    is_revoked=False,
                    last_seen_at=now,
                )
                db.add(device)
                await db.flush()
        except IntegrityError:
            device = await db_scalar_one_or_none(db, stmt)
            if device is None:
                raise
            device.is_revoked = False
            device.platform = platform
            device.device_name = device_name or device.device_name
            device.app_version = app_version or device.app_version
            device.last_seen_at = now
    else:
        device.is_revoked = False
        device.platform = platform
        device.device_name = device_name or device.device_name
        device.app_version = app_version or device.app_version
        device.last_seen_at = now
    return device


async def list_user_workspaces(db: AsyncSession, user_id: uuid.UUID) -> list[WorkspaceSummary]:
    stmt = (
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(
            WorkspaceMember.user_id == user_id,
            WorkspaceMember.status == "active",
            Workspace.archived_at.is_(None),
        )
        .order_by(Workspace.created_at.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [WorkspaceSummary(id=ws.id, name=ws.name, slug=ws.slug, role=role) for ws, role in rows]


async def issue_token_pair(
    db: AsyncSession,
    user: User,
    device: Device,
    family_id: uuid.UUID | None = None,
) -> tuple[TokenPairResponse, RefreshToken]:
    settings = get_settings()
    raw_refresh = generate_refresh_token()
    token_family = family_id or uuid.uuid4()
    refresh_row = RefreshToken(
        user_id=user.id,
        device_id=device.id,
        token_hash=hash_token(raw_refresh),
        token_family_id=token_family,
        expires_at=utcnow() + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(refresh_row)
    await db.flush()

    access_token, expires_in = create_access_token(user.id, device.id)
    workspaces = await list_user_workspaces(db, user.id)
    resp = TokenPairResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        device_id=device.id,
        user=UserProfile(
            id=user.id,
            username=user.username,
            email=user.email,
            display_name=user.display_name,
            is_active=user.is_active,
            is_platform_admin=user.username.strip().lower() in settings.platform_admin_set,
            created_at=user.created_at,
        ),
        workspaces=workspaces,
    )
    return resp, refresh_row


async def register_user(db: AsyncSession, req: RegisterRequest, request_id: str) -> TokenPairResponse:
    if not get_settings().allow_registration:
        raise AppError("REGISTRATION_DISABLED", "当前服务器未开放自助注册，请联系管理员创建账号", status_code=403)
    _validate_password_strength(req.password)
    email_norm = str(req.email).lower().strip()
    username_norm = req.username.strip()
    username_lower = username_norm.lower()

    settings = get_settings()
    if username_lower in settings.platform_admin_set:
        raise AppError("USERNAME_RESERVED", "该用户名为系统保留账号，禁止自行注册", status_code=403)

    existing = await db_scalar_one_or_none(
        db,
        select(User)
        .where(
            or_(
                User.email == email_norm,
                func.lower(User.username) == username_lower,
            )
        )
        .limit(1),
    )
    if existing is not None:
        raise AppError("AUTH_USER_EXISTS", "用户名或邮箱已被注册", status_code=409)

    hashed_pwd = await asyncio.to_thread(hash_password, req.password)
    user = User(
        username=username_norm,
        email=email_norm,
        password_hash=hashed_pwd,
        display_name=req.display_name.strip(),
        is_active=True,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("AUTH_USER_EXISTS", "用户名或邮箱已被注册", status_code=409) from exc

    ws_name = (req.workspace_name or f"{user.display_name}的工作空间").strip()
    slug = f"ws-{username_norm.lower()}-{uuid.uuid4().hex[:6]}"
    workspace = Workspace(name=ws_name, slug=slug, owner_id=user.id, plan_type="personal")
    db.add(workspace)
    await db.flush()

    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner", status="active"))
    device = await upsert_device(
        db,
        user.id,
        req.device_identifier,
        req.platform,
        device_name=req.device_name,
    )
    resp, _ = await issue_token_pair(db, user, device)
    db.add(
        AuditLog(
            workspace_id=workspace.id,
            actor_id=user.id,
            device_id=device.id,
            action="auth.register",
            entity_type="user",
            entity_id=str(user.id),
            request_id=request_id,
        )
    )
    await db.commit()
    return resp


async def login_user(db: AsyncSession, req: LoginRequest, request_id: str) -> TokenPairResponse:
    ident = req.username_or_email.strip()
    stmt = select(User).where(or_(User.username == ident, User.email == ident.lower()))
    user = await db_scalar_one_or_none(db, stmt)
    if user is None:
        candidates = (
            await db.execute(select(User).where(func.lower(User.username) == ident.lower()).limit(2))
        ).scalars().all()
        if len(candidates) == 1:
            user = candidates[0]
    if user is None or not user.is_active or not await asyncio.to_thread(verify_password, req.password, user.password_hash):
        raise AppError("AUTH_INVALID_CREDENTIALS", "用户名或密码错误", status_code=401)

    device = await upsert_device(
        db,
        user.id,
        req.device_identifier,
        req.platform,
        device_name=req.device_name,
        app_version=req.app_version,
    )
    resp, _ = await issue_token_pair(db, user, device)
    db.add(
        AuditLog(
            actor_id=user.id,
            device_id=device.id,
            action="auth.login",
            entity_type="device",
            entity_id=str(device.id),
            details={"platform": req.platform},
            request_id=request_id,
        )
    )
    await db.commit()
    return resp


async def refresh_tokens(db: AsyncSession, raw_refresh_token: str, request_id: str) -> TokenPairResponse:
    token_digest = hash_token(raw_refresh_token)
    row = await db_scalar_one_or_none(db,
            select(RefreshToken).where(RefreshToken.token_hash == token_digest).with_for_update()
        )
    if row is None:
        raise AppError("AUTH_TOKEN_INVALID", "刷新凭据无效", status_code=401)

    now = utcnow()
    if row.revoked_at is not None or row.replaced_by_id is not None:
        # Replay detection: revoke the entire token family and device immediately
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.token_family_id == row.token_family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await db.execute(
            update(Device)
            .where(Device.id == row.device_id)
            .values(is_revoked=True)
        )
        await db.commit()
        raise AppError("AUTH_TOKEN_REVOKED", "检测到刷新凭据重复使用，会话已全部吊销", status_code=401)

    expires_at = (
        row.expires_at.replace(tzinfo=UTC) if row.expires_at.tzinfo is None else row.expires_at
    )
    if expires_at <= now:
        row.revoked_at = now
        await db.commit()
        raise AppError("AUTH_TOKEN_EXPIRED", "刷新凭据已过期，请重新登录", status_code=401)

    user = await db_get(db, User, row.user_id)
    device = await db_get(db, Device, row.device_id)
    if not user or not user.is_active or not device or device.is_revoked:
        raise AppError("AUTH_TOKEN_REVOKED", "账号或设备已被吊销", status_code=401)

    device.last_seen_at = now
    resp, new_row = await issue_token_pair(db, user, device, family_id=row.token_family_id)
    row.revoked_at = now
    row.replaced_by_id = new_row.id
    db.add(
        AuditLog(
            actor_id=user.id,
            device_id=device.id,
            action="auth.refresh",
            entity_type="refresh_token",
            entity_id=str(new_row.id),
            request_id=request_id,
        )
    )
    await db.commit()
    return resp


async def logout_device(
    db: AsyncSession,
    user: User,
    device: Device,
    request_id: str,
) -> None:
    now = utcnow()
    device.is_revoked = True
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user.id,
            RefreshToken.device_id == device.id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    db.add(
        AuditLog(
            actor_id=user.id,
            device_id=device.id,
            action="auth.logout",
            entity_type="device",
            entity_id=str(device.id),
            request_id=request_id,
        )
    )
    await db.commit()


async def logout_by_refresh_token(
    db: AsyncSession,
    raw_refresh_token: str,
    request_id: str,
) -> None:
    token_digest = hash_token(raw_refresh_token)
    row = await db_scalar_one_or_none(
        db,
        select(RefreshToken).where(RefreshToken.token_hash == token_digest).with_for_update(),
    )
    if row is None:
        raise AppError("AUTH_TOKEN_INVALID", "刷新凭据无效", status_code=401)
    if row.revoked_at is not None or row.replaced_by_id is not None:
        raise AppError("AUTH_TOKEN_REVOKED", "刷新凭据已失效", status_code=401)

    now = utcnow()
    expires_at = row.expires_at.replace(tzinfo=UTC) if row.expires_at.tzinfo is None else row.expires_at
    if expires_at <= now:
        row.revoked_at = now
        await db.commit()
        raise AppError("AUTH_TOKEN_EXPIRED", "刷新凭据已过期，请重新登录", status_code=401)
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == row.user_id,
            RefreshToken.device_id == row.device_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    device = await db_get(db, Device, row.device_id)
    if device is not None:
        device.is_revoked = True
    db.add(
        AuditLog(
            actor_id=row.user_id,
            device_id=row.device_id,
            action="auth.logout",
            entity_type="device",
            entity_id=str(row.device_id),
            details={"via": "refresh_token"},
            request_id=request_id,
        )
    )
    await db.commit()


async def change_password(
    db: AsyncSession,
    user: User,
    current_device: Device,
    req: ChangePasswordRequest,
    request_id: str,
) -> TokenPairResponse:
    if not await asyncio.to_thread(verify_password, req.old_password, user.password_hash):
        raise AppError("AUTH_OLD_PASSWORD_WRONG", "原密码不正确", status_code=400)
    _validate_password_strength(req.new_password)

    now = utcnow()
    user.password_hash = await asyncio.to_thread(hash_password, req.new_password)
    user.password_changed_at = now
    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    await db.execute(
        update(Device)
        .where(Device.user_id == user.id, Device.id != current_device.id)
        .values(is_revoked=True)
    )
    fresh_tokens, _ = await issue_token_pair(db, user, current_device)
    db.add(
        AuditLog(
            actor_id=user.id,
            device_id=current_device.id,
            action="auth.change_password",
            entity_type="user",
            entity_id=str(user.id),
            request_id=request_id,
        )
    )
    await db.commit()
    return fresh_tokens


async def list_devices(db: AsyncSession, user: User) -> list[DeviceItem]:
    rows = (
        await db.execute(
            select(Device).where(Device.user_id == user.id).order_by(Device.last_seen_at.desc())
        )
    ).scalars().all()
    return [
        DeviceItem(
            id=d.id,
            device_identifier=d.device_identifier,
            platform=d.platform,
            device_name=d.device_name,
            app_version=d.app_version,
            is_revoked=d.is_revoked,
            last_seen_at=d.last_seen_at,
        )
        for d in rows
    ]


async def revoke_device_by_id(
    db: AsyncSession,
    user: User,
    target_device_id: uuid.UUID,
    request_id: str,
) -> None:
    device = await db_get(db, Device, target_device_id)
    if device is None or device.user_id != user.id:
        raise AppError("RESOURCE_NOT_FOUND", "设备不存在", status_code=404)
    await logout_device(db, user, device, request_id)
