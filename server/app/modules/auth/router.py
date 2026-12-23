import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import db_scalar_one_or_none, get_db
from app.core.dependencies import AuthContext, bearer_scheme, get_auth_context
from app.core.exceptions import AppError, ok_response
from app.core.rate_limit import client_ip, enforce_actor_rate_limit, enforce_rate_limit
from app.models.auth import User
from app.modules.auth import qr_login, service
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    QrLoginCreateRequest,
    RefreshRequest,
    RegisterRequest,
    UpdateProfileRequest,
    UserProfile,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register")
async def register(
    req: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    if not settings.allow_registration and not settings.app_env.startswith("test"):
        raise AppError("REGISTRATION_DISABLED", "当前系统已关闭自助注册，请联系管理员开通账号", status_code=403)
    await enforce_rate_limit(request, scope="auth_register", limit=15, window_seconds=60)
    data = await service.register_user(db, req, getattr(request.state, "request_id", ""))
    return ok_response(data.model_dump(mode="json"), "注册成功", getattr(request.state, "request_id", ""))


@router.post("/login")
async def login(
    req: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    await enforce_rate_limit(request, scope="auth_login_ip", limit=120, window_seconds=60)
    await enforce_rate_limit(
        request,
        scope="auth_login",
        limit=20,
        window_seconds=60,
        subject=req.username_or_email.strip().lower(),
    )
    data = await service.login_user(db, req, getattr(request.state, "request_id", ""))
    return ok_response(data.model_dump(mode="json"), "登录成功", getattr(request.state, "request_id", ""))


@router.post("/refresh")
async def refresh(
    req: RefreshRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    await enforce_rate_limit(request, scope="auth_refresh", limit=180, window_seconds=60)
    data = await service.refresh_tokens(db, req.refresh_token, getattr(request.state, "request_id", ""))
    return ok_response(data.model_dump(mode="json"), "刷新成功", getattr(request.state, "request_id", ""))


@router.post("/logout")
async def logout(
    req: LogoutRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", "")
    auth: AuthContext | None = None
    auth_err: AppError | None = None
    if credentials is not None:
        try:
            auth = await get_auth_context(credentials=credentials, db=db)
        except AppError as exc:
            auth_err = exc
    if auth is not None:
        await service.logout_device(db, auth.user, auth.device, request_id)
        return ok_response({"revoked": True}, "已安全退出", request_id)
    if req.refresh_token and req.refresh_token.strip():
        await service.logout_by_refresh_token(db, req.refresh_token.strip(), request_id)
        return ok_response({"revoked": True}, "已安全退出", request_id)
    if auth_err is not None:
        raise auth_err
    raise AppError("AUTH_TOKEN_MISSING", "未提供有效的认证凭据", status_code=401)


@router.get("/me")
async def me(
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    workspaces = await service.list_user_workspaces(db, auth.user.id)
    profile = UserProfile(
        id=auth.user.id,
        username=auth.user.username,
        email=auth.user.email,
        display_name=auth.user.display_name,
        is_active=auth.user.is_active,
        is_platform_admin=auth.user.username.strip().lower() in get_settings().platform_admin_set,
        created_at=auth.user.created_at,
    )
    return ok_response(
        {
            "user": profile.model_dump(mode="json"),
            "device_id": str(auth.device.id),
            "workspaces": [w.model_dump(mode="json") for w in workspaces],
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/me")
async def update_me(
    req: UpdateProfileRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    if req.display_name is not None:
        clean_name = req.display_name.strip()
        if not clean_name:
            raise AppError("VALIDATION_ERROR", "显示名称不能为空", status_code=422)
        auth.user.display_name = clean_name
    if req.email is not None:
        new_email = str(req.email).strip().lower()
        if new_email != (auth.user.email or "").lower():
            dup = await db_scalar_one_or_none(
                db,
                select(User.id).where(func.lower(User.email) == new_email, User.id != auth.user.id).limit(1),
            )
            if dup is not None:
                raise AppError("EMAIL_ALREADY_EXISTS", "该邮箱已被其他账号使用", status_code=409)
            auth.user.email = new_email
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("EMAIL_ALREADY_EXISTS", "该邮箱已被其他账号使用", status_code=409) from exc
    profile = UserProfile(
        id=auth.user.id,
        username=auth.user.username,
        email=auth.user.email,
        display_name=auth.user.display_name,
        is_active=auth.user.is_active,
        is_platform_admin=auth.user.username.strip().lower() in get_settings().platform_admin_set,
        created_at=auth.user.created_at,
    )
    return ok_response(
        {"user": profile.model_dump(mode="json")},
        "个人资料已更新",
        getattr(request.state, "request_id", ""),
    )


@router.put("/password")
async def update_password(
    req: ChangePasswordRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    await enforce_rate_limit(request, scope="auth_password_ip", limit=20, window_seconds=900)
    await enforce_actor_rate_limit(
        request,
        scope="auth_password",
        user_id=auth.user.id,
        user_limit=10,
        window_seconds=900,
    )
    fresh_tokens = await service.change_password(
        db, auth.user, auth.device, req, getattr(request.state, "request_id", "")
    )
    payload = fresh_tokens.model_dump(mode="json")
    payload["updated"] = True
    return ok_response(payload, "密码已修改，其他设备会话已注销", getattr(request.state, "request_id", ""))


@router.get("/devices")
async def get_devices(
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    items = await service.list_devices(db, auth.user)
    return ok_response(
        {"items": [i.model_dump(mode="json") for i in items]},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/devices/{device_id}")
async def revoke_device(
    device_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    await service.revoke_device_by_id(db, auth.user, device_id, getattr(request.state, "request_id", ""))
    return ok_response({"revoked": True}, "设备已注销", getattr(request.state, "request_id", ""))


@router.post("/qr-login/create")
async def create_qr_login(
    req: QrLoginCreateRequest,
    request: Request,
):
    await enforce_rate_limit(request, scope="auth_qr_create", limit=20, window_seconds=60)
    data = await qr_login.create_qr_session(
        device_identifier=req.device_identifier,
        device_name=req.device_name,
        client_ip=client_ip(request),
    )
    return ok_response(data, "二维码已生成", getattr(request.state, "request_id", ""))


@router.get("/qr-login/{ticket}")
async def poll_qr_login(
    ticket: str,
    request: Request,
    poll_secret: str = Query(..., min_length=8, max_length=128),
    db: AsyncSession = Depends(get_db),
):
    await enforce_rate_limit(request, scope="auth_qr_poll_ip", limit=240, window_seconds=60)
    await enforce_rate_limit(request, scope="auth_qr_poll", limit=120, window_seconds=60, subject=ticket[:16])
    data = await qr_login.poll_qr_session(
        db,
        ticket=ticket,
        poll_secret=poll_secret,
        request_id=getattr(request.state, "request_id", ""),
    )
    return ok_response(data, "success", getattr(request.state, "request_id", ""))


@router.post("/qr-login/{ticket}/scan")
async def scan_qr_login(
    ticket: str,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
):
    data = await qr_login.scan_qr_session(ticket=ticket, user=auth.user, device=auth.device)
    return ok_response(data, "扫码成功，请确认登录网页端", getattr(request.state, "request_id", ""))


@router.post("/qr-login/{ticket}/confirm")
async def confirm_qr_login(
    ticket: str,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
):
    data = await qr_login.confirm_qr_session(ticket=ticket, user=auth.user, device=auth.device)
    return ok_response(data, "已确认登录网页端", getattr(request.state, "request_id", ""))


@router.post("/qr-login/{ticket}/cancel")
async def cancel_qr_login(
    ticket: str,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
):
    data = await qr_login.cancel_qr_session(ticket=ticket, user=auth.user)
    return ok_response(data, "已取消扫码登录", getattr(request.state, "request_id", ""))
