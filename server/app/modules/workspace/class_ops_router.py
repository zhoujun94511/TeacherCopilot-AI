import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.models.audit import AuditLog
from app.models.auth import User
from app.models.core_business import ClassSchedule
from app.models.workspace import ClassMember, Classroom, WorkspaceMember

router = APIRouter(tags=["workspaces"])

class SeatSlot(BaseModel):
    row: int = Field(ge=0, le=20)
    col: int = Field(ge=0, le=10)
    student_id: str | None = None
    student_name: str | None = None


class SaveSeatsRequest(BaseModel):
    seat_columns: int = Field(default=6, ge=3, le=10)
    seats: list[SeatSlot] = Field(default_factory=list, max_length=250)


class ScheduleSlot(BaseModel):
    week_day: int = Field(ge=1, le=7)
    period: int = Field(ge=1, le=12)
    subject: str = Field(min_length=1, max_length=64)
    teacher_name: str | None = Field(default=None, max_length=64)
    room: str | None = Field(default=None, max_length=64)


class SaveSchedulesRequest(BaseModel):
    items: list[ScheduleSlot] = Field(default_factory=list, max_length=100)


@router.get("/classes/{class_id}/seats")
async def get_class_seats(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    cls = await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    return ok_response(
        {"class_id": str(cls.id), "seat_columns": cls.seat_columns, "seats": cls.seat_layout or []},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.put("/classes/{class_id}/seats")
async def save_class_seats(
    class_id: uuid.UUID,
    req: SaveSeatsRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    # Lock Classroom row FOR UPDATE to prevent lost updates on concurrent seat edits (BE-P1-04)
    cls = await db_scalar_one_or_none(
        db,
        select(Classroom)
        .where(
            Classroom.id == class_id,
            Classroom.workspace_id == ws_ctx.workspace.id,
            Classroom.deleted_at.is_(None),
        )
        .with_for_update(),
    )
    if cls is None:
        raise AppError("RESOURCE_NOT_FOUND", "班级不存在", status_code=404)
    cls.seat_columns = req.seat_columns
    cls.seat_layout = [s.model_dump() for s in req.seats]
    cls.version += 1
    await db.commit()
    return ok_response(
        {"class_id": str(cls.id), "seat_columns": cls.seat_columns, "seats": cls.seat_layout},
        "座位表已保存",
        getattr(request.state, "request_id", ""),
    )


@router.get("/classes/{class_id}/schedules")
async def get_class_schedules(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    rows = (
        await db.execute(
            select(ClassSchedule)
            .where(
                ClassSchedule.workspace_id == ws_ctx.workspace.id,
                ClassSchedule.class_id == class_id,
                ClassSchedule.deleted_at.is_(None),
            )
            .order_by(ClassSchedule.week_day.asc(), ClassSchedule.period.asc())
        )
    ).scalars().all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(r.id),
                    "week_day": r.week_day,
                    "period": r.period,
                    "subject": r.subject,
                    "teacher_name": r.teacher_name,
                    "room": r.room,
                }
                for r in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.put("/classes/{class_id}/schedules")
async def save_class_schedules(
    class_id: uuid.UUID,
    req: SaveSchedulesRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    # Lock parent Classroom row FOR UPDATE to serialize concurrent schedule overwrites (BE-15)
    locked_cls = await db_scalar_one_or_none(
        db,
        select(Classroom)
        .where(
            Classroom.id == class_id,
            Classroom.workspace_id == ws_ctx.workspace.id,
            Classroom.deleted_at.is_(None),
        )
        .with_for_update(),
    )
    if locked_cls is None:
        raise AppError("RESOURCE_NOT_FOUND", "班级不存在", status_code=404)
    seen_slots: set[tuple[int, int]] = set()
    for slot in req.items:
        key = (slot.week_day, slot.period)
        if key in seen_slots:
            raise AppError("VALIDATION_ERROR", f"星期{slot.week_day}第{slot.period}节存在重复排课", status_code=422)
        seen_slots.add(key)
    await db.execute(
        delete(ClassSchedule).where(
            ClassSchedule.workspace_id == ws_ctx.workspace.id,
            ClassSchedule.class_id == class_id,
        )
    )
    for slot in req.items:
        db.add(
            ClassSchedule(
                workspace_id=ws_ctx.workspace.id,
                class_id=class_id,
                week_day=slot.week_day,
                period=slot.period,
                subject=slot.subject.strip(),
                teacher_name=slot.teacher_name,
                room=slot.room,
            )
        )
    await db.commit()
    return ok_response({"saved": len(req.items)}, "课程表已保存", getattr(request.state, "request_id", ""))


class AssignClassMemberRequest(BaseModel):
    user_id: uuid.UUID
    role: Literal["homeroom_teacher", "subject_teacher", "viewer"] = "subject_teacher"
    can_approve_leave: bool = False


@router.get("/classes/{class_id}/members")
async def list_class_members(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    rows = (
        await db.execute(
            select(ClassMember, User)
            .join(User, User.id == ClassMember.user_id)
            .where(
                ClassMember.workspace_id == ws_ctx.workspace.id,
                ClassMember.class_id == class_id,
            )
            .order_by(ClassMember.created_at.asc())
        )
    ).all()
    items = [
        {
            "id": str(cm.id),
            "class_id": str(cm.class_id),
            "user_id": str(cm.user_id),
            "username": u.username,
            "display_name": u.display_name,
            "email": u.email,
            "role": cm.role,
            "can_approve_leave": cm.can_approve_leave,
            "created_at": cm.created_at.isoformat(),
        }
        for cm, u in rows
    ]
    return ok_response({"items": items}, "success", getattr(request.state, "request_id", ""))


@router.post("/classes/{class_id}/members")
async def assign_class_member(
    class_id: uuid.UUID,
    req: AssignClassMemberRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可分配班级成员权限", status_code=403)
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    ws_member = await db_scalar_one_or_none(
        db,
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == ws_ctx.workspace.id,
            WorkspaceMember.user_id == req.user_id,
            WorkspaceMember.status == "active",
        ),
    )
    if ws_member is None:
        raise AppError("RESOURCE_NOT_FOUND", "该用户不是当前工作空间成员", status_code=404)

    existing = await db_scalar_one_or_none(
        db,
        select(ClassMember)
        .where(
            ClassMember.workspace_id == ws_ctx.workspace.id,
            ClassMember.class_id == class_id,
            ClassMember.user_id == req.user_id,
        )
        .with_for_update(),
    )
    can_approve = req.can_approve_leave or (req.role == "homeroom_teacher")
    member: ClassMember | None = None
    if existing is not None:
        existing.role = req.role
        existing.can_approve_leave = can_approve
        member = existing
    else:
        try:
            async with db.begin_nested():
                member = ClassMember(
                    workspace_id=ws_ctx.workspace.id,
                    class_id=class_id,
                    user_id=req.user_id,
                    role=req.role,
                    can_approve_leave=can_approve,
                )
                db.add(member)
                await db.flush()
        except IntegrityError:
            existing = await db_scalar_one_or_none(
                db,
                select(ClassMember)
                .where(
                    ClassMember.workspace_id == ws_ctx.workspace.id,
                    ClassMember.class_id == class_id,
                    ClassMember.user_id == req.user_id,
                )
                .with_for_update(),
            )
            if existing is None:
                raise
            existing.role = req.role
            existing.can_approve_leave = can_approve
            member = existing

    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="class.member_assign",
            entity_type="class_member",
            entity_id=str(member.id),
            details={"class_id": str(class_id), "user_id": str(req.user_id), "role": member.role},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(
        {
            "id": str(member.id),
            "class_id": str(member.class_id),
            "user_id": str(member.user_id),
            "role": member.role,
            "can_approve_leave": member.can_approve_leave,
        },
        "班级成员授权已保存",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/classes/{class_id}/members/{member_id}")
async def remove_class_member(
    class_id: uuid.UUID,
    member_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可移除班级成员权限", status_code=403)
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    member = await db_get(db, ClassMember, member_id)
    if member is None or member.workspace_id != ws_ctx.workspace.id or member.class_id != class_id:
        raise AppError("RESOURCE_NOT_FOUND", "班级成员授权记录不存在", status_code=404)
    await db.delete(member)
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="class.member_remove",
            entity_type="class_member",
            entity_id=str(member_id),
            details={"class_id": str(class_id), "user_id": str(member.user_id)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response({"removed": True, "id": str(member_id)}, "班级成员授权已移除", getattr(request.state, "request_id", ""))


@router.get("/audit-logs")
async def list_audit_logs(
    request: Request,
    action: str | None = None,
    entity_type: str | None = None,
    page: int = 1,
    page_size: int = 30,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可查看操作审计日志", status_code=403)
    safe_page = max(1, page)
    safe_size = max(1, min(100, page_size))

    stmt = (
        select(AuditLog, User.display_name, User.username)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.workspace_id == ws_ctx.workspace.id)
    )
    count_stmt = select(func.count(AuditLog.id)).where(AuditLog.workspace_id == ws_ctx.workspace.id)
    if action:
        stmt = stmt.where(AuditLog.action == action.strip())
        count_stmt = count_stmt.where(AuditLog.action == action.strip())
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type.strip())
        count_stmt = count_stmt.where(AuditLog.entity_type == entity_type.strip())

    total = int((await db.execute(count_stmt)).scalar_one())
    rows = (
        await db.execute(
            stmt.order_by(AuditLog.created_at.desc())
            .offset((safe_page - 1) * safe_size)
            .limit(safe_size)
        )
    ).all()
    items = [
        {
            "id": str(log.id),
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "actor_id": str(log.actor_id) if log.actor_id else None,
            "actor_name": actor_name or actor_username or "system",
            "details": log.details,
            "request_id": log.request_id,
            "created_at": log.created_at.isoformat(),
        }
        for log, actor_name, actor_username in rows
    ]
    return ok_response(
        {"items": items, "total": total, "page": safe_page, "page_size": safe_size},
        "success",
        getattr(request.state, "request_id", ""),
    )
