import uuid
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.core.rate_limit import enforce_actor_rate_limit
from app.models.base import utcnow
from app.models.core_business import AttendanceEvent, AttendanceRecord, AttendanceSession, Student
from app.models.sync import SyncChange, SyncConflict, SyncOperation
from app.models.workspace import ClassMember, Classroom
from app.modules.file_notification.helpers import add_notification
from app.modules.sync.conflict_router import router as _conflict_router
from app.modules.sync.extended_ops import (
    SyncBatchCache,
    acquire_workspace_sync_cursor_lock,
    apply_point_record_op,
    apply_recitation_record_op,
    find_approved_leave_for_date,
    prefetch_sync_batch,
    rejected_op,
)

router = APIRouter(prefix="/sync", tags=["sync"])
router.include_router(_conflict_router)

SUPPORTED_PROTOCOL_VERSIONS = {"1.0"}


def _check_protocol(version: str | None) -> str:
    ver = (version or "1.0").strip()
    if ver not in SUPPORTED_PROTOCOL_VERSIONS:
        raise AppError(
            "SYNC_PROTOCOL_UNSUPPORTED",
            f"不支持的同步协议版本: {ver}，当前支持: {sorted(SUPPORTED_PROTOCOL_VERSIONS)}",
            status_code=426,
        )
    return ver


class PushOperationItem(BaseModel):
    operation_id: uuid.UUID
    class_id: uuid.UUID
    entity_type: Literal["attendance_session", "attendance_record", "point_record", "recitation_record"]
    entity_id: uuid.UUID
    operation_type: Literal["create", "update", "submit", "delete"]
    base_version: int = Field(default=0, ge=0)
    payload: dict[str, Any] = Field(default_factory=dict)


class SyncPushRequest(BaseModel):
    protocol_version: str = "1.0"
    operations: list[PushOperationItem] = Field(min_length=1, max_length=50)


@router.post("/push")
async def sync_push(
    req: SyncPushRequest,
    request: Request,
    x_sync_protocol_version: str | None = Header(default=None, alias="X-Sync-Protocol-Version"),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    _check_protocol(x_sync_protocol_version or req.protocol_version)
    await enforce_actor_rate_limit(
        request,
        scope="sync_push",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=60,
        workspace_limit=200,
        window_seconds=60,
    )
    results: list[dict[str, Any]] = []
    seen_in_batch: dict[uuid.UUID, dict[str, Any]] = {}
    now = utcnow()

    # Fail-closed class write authorization BEFORE acquiring workspace cursor lock or FOR UPDATE row locks
    class_auth_cache: dict[uuid.UUID, AppError | None] = {}
    for cid in dict.fromkeys(op.class_id for op in req.operations):
        try:
            await ensure_class_access(db, ws_ctx, cid, require_write=True)
            class_auth_cache[cid] = None
        except AppError as exc:
            class_auth_cache[cid] = exc

    authorized_ops = [op for op in req.operations if class_auth_cache.get(op.class_id) is None]
    active_batch_cache: SyncBatchCache | None = None
    if authorized_ops:
        await acquire_workspace_sync_cursor_lock(db, ws_ctx.workspace.id)
        active_batch_cache = await prefetch_sync_batch(db, ws_ctx.workspace.id, authorized_ops)

    new_conflict_types: list[str] = []
    for op in req.operations:
        # 1. Idempotency check (in-batch + persisted operation_id)
        if op.operation_id in seen_in_batch:
            snap = dict(seen_in_batch[op.operation_id])
            snap["status"] = "duplicate"
            results.append(snap)
            continue

        existing_op = (
            active_batch_cache.ops.get(op.operation_id)
            if active_batch_cache is not None and class_auth_cache.get(op.class_id) is None
            else await db_get(db, SyncOperation, op.operation_id)
        )
        if existing_op is not None:
            if existing_op.workspace_id != ws_ctx.workspace.id or existing_op.user_id != ws_ctx.user.id:
                results.append(rejected_op(op.operation_id, "IDEMPOTENCY_CONFLICT", "operation_id 归属不匹配"))
            else:
                snap: dict[str, Any] = dict(existing_op.response_snapshot)
                if existing_op.result_status == "applied":
                    snap["status"] = "duplicate"
                results.append(snap)
            continue

        # 2. Fail-closed class write authorization (pre-validated before lock & prefetch)
        auth_err = class_auth_cache.get(op.class_id)
        if auth_err is not None:
            res_item = rejected_op(op.operation_id, auth_err.code, auth_err.message)
            try:
                async with db.begin_nested():
                    db.add(
                        SyncOperation(
                            operation_id=op.operation_id,
                            device_id=ws_ctx.device.id,
                            user_id=ws_ctx.user.id,
                            workspace_id=ws_ctx.workspace.id,
                            entity_type=op.entity_type,
                            entity_id=op.entity_id,
                            operation_type=op.operation_type,
                            base_version=op.base_version,
                            result_status="rejected",
                            response_snapshot=res_item,
                        )
                    )
                    await db.flush()
            except IntegrityError:
                active_batch_cache = None
            results.append(res_item)
            continue

        # 3. Process entity operation inside savepoint to guard against concurrent duplicate operation_id
        res_item: dict[str, Any] = {}
        try:
            async with db.begin_nested():
                if op.entity_type == "attendance_session":
                    res_item = await _apply_session_op(db, ws_ctx, op, now, active_batch_cache)
                elif op.entity_type == "point_record":
                    res_item = await apply_point_record_op(db, ws_ctx, op, now, batch_cache=active_batch_cache)
                elif op.entity_type == "recitation_record":
                    res_item = await apply_recitation_record_op(db, ws_ctx, op, now, batch_cache=active_batch_cache)
                else:
                    res_item = await _apply_record_op(db, ws_ctx, op, now, batch_cache=active_batch_cache)

                db.add(
                    SyncOperation(
                        operation_id=op.operation_id,
                        device_id=ws_ctx.device.id,
                        user_id=ws_ctx.user.id,
                        workspace_id=ws_ctx.workspace.id,
                        entity_type=op.entity_type,
                        entity_id=op.entity_id,
                        operation_type=op.operation_type,
                        base_version=op.base_version,
                        result_status=res_item["status"],
                        response_snapshot=res_item,
                    )
                )
                await db.flush()
                if res_item.get("status") == "conflict":
                    ctype = str((res_item.get("conflict") or {}).get("conflict_type") or "CONFLICT")
                    new_conflict_types.append(f"{op.entity_type}:{ctype}")
        except IntegrityError:
            # Savepoint rollback expires mutated ORM objects and expunges newly flushed rows;
            # disable batch cache so all subsequent ops query DB directly with FOR UPDATE.
            active_batch_cache = None
            existing_after_race = await db_get(db, SyncOperation, op.operation_id)
            if (
                existing_after_race is not None
                and existing_after_race.workspace_id == ws_ctx.workspace.id
                and existing_after_race.user_id == ws_ctx.user.id
            ):
                res_item = dict(existing_after_race.response_snapshot)
                if existing_after_race.result_status == "applied":
                    res_item["status"] = "duplicate"
            else:
                res_item = rejected_op(op.operation_id, "INTEGRITY_ERROR", "数据约束冲突，操作已被拒绝")
        seen_in_batch[op.operation_id] = res_item
        results.append(res_item)

    if new_conflict_types:
        summary_text = "、".join(dict.fromkeys(new_conflict_types))[:200]
        add_notification(
            db,
            workspace_id=ws_ctx.workspace.id,
            user_id=ws_ctx.user.id,
            category="sync",
            title=f"离线同步产生 {len(new_conflict_types)} 条冲突",
            body=f"以下离线同步变更存在版本或锁定冲突（{summary_text}），请前往同步冲突中心人工裁决。",
        )

    await db.commit()
    return ok_response(
        {"server_time": now.isoformat(), "results": results},
        "success",
        getattr(request.state, "request_id", ""),
    )


async def _apply_session_op(
    db: AsyncSession,
    ws_ctx: WorkspaceContext,
    op: PushOperationItem,
    now,
    batch_cache: SyncBatchCache | None = None,
) -> dict[str, Any]:
    sess: Any = (
        batch_cache.sessions.get(op.entity_id)
        if batch_cache is not None
        else await db_scalar_one_or_none(
            db,
            select(AttendanceSession)
            .where(AttendanceSession.id == op.entity_id, AttendanceSession.workspace_id == ws_ctx.workspace.id)
            .with_for_update(),
        )
    )
    change_type = "upsert"
    if sess is None:
        if op.operation_type == "delete":
            return {
                "operation_id": str(op.operation_id),
                "status": "applied",
                "entity_version": 1,
                "conflict": None,
                "error": None,
            }
        try:
            sess_date = date.fromisoformat(str(op.payload.get("session_date", now.astimezone().date().isoformat())))
        except ValueError:
            return rejected_op(op.operation_id, "VALIDATION_ERROR", "无效的 session_date 日期格式")
        period = (str(op.payload.get("period_label", "离线点名")).strip() or "离线点名")[:32]
        sess = AttendanceSession(
            id=op.entity_id,
            workspace_id=ws_ctx.workspace.id,
            class_id=op.class_id,
            session_date=sess_date,
            period_label=period,
            status="submitted" if op.operation_type == "submit" else "open",
            created_by=ws_ctx.user.id,
            submitted_at=now if op.operation_type == "submit" else None,
            note=op.payload.get("note"),
            version=1,
        )
        db.add(sess)
        await db.flush()
        if batch_cache is not None:
            batch_cache.sessions[sess.id] = sess
    else:
        if sess.workspace_id != ws_ctx.workspace.id or sess.class_id != op.class_id:
            return rejected_op(op.operation_id, "CLASS_ACCESS_DENIED", "会话归属班级不匹配")
        if sess.status == "locked":
            conflict = SyncConflict(
                workspace_id=ws_ctx.workspace.id,
                class_id=op.class_id,
                operation_id=op.operation_id,
                entity_type=op.entity_type,
                entity_id=op.entity_id,
                conflict_type="SESSION_LOCKED",
                local_payload=op.payload,
                server_payload={"status": sess.status, "version": sess.version},
                server_version=sess.version,
            )
            db.add(conflict)
            await db.flush()
            return {
                "operation_id": str(op.operation_id),
                "status": "conflict",
                "entity_version": sess.version,
                "conflict": {
                    "conflict_id": str(conflict.id),
                    "conflict_type": "SESSION_LOCKED",
                    "server_version": sess.version,
                },
                "error": None,
            }
        if sess.deleted_at is not None:
            conflict = SyncConflict(
                workspace_id=ws_ctx.workspace.id,
                class_id=op.class_id,
                operation_id=op.operation_id,
                entity_type="attendance_session",
                entity_id=sess.id,
                conflict_type="ENTITY_DELETED",
                local_payload=op.payload,
                server_payload={"deleted_at": sess.deleted_at.isoformat(), "version": sess.version},
                server_version=sess.version,
            )
            db.add(conflict)
            await db.flush()
            return {
                "operation_id": str(op.operation_id),
                "status": "conflict",
                "entity_version": sess.version,
                "conflict": {
                    "conflict_id": str(conflict.id),
                    "conflict_type": "ENTITY_DELETED",
                    "server_version": sess.version,
                },
                "error": None,
            }
        if op.operation_type != "create" and op.base_version != sess.version:
            conflict = SyncConflict(
                workspace_id=ws_ctx.workspace.id,
                class_id=op.class_id,
                operation_id=op.operation_id,
                entity_type="attendance_session",
                entity_id=sess.id,
                conflict_type="VERSION_CONFLICT",
                local_payload=op.payload,
                server_payload={
                    "period_label": sess.period_label,
                    "status": sess.status,
                    "note": sess.note,
                    "version": sess.version,
                },
                server_version=sess.version,
            )
            db.add(conflict)
            await db.flush()
            return {
                "operation_id": str(op.operation_id),
                "status": "conflict",
                "entity_version": sess.version,
                "conflict": {
                    "conflict_id": str(conflict.id),
                    "conflict_type": "VERSION_CONFLICT",
                    "server_version": sess.version,
                },
                "error": None,
            }
        if op.operation_type == "create":
            return {
                "operation_id": str(op.operation_id),
                "status": "applied",
                "entity_version": sess.version,
                "conflict": None,
                "error": None,
            }
        if op.operation_type == "delete":
            sess.deleted_at = now
            change_type = "delete"
        elif op.operation_type == "submit":
            sess.status = "submitted"
            sess.submitted_at = now
        elif op.operation_type == "update":
            if "period_label" in op.payload and str(op.payload["period_label"]).strip():
                sess.period_label = str(op.payload["period_label"]).strip()[:32]
            if "note" in op.payload:
                sess.note = op.payload.get("note")
            if "session_date" in op.payload:
                try:
                    sess.session_date = date.fromisoformat(str(op.payload["session_date"]))
                except ValueError:
                    pass
        sess.version += 1

    db.add(
        SyncChange(
            workspace_id=ws_ctx.workspace.id,
            class_id=op.class_id,
            entity_type="attendance_session",
            entity_id=sess.id,
            change_type=change_type,
            entity_version=sess.version,
            payload={
                "id": str(sess.id),
                "class_id": str(sess.class_id),
                "session_date": sess.session_date.isoformat(),
                "period_label": sess.period_label,
                "status": sess.status,
                "version": sess.version,
            },
            origin_device_id=ws_ctx.device.id,
        )
    )
    return {
        "operation_id": str(op.operation_id),
        "status": "applied",
        "entity_version": sess.version,
        "conflict": None,
        "error": None,
    }


async def _apply_record_op(
    db: AsyncSession,
    ws_ctx: WorkspaceContext,
    op: PushOperationItem,
    now,
    prefetched_students: dict[uuid.UUID, Student] | None = None,
    batch_cache: SyncBatchCache | None = None,
) -> dict[str, Any]:
    try:
        session_id = uuid.UUID(str(op.payload["session_id"]))
        student_id = uuid.UUID(str(op.payload["student_id"]))
    except (KeyError, ValueError, TypeError):
        return rejected_op(op.operation_id, "VALIDATION_ERROR", "缺少合法的 session_id 或 student_id")
    new_status = str(op.payload.get("status", "present"))
    if op.operation_type != "delete" and new_status not in ("present", "absent", "late", "leave", "early_leave"):
        return rejected_op(op.operation_id, "VALIDATION_ERROR", f"非法考勤状态: {new_status}")
    remark = op.payload.get("remark")

    sess = (
        batch_cache.sessions.get(session_id)
        if batch_cache is not None
        else await db_scalar_one_or_none(
            db,
            select(AttendanceSession)
            .where(AttendanceSession.id == session_id, AttendanceSession.workspace_id == ws_ctx.workspace.id)
            .with_for_update(),
        )
    )
    if sess is None or sess.deleted_at is not None or sess.workspace_id != ws_ctx.workspace.id or sess.class_id != op.class_id:
        return rejected_op(op.operation_id, "RESOURCE_NOT_FOUND", "关联考勤会话不存在")
    if sess.status == "locked":
        conflict = SyncConflict(
            workspace_id=ws_ctx.workspace.id,
            class_id=op.class_id,
            operation_id=op.operation_id,
            entity_type="attendance_record",
            entity_id=op.entity_id,
            conflict_type="SESSION_LOCKED",
            local_payload=op.payload,
            server_payload={"session_status": "locked"},
            server_version=sess.version,
        )
        db.add(conflict)
        await db.flush()
        return {
            "operation_id": str(op.operation_id),
            "status": "conflict",
            "entity_version": sess.version,
            "conflict": {"conflict_id": str(conflict.id), "conflict_type": "SESSION_LOCKED"},
            "error": None,
        }

    students_map = batch_cache.students if batch_cache is not None else prefetched_students
    stu = (
        students_map.get(student_id)
        if students_map is not None
        else await db_get(db, Student, student_id)
    )
    if stu is None or stu.deleted_at is not None or stu.class_id != op.class_id or stu.workspace_id != ws_ctx.workspace.id:
        return rejected_op(op.operation_id, "RESOURCE_NOT_FOUND", "学生不存在于该班级")
    if op.operation_type != "delete" and stu.status != "active":
        return rejected_op(op.operation_id, "STUDENT_NOT_ACTIVE", "非在读学生不可写入考勤记录")

    rec: Any = (
        batch_cache.attendance_records.get((session_id, student_id))
        if batch_cache is not None
        else await db_scalar_one_or_none(
            db,
            select(AttendanceRecord)
            .where(
                AttendanceRecord.workspace_id == ws_ctx.workspace.id,
                AttendanceRecord.session_id == session_id,
                AttendanceRecord.student_id == student_id,
            )
            .with_for_update(),
        )
    )

    if op.operation_type == "delete":
        if rec is None or rec.deleted_at is not None:
            return {
                "operation_id": str(op.operation_id),
                "status": "applied",
                "entity_version": rec.version if rec is not None else 0,
                "conflict": None,
                "error": None,
            }
        if op.base_version != rec.version:
            conflict = SyncConflict(
                workspace_id=ws_ctx.workspace.id,
                class_id=op.class_id,
                operation_id=op.operation_id,
                entity_type="attendance_record",
                entity_id=rec.id,
                conflict_type="VERSION_CONFLICT",
                local_payload=op.payload,
                server_payload={"status": rec.status, "remark": rec.remark, "version": rec.version},
                server_version=rec.version,
            )
            db.add(conflict)
            await db.flush()
            return {
                "operation_id": str(op.operation_id),
                "status": "conflict",
                "entity_version": rec.version,
                "conflict": {
                    "conflict_id": str(conflict.id),
                    "conflict_type": "VERSION_CONFLICT",
                    "server_version": rec.version,
                },
                "error": None,
            }
        rec.deleted_at = now
        rec.version += 1
        db.add(
            SyncChange(
                workspace_id=ws_ctx.workspace.id,
                class_id=op.class_id,
                entity_type="attendance_record",
                entity_id=rec.id,
                change_type="delete",
                entity_version=rec.version,
                payload={"id": str(rec.id), "session_id": str(rec.session_id), "deleted_at": now.isoformat()},
                origin_device_id=ws_ctx.device.id,
            )
        )
        return {
            "operation_id": str(op.operation_id),
            "status": "applied",
            "entity_version": rec.version,
            "conflict": None,
            "error": None,
        }

    approved_leave = await find_approved_leave_for_date(
        db, ws_ctx.workspace.id, op.class_id, student_id, sess.session_date, batch_cache=batch_cache
    )
    effective_status = new_status
    if rec is None and approved_leave is not None and new_status == "present" and not op.payload.get("override_leave"):
        effective_status = "leave"
    linked_leave_id = approved_leave.id if (approved_leave is not None and effective_status == "leave") else None

    if rec is None:
        rec = AttendanceRecord(
            id=op.entity_id,
            workspace_id=ws_ctx.workspace.id,
            class_id=op.class_id,
            session_id=session_id,
            student_id=student_id,
            status=effective_status,
            leave_request_id=linked_leave_id,
            remark=remark,
            marked_by=ws_ctx.user.id,
            marked_at=now,
            version=1,
        )
        db.add(rec)
        await db.flush()
        if batch_cache is not None:
            batch_cache.attendance_records[(session_id, student_id)] = rec
        prev_status = None
    else:
        if rec.deleted_at is not None:
            conflict = SyncConflict(
                workspace_id=ws_ctx.workspace.id,
                class_id=op.class_id,
                operation_id=op.operation_id,
                entity_type="attendance_record",
                entity_id=rec.id,
                conflict_type="ENTITY_DELETED",
                local_payload=op.payload,
                server_payload={"deleted_at": rec.deleted_at.isoformat()},
                server_version=rec.version,
            )
            db.add(conflict)
            await db.flush()
            return {
                "operation_id": str(op.operation_id),
                "status": "conflict",
                "entity_version": rec.version,
                "conflict": {"conflict_id": str(conflict.id), "conflict_type": "ENTITY_DELETED"},
                "error": None,
            }

        # Optimistic concurrency version check: NEVER silently overwrite!
        if op.base_version != rec.version:
            server_snap = {
                "id": str(rec.id),
                "session_id": str(rec.session_id),
                "student_id": str(rec.student_id),
                "status": rec.status,
                "remark": rec.remark,
                "version": rec.version,
            }
            conflict = SyncConflict(
                workspace_id=ws_ctx.workspace.id,
                class_id=op.class_id,
                operation_id=op.operation_id,
                entity_type="attendance_record",
                entity_id=rec.id,
                conflict_type="VERSION_CONFLICT",
                local_payload=op.payload,
                server_payload=server_snap,
                server_version=rec.version,
            )
            db.add(conflict)
            await db.flush()
            return {
                "operation_id": str(op.operation_id),
                "status": "conflict",
                "entity_version": rec.version,
                "conflict": {
                    "conflict_id": str(conflict.id),
                    "conflict_type": "VERSION_CONFLICT",
                    "server_version": rec.version,
                    "server_payload": server_snap,
                },
                "error": None,
            }

        prev_status = rec.status
        rec.status = effective_status
        rec.leave_request_id = linked_leave_id
        rec.remark = remark
        rec.marked_by = ws_ctx.user.id
        rec.marked_at = now
        rec.version += 1

    db.add(
        AttendanceEvent(
            workspace_id=ws_ctx.workspace.id,
            attendance_record_id=rec.id,
            previous_status=prev_status,
            new_status=effective_status,
            reason=remark,
            source="offline_sync",
            actor_id=ws_ctx.user.id,
        )
    )
    db.add(
        SyncChange(
            workspace_id=ws_ctx.workspace.id,
            class_id=op.class_id,
            entity_type="attendance_record",
            entity_id=rec.id,
            change_type="upsert",
            entity_version=rec.version,
            payload={
                "id": str(rec.id),
                "session_id": str(rec.session_id),
                "student_id": str(rec.student_id),
                "status": rec.status,
                "leave_request_id": str(rec.leave_request_id) if rec.leave_request_id else None,
                "remark": rec.remark,
                "version": rec.version,
            },
            origin_device_id=ws_ctx.device.id,
        )
    )
    return {
        "operation_id": str(op.operation_id),
        "status": "applied",
        "entity_version": rec.version,
        "conflict": None,
        "error": None,
    }


@router.get("/pull")
async def sync_pull(
    request: Request,
    cursor: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
    x_sync_protocol_version: str | None = Header(default=None, alias="X-Sync-Protocol-Version"),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    _check_protocol(x_sync_protocol_version)
    auth_class_ids = await authorized_class_ids(db, ws_ctx)

    stmt = (
        select(SyncChange)
        .where(
            SyncChange.workspace_id == ws_ctx.workspace.id,
            SyncChange.cursor > cursor,
            (SyncChange.class_id.is_(None)) | (SyncChange.class_id.in_(auth_class_ids or [uuid.UUID(int=0)])),
        )
        .order_by(SyncChange.cursor.asc())
        .limit(limit + 1)
    )
    rows = (await db.execute(stmt)).scalars().all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = page_rows[-1].cursor if page_rows else cursor

    return ok_response(
        {
            "changes": [
                {
                    "cursor": c.cursor,
                    "class_id": str(c.class_id) if c.class_id else None,
                    "entity_type": c.entity_type,
                    "entity_id": str(c.entity_id),
                    "change_type": c.change_type,
                    "entity_version": c.entity_version,
                    "payload": c.payload,
                    "origin_device_id": str(c.origin_device_id) if c.origin_device_id else None,
                    "created_at": c.created_at.isoformat(),
                }
                for c in page_rows
            ],
            "next_cursor": next_cursor,
            "has_more": has_more,
            "server_time": utcnow().isoformat(),
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


async def authorized_class_ids(db: AsyncSession, ws_ctx: WorkspaceContext) -> list[uuid.UUID]:
    if ws_ctx.membership.role in ("owner", "admin"):
        return list(
            (
                await db.execute(
                    select(Classroom.id).where(
                        Classroom.workspace_id == ws_ctx.workspace.id,
                        Classroom.deleted_at.is_(None),
                    )
                )
            ).scalars().all()
        )
    return list(
        (
            await db.execute(
                select(ClassMember.class_id)
                .join(Classroom, Classroom.id == ClassMember.class_id)
                .where(
                    ClassMember.workspace_id == ws_ctx.workspace.id,
                    ClassMember.user_id == ws_ctx.user.id,
                    Classroom.deleted_at.is_(None),
                )
            )
        ).scalars().all()
    )


@router.get("/status")
async def sync_status(
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    auth_class_ids = await authorized_class_ids(db, ws_ctx)
    class_filter = auth_class_ids or [uuid.UUID(int=0)]
    head_cursor = (
        await db.execute(
            select(func.coalesce(func.max(SyncChange.cursor), 0)).where(
                SyncChange.workspace_id == ws_ctx.workspace.id,
                (SyncChange.class_id.is_(None)) | (SyncChange.class_id.in_(class_filter)),
            )
        )
    ).scalar_one()
    open_conflicts = (
        await db.execute(
            select(func.count(SyncConflict.id)).where(
                SyncConflict.workspace_id == ws_ctx.workspace.id,
                SyncConflict.status == "open",
                SyncConflict.class_id.in_(class_filter),
            )
        )
    ).scalar_one()
    return ok_response(
        {
            "protocol_version": "1.0",
            "head_cursor": int(head_cursor),
            "open_conflicts": int(open_conflicts),
            "device_id": str(ws_ctx.device.id),
            "device_revoked": ws_ctx.device.is_revoked,
        },
        "success",
        getattr(request.state, "request_id", ""),
    )
