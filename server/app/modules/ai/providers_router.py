import time
import uuid

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.guardrails import mask_api_key
from app.ai.providers.adapter import PRESET_BY_KEY, PROVIDER_PRESETS, ProviderConfig, get_provider_adapter
from app.ai.url_guard import parse_safe_temperature, validate_provider_base_url
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import WorkspaceContext, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.core.rate_limit import enforce_actor_rate_limit
from app.models.ai import AIProvider, AITask
from app.models.workspace import Workspace
from app.modules.ai.schemas import CreateProviderRequest, UpdateProviderRequest

router = APIRouter()

_validate_provider_base_url = validate_provider_base_url


def _serialize_provider(p: AIProvider) -> dict:
    key_decrypt_error = False
    try:
        plain_key = decrypt_secret(p.api_key_encrypted)
    except Exception:
        plain_key = ""
        key_decrypt_error = True
    return {
        "id": str(p.id),
        "name": p.name,
        "provider_type": p.provider_type,
        "base_url": p.base_url,
        "model_name": p.model_name,
        "api_key_set": bool(plain_key) and not key_decrypt_error,
        "api_key_masked": mask_api_key(plain_key) if not key_decrypt_error else "",
        "key_decrypt_error": key_decrypt_error,
        "capabilities": p.capabilities,
        "default_params": p.default_params,
        "is_active": p.is_active,
        "is_default": p.is_default,
    }

@router.get("/presets")
async def list_provider_presets(
    request: Request,
    _ws_ctx: WorkspaceContext = Depends(get_workspace_context),
):
    from app.core.i18n import get_request_locale

    locale = get_request_locale()
    return ok_response(
        {"items": [p.to_dict(locale) for p in PROVIDER_PRESETS]},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.get("/providers")
async def list_providers(
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(AIProvider)
            .where(AIProvider.workspace_id == ws_ctx.workspace.id)
            .order_by(AIProvider.is_default.desc(), AIProvider.created_at.desc())
        )
    ).scalars().all()
    return ok_response(
        {"items": [_serialize_provider(p) for p in rows]},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/providers")
async def create_provider(
    req: CreateProviderRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可配置 AI 模型供应商", status_code=403)
    ws_id = ws_ctx.workspace.id
    preset = PRESET_BY_KEY.get(req.provider_type)
    resolved_base_url = req.base_url.strip() or (preset.default_base_url if preset else "")
    if not resolved_base_url:
        raise AppError("VALIDATION_ERROR", "服务地址 (base_url) 不能为空", status_code=422)
    # Release DB connection before DNS resolution / SSRF validation (BE-P0-01)
    await db.rollback()
    resolved_base_url = await _validate_provider_base_url(resolved_base_url, req.provider_type)

    resolved_model = req.model_name.strip() or (preset.default_model if preset else "")
    if not resolved_model:
        raise AppError("VALIDATION_ERROR", "模型名称 (model_name) 不能为空", status_code=422)

    resolved_name = req.name.strip() or (preset.label if preset else resolved_model)
    resolved_capabilities = (
        req.capabilities
        if req.capabilities is not None
        else {"text": True, "vision": bool(preset.supports_vision) if preset else (req.provider_type != "dify")}
    )

    # Lock parent Workspace row FOR UPDATE to serialize default provider switches (BE-P1-04)
    await db.execute(select(Workspace.id).where(Workspace.id == ws_id).with_for_update())
    existing_count = len(
        (await db.execute(select(AIProvider.id).where(AIProvider.workspace_id == ws_id))).all()
    )
    make_default = req.is_default or existing_count == 0
    if make_default:
        await db.execute(
            update(AIProvider).where(AIProvider.workspace_id == ws_id).values(is_default=False)
        )

    provider = AIProvider(
        workspace_id=ws_id,
        name=resolved_name,
        provider_type=req.provider_type,
        base_url=resolved_base_url,
        api_key_encrypted=encrypt_secret(req.api_key.strip()),
        model_name=resolved_model,
        capabilities=resolved_capabilities,
        default_params=req.default_params,
        is_default=make_default,
    )
    db.add(provider)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("RESOURCE_CONFLICT", "默认模型供应商配置冲突，请重试", status_code=409) from exc
    return ok_response(
        _serialize_provider(provider),
        "模型供应商已保存",
        getattr(request.state, "request_id", ""),
    )


@router.put("/providers/{provider_id}")
async def update_provider(
    provider_id: uuid.UUID,
    req: UpdateProviderRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可修改 AI 模型供应商", status_code=403)
    ws_id = ws_ctx.workspace.id
    provider_preview = await db_get(db, AIProvider, provider_id)
    if provider_preview is None or provider_preview.workspace_id != ws_id:
        raise AppError("RESOURCE_NOT_FOUND", "模型供应商不存在", status_code=404)

    target_type = req.provider_type if req.provider_type is not None else provider_preview.provider_type
    url_to_validate: str | None = None
    if req.base_url is not None and req.base_url.strip():
        url_to_validate = req.base_url
    elif req.provider_type is not None and provider_preview.base_url:
        url_to_validate = provider_preview.base_url

    validated_base_url: str | None = None
    if url_to_validate is not None:
        # Release DB connection before DNS resolution (BE-P0-01)
        await db.rollback()
        validated_base_url = await _validate_provider_base_url(url_to_validate, target_type)

    provider = await db_scalar_one_or_none(
        db,
        select(AIProvider)
        .where(AIProvider.id == provider_id, AIProvider.workspace_id == ws_id)
        .with_for_update(),
    )
    if provider is None:
        raise AppError("RESOURCE_NOT_FOUND", "模型供应商不存在", status_code=404)

    if req.name is not None:
        provider.name = req.name.strip()
    if req.provider_type is not None:
        provider.provider_type = req.provider_type
    if validated_base_url is not None:
        provider.base_url = validated_base_url
    if req.model_name is not None:
        provider.model_name = req.model_name.strip()
    if req.api_key is not None and req.api_key.strip() and "****" not in req.api_key:
        provider.api_key_encrypted = encrypt_secret(req.api_key)
    if req.capabilities is not None:
        provider.capabilities = req.capabilities
    if req.default_params is not None:
        provider.default_params = req.default_params
    if req.is_active is not None:
        provider.is_active = req.is_active

    await db.commit()
    return ok_response(
        _serialize_provider(provider),
        "模型供应商已更新",
        getattr(request.state, "request_id", ""),
    )


@router.post("/providers/{provider_id}/activate")
async def activate_provider(
    provider_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可切换默认模型", status_code=403)
    await db.execute(select(Workspace.id).where(Workspace.id == ws_ctx.workspace.id).with_for_update())
    provider = await db_scalar_one_or_none(
        db,
        select(AIProvider)
        .where(AIProvider.id == provider_id, AIProvider.workspace_id == ws_ctx.workspace.id)
        .with_for_update(),
    )
    if provider is None:
        raise AppError("RESOURCE_NOT_FOUND", "模型供应商不存在", status_code=404)

    await db.execute(
        update(AIProvider).where(AIProvider.workspace_id == ws_ctx.workspace.id).values(is_default=False)
    )
    provider.is_default = True
    provider.is_active = True
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("RESOURCE_CONFLICT", "默认模型供应商切换冲突，请重试", status_code=409) from exc
    return ok_response(
        {"id": str(provider.id), "is_default": True},
        "已设为当前默认供应商",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/providers/{provider_id}")
async def delete_provider(
    provider_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可删除模型供应商", status_code=403)
    await db.execute(select(Workspace.id).where(Workspace.id == ws_ctx.workspace.id).with_for_update())
    provider = await db_scalar_one_or_none(
        db,
        select(AIProvider)
        .where(AIProvider.id == provider_id, AIProvider.workspace_id == ws_ctx.workspace.id)
        .with_for_update(),
    )
    if provider is None:
        raise AppError("RESOURCE_NOT_FOUND", "模型供应商不存在", status_code=404)
    was_default = provider.is_default
    await db.execute(update(AITask).where(AITask.provider_id == provider.id).values(provider_id=None))
    await db.delete(provider)
    await db.flush()
    if was_default:
        nxt = await db_scalar_one_or_none(
            db,
            select(AIProvider)
            .where(AIProvider.workspace_id == ws_ctx.workspace.id)
            .order_by(AIProvider.created_at.desc())
            .limit(1)
            .with_for_update(),
        )
        if nxt is not None:
            nxt.is_default = True
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("RESOURCE_CONFLICT", "默认模型供应商更新冲突，请重试", status_code=409) from exc
    return ok_response({"deleted": True}, "模型供应商已删除", getattr(request.state, "request_id", ""))


@router.post("/providers/{provider_id}/test")
async def test_provider_config(
    provider_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Execute a lightweight real HTTP connectivity probe against the configured provider."""
    if ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可测试 AI 模型供应商", status_code=403)
    await enforce_actor_rate_limit(
        request,
        scope="ai_provider_test",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=20,
        workspace_limit=60,
        window_seconds=60,
    )
    provider = await db_get(db, AIProvider, provider_id)
    if provider is None or provider.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "模型供应商不存在", status_code=404)
    preset = PRESET_BY_KEY.get(provider.provider_type)
    try:
        plain_api_key = decrypt_secret(provider.api_key_encrypted)
    except Exception as exc:
        raise AppError("AI_KEY_DECRYPT_FAILED", "模型 API Key 解密失败，请重新保存密钥", status_code=400) from exc
    if preset and preset.requires_api_key and not plain_api_key:
        raise AppError("AI_PROVIDER_NOT_CONFIGURED", f"{preset.label} 必须配置 API Key", status_code=400)

    p_id = str(provider.id)
    p_name = provider.name
    p_type = provider.provider_type
    p_model = provider.model_name
    p_base_url = provider.base_url
    p_params = dict(provider.default_params or {})
    protocol = preset.protocol if preset else "openai_compatible"
    # Release DB connection before DNS re-validation & external HTTP probe (BE-P0-01)
    await db.rollback()
    p_base_url = await _validate_provider_base_url(p_base_url, p_type)

    temperature = parse_safe_temperature(p_params, default=0.1)

    adapter = get_provider_adapter(p_type)
    cfg = ProviderConfig(
        provider_type=p_type,
        base_url=p_base_url,
        api_key=plain_api_key,
        model_name=p_model,
        temperature=temperature,
        max_tokens=8,
        stream=False,
        thinking_mode=str(p_params.get("thinking_mode") or "default"),
    )
    url, headers, body = adapter.build_request(cfg, [{"role": "user", "content": "ping"}])
    auth_scheme = (
        "x-api-key"
        if "x-api-key" in headers
        else ("x-goog-api-key" if "x-goog-api-key" in headers else ("Bearer" if "Authorization" in headers else "none"))
    )

    ready = False
    status_code: int | None = None
    t0 = time.perf_counter()
    try:
        timeout = httpx.Timeout(12.0, connect=5.0)
        async with httpx.AsyncClient(timeout=timeout) as probe_client:
            resp = await probe_client.post(url, headers=headers, json=body)
        latency_ms = round((time.perf_counter() - t0) * 1000)
        status_code = resp.status_code
        if 200 <= resp.status_code < 300:
            try:
                payload = resp.json()
                if isinstance(payload, dict):
                    err_val = payload.get("error")
                    if err_val:
                        ready = False
                        if isinstance(err_val, dict):
                            err_detail = str(err_val.get("message") or err_val.get("code") or err_val)[:160]
                        else:
                            err_detail = str(err_val)[:160]
                        probe_message = f"上游返回错误响应（HTTP {resp.status_code}）：{err_detail}"
                    else:
                        ready = True
                        probe_message = f"上游连通性测试通过（HTTP {resp.status_code}，耗时 {latency_ms}ms）"
                else:
                    probe_message = "上游返回了非预期响应结构，请检查服务地址 (base_url)"
            except ValueError:
                probe_message = "上游返回了非 JSON 响应，请检查服务地址 (base_url) 是否正确"
        elif resp.status_code in (401, 403):
            probe_message = f"认证失败（HTTP {resp.status_code}）：API Key 无效或无权访问该模型"
        elif resp.status_code == 404:
            probe_message = f"接口或模型不存在（HTTP 404）：请检查服务地址与模型名 {p_model}"
        elif resp.status_code == 429:
            probe_message = "上游触发频率限制或账户额度不足（HTTP 429）"
        else:
            snippet = (resp.text or "").strip().replace("\n", " ")[:160]
            probe_message = f"上游返回异常（HTTP {resp.status_code}）：{snippet or '请求失败'}"
    except httpx.TimeoutException:
        latency_ms = round((time.perf_counter() - t0) * 1000)
        probe_message = "连接上游模型服务超时（>12s），请检查网络或服务地址"
    except httpx.RequestError as exc:
        latency_ms = round((time.perf_counter() - t0) * 1000)
        probe_message = f"无法连接上游模型服务：{str(exc)[:160]}"

    return ok_response(
        {
            "provider_id": p_id,
            "provider_name": p_name,
            "provider_type": p_type,
            "protocol": protocol,
            "resolved_endpoint": url,
            "auth_header": auth_scheme,
            "model": p_model,
            "model_name": p_model,
            "status_code": status_code,
            "latency_ms": latency_ms,
            "ready": ready,
            "message": probe_message,
        },
        probe_message,
        getattr(request.state, "request_id", ""),
    )


