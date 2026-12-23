import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.core.i18n import get_request_locale
from app.models.base import utcnow
from app.models.core_business import Student
from app.models.extended_business import Homework, HomeworkSubmission

router = APIRouter(tags=["homeworks"])


class CreateHomeworkRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=64)
    content: str | None = None
    answer_ref: dict[str, Any] | None = None
    due_at: datetime | None = None


class UpdateHomeworkRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    subject: str | None = Field(default=None, min_length=1, max_length=64)
    content: str | None = None
    answer_ref: dict[str, Any] | None = None
    due_at: datetime | None = None
    status: Literal["published", "open", "closed"] | None = None


class SubmissionUpsertItem(BaseModel):
    student_id: uuid.UUID
    status: Literal["pending", "submitted", "graded", "missing"]
    score: Decimal | None = Field(default=None, ge=0, le=Decimal("9999.99"))
    feedback: str | None = None


class BatchSubmissionsRequest(BaseModel):
    submissions: list[SubmissionUpsertItem] = Field(min_length=1, max_length=500)


@router.get("/classes/{class_id}/homeworks")
async def list_homeworks(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    rows = (await db.execute(select(Homework)
            .where(
                Homework.workspace_id == ws_ctx.workspace.id,
                Homework.class_id == class_id,
                Homework.deleted_at.is_(None),
            )
            .order_by(Homework.created_at.desc())
        .limit(500)
        )
    ).scalars().all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(h.id),
                    "title": h.title,
                    "subject": h.subject,
                    "content": h.content,
                    "answer_ref": h.answer_ref,
                    "has_answer_ref": bool(h.answer_ref),
                    "due_at": h.due_at.isoformat() if h.due_at else None,
                    "status": h.status,
                }
                for h in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/homeworks")
async def create_homework(
    class_id: uuid.UUID,
    req: CreateHomeworkRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    hw = Homework(
        workspace_id=ws_ctx.workspace.id,
        class_id=class_id,
        title=req.title.strip(),
        subject=req.subject.strip(),
        content=req.content,
        answer_ref=req.answer_ref,
        due_at=req.due_at,
        created_by=ws_ctx.user.id,
    )
    db.add(hw)
    await db.flush()
    students = (
        await db.execute(
            select(Student).where(
                Student.workspace_id == ws_ctx.workspace.id,
                Student.class_id == class_id,
                Student.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    for stu in students:
        db.add(
            HomeworkSubmission(
                workspace_id=ws_ctx.workspace.id,
                homework_id=hw.id,
                student_id=stu.id,
                status="pending",
            )
        )
    await db.commit()
    return ok_response({"id": str(hw.id), "title": hw.title}, "作业已发布", getattr(request.state, "request_id", ""))


@router.get("/homeworks/{homework_id}")
async def get_homework_detail(
    homework_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    hw = await db_get(db, Homework, homework_id)
    if hw is None or hw.deleted_at is not None or hw.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "作业不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, hw.class_id, require_write=False)
    return ok_response(
        {
            "id": str(hw.id),
            "class_id": str(hw.class_id),
            "title": hw.title,
            "subject": hw.subject,
            "content": hw.content,
            "answer_ref": hw.answer_ref,
            "has_answer_ref": bool(hw.answer_ref),
            "due_at": hw.due_at.isoformat() if hw.due_at else None,
            "status": hw.status,
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/homeworks/{homework_id}")
async def update_homework(
    homework_id: uuid.UUID,
    req: UpdateHomeworkRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    hw = await db_scalar_one_or_none(db, select(Homework).where(Homework.id == homework_id).with_for_update())
    if hw is None or hw.deleted_at is not None or hw.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "作业不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, hw.class_id, require_write=True)
    if req.title is not None:
        clean_title = req.title.strip()
        if not clean_title:
            raise AppError("VALIDATION_ERROR", "作业标题不能为空", status_code=422)
        hw.title = clean_title
    if req.subject is not None:
        clean_sub = req.subject.strip()
        if not clean_sub:
            raise AppError("VALIDATION_ERROR", "作业学科不能为空", status_code=422)
        hw.subject = clean_sub
    if "content" in req.model_fields_set:
        hw.content = req.content
    if "answer_ref" in req.model_fields_set:
        hw.answer_ref = req.answer_ref
    if "due_at" in req.model_fields_set:
        hw.due_at = req.due_at
    if req.status is not None:
        hw.status = req.status
    hw.version += 1
    await db.commit()
    return ok_response(
        {
            "id": str(hw.id),
            "title": hw.title,
            "subject": hw.subject,
            "content": hw.content,
            "answer_ref": hw.answer_ref,
            "has_answer_ref": bool(hw.answer_ref),
            "due_at": hw.due_at.isoformat() if hw.due_at else None,
            "status": hw.status,
        },
        "作业已更新",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/homeworks/{homework_id}")
async def delete_homework(
    homework_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    hw = await db_scalar_one_or_none(db, select(Homework).where(Homework.id == homework_id).with_for_update())
    if hw is None or hw.deleted_at is not None or hw.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "作业不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, hw.class_id, require_write=True)
    hw.deleted_at = utcnow()
    hw.version += 1
    await db.commit()
    return ok_response(
        {"deleted": True, "id": str(hw.id)},
        "作业已删除",
        getattr(request.state, "request_id", ""),
    )


@router.get("/homeworks/{homework_id}/submissions")
async def list_homework_submissions(
    homework_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    hw = await db_get(db, Homework, homework_id)
    if hw is None or hw.deleted_at is not None or hw.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "作业不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, hw.class_id, require_write=False)
    rows = (
        await db.execute(
            select(HomeworkSubmission, Student.name, Student.student_no)
            .join(Student, Student.id == HomeworkSubmission.student_id)
            .where(HomeworkSubmission.homework_id == hw.id, Student.deleted_at.is_(None))
            .order_by(Student.student_no.asc().nulls_last(), Student.name.asc())
        )
    ).all()
    return ok_response(
        {
            "homework_id": str(hw.id),
            "items": [
                {
                    "id": str(sub.id),
                    "student_id": str(sub.student_id),
                    "student_name": name,
                    "student_no": sno,
                    "status": sub.status,
                    "score": float(sub.score) if sub.score is not None else None,
                    "feedback": sub.feedback,
                    "submitted_at": sub.submitted_at.isoformat() if sub.submitted_at else None,
                }
                for sub, name, sno in rows
            ],
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.put("/homeworks/{homework_id}/submissions")
async def upsert_submissions(
    homework_id: uuid.UUID,
    req: BatchSubmissionsRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    hw = await db_scalar_one_or_none(db, select(Homework).where(Homework.id == homework_id).with_for_update())
    if hw is None or hw.deleted_at is not None or hw.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "作业不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, hw.class_id, require_write=True)

    student_ids = {item.student_id for item in req.submissions}
    valid_student_ids = {
        s.id
        for s in (
            await db.execute(
                select(Student).where(
                    Student.id.in_(student_ids),
                    Student.workspace_id == ws_ctx.workspace.id,
                    Student.class_id == hw.class_id,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalars().all()
    }
    if len(valid_student_ids) != len(student_ids):
        raise AppError("RESOURCE_NOT_FOUND", "包含不属于当前班级的学生", status_code=404)

    existing_subs = {
        s.student_id: s
        for s in (
            await db.execute(
                select(HomeworkSubmission)
                .where(
                    HomeworkSubmission.homework_id == hw.id,
                    HomeworkSubmission.student_id.in_(student_ids),
                )
                .with_for_update()
            )
        ).scalars().all()
    }

    now = utcnow()
    for item in req.submissions:
        sub = existing_subs.get(item.student_id)
        if sub is None:
            try:
                async with db.begin_nested():
                    new_sub = HomeworkSubmission(
                        workspace_id=ws_ctx.workspace.id,
                        homework_id=hw.id,
                        student_id=item.student_id,
                        status=item.status,
                        score=item.score,
                        feedback=item.feedback,
                        submitted_at=now if item.status in ("submitted", "graded") else None,
                    )
                    db.add(new_sub)
                    await db.flush()
                existing_subs[item.student_id] = new_sub
            except IntegrityError:
                sub = await db_scalar_one_or_none(
                    db,
                    select(HomeworkSubmission)
                    .where(
                        HomeworkSubmission.homework_id == hw.id,
                        HomeworkSubmission.student_id == item.student_id,
                    )
                    .with_for_update(),
                )
                if sub is None:
                    raise
                sub.status = item.status
                if "score" in item.model_fields_set:
                    sub.score = item.score
                if "feedback" in item.model_fields_set:
                    sub.feedback = item.feedback
                if item.status in ("submitted", "graded") and sub.submitted_at is None:
                    sub.submitted_at = now
                sub.version += 1
                existing_subs[item.student_id] = sub
        else:
            sub.status = item.status
            if "score" in item.model_fields_set:
                sub.score = item.score
            if "feedback" in item.model_fields_set:
                sub.feedback = item.feedback
            if item.status in ("submitted", "graded") and sub.submitted_at is None:
                sub.submitted_at = now
            sub.version += 1
    await db.commit()
    return ok_response({"updated": len(req.submissions)}, "作业完成情况已更新", getattr(request.state, "request_id", ""))


@router.get("/homeworks/{homework_id}/stats")
async def homework_stats(
    homework_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    hw = await db_get(db, Homework, homework_id)
    if hw is None or hw.deleted_at is not None or hw.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "作业不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, hw.class_id, require_write=False)

    rows = (
        await db.execute(
            select(HomeworkSubmission.status, func.count(HomeworkSubmission.id))
            .join(Student, Student.id == HomeworkSubmission.student_id)
            .where(HomeworkSubmission.homework_id == hw.id, Student.deleted_at.is_(None))
            .group_by(HomeworkSubmission.status)
        )
    ).all()
    total = sum(int(cnt or 0) for _, cnt in rows)
    completed = sum(int(cnt or 0) for st, cnt in rows if st in ("submitted", "graded"))
    rate = round((completed / total) * 100, 2) if total else 0.0
    return ok_response(
        {"total": total, "completed": completed, "pending": total - completed, "completion_rate": rate},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/homeworks/{homework_id}/remind")
async def remind_unsubmitted_homework(
    homework_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    from app.models.audit import AuditLog
    from app.models.core_business import Student
    from app.models.files_notifications import Notification

    hw = await db_scalar_one_or_none(
        db,
        select(Homework).where(Homework.id == homework_id).with_for_update(),
    )
    if hw is None or hw.deleted_at is not None or hw.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "作业不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, hw.class_id, require_write=True)

    students = (
        await db.execute(
            select(Student)
            .where(Student.class_id == hw.class_id, Student.deleted_at.is_(None))
            .order_by(Student.student_no.asc())
        )
    ).scalars().all()
    done_ids = {
        r.student_id
        for r in (
            await db.execute(
                select(HomeworkSubmission).where(
                    HomeworkSubmission.homework_id == hw.id,
                    HomeworkSubmission.status.in_(["submitted", "graded"]),
                )
            )
        ).scalars().all()
    }
    pending_students = [
        {"id": str(s.id), "student_no": s.student_no, "name": s.name}
        for s in students
        if s.id not in done_ids
    ]
    is_en = get_request_locale() == "en-US"
    if is_en:
        names_preview = ", ".join(s["name"] for s in pending_students[:8])
        if len(pending_students) > 8:
            names_preview += f" and {len(pending_students)} students in total"
        draft_notice = (
            f'Dear parents, the following students have not yet submitted the homework "{hw.title}": '
            f"{names_preview}. Please remind them to complete and submit it on time."
            if pending_students
            else f'All students have submitted the homework "{hw.title}". Thank you for your cooperation!'
        )
        notif_title = f'Homework Reminder: "{hw.title}" ({len(pending_students)} pending)'
    else:
        names_preview = "、".join(s["name"] for s in pending_students[:8])
        if len(pending_students) > 8:
            names_preview += f" 等 {len(pending_students)} 人"
        draft_notice = (
            f"各位家长好，本次作业《{hw.title}》尚未提交的学生有：{names_preview}，请督促孩子按时完成并打卡。"
            if pending_students
            else f"本次作业《{hw.title}》全班已全部提交，感谢各位家长配合！"
        )
        notif_title = f"作业提醒：《{hw.title}》({len(pending_students)} 人未交)"
    now = utcnow()
    cooldown_seconds = 300
    cooldown_cutoff = now - timedelta(seconds=cooldown_seconds)
    recent_remind = await db_scalar_one_or_none(
        db,
        select(AuditLog.created_at)
        .where(
            AuditLog.workspace_id == ws_ctx.workspace.id,
            AuditLog.action == "homework.remind",
            AuditLog.entity_type == "homework",
            AuditLog.entity_id == str(hw.id),
            AuditLog.created_at >= cooldown_cutoff,
        )
        .order_by(AuditLog.created_at.desc())
        .limit(1),
    )
    if recent_remind is not None:
        last_ts = recent_remind if recent_remind.tzinfo else recent_remind.replace(tzinfo=UTC)
        rem_sec = max(1, int(cooldown_seconds - (now - last_ts).total_seconds()))
        return ok_response(
            {
                "homework_id": str(hw.id),
                "unsubmitted_count": len(pending_students),
                "unsubmitted_students": pending_students,
                "draft_notice": draft_notice,
                "cooldown_reused": True,
                "cooldown_remaining_seconds": rem_sec,
            },
            "5 分钟内已发送过催交提醒，已复用提醒文案",
            getattr(request.state, "request_id", ""),
        )

    if pending_students:
        db.add(
            Notification(
                workspace_id=ws_ctx.workspace.id,
                user_id=ws_ctx.user.id,
                category="homework",
                title=notif_title,
                body=draft_notice,
            )
        )
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="homework.remind",
            entity_type="homework",
            entity_id=str(hw.id),
            details={"unsubmitted_count": len(pending_students)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(
        {
            "homework_id": str(hw.id),
            "unsubmitted_count": len(pending_students),
            "unsubmitted_students": pending_students,
            "draft_notice": draft_notice,
            "cooldown_reused": False,
        },
        "作业未交提醒已生成",
        getattr(request.state, "request_id", ""),
    )
