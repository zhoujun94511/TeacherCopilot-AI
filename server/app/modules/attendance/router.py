import asyncio
import uuid
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.core.rate_limit import enforce_actor_rate_limit
from app.core.spreadsheet import (
    CSV_MEDIA_TYPE,
    XLSX_MEDIA_TYPE,
    build_content_disposition,
    build_csv_bytes,
    build_xlsx_bytes,
    is_english_request,
)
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
from app.modules.sync.extended_ops import acquire_workspace_sync_cursor_lock

router = APIRouter(tags=["attendance"])

AttendanceStatus = Literal["present", "absent", "late", "leave", "early_leave"]


class CreateSessionRequest(BaseModel):
    session_date: date
    period_label: str = Field(min_length=1, max_length=32)
    note: str | None = None


class RecordUpsertItem(BaseModel):
    student_id: uuid.UUID
    status: AttendanceStatus
    remark: str | None = None


class BatchUpsertRecordsRequest(BaseModel):
    records: list[RecordUpsertItem] = Field(min_length=1, max_length=500)


def _serialize_session(s: AttendanceSession) -> dict:
    return {
        "id": str(s.id),
        "class_id": str(s.class_id),
        "session_date": s.session_date.isoformat(),
        "period_label": s.period_label,
        "status": s.status,
        "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
        "note": s.note,
        "version": s.version,
    }


@router.get("/classes/{class_id}/attendance/sessions")
async def list_sessions(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    stmt = (
        select(AttendanceSession)
        .where(
            AttendanceSession.workspace_id == ws_ctx.workspace.id,
            AttendanceSession.class_id == class_id,
            AttendanceSession.deleted_at.is_(None),
        )
        .order_by(AttendanceSession.session_date.desc(), AttendanceSession.created_at.desc())
        .limit(500)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return ok_response(
        {"items": [_serialize_session(r) for r in rows]},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/attendance/sessions")
async def create_session(
    class_id: uuid.UUID,
    req: CreateSessionRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    await acquire_workspace_sync_cursor_lock(db, ws_ctx.workspace.id)
    session = AttendanceSession(
        workspace_id=ws_ctx.workspace.id,
        class_id=class_id,
        session_date=req.session_date,
        period_label=req.period_label.strip(),
        status="open",
        created_by=ws_ctx.user.id,
        note=req.note,
    )
    db.add(session)
    await db.flush()

    # Pre-populate active students; students with approved leave covering session_date default to 'leave'
    students = (await db.execute(select(Student).where(
                Student.workspace_id == ws_ctx.workspace.id,
                Student.class_id == class_id,
                Student.deleted_at.is_(None),
                Student.status == "active",
            )
        )
    ).scalars().all()

    day_start = datetime(req.session_date.year, req.session_date.month, req.session_date.day, tzinfo=UTC)
    day_end = datetime(
        req.session_date.year, req.session_date.month, req.session_date.day, 23, 59, 59, tzinfo=UTC
    )
    approved_leaves = (
        await db.execute(
            select(LeaveRequest).where(
                LeaveRequest.workspace_id == ws_ctx.workspace.id,
                LeaveRequest.class_id == class_id,
                LeaveRequest.status == "approved",
                LeaveRequest.deleted_at.is_(None),
                LeaveRequest.start_at <= day_end,
                LeaveRequest.end_at >= day_start,
            )
        )
    ).scalars().all()
    leave_by_student = {lv.student_id: lv.id for lv in approved_leaves}

    now = utcnow()
    db.add(
        SyncChange(
            workspace_id=ws_ctx.workspace.id,
            class_id=class_id,
            entity_type="attendance_session",
            entity_id=session.id,
            change_type="upsert",
            entity_version=session.version,
            payload={
                "id": str(session.id),
                "class_id": str(session.class_id),
                "session_date": session.session_date.isoformat(),
                "period_label": session.period_label,
                "status": session.status,
                "version": session.version,
            },
            origin_device_id=ws_ctx.device.id,
        )
    )
    pending_events: list[AttendanceEvent] = []
    for stu in students:
        lv_id = leave_by_student.get(stu.id)
        init_status = "leave" if lv_id else "present"
        rec_id = uuid.uuid4()
        rec = AttendanceRecord(
            id=rec_id,
            workspace_id=ws_ctx.workspace.id,
            class_id=class_id,
            session_id=session.id,
            student_id=stu.id,
            status=init_status,
            leave_request_id=lv_id,
            marked_by=ws_ctx.user.id,
            marked_at=now,
            version=1,
        )
        db.add(rec)
        pending_events.append(
            AttendanceEvent(
                workspace_id=ws_ctx.workspace.id,
                attendance_record_id=rec_id,
                previous_status=None,
                new_status=init_status,
                reason="session_init",
                source="online",
                actor_id=ws_ctx.user.id,
            )
        )
        db.add(
            SyncChange(
                workspace_id=ws_ctx.workspace.id,
                class_id=class_id,
                entity_type="attendance_record",
                entity_id=rec.id,
                change_type="upsert",
                entity_version=rec.version,
                payload={
                    "id": str(rec.id),
                    "session_id": str(rec.session_id),
                    "student_id": str(rec.student_id),
                    "status": rec.status,
                    "remark": rec.remark,
                    "version": rec.version,
                },
                origin_device_id=ws_ctx.device.id,
            )
        )

    await db.flush()
    db.add_all(pending_events)
    await db.commit()
    return ok_response(_serialize_session(session), "考勤会话已创建", getattr(request.state, "request_id", ""))


@router.get("/attendance/sessions/{session_id}/records")
async def list_session_records(
    session_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    session = await db_get(db, AttendanceSession, session_id)
    if session is None or session.deleted_at is not None or session.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考勤会话不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, session.class_id, require_write=False)

    stmt = (
        select(AttendanceRecord, Student.name, Student.student_no)
        .join(Student, Student.id == AttendanceRecord.student_id)
        .where(
            AttendanceRecord.session_id == session.id,
            AttendanceRecord.deleted_at.is_(None),
            Student.deleted_at.is_(None),
        )
        .order_by(Student.student_no.asc().nulls_last(), Student.name.asc())
    )
    rows = (await db.execute(stmt)).all()
    items = [
        {
            "id": str(rec.id),
            "student_id": str(rec.student_id),
            "student_name": name,
            "student_no": sno,
            "status": rec.status,
            "leave_request_id": str(rec.leave_request_id) if rec.leave_request_id else None,
            "remark": rec.remark,
            "version": rec.version,
        }
        for rec, name, sno in rows
    ]
    return ok_response(
        {"session": _serialize_session(session), "items": items},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.put("/attendance/sessions/{session_id}/records")
async def batch_upsert_records(
    session_id: uuid.UUID,
    req: BatchUpsertRecordsRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    # Auth & basic validation BEFORE acquiring workspace sync cursor lock (BE-P0-04)
    session_preview = await db_get(db, AttendanceSession, session_id)
    if session_preview is None or session_preview.deleted_at is not None or session_preview.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考勤会话不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, session_preview.class_id, require_write=True)
    if session_preview.status == "locked":
        raise AppError("SESSION_LOCKED", "考勤会话已锁定，不可重新提交", status_code=409)

    student_ids = {item.student_id for item in req.records}
    valid_students = {
        s.id: s
        for s in (
            await db.execute(
                select(Student).where(
                    Student.id.in_(student_ids),
                    Student.class_id == session_preview.class_id,
                    Student.workspace_id == ws_ctx.workspace.id,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalars().all()
    }
    if len(valid_students) != len(student_ids):
        raise AppError("VALIDATION_ERROR", "存在不属于本班级的学生 ID", status_code=422)

    await acquire_workspace_sync_cursor_lock(db, ws_ctx.workspace.id)
    session = await db_scalar_one_or_none(
        db,
        select(AttendanceSession).where(AttendanceSession.id == session_id).with_for_update(),
    )
    if session is None or session.deleted_at is not None or session.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考勤会话不存在", status_code=404)
    if session.status == "locked":
        raise AppError("SESSION_LOCKED", "考勤会话已锁定，不可重新提交", status_code=409)

    existing_records = {
        r.student_id: r
        for r in (
            await db.execute(
                select(AttendanceRecord)
                .where(
                    AttendanceRecord.session_id == session.id,
                    AttendanceRecord.student_id.in_(student_ids),
                )
                .with_for_update()
            )
        ).scalars().all()
    }

    updated = 0
    now = utcnow()
    pending_events: list[AttendanceEvent] = []
    for item in req.records:
        rec = existing_records.get(item.student_id)
        if rec is None:
            rec = AttendanceRecord(
                id=uuid.uuid4(),
                workspace_id=ws_ctx.workspace.id,
                class_id=session.class_id,
                session_id=session.id,
                student_id=item.student_id,
                status=item.status,
                remark=item.remark,
                marked_by=ws_ctx.user.id,
                marked_at=now,
                version=1,
            )
            db.add(rec)
            existing_records[item.student_id] = rec
            prev = None
        else:
            prev = rec.status
            rec.deleted_at = None
            rec.status = item.status
            rec.remark = item.remark
            rec.marked_by = ws_ctx.user.id
            rec.marked_at = now
            rec.version += 1

        if prev != item.status or item.remark is not None:
            pending_events.append(
                AttendanceEvent(
                    workspace_id=ws_ctx.workspace.id,
                    attendance_record_id=rec.id,
                    previous_status=prev,
                    new_status=item.status,
                    reason=item.remark,
                    source="online",
                    actor_id=ws_ctx.user.id,
                )
            )
        db.add(
            SyncChange(
                workspace_id=ws_ctx.workspace.id,
                class_id=session.class_id,
                entity_type="attendance_record",
                entity_id=rec.id,
                change_type="upsert",
                entity_version=rec.version,
                payload={
                    "id": str(rec.id),
                    "session_id": str(rec.session_id),
                    "student_id": str(rec.student_id),
                    "status": rec.status,
                    "remark": rec.remark,
                    "version": rec.version,
                },
                origin_device_id=ws_ctx.device.id,
            )
        )
        updated += 1

    await db.flush()
    db.add_all(pending_events)
    await db.commit()
    return ok_response({"updated": updated}, "考勤记录已保存", getattr(request.state, "request_id", ""))


@router.post("/attendance/sessions/{session_id}/submit")
async def submit_session(
    session_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    # Auth BEFORE acquiring workspace sync cursor lock (BE-P0-04)
    session_preview = await db_get(db, AttendanceSession, session_id)
    if session_preview is None or session_preview.deleted_at is not None or session_preview.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考勤会话不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, session_preview.class_id, require_write=True)
    if session_preview.status == "locked":
        raise AppError("SESSION_LOCKED", "考勤会话已锁定，不可重新提交", status_code=409)

    await acquire_workspace_sync_cursor_lock(db, ws_ctx.workspace.id)
    session = await db_scalar_one_or_none(
        db,
        select(AttendanceSession).where(AttendanceSession.id == session_id).with_for_update(),
    )
    if session is None or session.deleted_at is not None or session.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考勤会话不存在", status_code=404)
    if session.status == "locked":
        raise AppError("SESSION_LOCKED", "考勤会话已锁定，不可重新提交", status_code=409)

    session.status = "submitted"
    session.submitted_at = utcnow()
    session.version += 1
    db.add(
        SyncChange(
            workspace_id=ws_ctx.workspace.id,
            class_id=session.class_id,
            entity_type="attendance_session",
            entity_id=session.id,
            change_type="upsert",
            entity_version=session.version,
            payload={
                "id": str(session.id),
                "class_id": str(session.class_id),
                "session_date": session.session_date.isoformat(),
                "period_label": session.period_label,
                "status": session.status,
                "version": session.version,
            },
            origin_device_id=ws_ctx.device.id,
        )
    )
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="attendance.submit",
            entity_type="attendance_session",
            entity_id=str(session.id),
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(_serialize_session(session), "考勤已提交", getattr(request.state, "request_id", ""))


@router.get("/attendance/records/{record_id}/events")
async def list_record_events(
    record_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    rec = await db_get(db, AttendanceRecord, record_id)
    if rec is None or rec.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考勤记录不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, rec.class_id, require_write=False)

    events = (
        await db.execute(
            select(AttendanceEvent)
            .where(AttendanceEvent.attendance_record_id == rec.id)
            .order_by(AttendanceEvent.created_at.asc())
        .limit(500)
        )
    ).scalars().all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(e.id),
                    "previous_status": e.previous_status,
                    "new_status": e.new_status,
                    "reason": e.reason,
                    "source": e.source,
                    "created_at": e.created_at.isoformat(),
                }
                for e in events
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.get("/classes/{class_id}/attendance/export")
async def export_class_attendance(
    class_id: uuid.UUID,
    request: Request,
    export_format: str = Query(default="xlsx", alias="format", pattern="^(csv|xlsx)$"),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await enforce_actor_rate_limit(
        request,
        scope="data_export",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=20,
        workspace_limit=60,
        window_seconds=60,
    )
    classroom = await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    stmt = (
        select(AttendanceRecord, AttendanceSession.session_date, AttendanceSession.period_label, Student.student_no, Student.name)
        .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
        .join(Student, Student.id == AttendanceRecord.student_id)
        .where(
            AttendanceRecord.workspace_id == ws_ctx.workspace.id,
            AttendanceRecord.class_id == class_id,
            AttendanceRecord.deleted_at.is_(None),
            AttendanceSession.deleted_at.is_(None),
            Student.deleted_at.is_(None),
        )
        .order_by(AttendanceSession.session_date.desc(), Student.student_no.asc().nulls_last(), Student.name.asc())
        .limit(10000)
    )
    rows = (await db.execute(stmt)).all()
    en = is_english_request(request)
    status_zh = {"present": "出勤", "absent": "缺勤", "late": "迟到", "leave": "请假", "early_leave": "早退"}
    headers = (
        ["date", "period", "student_no", "name", "status", "note"]
        if en
        else ["日期", "节次", "学号", "姓名", "状态", "备注"]
    )
    data_rows = [
        [
            s_date.isoformat(),
            period_label or "",
            sno or "",
            sname,
            rec.status if en else status_zh.get(rec.status, rec.status),
            rec.remark or "",
        ]
        for rec, s_date, period_label, sno, sname in rows
    ]
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="attendance.export",
            entity_type="class",
            entity_id=str(class_id),
            details={"format": export_format, "count": len(data_rows)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    file_label = f"{classroom.name}-{'Attendance' if en else '考勤记录'}.{export_format}"
    disposition = build_content_disposition("attachment", file_label, fallback=f"attendance.{export_format}")
    if export_format == "xlsx":
        xlsx_bytes = await asyncio.to_thread(build_xlsx_bytes, "Attendance" if en else "考勤记录", headers, data_rows)
        return Response(content=xlsx_bytes, media_type=XLSX_MEDIA_TYPE, headers={"Content-Disposition": disposition})
    csv_bytes = await asyncio.to_thread(build_csv_bytes, headers, data_rows)
    return Response(
        content=csv_bytes,
        media_type=CSV_MEDIA_TYPE,
        headers={"Content-Disposition": disposition},
    )
