import asyncio
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import (
    WorkspaceContext,
    ensure_class_access,
    get_authorized_class_ids,
    get_workspace_context,
)
from app.core.exceptions import AppError, ok_response
from app.models.base import utcnow
from app.models.core_business import Student
from app.models.extended_business import (
    CommunicationFollowup,
    CommunicationRecord,
    RecitationRecord,
    RecitationTask,
    TeachingResource,
)
from app.models.sync import SyncChange
from app.modules.sync.extended_ops import acquire_workspace_sync_cursor_lock
from app.storage.object_store import get_object_store

router = APIRouter(tags=["teaching_and_communication"])


class CreateRecitationRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    subject: str = Field(default="语文", max_length=64)
    content: str | None = None


class UpdateRecitationRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    subject: str | None = Field(default=None, min_length=1, max_length=64)
    content: str | None = None
    due_at: datetime | None = None


class UpdateRecitationRecordRequest(BaseModel):
    student_id: uuid.UUID
    status: Literal["pending", "passed", "needs_retry"]
    remark: str | None = None


class CreateResourceRequest(BaseModel):
    class_id: uuid.UUID | None = None
    category: str = Field(default="课件", max_length=64)
    title: str = Field(min_length=1, max_length=160)
    tags: list[str] = Field(default_factory=list, max_length=20)
    file_name: str | None = Field(default=None, max_length=255)
    content: str | None = Field(default=None, max_length=100_000)


class UpdateResourceRequest(BaseModel):
    category: str | None = Field(default=None, min_length=1, max_length=64)
    title: str | None = Field(default=None, min_length=1, max_length=160)
    tags: list[str] | None = Field(default=None, max_length=20)
    file_name: str | None = Field(default=None, max_length=255)
    content: str | None = Field(default=None, max_length=100_000)


class CreateCommunicationRequest(BaseModel):
    student_id: uuid.UUID
    channel: Literal["phone", "wechat", "in_person", "sms"] = "wechat"
    summary: str = Field(min_length=1, max_length=2000)
    result: str | None = None
    ai_draft_used: bool = False
    teacher_confirmed: bool = True
    followup_note: str | None = None
    followup_due_at: datetime | None = None


class UpdateCommunicationRequest(BaseModel):
    channel: Literal["phone", "wechat", "in_person", "sms"] | None = None
    summary: str | None = Field(default=None, min_length=1, max_length=2000)
    result: str | None = None
    teacher_confirmed: bool | None = None


class UpdateFollowupRequest(BaseModel):
    status: Literal["done", "pending"]
    note: str | None = Field(default=None, min_length=1, max_length=1000)
    due_at: datetime | None = None


@router.get("/classes/{class_id}/recitations")
async def list_recitations(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    rows = (await db.execute(select(RecitationTask)
            .where(
                RecitationTask.workspace_id == ws_ctx.workspace.id,
                RecitationTask.class_id == class_id,
                RecitationTask.deleted_at.is_(None),
            )
            .order_by(RecitationTask.created_at.desc())
        .limit(500)
        )
    ).scalars().all()
    return ok_response(
        {
            "items": [
                {"id": str(t.id), "title": t.title, "subject": t.subject, "content": t.content}
                for t in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/recitations")
async def create_recitation(
    class_id: uuid.UUID,
    req: CreateRecitationRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    task = RecitationTask(
        workspace_id=ws_ctx.workspace.id,
        class_id=class_id,
        title=req.title.strip(),
        subject=req.subject.strip(),
        content=req.content,
        created_by=ws_ctx.user.id,
    )
    db.add(task)
    await db.commit()
    return ok_response(
        {"id": str(task.id), "title": task.title},
        "背书任务已创建",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/recitations/{task_id}")
async def update_recitation(
    task_id: uuid.UUID,
    req: UpdateRecitationRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    task = await db_scalar_one_or_none(db, select(RecitationTask).where(RecitationTask.id == task_id).with_for_update())
    if task is None or task.deleted_at is not None or task.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "背书任务不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, task.class_id, require_write=True)
    if req.title is not None:
        clean_title = req.title.strip()
        if not clean_title:
            raise AppError("VALIDATION_ERROR", "背书标题不能为空", status_code=422)
        task.title = clean_title
    if req.subject is not None:
        clean_subject = req.subject.strip()
        if not clean_subject:
            raise AppError("VALIDATION_ERROR", "背书学科不能为空", status_code=422)
        task.subject = clean_subject
    if "content" in req.model_fields_set:
        task.content = req.content
    if "due_at" in req.model_fields_set:
        task.due_at = req.due_at
    await db.commit()
    return ok_response(
        {
            "id": str(task.id),
            "title": task.title,
            "subject": task.subject,
            "content": task.content,
            "due_at": task.due_at.isoformat() if task.due_at else None,
        },
        "背书任务已更新",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/recitations/{task_id}")
async def delete_recitation(
    task_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    task = await db_scalar_one_or_none(db, select(RecitationTask).where(RecitationTask.id == task_id).with_for_update())
    if task is None or task.deleted_at is not None or task.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "背书任务不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, task.class_id, require_write=True)
    task.deleted_at = utcnow()
    await db.commit()
    return ok_response(
        {"deleted": True, "id": str(task.id)},
        "背书任务已删除",
        getattr(request.state, "request_id", ""),
    )


@router.put("/recitations/{task_id}/record")
async def update_recitation_record(
    task_id: uuid.UUID,
    req: UpdateRecitationRecordRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    # Auth & existence check BEFORE acquiring workspace sync cursor lock (BE-P0-04)
    task_preview = await db_get(db, RecitationTask, task_id)
    if task_preview is None or task_preview.deleted_at is not None or task_preview.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "背书任务不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, task_preview.class_id, require_write=True)

    stu = await db_get(db, Student, req.student_id)
    if stu is None or stu.deleted_at is not None or stu.workspace_id != ws_ctx.workspace.id or stu.class_id != task_preview.class_id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在于该班级", status_code=404)

    await acquire_workspace_sync_cursor_lock(db, ws_ctx.workspace.id)
    task = await db_scalar_one_or_none(
        db,
        select(RecitationTask).where(RecitationTask.id == task_id).with_for_update(),
    )
    if task is None or task.deleted_at is not None or task.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "背书任务不存在", status_code=404)

    rec = await db_scalar_one_or_none(
        db,
        select(RecitationRecord)
        .where(RecitationRecord.task_id == task.id, RecitationRecord.student_id == req.student_id)
        .with_for_update(),
    )
    now = utcnow()
    if rec is None:
        try:
            async with db.begin_nested():
                rec = RecitationRecord(
                    workspace_id=ws_ctx.workspace.id,
                    task_id=task.id,
                    student_id=req.student_id,
                    status=req.status,
                    remark=req.remark,
                    completed_at=now if req.status == "passed" else None,
                    version=1,
                )
                db.add(rec)
                await db.flush()
        except IntegrityError:
            rec = await db_scalar_one_or_none(
                db,
                select(RecitationRecord)
                .where(RecitationRecord.task_id == task.id, RecitationRecord.student_id == req.student_id)
                .with_for_update(),
            )
            if rec is None:
                raise
            rec.status = req.status
            if "remark" in req.model_fields_set:
                rec.remark = req.remark
            rec.completed_at = now if req.status == "passed" else None
            rec.version = (rec.version or 1) + 1
    else:
        rec.status = req.status
        if "remark" in req.model_fields_set:
            rec.remark = req.remark
        rec.completed_at = now if req.status == "passed" else None
        rec.version = (rec.version or 1) + 1

    db.add(
        SyncChange(
            workspace_id=ws_ctx.workspace.id,
            class_id=task.class_id,
            entity_type="recitation_record",
            entity_id=rec.id,
            change_type="upsert",
            entity_version=rec.version,
            origin_device_id=ws_ctx.device.id,
            payload={
                "task_id": str(task.id),
                "student_id": str(stu.id),
                "status": rec.status,
                "remark": rec.remark,
                "version": rec.version,
                "updated_at": now.isoformat(),
            },
        )
    )
    await db.commit()
    return ok_response(
        {"id": str(rec.id), "status": rec.status, "entity_version": rec.version},
        "背书状态已更新",
        getattr(request.state, "request_id", ""),
    )


@router.get("/recitations/{task_id}/records")
async def list_recitation_records(
    task_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    task = await db_get(db, RecitationTask, task_id)
    if task is None or task.deleted_at is not None or task.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "背书任务不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, task.class_id, require_write=False)
    rows = (
        await db.execute(
            select(RecitationRecord, Student.name, Student.student_no)
            .join(Student, Student.id == RecitationRecord.student_id)
            .where(RecitationRecord.task_id == task.id, Student.deleted_at.is_(None))
            .order_by(Student.student_no.asc().nulls_last(), Student.name.asc())
        )
    ).all()
    return ok_response(
        {
            "task_id": str(task.id),
            "items": [
                {
                    "id": str(rec.id),
                    "student_id": str(rec.student_id),
                    "student_name": name,
                    "student_no": sno,
                    "status": rec.status,
                    "remark": rec.remark,
                    "version": rec.version,
                    "completed_at": rec.completed_at.isoformat() if rec.completed_at else None,
                }
                for rec, name, sno in rows
            ],
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.get("/resources")
async def list_resources(
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(TeachingResource).where(
        TeachingResource.workspace_id == ws_ctx.workspace.id,
        TeachingResource.deleted_at.is_(None),
    )
    auth_ids = await get_authorized_class_ids(db, ws_ctx)
    if auth_ids is not None:
        stmt = stmt.where(or_(TeachingResource.class_id.is_(None), TeachingResource.class_id.in_(auth_ids)))
    rows = (await db.execute(stmt.order_by(TeachingResource.created_at.desc()).limit(200))).scalars().all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(r.id),
                    "class_id": str(r.class_id) if r.class_id else None,
                    "category": r.category,
                    "title": r.title,
                    "tags": r.tags,
                    "file_name": r.file_name,
                    "mime_type": r.mime_type,
                    "has_content": bool(r.object_key),
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                    "updated_at": r.updated_at.isoformat() if r.updated_at else None,
                }
                for r in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/resources")
async def create_resource(
    req: CreateResourceRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if req.class_id:
        await ensure_class_access(db, ws_ctx, req.class_id, require_write=True)
    elif ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权归档教学资源", status_code=403)
    ws_id = ws_ctx.workspace.id
    user_id = ws_ctx.user.id
    object_key: str | None = None
    mime_type: str | None = None
    file_name = req.file_name.strip()[:255] if req.file_name else None
    if req.content and req.content.strip():
        # Release DB connection before object storage I/O (BE-P0-01)
        await db.rollback()
        store = get_object_store()
        bucket = get_settings().minio_bucket
        object_key = f"{ws_id}/resources/{uuid.uuid4().hex}.md"
        mime_type = "text/markdown; charset=utf-8"
        if not file_name:
            file_name = f"{req.title.strip()[:40]}.md"
        await asyncio.to_thread(store.put_bytes, bucket, object_key, req.content.encode("utf-8"), mime_type)
    res = TeachingResource(
        workspace_id=ws_id,
        class_id=req.class_id,
        category=req.category.strip(),
        title=req.title.strip(),
        tags=req.tags,
        file_name=file_name,
        mime_type=mime_type,
        object_key=object_key,
        uploaded_by=user_id,
    )
    db.add(res)
    await db.commit()
    return ok_response(
        {"id": str(res.id), "title": res.title},
        "教学资源已归档",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/resources/{resource_id}")
async def update_resource(
    resource_id: uuid.UUID,
    req: UpdateResourceRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    clean_title: str | None = None
    if req.title is not None:
        clean_title = req.title.strip()
        if not clean_title:
            raise AppError("VALIDATION_ERROR", "资源标题不能为空", status_code=422)
    clean_category: str | None = None
    if req.category is not None:
        clean_category = req.category.strip()
        if not clean_category:
            raise AppError("VALIDATION_ERROR", "资源分类不能为空", status_code=422)

    ws_id = ws_ctx.workspace.id
    res_preview = await db_get(db, TeachingResource, resource_id)
    if res_preview is None or res_preview.deleted_at is not None or res_preview.workspace_id != ws_id:
        raise AppError("RESOURCE_NOT_FOUND", "教学资源不存在", status_code=404)
    if res_preview.class_id is not None:
        await ensure_class_access(db, ws_ctx, res_preview.class_id, require_write=True)
    elif ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权修改教学资源", status_code=403)

    new_object_key: str | None = None
    new_mime_type: str | None = None
    bucket = get_settings().minio_bucket
    if req.content is not None and req.content.strip():
        await db.rollback()
        store = get_object_store()
        new_object_key = f"{ws_id}/resources/{uuid.uuid4().hex}.md"
        new_mime_type = "text/markdown; charset=utf-8"
        await asyncio.to_thread(store.put_bytes, bucket, new_object_key, req.content.encode("utf-8"), new_mime_type)

    res = await db_scalar_one_or_none(
        db,
        select(TeachingResource)
        .where(
            TeachingResource.id == resource_id,
            TeachingResource.workspace_id == ws_id,
            TeachingResource.deleted_at.is_(None),
        )
        .with_for_update(),
    )
    if res is None:
        if new_object_key is not None:
            try:
                await asyncio.to_thread(get_object_store().delete, bucket, new_object_key)
            except Exception:
                pass
        raise AppError("RESOURCE_NOT_FOUND", "教学资源不存在", status_code=404)
    if clean_category is not None:
        res.category = clean_category
    if clean_title is not None:
        res.title = clean_title
    if req.tags is not None:
        res.tags = req.tags
    if "file_name" in req.model_fields_set:
        res.file_name = req.file_name.strip()[:255] if req.file_name else None
    old_object_key = res.object_key
    if new_object_key is not None:
        res.object_key = new_object_key
        res.mime_type = new_mime_type
        if not res.file_name:
            res.file_name = f"{res.title[:40]}.md"
    await db.commit()
    if new_object_key is not None and old_object_key and old_object_key != new_object_key:
        try:
            await asyncio.to_thread(get_object_store().delete, bucket, old_object_key)
        except Exception:
            pass
    return ok_response(
        {
            "id": str(res.id),
            "category": res.category,
            "title": res.title,
            "tags": res.tags,
            "file_name": res.file_name,
            "has_content": bool(res.object_key),
        },
        "教学资源已更新",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/resources/{resource_id}")
async def delete_resource(
    resource_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    res = await db_scalar_one_or_none(db, select(TeachingResource).where(TeachingResource.id == resource_id).with_for_update())
    if res is None or res.deleted_at is not None or res.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "教学资源不存在", status_code=404)
    if res.class_id is not None:
        await ensure_class_access(db, ws_ctx, res.class_id, require_write=True)
    elif ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权删除教学资源", status_code=403)
    res.deleted_at = utcnow()
    await db.commit()
    return ok_response(
        {"deleted": True, "id": str(res.id)},
        "教学资源已删除",
        getattr(request.state, "request_id", ""),
    )


@router.get("/resources/{resource_id}/content")
async def get_resource_content(
    resource_id: uuid.UUID,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    from fastapi.responses import Response

    from app.core.spreadsheet import build_content_disposition

    res = await db_get(db, TeachingResource, resource_id)
    if res is None or res.deleted_at is not None or res.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "教学资源不存在", status_code=404)
    if res.class_id is not None:
        await ensure_class_access(db, ws_ctx, res.class_id, require_write=False)
    if not res.object_key:
        raise AppError("RESOURCE_NOT_FOUND", "该教学资源没有正文附件", status_code=404)
    object_key = res.object_key
    fname = res.file_name or f"{res.title}.md"
    mime_type = res.mime_type or "text/markdown; charset=utf-8"
    # Release DB connection before object storage I/O (BE-P0-01)
    await db.rollback()
    store = get_object_store()
    raw = await asyncio.to_thread(store.get_bytes, get_settings().minio_bucket, object_key)
    if raw is None:
        raise AppError("RESOURCE_NOT_FOUND", "资源文件内容缺失", status_code=404)
    return Response(
        content=raw,
        media_type=mime_type,
        headers={"Content-Disposition": build_content_disposition("attachment", fname, fallback="resource.md")},
    )


@router.get("/classes/{class_id}/communications")
async def list_communications(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    stmt = (
        select(CommunicationRecord, Student.name)
        .join(Student, Student.id == CommunicationRecord.student_id)
        .where(
            CommunicationRecord.workspace_id == ws_ctx.workspace.id,
            CommunicationRecord.class_id == class_id,
            Student.deleted_at.is_(None),
        )
        .order_by(CommunicationRecord.communicated_at.desc())
        .limit(500)
    )
    rows = (await db.execute(stmt)).all()
    comm_ids = [c.id for c, _ in rows]
    followups_by_comm: dict[uuid.UUID, list[dict]] = {}
    if comm_ids:
        fu_rows = (
            await db.execute(
                select(CommunicationFollowup)
                .where(
                    CommunicationFollowup.workspace_id == ws_ctx.workspace.id,
                    CommunicationFollowup.communication_id.in_(comm_ids),
                )
                .order_by(CommunicationFollowup.created_at.asc())
            )
        ).scalars().all()
        for fu in fu_rows:
            followups_by_comm.setdefault(fu.communication_id, []).append(
                {
                    "id": str(fu.id),
                    "note": fu.note,
                    "due_at": fu.due_at.isoformat() if fu.due_at else None,
                    "status": fu.status,
                }
            )
    return ok_response(
        {
            "items": [
                {
                    "id": str(c.id),
                    "student_id": str(c.student_id),
                    "student_name": student_name,
                    "channel": c.channel,
                    "summary": c.summary,
                    "result": c.result,
                    "ai_draft_used": c.ai_draft_used,
                    "teacher_confirmed": c.teacher_confirmed,
                    "communicated_at": c.communicated_at.isoformat(),
                    "followups": followups_by_comm.get(c.id, []),
                }
                for c, student_name in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/communications")
async def create_communication(
    class_id: uuid.UUID,
    req: CreateCommunicationRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    if req.ai_draft_used and not req.teacher_confirmed:
        raise AppError("AI_CONFIRMATION_REQUIRED", "AI 生成的家长消息必须经教师确认后才可保存/发送", status_code=400)
    stu = await db_get(db, Student, req.student_id)
    if stu is None or stu.deleted_at is not None or stu.class_id != class_id or stu.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在于该班级", status_code=404)

    rec = CommunicationRecord(
        workspace_id=ws_ctx.workspace.id,
        class_id=class_id,
        student_id=req.student_id,
        channel=req.channel,
        summary=req.summary.strip(),
        result=req.result,
        ai_draft_used=req.ai_draft_used,
        teacher_confirmed=req.teacher_confirmed,
        created_by=ws_ctx.user.id,
    )
    db.add(rec)
    await db.flush()
    if req.followup_note:
        db.add(
            CommunicationFollowup(
                workspace_id=ws_ctx.workspace.id,
                communication_id=rec.id,
                due_at=req.followup_due_at,
                note=req.followup_note.strip(),
            )
        )
    await db.commit()
    return ok_response(
        {"id": str(rec.id), "student_name": stu.name},
        "家校沟通记录已保存",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/communications/{comm_id}")
async def update_communication(
    comm_id: uuid.UUID,
    req: UpdateCommunicationRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    rec = await db_scalar_one_or_none(
        db,
        select(CommunicationRecord)
        .where(CommunicationRecord.id == comm_id, CommunicationRecord.workspace_id == ws_ctx.workspace.id)
        .with_for_update(),
    )
    if rec is None:
        raise AppError("RESOURCE_NOT_FOUND", "家校沟通记录不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, rec.class_id, require_write=True)
    if req.channel is not None:
        rec.channel = req.channel
    if req.summary is not None:
        clean_summary = req.summary.strip()
        if not clean_summary:
            raise AppError("VALIDATION_ERROR", "沟通内容不能为空", status_code=422)
        rec.summary = clean_summary
    if "result" in req.model_fields_set:
        rec.result = req.result
    if rec.ai_draft_used and req.teacher_confirmed is False:
        raise AppError("AI_CONFIRMATION_REQUIRED", "AI 生成的家校沟通内容必须经过教师人工确认", status_code=400)
    if req.teacher_confirmed is not None:
        rec.teacher_confirmed = req.teacher_confirmed
    await db.commit()
    return ok_response(
        {
            "id": str(rec.id),
            "channel": rec.channel,
            "summary": rec.summary,
            "result": rec.result,
            "teacher_confirmed": rec.teacher_confirmed,
        },
        "家校沟通记录已更新",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/communications/{comm_id}")
async def delete_communication(
    comm_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    rec = await db_scalar_one_or_none(
        db,
        select(CommunicationRecord)
        .where(CommunicationRecord.id == comm_id, CommunicationRecord.workspace_id == ws_ctx.workspace.id)
        .with_for_update(),
    )
    if rec is None:
        raise AppError("RESOURCE_NOT_FOUND", "家校沟通记录不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, rec.class_id, require_write=True)
    await db.execute(delete(CommunicationFollowup).where(CommunicationFollowup.communication_id == rec.id))
    await db.delete(rec)
    await db.commit()
    return ok_response(
        {"deleted": True, "id": str(comm_id)},
        "家校沟通记录已删除",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/communications/followups/{followup_id}")
async def update_communication_followup(
    followup_id: uuid.UUID,
    req: UpdateFollowupRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    fu = await db_scalar_one_or_none(
        db,
        select(CommunicationFollowup)
        .where(
            CommunicationFollowup.id == followup_id,
            CommunicationFollowup.workspace_id == ws_ctx.workspace.id,
        )
        .with_for_update(),
    )
    if fu is None:
        raise AppError("RESOURCE_NOT_FOUND", "家校跟进待办不存在", status_code=404)
    parent_comm = await db_get(db, CommunicationRecord, fu.communication_id)
    if parent_comm is None or parent_comm.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "关联家校沟通记录不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, parent_comm.class_id, require_write=True)
    fu.status = req.status
    if req.note is not None:
        clean_note = req.note.strip()
        if not clean_note:
            raise AppError("VALIDATION_ERROR", "跟进备注不能为空", status_code=422)
        fu.note = clean_note
    if "due_at" in req.model_fields_set:
        fu.due_at = req.due_at
    await db.commit()
    return ok_response(
        {
            "id": str(fu.id),
            "communication_id": str(fu.communication_id),
            "note": fu.note,
            "due_at": fu.due_at.isoformat() if fu.due_at else None,
            "status": fu.status,
        },
        "跟进状态已更新",
        getattr(request.state, "request_id", ""),
    )
