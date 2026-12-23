import asyncio
import hashlib
import logging
import pathlib
import uuid
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from app.core.config import get_settings
from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import (
    AuthContext,
    WorkspaceContext,
    get_auth_context,
    get_authorized_class_ids,
    get_workspace_context,
)
from app.core.exceptions import AppError, ok_response
from app.core.image_compressor import TARGET_MODEL_IMAGE_BYTES, compress_image_for_llm_async
from app.core.rate_limit import enforce_actor_rate_limit
from app.core.spreadsheet import build_content_disposition
from app.models.ai import AITask
from app.models.base import utcnow
from app.models.files_notifications import FileAsset, Notification, NotificationDevice
from app.modules.file_notification.helpers import ensure_file_read_access
from app.storage.object_store import get_object_store

router = APIRouter(tags=["files_and_notifications"])
logger = logging.getLogger(__name__)

ALLOWED_UPLOAD_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".pdf", ".docx", ".xlsx"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


class RegisterPushDeviceRequest(BaseModel):
    platform: Literal["android", "ios"]
    push_provider: Literal["fcm", "apns"]
    push_token: str = Field(min_length=16, max_length=512)


@router.post("/files/upload")
async def upload_private_file(
    request: Request,
    file: UploadFile = File(...),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权上传文件", status_code=403)
    await enforce_actor_rate_limit(
        request,
        scope="file_upload",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=60,
        workspace_limit=600,
        window_seconds=60,
    )
    filename = pathlib.Path(file.filename or "unnamed").name
    ext = pathlib.Path(filename).suffix.lower()
    if len(filename) > 255:
        stem = pathlib.Path(filename).stem[: max(1, 255 - len(ext))]
        filename = f"{stem}{ext}"
    if ext in (".heic", ".heif"):
        raise AppError("FILE_TYPE_NOT_ALLOWED", "不支持 HEIC/HEIF 格式，请转换为 JPG 或 PNG 后上传", status_code=400)
    if ext not in ALLOWED_UPLOAD_EXTS:
        raise AppError("FILE_TYPE_NOT_ALLOWED", f"不允许的文件格式: {ext or '未知'}", status_code=400)

    # Release DB connection BEFORE reading slow upload stream, Pillow compression, and MinIO I/O (BE-P0-01)
    ws_id = ws_ctx.workspace.id
    user_id = ws_ctx.user.id
    await db.rollback()

    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise AppError("FILE_TOO_LARGE", "单文件大小不能超过 10MB", status_code=413)

    ext_mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".pdf": "application/pdf",
        ".doc": "application/msword",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xls": "application/vnd.ms-excel",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".ppt": "application/vnd.ms-powerpoint",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".csv": "text/csv; charset=utf-8",
        ".txt": "text/plain; charset=utf-8",
        ".md": "text/markdown; charset=utf-8",
    }
    safe_mime = ext_mime.get(ext, "application/octet-stream")
    original_size_bytes = len(raw)
    was_compressed = False
    img_width: int | None = None
    img_height: int | None = None

    if ext in {".jpg", ".jpeg", ".png", ".webp"}:
        try:
            comp = await compress_image_for_llm_async(
                raw,
                max_bytes=TARGET_MODEL_IMAGE_BYTES,
            )
        except ValueError as exc:
            raise AppError("FILE_COMPRESS_FAILED", str(exc), status_code=400) from exc
        if comp.was_compressed:
            raw = comp.data
            safe_mime = comp.mime_type
            if comp.mime_type == "image/jpeg" and ext not in (".jpg", ".jpeg"):
                ext = ".jpg"
                stem = pathlib.Path(filename).stem[: max(1, 255 - len(ext))]
                filename = f"{stem}{ext}"
        elif comp.mime_type:
            safe_mime = comp.mime_type
        was_compressed = comp.was_compressed
        img_width = comp.width or None
        img_height = comp.height or None

    digest = hashlib.sha256(raw).hexdigest()
    settings = get_settings()
    object_key = f"ws/{ws_id}/{uuid.uuid4().hex}{ext}"
    store = get_object_store()
    await asyncio.to_thread(
        store.put_bytes,
        settings.minio_bucket,
        object_key,
        raw,
        safe_mime,
    )

    asset = FileAsset(
        workspace_id=ws_id,
        bucket=settings.minio_bucket,
        object_key=object_key,
        original_filename=filename,
        mime_type=safe_mime,
        size_bytes=len(raw),
        sha256=digest,
        uploaded_by=user_id,
    )
    db.add(asset)
    await db.commit()
    return ok_response(
        {
            "id": str(asset.id),
            "original_filename": asset.original_filename,
            "size_bytes": asset.size_bytes,
            "original_size_bytes": original_size_bytes,
            "compressed": was_compressed,
            "width": img_width,
            "height": img_height,
            "sha256": asset.sha256,
            "bucket": asset.bucket,
        },
        "私有文件已登记",
        getattr(request.state, "request_id", ""),
    )


_ensure_file_read_access = ensure_file_read_access


@router.get("/files")
async def list_private_files(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    crop_prefix = f"ws/{ws_ctx.workspace.id}/crops/%"
    stmt = select(FileAsset).where(
        FileAsset.workspace_id == ws_ctx.workspace.id,
        FileAsset.deleted_at.is_(None),
        ~FileAsset.object_key.like(crop_prefix),
    )
    if ws_ctx.membership.role not in ("owner", "admin"):
        auth_class_ids = await get_authorized_class_ids(db, ws_ctx) or []
        accessible_file_ids: set[uuid.UUID] = set()
        if auth_class_ids:
            task_payloads = (
                await db.execute(
                    select(AITask.input_payload).where(
                        AITask.workspace_id == ws_ctx.workspace.id,
                        AITask.class_id.in_(auth_class_ids),
                    )
                )
            ).scalars().all()
            for payload in task_payloads:
                if isinstance(payload, dict) and payload.get("file_id"):
                    try:
                        accessible_file_ids.add(uuid.UUID(str(payload["file_id"])))
                    except (ValueError, TypeError):
                        continue
        if accessible_file_ids:
            stmt = stmt.where(
                or_(FileAsset.uploaded_by == ws_ctx.user.id, FileAsset.id.in_(accessible_file_ids))
            )
        else:
            stmt = stmt.where(FileAsset.uploaded_by == ws_ctx.user.id)

    rows = (
        await db.execute(stmt.order_by(FileAsset.created_at.desc()).offset(offset).limit(limit))
    ).scalars().all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(a.id),
                    "original_filename": a.original_filename,
                    "mime_type": a.mime_type,
                    "size_bytes": a.size_bytes,
                    "sha256": a.sha256,
                    "uploaded_by": str(a.uploaded_by),
                    "created_at": a.created_at.isoformat(),
                }
                for a in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/files/{file_id}")
async def delete_private_file(
    file_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权删除文件", status_code=403)
    asset = await db_get(db, FileAsset, file_id)
    if asset is None or asset.deleted_at is not None or asset.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "文件不存在或无权访问", status_code=404)
    if ws_ctx.membership.role not in ("owner", "admin") and asset.uploaded_by != ws_ctx.user.id:
        raise AppError("PERMISSION_DENIED", "仅管理员或文件上传者可删除该文件", status_code=403)
    bucket = asset.bucket
    object_key = asset.object_key
    asset.deleted_at = utcnow()
    await db.commit()
    try:
        await asyncio.to_thread(get_object_store().delete, bucket, object_key)
    except Exception as exc:
        logger.warning("Best-effort object storage delete failed for %s/%s: %s", bucket, object_key, exc)
    return ok_response(
        {"deleted": True, "id": str(file_id)},
        "文件已删除",
        getattr(request.state, "request_id", ""),
    )


@router.get("/files/{file_id}/meta")
async def get_file_meta(
    file_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    asset = await db_get(db, FileAsset, file_id)
    if asset is None or asset.deleted_at is not None or asset.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "文件不存在或无权访问", status_code=404)
    await _ensure_file_read_access(db, ws_ctx, asset)
    return ok_response(
        {
            "id": str(asset.id),
            "original_filename": asset.original_filename,
            "mime_type": asset.mime_type,
            "size_bytes": asset.size_bytes,
            "sha256": asset.sha256,
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.get("/notifications")
async def list_notifications(
    request: Request,
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    unread_count = int(
        (
            await db.execute(
                select(func.count(Notification.id)).where(
                    Notification.workspace_id == ws_ctx.workspace.id,
                    Notification.user_id == ws_ctx.user.id,
                    Notification.is_read.is_(False),
                )
            )
        ).scalar_one()
    )
    stmt = select(Notification).where(
        Notification.workspace_id == ws_ctx.workspace.id,
        Notification.user_id == ws_ctx.user.id,
    )
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    rows = (
        await db.execute(stmt.order_by(Notification.created_at.desc()).offset(offset).limit(limit))
    ).scalars().all()
    return ok_response(
        {
            "unread_count": unread_count,
            "items": [
                {
                    "id": str(n.id),
                    "category": n.category,
                    "title": n.title,
                    "body": n.body,
                    "is_read": n.is_read,
                    "created_at": n.created_at.isoformat(),
                }
                for n in rows
            ],
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.get("/files/{file_id}/content")
async def download_private_file(
    file_id: uuid.UUID,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Fail-closed private file download: verifies Workspace ownership before streaming bytes."""
    asset = await db_get(db, FileAsset, file_id)
    if asset is None or asset.deleted_at is not None or asset.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "文件不存在或无权访问", status_code=404)
    await _ensure_file_read_access(db, ws_ctx, asset)
    bucket = asset.bucket
    object_key = asset.object_key
    mime_type = asset.mime_type
    orig_filename = asset.original_filename
    size_bytes = asset.size_bytes
    # Release DB connection before streaming object bytes
    await db.rollback()

    stream = await asyncio.to_thread(get_object_store().open_stream, bucket, object_key)
    if stream is None:
        raise AppError("RESOURCE_NOT_FOUND", "文件内容缺失", status_code=404)
    inline_safe = mime_type in ("image/jpeg", "image/png", "image/webp", "application/pdf")
    disp_type = "inline" if inline_safe else "attachment"
    headers = {
        "Content-Disposition": build_content_disposition(disp_type, orig_filename, fallback="file"),
        "X-Content-Type-Options": "nosniff",
    }
    if size_bytes is not None and size_bytes >= 0:
        headers["Content-Length"] = str(size_bytes)

    close_fn = getattr(stream, "close", None)

    async def _stream_and_close() -> AsyncIterator[bytes]:
        try:
            while True:
                chunk = await asyncio.to_thread(lambda: next(stream, None))
                if chunk is None:
                    break
                yield chunk
        finally:
            if callable(close_fn):
                await asyncio.to_thread(close_fn)

    return StreamingResponse(
        _stream_and_close(),
        media_type=mime_type,
        headers=headers,
        background=BackgroundTask(close_fn) if callable(close_fn) else None,
    )


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    n = await db_get(db, Notification, notification_id)
    if n is None or n.workspace_id != ws_ctx.workspace.id or n.user_id != ws_ctx.user.id:
        raise AppError("RESOURCE_NOT_FOUND", "通知不存在", status_code=404)
    n.is_read = True
    n.read_at = utcnow()
    await db.commit()
    return ok_response(
        {"id": str(n.id), "is_read": True},
        "已标记已读",
        getattr(request.state, "request_id", ""),
    )


@router.post("/notifications/read-all")
async def mark_all_notifications_read(
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import update

    now = utcnow()
    res = await db.execute(
        update(Notification)
        .where(
            Notification.workspace_id == ws_ctx.workspace.id,
            Notification.user_id == ws_ctx.user.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=now)
    )
    await db.commit()
    return ok_response(
        {"updated": int(getattr(res, "rowcount", 0) or 0)},
        "已全部标记已读",
        getattr(request.state, "request_id", ""),
    )


@router.post("/notifications/devices")
async def register_push_device(
    req: RegisterPushDeviceRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(NotificationDevice)
        .where(
            NotificationDevice.user_id == auth.user.id,
            NotificationDevice.push_token == req.push_token,
        )
        .with_for_update()
    )
    existing = await db_scalar_one_or_none(db, stmt)
    dev: Any = None
    if existing is None:
        try:
            async with db.begin_nested():
                dev = NotificationDevice(
                    user_id=auth.user.id,
                    device_id=auth.device.id,
                    platform=req.platform,
                    push_provider=req.push_provider,
                    push_token=req.push_token,
                    is_active=True,
                )
                db.add(dev)
                await db.flush()
        except IntegrityError:
            existing = await db_scalar_one_or_none(db, stmt)
            if existing is None:
                raise
            dev = existing
            dev.device_id = auth.device.id
            dev.is_active = True
    else:
        dev = existing
        dev.device_id = auth.device.id
        dev.is_active = True
    await db.commit()
    return ok_response(
        {"id": str(dev.id), "platform": dev.platform},
        "推送设备已注册",
        getattr(request.state, "request_id", ""),
    )
