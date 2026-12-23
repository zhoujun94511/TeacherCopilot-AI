"""Extended offline sync operations, workspace cursor lock, and batch prefetch cache."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none
from app.core.dependencies import WorkspaceContext
from app.core.i18n import translate_message
from app.models.core_business import (
    AttendanceRecord,
    AttendanceSession,
    LeaveRequest,
    PointRecord,
    PointRule,
    Student,
)
from app.models.extended_business import RecitationRecord, RecitationTask
from app.models.sync import SyncChange, SyncConflict, SyncOperation


@dataclass
class SyncBatchCache:
    """Prefetched entity maps for a single sync/push batch to eliminate N+1 SQL inside the workspace lock."""

    ops: dict[uuid.UUID, SyncOperation] = field(default_factory=dict)
    students: dict[uuid.UUID, Student] = field(default_factory=dict)
    sessions: dict[uuid.UUID, AttendanceSession] = field(default_factory=dict)
    attendance_records: dict[tuple[uuid.UUID, uuid.UUID], AttendanceRecord] = field(default_factory=dict)
    approved_leaves: dict[tuple[uuid.UUID, uuid.UUID], list[LeaveRequest]] = field(default_factory=dict)
    point_rules: dict[uuid.UUID, PointRule] = field(default_factory=dict)
    point_records: dict[uuid.UUID, PointRecord] = field(default_factory=dict)
    recitation_tasks: dict[uuid.UUID, RecitationTask] = field(default_factory=dict)
    recitation_records: dict[tuple[uuid.UUID, uuid.UUID], RecitationRecord] = field(default_factory=dict)
    recitation_records_by_id: dict[uuid.UUID, RecitationRecord] = field(default_factory=dict)
    leaves_loaded: bool = False


def _parse_uuid(raw: Any) -> uuid.UUID | None:
    if not raw:
        return None
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError):
        return None


async def prefetch_sync_batch(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    operations: list[Any],
) -> SyncBatchCache:
    """Batch-prefetch SyncOperations and all target entities to eliminate N+1 queries inside workspace lock."""
    cache = SyncBatchCache()
    op_ids = list({op.operation_id for op in operations})
    if op_ids:
        cache.ops = {
            row.operation_id: row
            for row in (
                await db.execute(select(SyncOperation).where(SyncOperation.operation_id.in_(op_ids)))
            ).scalars().all()
        }

    student_ids: set[uuid.UUID] = set()
    session_ids: set[uuid.UUID] = set()
    point_record_ids: set[uuid.UUID] = set()
    point_rule_ids: set[uuid.UUID] = set()
    rec_task_ids: set[uuid.UUID] = set()
    rec_record_ids: set[uuid.UUID] = set()
    att_class_ids: set[uuid.UUID] = set()
    att_student_ids: set[uuid.UUID] = set()

    for op in operations:
        payload = op.payload or {}
        sid = _parse_uuid(payload.get("student_id"))
        if sid is not None:
            student_ids.add(sid)

        if op.entity_type == "attendance_session":
            session_ids.add(op.entity_id)
        elif op.entity_type == "attendance_record":
            sess_id = _parse_uuid(payload.get("session_id"))
            if sess_id is not None:
                session_ids.add(sess_id)
            if sid is not None:
                att_student_ids.add(sid)
                att_class_ids.add(op.class_id)
        elif op.entity_type == "point_record":
            point_record_ids.add(op.entity_id)
            rule_id = _parse_uuid(payload.get("rule_id"))
            if rule_id is not None:
                point_rule_ids.add(rule_id)
        elif op.entity_type == "recitation_record":
            rec_record_ids.add(op.entity_id)
            task_id = _parse_uuid(payload.get("task_id"))
            if task_id is not None:
                rec_task_ids.add(task_id)

    if student_ids:
        cache.students = {
            s.id: s
            for s in (
                await db.execute(
                    select(Student).where(
                        Student.id.in_(student_ids),
                        Student.workspace_id == workspace_id,
                    )
                )
            ).scalars().all()
        }

    if session_ids:
        cache.sessions = {
            s.id: s
            for s in (
                await db.execute(
                    select(AttendanceSession)
                    .where(
                        AttendanceSession.id.in_(sorted(session_ids)),
                        AttendanceSession.workspace_id == workspace_id,
                    )
                    .order_by(AttendanceSession.id.asc())
                    .with_for_update()
                )
            ).scalars().all()
        }

    if session_ids and att_student_ids:
        cache.attendance_records = {
            (r.session_id, r.student_id): r
            for r in (
                await db.execute(
                    select(AttendanceRecord)
                    .where(
                        AttendanceRecord.workspace_id == workspace_id,
                        AttendanceRecord.session_id.in_(sorted(session_ids)),
                        AttendanceRecord.student_id.in_(sorted(att_student_ids)),
                    )
                    .order_by(AttendanceRecord.id.asc())
                    .with_for_update()
                )
            ).scalars().all()
        }

    if att_class_ids and att_student_ids:
        leaves = (
            await db.execute(
                select(LeaveRequest)
                .where(
                    LeaveRequest.workspace_id == workspace_id,
                    LeaveRequest.class_id.in_(att_class_ids),
                    LeaveRequest.student_id.in_(att_student_ids),
                    LeaveRequest.status == "approved",
                    LeaveRequest.deleted_at.is_(None),
                )
                .order_by(LeaveRequest.approved_at.desc(), LeaveRequest.created_at.desc())
            )
        ).scalars().all()
        for lv in leaves:
            cache.approved_leaves.setdefault((lv.class_id, lv.student_id), []).append(lv)
        cache.leaves_loaded = True

    if point_rule_ids:
        cache.point_rules = {
            r.id: r
            for r in (
                await db.execute(
                    select(PointRule).where(
                        PointRule.id.in_(point_rule_ids),
                        PointRule.workspace_id == workspace_id,
                    )
                )
            ).scalars().all()
        }

    if point_record_ids:
        cache.point_records = {
            r.id: r
            for r in (
                await db.execute(
                    select(PointRecord)
                    .where(
                        PointRecord.id.in_(sorted(point_record_ids)),
                        PointRecord.workspace_id == workspace_id,
                    )
                    .order_by(PointRecord.id.asc())
                    .with_for_update()
                )
            ).scalars().all()
        }

    if rec_task_ids:
        cache.recitation_tasks = {
            t.id: t
            for t in (
                await db.execute(
                    select(RecitationTask)
                    .where(
                        RecitationTask.id.in_(sorted(rec_task_ids)),
                        RecitationTask.workspace_id == workspace_id,
                    )
                    .order_by(RecitationTask.id.asc())
                    .with_for_update()
                )
            ).scalars().all()
        }

    if rec_record_ids or (rec_task_ids and student_ids):
        rec_rows_by_id = (
            (
                await db.execute(
                    select(RecitationRecord)
                    .where(
                        RecitationRecord.id.in_(sorted(rec_record_ids)),
                        RecitationRecord.workspace_id == workspace_id,
                    )
                    .order_by(RecitationRecord.id.asc())
                    .with_for_update()
                )
            ).scalars().all()
            if rec_record_ids
            else []
        )
        rec_rows_by_pair = (
            (
                await db.execute(
                    select(RecitationRecord)
                    .where(
                        RecitationRecord.workspace_id == workspace_id,
                        RecitationRecord.task_id.in_(sorted(rec_task_ids)),
                        RecitationRecord.student_id.in_(sorted(student_ids)),
                    )
                    .order_by(RecitationRecord.id.asc())
                    .with_for_update()
                )
            ).scalars().all()
            if rec_task_ids and student_ids
            else []
        )
        for rec in (*rec_rows_by_id, *rec_rows_by_pair):
            cache.recitation_records_by_id[rec.id] = rec
            cache.recitation_records[(rec.task_id, rec.student_id)] = rec

    return cache


async def acquire_workspace_sync_cursor_lock(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    """Serialize SyncChange cursor allocation per workspace on PostgreSQL to prevent MVCC cursor gaps."""
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return
    digest = hashlib.sha256(f"tc:sync_cursor:{workspace_id}".encode()).digest()
    lock_key = int.from_bytes(digest[:8], "big", signed=True)
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_key})


def rejected_op(op_id: uuid.UUID, code: str, message: str) -> dict[str, Any]:
    return {
        "operation_id": str(op_id),
        "status": "rejected",
        "entity_version": None,
        "conflict": None,
        "error": {"code": code, "message": translate_message(code, message)},
    }


_rejected_op = rejected_op


async def find_approved_leave_for_date(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    class_id: uuid.UUID,
    student_id: uuid.UUID,
    session_date: date,
    batch_cache: SyncBatchCache | None = None,
) -> LeaveRequest | None:
    """Return an approved LeaveRequest covering `session_date` using the exact attendance day-window bounds."""
    day_start = datetime(session_date.year, session_date.month, session_date.day, tzinfo=UTC)
    day_end = datetime(session_date.year, session_date.month, session_date.day, 23, 59, 59, tzinfo=UTC)
    if batch_cache is not None and batch_cache.leaves_loaded:
        for lv in batch_cache.approved_leaves.get((class_id, student_id), ()):
            start_dt: datetime = lv.start_at
            end_dt: datetime = lv.end_at
            s_at = start_dt if start_dt.tzinfo else start_dt.replace(tzinfo=UTC)
            e_at = end_dt if end_dt.tzinfo else end_dt.replace(tzinfo=UTC)
            if s_at <= day_end and e_at >= day_start:
                return lv
        return None
    return await db_scalar_one_or_none(
        db,
        select(LeaveRequest)
        .where(
            LeaveRequest.workspace_id == workspace_id,
            LeaveRequest.class_id == class_id,
            LeaveRequest.student_id == student_id,
            LeaveRequest.status == "approved",
            LeaveRequest.deleted_at.is_(None),
            LeaveRequest.start_at <= day_end,
            LeaveRequest.end_at >= day_start,
        )
        .order_by(LeaveRequest.approved_at.desc(), LeaveRequest.created_at.desc())
        .limit(1),
    )


async def apply_point_record_op(
    db: AsyncSession,
    ws_ctx: WorkspaceContext,
    op: Any,
    now: datetime,
    prefetched_students: dict[uuid.UUID, Student] | None = None,
    batch_cache: SyncBatchCache | None = None,
) -> dict[str, Any]:
    payload = op.payload or {}
    reason = str(payload.get("reason") or payload.get("void_reason") or "课堂表现").strip()[:300] or "课堂表现"

    if batch_cache is not None:
        existing: PointRecord | None = batch_cache.point_records.get(op.entity_id)
    else:
        existing = await db_scalar_one_or_none(
            db,
            select(PointRecord)
            .where(PointRecord.id == op.entity_id, PointRecord.workspace_id == ws_ctx.workspace.id)
            .with_for_update(),
        )

    if op.operation_type == "delete":
        if existing is None:
            return {
                "operation_id": str(op.operation_id),
                "status": "applied",
                "entity_version": 0,
                "conflict": None,
                "error": None,
            }
        if existing.workspace_id != ws_ctx.workspace.id or existing.class_id != op.class_id:
            return _rejected_op(op.operation_id, "IDEMPOTENCY_CONFLICT", "积分记录归属不匹配")
        if not existing.is_voided:
            if op.base_version != existing.version:
                conflict = SyncConflict(
                    workspace_id=ws_ctx.workspace.id,
                    class_id=op.class_id,
                    operation_id=op.operation_id,
                    entity_type="point_record",
                    entity_id=existing.id,
                    conflict_type="VERSION_CONFLICT",
                    local_payload=payload,
                    server_payload={"is_voided": existing.is_voided, "version": existing.version},
                    server_version=existing.version,
                )
                db.add(conflict)
                await db.flush()
                return {
                    "operation_id": str(op.operation_id),
                    "status": "conflict",
                    "entity_version": existing.version,
                    "conflict": {
                        "conflict_id": str(conflict.id),
                        "conflict_type": "VERSION_CONFLICT",
                        "server_version": existing.version,
                    },
                    "error": None,
                }
            existing.is_voided = True
            existing.void_reason = reason
            existing.version += 1
            db.add(
                SyncChange(
                    workspace_id=ws_ctx.workspace.id,
                    class_id=op.class_id,
                    entity_type="point_record",
                    entity_id=existing.id,
                    change_type="delete",
                    entity_version=existing.version,
                    origin_device_id=ws_ctx.device.id,
                    payload={
                        "student_id": str(existing.student_id),
                        "void_reason": reason,
                        "updated_at": now.isoformat(),
                    },
                )
            )
        return {
            "operation_id": str(op.operation_id),
            "status": "applied",
            "entity_version": existing.version,
            "conflict": None,
            "error": None,
        }

    if op.operation_type == "update":
        return _rejected_op(op.operation_id, "INVALID_OPERATION", "积分流水不可修改，请作废后重新登记")

    raw_sid = payload.get("student_id")
    try:
        student_id = uuid.UUID(str(raw_sid))
    except (ValueError, TypeError):
        return _rejected_op(op.operation_id, "VALIDATION_ERROR", "缺少有效的 student_id")

    students_map = batch_cache.students if batch_cache is not None else prefetched_students
    stu = (
        students_map.get(student_id)
        if students_map is not None
        else await db_get(db, Student, student_id)
    )
    if (
        stu is None
        or stu.deleted_at is not None
        or stu.workspace_id != ws_ctx.workspace.id
        or stu.class_id != op.class_id
    ):
        return _rejected_op(op.operation_id, "RESOURCE_NOT_FOUND", "学生不存在于该班级")

    try:
        delta = int(payload.get("delta", 1))
    except (ValueError, TypeError):
        delta = 1
    delta = max(-100, min(100, delta))
    if delta == 0:
        delta = 1

    if existing is not None:
        if existing.workspace_id != ws_ctx.workspace.id or existing.class_id != op.class_id:
            return _rejected_op(op.operation_id, "IDEMPOTENCY_CONFLICT", "积分记录归属不匹配")
        return _rejected_op(op.operation_id, "RESOURCE_CONFLICT", "该积分记录已存在，不可重复创建")

    rule_id: uuid.UUID | None = None
    raw_rule_id = payload.get("rule_id")
    if raw_rule_id:
        cand_rule_id = _parse_uuid(raw_rule_id)
        if cand_rule_id is not None:
            rule_obj = (
                batch_cache.point_rules.get(cand_rule_id)
                if batch_cache is not None
                else await db_get(db, PointRule, cand_rule_id)
            )
            if (
                rule_obj is not None
                and rule_obj.workspace_id == ws_ctx.workspace.id
                and (rule_obj.class_id is None or rule_obj.class_id == op.class_id)
            ):
                rule_id = rule_obj.id

    rec = PointRecord(
        id=op.entity_id,
        workspace_id=ws_ctx.workspace.id,
        class_id=op.class_id,
        student_id=stu.id,
        rule_id=rule_id,
        delta=delta,
        reason=reason,
        recorded_by=ws_ctx.user.id,
        version=1,
    )
    db.add(rec)
    await db.flush()
    if batch_cache is not None:
        batch_cache.point_records[rec.id] = rec
    db.add(
        SyncChange(
            workspace_id=ws_ctx.workspace.id,
            class_id=op.class_id,
            entity_type="point_record",
            entity_id=rec.id,
            change_type="upsert",
            entity_version=rec.version,
            origin_device_id=ws_ctx.device.id,
            payload={
                "student_id": str(stu.id),
                "rule_id": str(rule_id) if rule_id else None,
                "delta": delta,
                "reason": reason,
                "created_at": now.isoformat(),
            },
        )
    )
    return {
        "operation_id": str(op.operation_id),
        "status": "applied",
        "entity_version": rec.version,
        "conflict": None,
        "error": None,
    }


async def apply_recitation_record_op(
    db: AsyncSession,
    ws_ctx: WorkspaceContext,
    op: Any,
    now: datetime,
    prefetched_students: dict[uuid.UUID, Student] | None = None,
    batch_cache: SyncBatchCache | None = None,
) -> dict[str, Any]:
    payload = op.payload or {}

    if op.operation_type == "delete":
        rec: RecitationRecord | None = (
            batch_cache.recitation_records_by_id.get(op.entity_id)
            if batch_cache is not None
            else await db_scalar_one_or_none(
                db,
                select(RecitationRecord)
                .where(RecitationRecord.id == op.entity_id, RecitationRecord.workspace_id == ws_ctx.workspace.id)
                .with_for_update(),
            )
        )
        if rec is None and payload.get("task_id") and payload.get("student_id"):
            t_id = _parse_uuid(payload["task_id"])
            s_id = _parse_uuid(payload["student_id"])
            if t_id is not None and s_id is not None:
                rec = (
                    batch_cache.recitation_records.get((t_id, s_id))
                    if batch_cache is not None
                    else await db_scalar_one_or_none(
                        db,
                        select(RecitationRecord)
                        .where(
                            RecitationRecord.workspace_id == ws_ctx.workspace.id,
                            RecitationRecord.task_id == t_id,
                            RecitationRecord.student_id == s_id,
                        )
                        .with_for_update(),
                    )
                )
        if rec is None:
            return {
                "operation_id": str(op.operation_id),
                "status": "applied",
                "entity_version": 0,
                "conflict": None,
                "error": None,
            }
        parent_task = (
            batch_cache.recitation_tasks.get(rec.task_id)
            if batch_cache is not None and rec.task_id in batch_cache.recitation_tasks
            else await db_get(db, RecitationTask, rec.task_id)
        )
        if (
            rec.workspace_id != ws_ctx.workspace.id
            or parent_task is None
            or parent_task.class_id != op.class_id
        ):
            return _rejected_op(op.operation_id, "CLASS_ACCESS_DENIED", "背书记录归属不匹配")
        if op.base_version != rec.version:
            conflict = SyncConflict(
                workspace_id=ws_ctx.workspace.id,
                class_id=op.class_id,
                operation_id=op.operation_id,
                entity_type="recitation_record",
                entity_id=rec.id,
                conflict_type="VERSION_CONFLICT",
                local_payload=payload,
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
        next_ver = (rec.version or 1) + 1
        rec_id = rec.id
        task_id_val = rec.task_id
        student_id_val = rec.student_id
        await db.delete(rec)
        if batch_cache is not None:
            batch_cache.recitation_records_by_id.pop(rec_id, None)
            batch_cache.recitation_records.pop((task_id_val, student_id_val), None)
        db.add(
            SyncChange(
                workspace_id=ws_ctx.workspace.id,
                class_id=op.class_id,
                entity_type="recitation_record",
                entity_id=rec_id,
                change_type="delete",
                entity_version=next_ver,
                origin_device_id=ws_ctx.device.id,
                payload={
                    "task_id": str(task_id_val),
                    "student_id": str(student_id_val),
                    "deleted_at": now.isoformat(),
                },
            )
        )
        return {
            "operation_id": str(op.operation_id),
            "status": "applied",
            "entity_version": next_ver,
            "conflict": None,
            "error": None,
        }

    try:
        task_id = uuid.UUID(str(payload.get("task_id")))
        student_id = uuid.UUID(str(payload.get("student_id")))
    except (ValueError, TypeError):
        return _rejected_op(op.operation_id, "VALIDATION_ERROR", "缺少有效的 task_id 或 student_id")

    status = str(payload.get("status") or "pending").strip()
    if status not in ("pending", "passed", "needs_retry"):
        status = "pending"
    remark = payload.get("remark")
    remark_str = str(remark).strip()[:200] if remark is not None else None

    task = (
        batch_cache.recitation_tasks.get(task_id)
        if batch_cache is not None
        else await db_scalar_one_or_none(
            db,
            select(RecitationTask)
            .where(RecitationTask.id == task_id, RecitationTask.workspace_id == ws_ctx.workspace.id)
            .with_for_update(),
        )
    )
    if (
        task is None
        or task.deleted_at is not None
        or task.workspace_id != ws_ctx.workspace.id
        or task.class_id != op.class_id
    ):
        return _rejected_op(op.operation_id, "RESOURCE_NOT_FOUND", "背书任务不存在")

    students_map = batch_cache.students if batch_cache is not None else prefetched_students
    stu = (
        students_map.get(student_id)
        if students_map is not None
        else await db_get(db, Student, student_id)
    )
    if (
        stu is None
        or stu.deleted_at is not None
        or stu.workspace_id != ws_ctx.workspace.id
        or stu.class_id != op.class_id
    ):
        return _rejected_op(op.operation_id, "RESOURCE_NOT_FOUND", "学生不存在于该班级")

    rec = (
        batch_cache.recitation_records.get((task.id, stu.id))
        if batch_cache is not None
        else await db_scalar_one_or_none(
            db,
            select(RecitationRecord)
            .where(
                RecitationRecord.workspace_id == ws_ctx.workspace.id,
                RecitationRecord.task_id == task.id,
                RecitationRecord.student_id == stu.id,
            )
            .with_for_update(),
        )
    )
    if rec is None:
        id_in_use = (
            batch_cache.recitation_records_by_id.get(op.entity_id)
            if batch_cache is not None
            else await db_get(db, RecitationRecord, op.entity_id)
        )
        rec_kwargs: dict[str, Any] = {
            "workspace_id": ws_ctx.workspace.id,
            "task_id": task.id,
            "student_id": stu.id,
            "status": status,
            "remark": remark_str,
            "completed_at": now if status == "passed" else None,
            "version": 1,
        }
        if id_in_use is None:
            rec_kwargs["id"] = op.entity_id
        rec = RecitationRecord(**rec_kwargs)
        db.add(rec)
        await db.flush()
        if batch_cache is not None:
            batch_cache.recitation_records[(task.id, stu.id)] = rec
            rec_id: uuid.UUID = rec.id
            batch_cache.recitation_records_by_id[rec_id] = rec
    else:
        if (
            op.operation_type == "create"
            and op.base_version == 0
            and rec.status == status
            and (remark_str is None or remark_str == rec.remark)
        ):
            return {
                "operation_id": str(op.operation_id),
                "status": "applied",
                "entity_version": rec.version,
                "conflict": None,
                "error": None,
            }
        if op.base_version != rec.version:
            server_snap = {
                "id": str(rec.id),
                "task_id": str(rec.task_id),
                "student_id": str(rec.student_id),
                "status": rec.status,
                "remark": rec.remark,
                "version": rec.version,
            }
            conflict = SyncConflict(
                workspace_id=ws_ctx.workspace.id,
                class_id=op.class_id,
                operation_id=op.operation_id,
                entity_type="recitation_record",
                entity_id=rec.id,
                conflict_type="VERSION_CONFLICT",
                local_payload=payload,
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
        rec.status = status
        if remark_str is not None:
            rec.remark = remark_str
        rec.completed_at = now if status == "passed" else None
        rec.version = (rec.version or 1) + 1

    db.add(
        SyncChange(
            workspace_id=ws_ctx.workspace.id,
            class_id=op.class_id,
            entity_type="recitation_record",
            entity_id=rec.id,
            change_type="upsert",
            entity_version=rec.version,
            origin_device_id=ws_ctx.device.id,
            payload={
                "task_id": str(task.id),
                "student_id": str(stu.id),
                "status": status,
                "version": rec.version,
                "updated_at": now.isoformat(),
            },
        )
    )
    return {
        "operation_id": str(op.operation_id),
        "status": "applied",
        "entity_version": rec.version,
        "conflict": None,
        "error": None,
    }
