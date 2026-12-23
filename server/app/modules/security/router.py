"""Security module: ECDH P-256 AES transport handshake & admin whitelist management."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.aes_transport import (
    get_aes_policy_store,
    get_aes_session_key_store,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.dependencies import WorkspaceContext, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.core.rate_limit import enforce_rate_limit
from app.models.audit import AuditLog

router = APIRouter(prefix="/security", tags=["security"])


def _ensure_platform_superadmin(ws_ctx: WorkspaceContext, message: str) -> None:
    settings = get_settings()
    if (
        ws_ctx.membership.role not in ("owner", "admin")
        or (ws_ctx.user.username or "").strip().lower() not in settings.platform_admin_set
    ):
        raise AppError("PERMISSION_DENIED", message, status_code=403)


class HandshakeRequest(BaseModel):
    mode: Literal["ecdh", "compat"] = "ecdh"
    client_pub_key: str | None = Field(default=None, max_length=256)


class UpdateAesWhitelistRequest(BaseModel):
    whitelist_paths: list[str] = Field(default_factory=list, max_length=100)
    encrypted_paths: list[str] | None = Field(default=None, max_length=100)
    enforce_required: bool | None = None
    enabled: bool | None = None


@router.post("/handshake")
async def aes_transport_handshake(req: HandshakeRequest, request: Request):
    """Public whitelisted ECDH P-256 (or compat) handshake issuing a per-session AES-256-GCM key."""
    await enforce_rate_limit(request, scope="security_handshake", limit=300, window_seconds=60)
    key_store = get_aes_session_key_store()
    policy = await get_aes_policy_store().get_policy_async()

    if req.mode == "ecdh":
        if not req.client_pub_key or not req.client_pub_key.strip():
            raise AppError("VALIDATION_ERROR", "ECDH 握手模式必须提供 client_pub_key", status_code=422)
        try:
            session_info = await key_store.create_ecdh_session(req.client_pub_key)
        except ValueError as exc:
            raise AppError("INVALID_HANDSHAKE_KEY", str(exc), status_code=400) from exc
    else:
        session_info = await key_store.create_compat_session()

    payload = {
        **session_info,
        "enabled": policy.enabled,
        "enforce_required": policy.enforce_required,
        "whitelist_paths": list(policy.whitelist_paths),
        "encrypted_paths": list(policy.encrypted_paths),
    }
    return ok_response(payload, "AES 传输握手成功", getattr(request.state, "request_id", ""))


@router.get("/crypto-policy")
async def get_crypto_policy(request: Request):
    """Public whitelisted endpoint exposing current transport crypto policy (never exposes keys)."""
    policy = await get_aes_policy_store().get_policy_async()
    return ok_response(policy.to_public_dict(), "success", getattr(request.state, "request_id", ""))


@router.get("/aes-whitelist")
async def get_aes_whitelist(
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
):
    """Platform superadmin-only view of AES transport whitelist, encrypted paths, and immutable safety paths."""
    _ensure_platform_superadmin(ws_ctx, "仅平台超级管理员可查看全局 AES 加密白名单配置")
    policy = await get_aes_policy_store().sync_from_redis()
    return ok_response(policy.to_admin_dict(), "success", getattr(request.state, "request_id", ""))


@router.put("/aes-whitelist")
async def update_aes_whitelist(
    req: UpdateAesWhitelistRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Platform superadmin-only runtime update of AES API whitelist, encrypted paths, and strict enforcement flag."""
    _ensure_platform_superadmin(ws_ctx, "仅平台超级管理员可修改全局 AES 加密白名单配置")

    store = get_aes_policy_store()
    try:
        updated = await store.update_policy(
            whitelist_paths=req.whitelist_paths,
            encrypted_paths=req.encrypted_paths,
            enforce_required=req.enforce_required,
            enabled=req.enabled,
        )
    except ValueError as exc:
        raise AppError("VALIDATION_ERROR", str(exc), status_code=422) from exc

    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="security.aes_whitelist_update",
            entity_type="aes_policy",
            entity_id="global",
            details={
                "whitelist_count": len(updated.whitelist_paths),
                "encrypted_count": len(updated.encrypted_paths),
                "enforce_required": updated.enforce_required,
                "enabled": updated.enabled,
            },
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(updated.to_admin_dict(), "AES 加密白名单已更新", getattr(request.state, "request_id", ""))
