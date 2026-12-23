import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.core_business import (
    AttendanceEvent,
    AttendanceRecord,
    AttendanceSession,
    LeaveRequest,
    Student,
)
from app.models.sync import SyncChange
from app.models.workspace import ClassMember
from app.modules.file_notification.helpers import (
    add_notification,
    get_class_leave_approver_user_ids,
    notify_users,
)
from app.modules.sync.extended_ops import acquire_workspace_sync_cursor_lock

router = APIRouter(tags=["leave"])


class CreateLeaveRequest(BaseModel):
    student_id: uuid.UUID
    leave_type: Literal["sick", "personal", "official", "other"] = "sick"
    start_at: datetime
    end_at: datetime
    reason: str = Field(min_length=1, max_length=500)


class RejectLeaveRequest(BaseModel):
    reason: str = Field(default="", max_length=500)


def _serialize_leave(lv: LeaveRequest, student_name: str | None = None) -> dict:
    return {
        "id": str(lv.id),
        "class_id": str(lv.class_id),
        "student_id": str(lv.student_id),
        "student_name": student_name,
        "leave_type": lv.leave_type,
        "start_at": lv.start_at.isoformat(),
        "end_at": lv.end_at.isoformat(),
        "reason": lv.reason,
        "status": lv.status,
        "approved_at": lv.approved_at.isoformat() if lv.approved_at else None,
        "returned_at": lv.returned_at.isoformat() if lv.returned_at else None,
        "version": lv.version,
    }


async def _ensure_leave_approver(db: AsyncSession, ws_ctx: WorkspaceContext, class_id: uuid.UUID) -> None:
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    if ws_ctx.membership.role in ("owner", "admin"):
        return
    member = await db_scalar_one_or_none(db,
            select(ClassMember).where(
                ClassMember.workspace_id == ws_ctx.workspace.id,
                ClassMember.class_id == class_id,
                ClassMember.user_id == ws_ctx.user.id,
            )
        )
    if member is None or not (member.role == "homeroom_teacher" or member.can_approve_leave):
        raise AppError("PERMISSION_DENIED", "您没有该班级的请假审批权限", status_code=403)


@router.get("/classes/{class_id}/leaves")
async def list_leaves(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    stmt = (
        select(LeaveRequest, Student.name)
        .join(Student, Student.id == LeaveRequest.student_id)
        .where(
            LeaveRequest.workspace_id == ws_ctx.workspace.id,
            LeaveRequest.class_id == class_id,
            LeaveRequest.deleted_at.is_(None),
            Student.deleted_at.is_(None),
        )
        .order_by(LeaveRequest.created_at.desc())
        .limit(500)
    )
    rows = (await db.execute(stmt)).all()
    return ok_response(
        {"items": [_serialize_leave(lv, student_name) for lv, student_name in rows]},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/leaves")
async def create_leave(
    class_id: uuid.UUID,
    req: CreateLeaveRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    from datetime import UTC

    start_utc = req.start_at.astimezone(UTC) if req.start_at.tzinfo else req.start_at.replace(tzinfo=UTC)
    end_utc = req.end_at.astimezone(UTC) if req.end_at.tzinfo else req.end_at.replace(tzinfo=UTC)
    if end_utc < start_utc:
        raise AppError("VALIDATION_ERROR", "结束时间不能早于开始时间", status_code=422)
    stu = await db_get(db, Student, req.student_id)
    if stu is None or stu.deleted_at is not None or stu.class_id != class_id or stu.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在于该班级", status_code=404)

    lv = LeaveRequest(
        workspace_id=ws_ctx.workspace.id,
        class_id=class_id,
        student_id=req.student_id,
        leave_type=req.leave_type,
        start_at=start_utc,
        end_at=end_utc,
        reason=req.reason.strip(),
        status="pending",
        created_by=ws_ctx.user.id,
    )
    db.add(lv)
    approver_ids = await get_class_leave_approver_user_ids(db, ws_ctx.workspace.id, class_id)
    notify_users(
        db,
        workspace_id=ws_ctx.workspace.id,
        user_ids=approver_ids,
        exclude_user_id=ws_ctx.user.id,
        category="leave",
        title=f"新请假待审批：{stu.name}",
        body=f"{stu.name} 提交了 {lv.leave_type} 请假申请，请及时审批。",
    )
    await db.commit()
    return ok_response(_serialize_leave(lv, stu.name), "请假已登记", getattr(request.state, "request_id", ""))


@router.post("/leaves/{leave_id}/approve")
async def approve_leave(
    leave_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    # Auth & existence check BEFORE acquiring workspace sync cursor lock (BE-P0-04)
    lv_preview = await db_get(db, LeaveRequest, leave_id)
    if lv_preview is None or lv_preview.deleted_at is not None or lv_preview.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "请假记录不存在", status_code=404)
    await _ensure_leave_approver(db, ws_ctx, lv_preview.class_id)
    if lv_preview.status != "pending":
        raise AppError("INVALID_STATE_TRANSITION", "仅待审批状态的请假记录可批准", status_code=409)

    await acquire_workspace_sync_cursor_lock(db, ws_ctx.workspace.id)
    lv = await db_scalar_one_or_none(
        db,
        select(LeaveRequest).where(LeaveRequest.id == leave_id).with_for_update(),
    )
    if lv is None or lv.deleted_at is not None or lv.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "请假记录不存在", status_code=404)
    if lv.status != "pending":
        raise AppError("INVALID_STATE_TRANSITION", "仅待审批状态的请假记录可批准", status_code=409)
    now = utcnow()
    lv.status = "approved"
    lv.approved_by = ws_ctx.user.id
    lv.approved_at = now
    lv.version += 1

    stu = await db_get(db, Student, lv.student_id)
    if stu is not None and stu.deleted_at is None and stu.status == "active" and stu.class_id == lv.class_id:
        start_date = lv.start_at.astimezone(UTC).date() if lv.start_at.tzinfo else lv.start_at.date()
        end_date = lv.end_at.astimezone(UTC).date() if lv.end_at.tzinfo else lv.end_at.date()
        open_sessions = (
            await db.execute(
                select(AttendanceSession)
                .where(
                    AttendanceSession.workspace_id == ws_ctx.workspace.id,
                    AttendanceSession.class_id == lv.class_id,
                    AttendanceSession.status == "open",
                    AttendanceSession.deleted_at.is_(None),
                    AttendanceSession.session_date >= start_date,
                    AttendanceSession.session_date <= end_date,
                )
                .order_by(AttendanceSession.id.asc())
                .with_for_update()
            )
        ).scalars().all()
        if open_sessions:
            # Batch IN query + pre-allocated UUIDs + add_all to eliminate N+1 selects & loop flushes (BE-P1-03)
            open_session_ids = [s.id for s in open_sessions]
            existing_recs = {
                r.session_id: r
                for r in (
                    await db.execute(
                        select(AttendanceRecord)
                        .where(
                            AttendanceRecord.session_id.in_(open_session_ids),
                            AttendanceRecord.student_id == lv.student_id,
                        )
                        .order_by(AttendanceRecord.id.asc())
                        .with_for_update()
                    )
                ).scalars().all()
            }
            new_records: list[AttendanceRecord] = []
            pending_events: list[AttendanceEvent] = []
            pending_changes: list[SyncChange] = []
            for sess in open_sessions:
                rec = existing_recs.get(sess.id)
                if rec is None:
                    rec_id = uuid.uuid4()
                    rec = AttendanceRecord(
                        id=rec_id,
                        workspace_id=ws_ctx.workspace.id,
                        class_id=lv.class_id,
                        session_id=sess.id,
                        student_id=lv.student_id,
                        status="leave",
                        leave_request_id=lv.id,
                        marked_by=ws_ctx.user.id,
                        marked_at=now,
                        version=1,
                    )
                    new_records.append(rec)
                    prev_status = None
                else:
                    prev_status = rec.status
                    rec.deleted_at = None
                    rec.status = "leave"
                    rec.leave_request_id = lv.id
                    rec.marked_by = ws_ctx.user.id
                    rec.marked_at = now
                    rec.version += 1
                pending_events.append(
                    AttendanceEvent(
                        workspace_id=ws_ctx.workspace.id,
                        attendance_record_id=rec.id,
                        previous_status=prev_status,
                        new_status="leave",
                        reason="leave_approved",
                        source="online",
                        actor_id=ws_ctx.user.id,
                    )
                )
                pending_changes.append(
                    SyncChange(
                        workspace_id=ws_ctx.workspace.id,
                        class_id=lv.class_id,
                        entity_type="attendance_record",
                        entity_id=rec.id,
                        change_type="upsert",
                        entity_version=rec.version,
                        payload={
                            "id": str(rec.id),
                            "session_id": str(rec.session_id),
                            "student_id": str(rec.student_id),
                            "status": rec.status,
                            "leave_request_id": str(lv.id),
                            "remark": rec.remark,
                            "version": rec.version,
                        },
                        origin_device_id=ws_ctx.device.id,
                    )
                )
            if new_records:
                db.add_all(new_records)
                await db.flush()
            db.add_all(pending_events)
            db.add_all(pending_changes)

    if lv.created_by != ws_ctx.user.id:
        stu_label = stu.name if stu is not None else "学生"
        add_notification(
            db,
            workspace_id=ws_ctx.workspace.id,
            user_id=lv.created_by,
            category="leave",
            title=f"请假申请已批准：{stu_label}",
            body=f"您登记的 {stu_label} 请假申请已获审批通过。",
        )
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="leave.approve",
            entity_type="leave_request",
            entity_id=str(lv.id),
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(_serialize_leave(lv), "请假已批准", getattr(request.state, "request_id", ""))


@router.post("/leaves/{leave_id}/return")
async def return_leave(
    leave_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    lv = await db_scalar_one_or_none(
        db,
        select(LeaveRequest).where(LeaveRequest.id == leave_id).with_for_update(),
    )
    if lv is None or lv.deleted_at is not None or lv.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "请假记录不存在", status_code=404)
    await _ensure_leave_approver(db, ws_ctx, lv.class_id)
    if lv.status != "approved":
        raise AppError("INVALID_STATE_TRANSITION", "仅已批准状态的请假记录可销假", status_code=409)
    lv.status = "returned"
    lv.returned_by = ws_ctx.user.id
    lv.returned_at = utcnow()
    lv.version += 1
    await db.commit()
    return ok_response(_serialize_leave(lv), "已完成销假", getattr(request.state, "request_id", ""))


@router.post("/leaves/{leave_id}/reject")
async def reject_leave(
    leave_id: uuid.UUID,
    request: Request,
    req: RejectLeaveRequest | None = None,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    lv = await db_scalar_one_or_none(
        db,
        select(LeaveRequest).where(LeaveRequest.id == leave_id).with_for_update(),
    )
    if lv is None or lv.deleted_at is not None or lv.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "请假记录不存在", status_code=404)
    await _ensure_leave_approver(db, ws_ctx, lv.class_id)
    if lv.status != "pending":
        raise AppError("INVALID_STATE_TRANSITION", "仅待审批状态的请假记录可驳回", status_code=409)
    reject_reason = (req.reason if req else "").strip()
    lv.status = "rejected"
    if reject_reason:
        lv.reason = f"{lv.reason} [驳回: {reject_reason}]"
    lv.version += 1
    if lv.created_by != ws_ctx.user.id:
        stu_obj = await db_get(db, Student, lv.student_id)
        stu_label = stu_obj.name if stu_obj is not None else "学生"
        reason_suffix = f"（原因：{reject_reason}）" if reject_reason else ""
        add_notification(
            db,
            workspace_id=ws_ctx.workspace.id,
            user_id=lv.created_by,
            category="leave",
            title=f"请假申请已驳回：{stu_label}",
            body=f"您登记的 {stu_label} 请假申请已被驳回{reason_suffix}。",
        )
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="leave.reject",
            entity_type="leave_request",
            entity_id=str(lv.id),
            details={"reason": reject_reason} if reject_reason else None,
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(_serialize_leave(lv), "请假已驳回", getattr(request.state, "request_id", ""))
