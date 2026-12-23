"""AI Skills discovery, conversation lifecycle (PATCH/DELETE), and apply-action writebacks."""

from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.skills_registry import list_skills
from app.core.config import get_settings
from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.models.ai import AIConversation, AIMessage
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.core_business import Student
from app.models.extended_business import (
    CommunicationRecord,
    EvaluationRecord,
    Homework,
    HomeworkSubmission,
    TeachingResource,
)
from app.modules.ai.schemas import ApplyAIActionRequest, UpdateConversationRequest
from app.storage.object_store import get_object_store

router = APIRouter()


@router.get("/skills")
async def get_ai_skills(
    request: Request,
    _ws_ctx: WorkspaceContext = Depends(get_workspace_context),
):
    """Return all dynamically discovered teaching AI skills."""
    return ok_response(
        {"items": list_skills()},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/conversations/{conversation_id}")
async def update_conversation(
    conversation_id: uuid.UUID,
    req: UpdateConversationRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权修改 AI 对话", status_code=403)
    conv = await db_get(db, AIConversation, conversation_id)
    if conv is None or conv.workspace_id != ws_ctx.workspace.id or conv.created_by != ws_ctx.user.id:
        raise AppError("RESOURCE_NOT_FOUND", "对话不存在", status_code=404)
    if req.title is not None:
        clean_title = req.title.strip()
        if not clean_title:
            raise AppError("VALIDATION_ERROR", "对话标题不能为空", status_code=422)
        conv.title = clean_title
    if req.skill_name is not None:
        clean_skill = req.skill_name.strip()
        if not clean_skill:
            raise AppError("VALIDATION_ERROR", "技能名称不能为空", status_code=422)
        conv.skill_name = clean_skill
    conv.updated_at = utcnow()
    await db.commit()
    return ok_response(
        {
            "id": str(conv.id),
            "skill_name": conv.skill_name,
            "title": conv.title,
            "updated_at": conv.updated_at.isoformat(),
        },
        "对话已更新",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权删除 AI 对话", status_code=403)
    conv = await db_get(db, AIConversation, conversation_id)
    if conv is None or conv.workspace_id != ws_ctx.workspace.id or conv.created_by != ws_ctx.user.id:
        raise AppError("RESOURCE_NOT_FOUND", "对话不存在", status_code=404)
    await db.execute(delete(AIMessage).where(AIMessage.conversation_id == conv.id))
    await db.delete(conv)
    await db.commit()
    return ok_response(
        {"deleted": True, "id": str(conversation_id)},
        "对话已删除",
        getattr(request.state, "request_id", ""),
    )


@router.post("/conversations/{conversation_id}/apply-action")
async def apply_ai_action(
    conversation_id: uuid.UUID,
    req: ApplyAIActionRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Apply an AI-generated draft into homework, student note, resource, communication, or evaluation comment."""
    conv = await db_get(db, AIConversation, conversation_id)
    if conv is None or conv.workspace_id != ws_ctx.workspace.id or conv.created_by != ws_ctx.user.id:
        raise AppError("RESOURCE_NOT_FOUND", "对话不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, req.class_id, require_write=True)

    clean_content = req.content.strip()
    if not clean_content:
        raise AppError("VALIDATION_ERROR", "应用内容不能为空", status_code=422)
    if req.action_type != "create_resource" and len(req.content) > 8000:
        raise AppError("VALIDATION_ERROR", "当前操作的应用内容不能超过 8000 字符", status_code=422)
    req_id = getattr(request.state, "request_id", "")

    if req.action_type == "create_homework":
        first_line = next((ln.strip() for ln in clean_content.splitlines() if ln.strip()), "")
        hw_title = (req.title.strip() or first_line[:60] or "AI 生成作业")[:120]
        hw = Homework(
            workspace_id=ws_ctx.workspace.id,
            class_id=req.class_id,
            subject=(req.subject or "综合").strip() or "综合",
            title=hw_title,
            content=clean_content,
            created_by=ws_ctx.user.id,
        )
        db.add(hw)
        await db.flush()
        stu_ids = (
            await db.execute(
                select(Student.id).where(
                    Student.workspace_id == ws_ctx.workspace.id,
                    Student.class_id == req.class_id,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalars().all()
        for sid in stu_ids:
            db.add(HomeworkSubmission(workspace_id=ws_ctx.workspace.id, homework_id=hw.id, student_id=sid, status="pending"))
        db.add(
            AuditLog(
                workspace_id=ws_ctx.workspace.id,
                actor_id=ws_ctx.user.id,
                device_id=ws_ctx.device.id,
                action="ai.apply_create_homework",
                entity_type="homework",
                entity_id=str(hw.id),
                details={"conversation_id": str(conv.id), "class_id": str(req.class_id)},
                request_id=req_id,
            )
        )
        await db.commit()
        return ok_response(
            {"action_type": req.action_type, "entity_id": str(hw.id), "title": hw.title},
            "已保存为班级作业",
            req_id,
        )

    if req.action_type == "create_resource":
        first_line = next((ln.strip().lstrip("# ") for ln in clean_content.splitlines() if ln.strip()), "")
        res_title = (req.title.strip() or first_line[:60] or "AI 教研资源")[:160]
        ws_id = ws_ctx.workspace.id
        user_id = ws_ctx.user.id
        device_id = ws_ctx.device.id
        conv_id_str = str(conv.id)
        # Release DB connection before object store write (BE-P0-01)
        await db.rollback()
        store = get_object_store()
        bucket = get_settings().minio_bucket
        object_key = f"{ws_id}/resources/{uuid.uuid4().hex}.md"
        mime_type = "text/markdown; charset=utf-8"
        file_name = f"{res_title[:40]}.md"
        await asyncio.to_thread(store.put_bytes, bucket, object_key, clean_content.encode("utf-8"), mime_type)
        res = TeachingResource(
            workspace_id=ws_id,
            class_id=req.class_id,
            category=(req.category or "教案").strip() or "教案",
            title=res_title,
            tags=list(req.tags or []),
            file_name=file_name,
            mime_type=mime_type,
            object_key=object_key,
            uploaded_by=user_id,
        )
        db.add(res)
        await db.flush()
        db.add(
            AuditLog(
                workspace_id=ws_id,
                actor_id=user_id,
                device_id=device_id,
                action="ai.apply_create_resource",
                entity_type="teaching_resource",
                entity_id=str(res.id),
                details={"conversation_id": conv_id_str, "class_id": str(req.class_id)},
                request_id=req_id,
            )
        )
        await db.commit()
        return ok_response(
            {"action_type": req.action_type, "entity_id": str(res.id), "title": res.title},
            "已保存为教学资源",
            req_id,
        )

    if req.student_id is None:
        raise AppError("VALIDATION_ERROR", "该操作必须指定 student_id", status_code=422)
    stu = await db_get(db, Student, req.student_id)
    if stu is None or stu.deleted_at is not None or stu.class_id != req.class_id or stu.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在于该班级", status_code=404)

    if req.action_type == "create_communication":
        if not req.teacher_confirmed:
            raise AppError("AI_CONFIRMATION_REQUIRED", "AI 生成的家长消息必须经教师确认后才可保存", status_code=400)
        comm = CommunicationRecord(
            workspace_id=ws_ctx.workspace.id,
            class_id=req.class_id,
            student_id=stu.id,
            channel=req.channel,
            summary=clean_content[:2000],
            result=(req.result.strip()[:1000] if req.result else None),
            ai_draft_used=True,
            teacher_confirmed=True,
            created_by=ws_ctx.user.id,
        )
        db.add(comm)
        await db.flush()
        db.add(
            AuditLog(
                workspace_id=ws_ctx.workspace.id,
                actor_id=ws_ctx.user.id,
                device_id=ws_ctx.device.id,
                action="ai.apply_create_communication",
                entity_type="communication_record",
                entity_id=str(comm.id),
                details={"conversation_id": str(conv.id), "class_id": str(req.class_id), "student_id": str(stu.id)},
                request_id=req_id,
            )
        )
        await db.commit()
        return ok_response(
            {"action_type": req.action_type, "entity_id": str(comm.id), "student_name": stu.name},
            "已保存为家校沟通记录",
            req_id,
        )

    if req.action_type == "update_evaluation_comment":
        term = (req.term_label or "").strip()
        stmt = select(EvaluationRecord).where(
            EvaluationRecord.workspace_id == ws_ctx.workspace.id,
            EvaluationRecord.class_id == req.class_id,
            EvaluationRecord.student_id == stu.id,
        )
        if term:
            stmt = stmt.where(EvaluationRecord.term_label == term)
        rec = await db_scalar_one_or_none(db, stmt.order_by(EvaluationRecord.updated_at.desc()).limit(1).with_for_update())
        if rec is None:
            target_term = term or "当前学期"
            try:
                async with db.begin_nested():
                    rec = EvaluationRecord(
                        workspace_id=ws_ctx.workspace.id,
                        class_id=req.class_id,
                        student_id=stu.id,
                        term_label=target_term,
                        dimension_scores={},
                        total_score=Decimal("0.00"),
                        final_grade="D",
                        teacher_comment=clean_content[:2000],
                        status="draft",
                        evaluated_by=ws_ctx.user.id,
                    )
                    db.add(rec)
                    await db.flush()
            except IntegrityError:
                rec = await db_scalar_one_or_none(
                    db,
                    select(EvaluationRecord)
                    .where(
                        EvaluationRecord.workspace_id == ws_ctx.workspace.id,
                        EvaluationRecord.class_id == req.class_id,
                        EvaluationRecord.student_id == stu.id,
                        EvaluationRecord.term_label == target_term,
                    )
                    .with_for_update(),
                )
                if rec is None:
                    raise
                rec.teacher_comment = clean_content[:2000]
                rec.evaluated_by = ws_ctx.user.id
        else:
            rec.teacher_comment = clean_content[:2000]
            rec.evaluated_by = ws_ctx.user.id
        db.add(
            AuditLog(
                workspace_id=ws_ctx.workspace.id,
                actor_id=ws_ctx.user.id,
                device_id=ws_ctx.device.id,
                action="ai.apply_evaluation_comment",
                entity_type="evaluation_record",
                entity_id=str(rec.id),
                details={"conversation_id": str(conv.id), "term_label": rec.term_label},
                request_id=req_id,
            )
        )
        await db.commit()
        return ok_response(
            {
                "action_type": req.action_type,
                "entity_id": str(rec.id),
                "term_label": rec.term_label,
                "student_name": stu.name,
            },
            "已写入综合评价评语",
            req_id,
        )

    stu.teacher_note = clean_content[:2000]
    stu.version += 1
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="ai.apply_student_note",
            entity_type="student",
            entity_id=str(stu.id),
            details={"conversation_id": str(conv.id), "class_id": str(req.class_id)},
            request_id=req_id,
        )
    )
    await db.commit()
    return ok_response(
        {"action_type": req.action_type, "entity_id": str(stu.id), "student_name": stu.name},
        "已写入学生教师评语",
        req_id,
    )
