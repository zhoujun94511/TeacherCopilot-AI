import asyncio
import json
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.asr_adapter import ALLOWED_AUDIO_EXTENSIONS, MAX_AUDIO_BYTES, ASRAdapter
from app.ai.guardrails import RepetitionCircuitBreaker, redact_minor_pii
from app.ai.ocr_adapter import PaddleOCRAdapter
from app.ai.prompt_isolation import build_isolated_chat_turn, strip_inline_base64
from app.ai.providers.adapter import ProviderConfig, get_provider_adapter, provider_supports_vision
from app.ai.skills_registry import resolve_skill_system_prompt
from app.ai.url_guard import parse_safe_temperature, validate_provider_base_url
from app.core.crypto import decrypt_secret
from app.core.database import db_get, db_scalar_one_or_none, get_db, get_session_factory
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.core.rate_limit import enforce_actor_rate_limit
from app.models.ai import AIConversation, AIMessage, AIProvider
from app.models.files_notifications import FileAsset
from app.modules.ai.context_builder import build_class_context_block
from app.modules.ai.schemas import (
    ChatMessageRequest,
    CreateConversationRequest,
)
from app.modules.file_notification.helpers import ensure_file_read_access
from app.storage.object_store import get_object_store

router = APIRouter()


async def _resolve_chat_turn_with_attachment(
    db: AsyncSession,
    ws_ctx: WorkspaceContext,
    req: ChatMessageRequest,
    *,
    include_vision_part: bool = True,
) -> tuple[str, Any]:
    raw_prompt = (req.prompt or "").strip()
    if not raw_prompt and req.image_file_id is None:
        raise AppError("VALIDATION_ERROR", "请输入消息或上传图片", status_code=422)

    if req.image_file_id is None:
        db_text, model_content, _ = build_isolated_chat_turn(raw_prompt, include_vision_part=False)
        return db_text, model_content

    file_obj: FileAsset | None = await db_get(db, FileAsset, req.image_file_id)
    if file_obj is None or file_obj.deleted_at is not None or file_obj.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "上传图片不存在或无权访问", status_code=404)
    await ensure_file_read_access(db, ws_ctx, file_obj)

    mime = (file_obj.mime_type or "").strip().lower()
    if not mime.startswith("image/"):
        raise AppError("INVALID_IMAGE_FILE", "附件不是有效的图片文件，请上传 JPG/PNG/WebP 图片", status_code=400)

    bucket = file_obj.bucket
    object_key = file_obj.object_key
    fname = file_obj.original_filename or "chat_image.jpg"
    # Release DB connection before MinIO / OCR / Pillow I/O
    await db.rollback()

    store = get_object_store()
    image_bytes = await asyncio.to_thread(store.get_bytes, bucket, object_key)
    if image_bytes is None:
        raise AppError("RESOURCE_NOT_FOUND", "图片存储对象缺失", status_code=404)

    try:
        ocr_res = await PaddleOCRAdapter().recognize_image_bytes(image_bytes, filename=fname)
        ocr_text = (ocr_res.full_text or "").strip()
    except Exception:
        ocr_text = ""

    try:
        db_text, model_content, _ = await asyncio.to_thread(
            build_isolated_chat_turn,
            raw_prompt,
            ocr_text=ocr_text,
            filename=fname,
            image_bytes=image_bytes,
            include_vision_part=include_vision_part,
        )
    except (ValueError, OSError) as exc:
        raise AppError("FILE_COMPRESS_FAILED", f"图片解析或压缩失败：{exc}", status_code=400) from exc
    return db_text, model_content



@router.get("/conversations")
async def list_conversations(
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(AIConversation)
            .where(
                AIConversation.workspace_id == ws_ctx.workspace.id,
                AIConversation.created_by == ws_ctx.user.id,
            )
            .order_by(AIConversation.updated_at.desc())
            .limit(30)
        )
    ).scalars().all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(c.id),
                    "skill_name": c.skill_name,
                    "title": c.title,
                    "created_at": c.created_at.isoformat(),
                    "updated_at": c.updated_at.isoformat(),
                }
                for c in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/conversations")
async def create_conversation(
    req: CreateConversationRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权发起 AI 对话", status_code=403)
    if req.class_id:
        await ensure_class_access(db, ws_ctx, req.class_id, require_write=False)
    conv = AIConversation(
        workspace_id=ws_ctx.workspace.id,
        class_id=req.class_id,
        created_by=ws_ctx.user.id,
        skill_name=req.skill_name,
        title=req.title.strip(),
    )
    db.add(conv)
    await db.commit()
    return ok_response(
        {"id": str(conv.id), "skill_name": conv.skill_name, "title": conv.title},
        "对话已创建",
        getattr(request.state, "request_id", ""),
    )


@router.get("/conversations/{conversation_id}/messages")
async def list_conversation_messages(
    conversation_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    conv = await db_get(db, AIConversation, conversation_id)
    if conv is None or conv.workspace_id != ws_ctx.workspace.id or conv.created_by != ws_ctx.user.id:
        raise AppError("RESOURCE_NOT_FOUND", "对话不存在", status_code=404)
    rows = list(
        reversed(
            (
                await db.execute(
                    select(AIMessage)
                    .where(AIMessage.conversation_id == conv.id)
                    .order_by(AIMessage.created_at.desc())
                    .limit(200)
                )
            ).scalars().all()
        )
    )
    return ok_response(
        {
            "items": [
                {
                    "id": str(m.id),
                    "role": m.role,
                    "content": m.content,
                    "provider_type": m.provider_type,
                    "model_name": m.model_name,
                    "created_at": m.created_at.isoformat(),
                }
                for m in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/conversations/{conversation_id}/chat")
async def chat_in_conversation(
    conversation_id: uuid.UUID,
    req: ChatMessageRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权发起 AI 对话", status_code=403)
    await enforce_actor_rate_limit(
        request,
        scope="ai_chat",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=30,
        workspace_limit=120,
        window_seconds=60,
    )
    conv = await db_get(db, AIConversation, conversation_id)
    if conv is None or conv.workspace_id != ws_ctx.workspace.id or conv.created_by != ws_ctx.user.id:
        raise AppError("RESOURCE_NOT_FOUND", "对话不存在", status_code=404)

    if req.provider_id:
        provider: Any = await db_get(db, AIProvider, req.provider_id)
        if provider is None or provider.workspace_id != ws_ctx.workspace.id:
            raise AppError("RESOURCE_NOT_FOUND", "指定模型供应商不存在", status_code=404)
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

    if provider is None:
        raise AppError("AI_PROVIDER_NOT_CONFIGURED", "尚未配置可用的 AI 模型供应商", status_code=400)

    ws_id = ws_ctx.workspace.id
    conv_id = conv.id
    p_type = provider.provider_type
    p_model = provider.model_name
    p_base_url = provider.base_url
    p_params = dict(provider.default_params or {})
    supports_vision = provider_supports_vision(provider)
    try:
        plain_api_key = decrypt_secret(provider.api_key_encrypted)
    except Exception as exc:
        raise AppError("AI_KEY_DECRYPT_FAILED", "模型 API Key 解密失败，请重新保存密钥", status_code=400) from exc

    history = list(
        reversed(
            (
                await db.execute(
                    select(AIMessage)
                    .where(AIMessage.conversation_id == conv_id)
                    .order_by(AIMessage.created_at.desc())
                    .limit(29)
                )
            ).scalars().all()
        )
    )
    history_payload = [{"role": m.role, "content": strip_inline_base64(m.content)} for m in history]
    effective_skill = (req.skill_name or "").strip() or conv.skill_name
    sys_prompt = resolve_skill_system_prompt(effective_skill)
    effective_class_id = req.class_id or conv.class_id
    if effective_class_id is not None:
        ctx_block = await build_class_context_block(db, ws_ctx, effective_class_id, req.student_id)
        sys_prompt = f"{sys_prompt}\n\n{ctx_block}"

    safe_prompt, model_user_content = await _resolve_chat_turn_with_attachment(
        db,
        ws_ctx,
        req,
        include_vision_part=supports_vision,
    )
    # Release read transaction before DNS re-validation & long external LLM call
    await db.rollback()
    p_base_url = await validate_provider_base_url(p_base_url, p_type)
    cfg = ProviderConfig(
        provider_type=p_type,
        base_url=p_base_url,
        api_key=plain_api_key,
        model_name=p_model,
        temperature=parse_safe_temperature(p_params, default=0.3),
        stream=bool(p_params.get("stream", True)),
        thinking_mode=str(p_params.get("thinking_mode", "default")),
    )
    messages = [
        {"role": "system", "content": strip_inline_base64(sys_prompt)},
        *history_payload,
        {"role": "user", "content": model_user_content},
    ]

    adapter = get_provider_adapter(p_type)
    try:
        reply_text = await adapter.chat_completion(cfg, messages)
    except Exception as exc:
        import logging

        logging.getLogger(__name__).warning("AI chat completion failed: %s", exc)
        raise AppError("AI_UPSTREAM_TIMEOUT", "模型调用失败，请稍后重试", status_code=502) from exc

    from app.models.base import utcnow

    conv_live = await db_get(db, AIConversation, conv_id)
    if conv_live is not None and conv_live.workspace_id == ws_id:
        user_ts = utcnow()
        assistant_ts = user_ts + timedelta(microseconds=1)
        db.add(
            AIMessage(
                workspace_id=ws_id,
                conversation_id=conv_id,
                role="user",
                content=safe_prompt,
                created_at=user_ts,
            )
        )
        assistant_msg = AIMessage(
            workspace_id=ws_id,
            conversation_id=conv_id,
            role="assistant",
            content=reply_text,
            provider_type=p_type,
            model_name=p_model,
            created_at=assistant_ts,
        )
        db.add(assistant_msg)
        conv_live.updated_at = assistant_ts
        await db.commit()
    return ok_response(
        {
            "conversation_id": str(conv_id),
            "provider_type": p_type,
            "model_name": p_model,
            "reply": reply_text,
            "redacted_prompt": safe_prompt,
        },
        "生成成功（请教师人工核对后使用）",
        getattr(request.state, "request_id", ""),
    )


@router.post("/conversations/{conversation_id}/chat/stream")
async def chat_in_conversation_stream(
    conversation_id: uuid.UUID,
    req: ChatMessageRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """SSE streaming chat with minor PII redaction and repetition circuit breaker."""
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权发起 AI 对话", status_code=403)
    await enforce_actor_rate_limit(
        request,
        scope="ai_chat_stream",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=30,
        workspace_limit=120,
        window_seconds=60,
    )
    conv = await db_get(db, AIConversation, conversation_id)
    if conv is None or conv.workspace_id != ws_ctx.workspace.id or conv.created_by != ws_ctx.user.id:
        raise AppError("RESOURCE_NOT_FOUND", "对话不存在", status_code=404)

    if req.provider_id:
        provider: Any = await db_get(db, AIProvider, req.provider_id)
        if provider is None or provider.workspace_id != ws_ctx.workspace.id:
            raise AppError("RESOURCE_NOT_FOUND", "指定模型供应商不存在", status_code=404)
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

    if provider is None:
        raise AppError("AI_PROVIDER_NOT_CONFIGURED", "尚未配置可用的 AI 模型供应商", status_code=400)

    ws_id = ws_ctx.workspace.id
    conv_id = conv.id
    p_type = provider.provider_type
    p_model = provider.model_name
    p_base_url = provider.base_url
    p_params = dict(provider.default_params or {})
    supports_vision = provider_supports_vision(provider)
    try:
        plain_api_key = decrypt_secret(provider.api_key_encrypted)
    except Exception as exc:
        raise AppError("AI_KEY_DECRYPT_FAILED", "模型 API Key 解密失败，请重新保存密钥", status_code=400) from exc

    history = list(
        reversed(
            (
                await db.execute(
                    select(AIMessage)
                    .where(AIMessage.conversation_id == conv_id)
                    .order_by(AIMessage.created_at.desc())
                    .limit(29)
                )
            ).scalars().all()
        )
    )
    history_payload = [{"role": m.role, "content": strip_inline_base64(m.content)} for m in history]
    effective_skill = (req.skill_name or "").strip() or conv.skill_name
    sys_prompt = resolve_skill_system_prompt(effective_skill)
    effective_class_id = req.class_id or conv.class_id
    if effective_class_id is not None:
        ctx_block = await build_class_context_block(db, ws_ctx, effective_class_id, req.student_id)
        sys_prompt = f"{sys_prompt}\n\n{ctx_block}"

    safe_prompt, model_user_content = await _resolve_chat_turn_with_attachment(
        db,
        ws_ctx,
        req,
        include_vision_part=supports_vision,
    )
    await db.rollback()
    p_base_url = await validate_provider_base_url(p_base_url, p_type)
    cfg = ProviderConfig(
        provider_type=p_type,
        base_url=p_base_url,
        api_key=plain_api_key,
        model_name=p_model,
        temperature=parse_safe_temperature(p_params, default=0.3),
        stream=bool(p_params.get("stream", True)),
        thinking_mode=str(p_params.get("thinking_mode", "default")),
    )
    messages = [
        {"role": "system", "content": strip_inline_base64(sys_prompt)},
        *history_payload,
        {"role": "user", "content": model_user_content},
    ]

    adapter = get_provider_adapter(p_type)
    from app.models.base import utcnow

    async def event_gen():
        breaker = RepetitionCircuitBreaker()
        collected: list[str] = []
        try:
            async for raw_chunk in adapter.stream_chat_completion(cfg, messages):
                if not raw_chunk:
                    continue
                piece, halted = breaker.feed(raw_chunk)
                if piece:
                    collected.append(piece)
                    yield f"event: delta\ndata: {json.dumps({'text': piece}, ensure_ascii=False)}\n\n"
                if halted:
                    break
        except Exception as stream_exc:
            import logging

            logging.getLogger(__name__).warning("AI chat stream failed: %s", stream_exc)
            err_payload = {"code": "AI_UPSTREAM_TIMEOUT", "message": "模型调用失败，请稍后重试"}
            yield f"event: error\ndata: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
            return

        final_text = "".join(collected)
        assistant_msg_id = ""
        factory = get_session_factory()
        try:
            async with factory() as save_db:
                conv_live = await db_get(save_db, AIConversation, conv_id)
                if conv_live is not None and conv_live.workspace_id == ws_id:
                    user_ts = utcnow()
                    assistant_ts = user_ts + timedelta(microseconds=1)
                    save_db.add(
                        AIMessage(
                            workspace_id=ws_id,
                            conversation_id=conv_id,
                            role="user",
                            content=safe_prompt,
                            created_at=user_ts,
                        )
                    )
                    assistant_msg = AIMessage(
                        workspace_id=ws_id,
                        conversation_id=conv_id,
                        role="assistant",
                        content=final_text,
                        provider_type=p_type,
                        model_name=p_model,
                        created_at=assistant_ts,
                    )
                    save_db.add(assistant_msg)
                    await save_db.flush()
                    assistant_msg_id = str(assistant_msg.id)
                    conv_live.updated_at = assistant_ts
                    await save_db.commit()
        except Exception as save_exc:
            import logging

            logging.getLogger(__name__).error("Failed to persist AI chat turn: %s", save_exc)
            err_payload = {"code": "DB_UNAVAILABLE", "message": "保存对话消息失败，请稍后重试"}
            yield f"event: error\ndata: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
            return

        done_payload = {
            "conversation_id": str(conv_id),
            "message_id": assistant_msg_id,
            "provider_type": p_type,
            "model_name": p_model,
            "repetition_halted": breaker.halted,
        }
        yield f"event: done\ndata: {json.dumps(done_payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/asr/status")
async def get_asr_status(
    request: Request,
    _ws_ctx: WorkspaceContext = Depends(get_workspace_context),
):
    adapter = ASRAdapter()
    return ok_response(adapter.get_status(), "success", getattr(request.state, "request_id", ""))


@router.post("/asr/transcribe")
async def transcribe_voice_audio(
    request: Request,
    file: UploadFile = File(...),
    language: str = Form(default="zh"),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权使用语音转写", status_code=403)
    await enforce_actor_rate_limit(
        request,
        scope="ai_asr",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=20,
        workspace_limit=60,
        window_seconds=60,
    )
    # Release DB connection acquired by get_workspace_context before slow upload read & ASR I/O (BE-P0-01)
    await db.rollback()
    filename = (file.filename or "voice.webm").strip() or "voice.webm"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise AppError(
            "VALIDATION_ERROR",
            f"不支持的音频格式（{ext or '未知'}），仅支持 {', '.join(sorted(ALLOWED_AUDIO_EXTENSIONS))}",
            status_code=422,
        )
    audio_bytes = await file.read(MAX_AUDIO_BYTES + 1)
    if not audio_bytes:
        raise AppError("VALIDATION_ERROR", "上传的音频文件为空", status_code=422)
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise AppError("FILE_TOO_LARGE", "音频文件不能超过 15 MB", status_code=413)

    adapter = ASRAdapter()
    try:
        result = await adapter.transcribe_bytes(audio_bytes, filename=filename, language=language.strip() or "zh")
    except RuntimeError as exc:
        raise AppError("ASR_NOT_CONFIGURED", str(exc), status_code=503) from exc
    except (OSError, ValueError, httpx.HTTPError) as exc:
        raise AppError("ASR_UPSTREAM_ERROR", f"语音转写服务调用失败：{exc}", status_code=502) from exc

    safe_text = redact_minor_pii(result.text)
    return ok_response(
        {
            "text": safe_text,
            "language": result.language,
            "engine": result.engine,
            "duration_ms": result.duration_ms,
        },
        "语音转写完成",
        getattr(request.state, "request_id", ""),
    )
