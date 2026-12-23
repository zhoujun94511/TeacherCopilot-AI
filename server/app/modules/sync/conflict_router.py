import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.core_business import AttendanceEvent, AttendanceRecord, AttendanceSession, PointRecord
from app.models.extended_business import RecitationRecord, RecitationTask
from app.models.sync import SyncChange, SyncConflict, SyncOperation
from app.modules.sync.extended_ops import acquire_workspace_sync_cursor_lock

router = APIRouter()


class ResolveConflictRequest(BaseModel):
    conflict_id: uuid.UUID
    strategy: Literal["keep_server", "apply_client_as_new_revision", "manual_merge"]
    merged_payload: dict[str, Any] | None = None
    note: str | None = None

@router.get("/conflicts")
async def list_sync_conflicts(
    request: Request,
    status: str = Query(default="open", pattern=r"^(open|resolved|all)$"),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    from app.modules.sync.router import authorized_class_ids

    auth_class_ids = await authorized_class_ids(db, ws_ctx)
    stmt = select(SyncConflict).where(
        SyncConflict.workspace_id == ws_ctx.workspace.id,
        SyncConflict.class_id.in_(auth_class_ids or [uuid.UUID(int=0)]),
    )
    if status != "all":
        stmt = stmt.where(SyncConflict.status.in_([status]))
    stmt = stmt.order_by(SyncConflict.created_at.desc()).limit(100)
    rows = (await db.execute(stmt)).scalars().all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(c.id),
                    "class_id": str(c.class_id),
                    "entity_type": c.entity_type,
                    "entity_id": str(c.entity_id),
                    "conflict_type": c.conflict_type,
                    "local_payload": c.local_payload,
                    "server_payload": c.server_payload,
                    "server_version": c.server_version,
                    "status": c.status,
                    "resolution_strategy": c.resolution_strategy,
                    "created_at": c.created_at.isoformat(),
                }
                for c in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/resolve-conflict")
async def resolve_conflict(
    req: ResolveConflictRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    # 1. Fail-closed existence & class write check BEFORE acquiring workspace advisory lock (BE-P0-03/04)
    conflict_preview = await db_get(db, SyncConflict, req.conflict_id)
    if conflict_preview is None or conflict_preview.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "冲突记录不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, conflict_preview.class_id, require_write=True)
    if conflict_preview.status == "resolved":
        return ok_response(
            {"conflict_id": str(conflict_preview.id), "status": "resolved"},
            "冲突已处理",
            getattr(request.state, "request_id", ""),
        )

    # 2. Enforce global lock order: Workspace cursor lock -> SyncConflict -> Parent -> Child (BE-P0-03)
    if req.strategy in ("apply_client_as_new_revision", "manual_merge"):
        await acquire_workspace_sync_cursor_lock(db, ws_ctx.workspace.id)

    conflict = await db_scalar_one_or_none(
        db,
        select(SyncConflict).where(SyncConflict.id == req.conflict_id).with_for_update(),
    )
    if conflict is None or conflict.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "冲突记录不存在", status_code=404)
    if conflict.status == "resolved":
        return ok_response(
            {"conflict_id": str(conflict.id), "status": "resolved"},
            "冲突已处理",
            getattr(request.state, "request_id", ""),
        )

    now = utcnow()
    new_version = conflict.server_version
    orig_op = await db_get(db, SyncOperation, conflict.operation_id)
    orig_op_type = (
        orig_op.operation_type
        if orig_op is not None and orig_op.workspace_id == ws_ctx.workspace.id
        else str((conflict.local_payload or {}).get("operation_type") or "")
    )
    is_delete_op = req.strategy == "apply_client_as_new_revision" and orig_op_type == "delete"

    if conflict.entity_type == "attendance_record" and req.strategy in (
        "apply_client_as_new_revision",
        "manual_merge",
    ):
        rec_session_id = await db_scalar_one_or_none(
            db,
            select(AttendanceRecord.session_id).where(
                AttendanceRecord.id == conflict.entity_id,
                AttendanceRecord.workspace_id == ws_ctx.workspace.id,
            ),
        )
        if rec_session_id is None:
            raise AppError("RESOURCE_NOT_FOUND", "目标考勤记录不存在", status_code=404)
        # Lock parent AttendanceSession FOR UPDATE BEFORE child AttendanceRecord (BE-P0-03)
        parent_sess = await db_scalar_one_or_none(
            db,
            select(AttendanceSession)
            .where(AttendanceSession.id == rec_session_id, AttendanceSession.workspace_id == ws_ctx.workspace.id)
            .with_for_update(),
        )
        if parent_sess is None or parent_sess.deleted_at is not None:
            raise AppError("RESOURCE_NOT_FOUND", "关联考勤会话不存在或已删除", status_code=404)
        if parent_sess.status == "locked":
            raise AppError("SESSION_LOCKED", "考勤会话已锁定，无法覆盖记录", status_code=409)
        rec = await db_scalar_one_or_none(
            db,
            select(AttendanceRecord)
            .where(AttendanceRecord.id == conflict.entity_id, AttendanceRecord.workspace_id == ws_ctx.workspace.id)
            .with_for_update(),
        )
        if rec is None:
            raise AppError("RESOURCE_NOT_FOUND", "目标考勤记录不存在", status_code=404)
        if is_delete_op:
            rec.deleted_at = now
            rec.version += 1
            new_version = rec.version
            db.add(
                SyncChange(
                    workspace_id=ws_ctx.workspace.id,
                    class_id=rec.class_id,
                    entity_type="attendance_record",
                    entity_id=rec.id,
                    change_type="delete",
                    entity_version=rec.version,
                    payload={"id": str(rec.id), "session_id": str(rec.session_id), "deleted_at": now.isoformat()},
                    origin_device_id=ws_ctx.device.id,
                )
            )
        else:
            chosen = req.merged_payload if req.strategy == "manual_merge" and req.merged_payload else conflict.local_payload
            target_status = str(chosen.get("status", rec.status))
            if target_status not in ("present", "absent", "late", "leave", "early_leave"):
                raise AppError("VALIDATION_ERROR", f"非法考勤状态: {target_status}", status_code=422)
            prev_status = rec.status
            rec.deleted_at = None
            rec.status = target_status
            rec.remark = chosen.get("remark", rec.remark)
            rec.marked_by = ws_ctx.user.id
            rec.marked_at = now
            rec.version += 1
            new_version = rec.version

            db.add(
                AttendanceEvent(
                    workspace_id=ws_ctx.workspace.id,
                    attendance_record_id=rec.id,
                    previous_status=prev_status,
                    new_status=rec.status,
                    reason=req.note or f"conflict_resolution:{req.strategy}",
                    source="conflict_resolution",
                    actor_id=ws_ctx.user.id,
                )
            )
            db.add(
                SyncChange(
                    workspace_id=ws_ctx.workspace.id,
                    class_id=rec.class_id,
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
    elif conflict.entity_type == "attendance_session" and req.strategy in (
        "apply_client_as_new_revision",
        "manual_merge",
    ):
        sess = await db_scalar_one_or_none(
            db,
            select(AttendanceSession)
            .where(AttendanceSession.id == conflict.entity_id, AttendanceSession.workspace_id == ws_ctx.workspace.id)
            .with_for_update(),
        )
        if sess is None:
            raise AppError("RESOURCE_NOT_FOUND", "目标考勤会话不存在", status_code=404)
        if sess.status == "locked":
            raise AppError("SESSION_LOCKED", "该考勤场次已锁定，无法通过冲突裁决覆写", status_code=409)
        if is_delete_op:
            sess.deleted_at = now
            sess.version += 1
            new_version = sess.version
            sess_change_type = "delete"
        else:
            chosen = req.merged_payload if req.strategy == "manual_merge" and req.merged_payload else conflict.local_payload
            if "period_label" in chosen and str(chosen["period_label"]).strip():
                sess.period_label = str(chosen["period_label"]).strip()[:32]
            if "note" in chosen:
                sess.note = chosen.get("note")
            if "status" in chosen and str(chosen["status"]) in ("open", "submitted"):
                sess.status = str(chosen["status"])
            sess.deleted_at = None
            sess.version += 1
            new_version = sess.version
            sess_change_type = "upsert"
        db.add(
            SyncChange(
                workspace_id=ws_ctx.workspace.id,
                class_id=sess.class_id,
                entity_type="attendance_session",
                entity_id=sess.id,
                change_type=sess_change_type,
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
    elif conflict.entity_type == "point_record" and req.strategy in (
        "apply_client_as_new_revision",
        "manual_merge",
    ):
        pt = await db_scalar_one_or_none(
            db,
            select(PointRecord).where(PointRecord.id == conflict.entity_id).with_for_update(),
        )
        if pt is None or pt.workspace_id != ws_ctx.workspace.id:
            raise AppError("RESOURCE_NOT_FOUND", "目标积分记录不存在", status_code=404)
        chosen = req.merged_payload if req.strategy == "manual_merge" and req.merged_payload else (conflict.local_payload or {})
        target_voided = bool(chosen.get("is_voided", True))
        pt.is_voided = target_voided
        if target_voided:
            pt.void_reason = str(
                chosen.get("void_reason") or chosen.get("reason") or req.note or "冲突裁决作废"
            ).strip()[:120]
        elif chosen.get("reason"):
            pt.reason = str(chosen["reason"]).strip()[:120] or pt.reason
            pt.void_reason = None
        else:
            pt.void_reason = None
        pt.version = (pt.version or 1) + 1
        new_version = pt.version
        db.add(
            SyncChange(
                workspace_id=ws_ctx.workspace.id,
                class_id=pt.class_id,
                entity_type="point_record",
                entity_id=pt.id,
                change_type="delete" if pt.is_voided else "upsert",
                entity_version=pt.version,
                payload={
                    "id": str(pt.id),
                    "student_id": str(pt.student_id),
                    "delta": pt.delta,
                    "reason": pt.reason,
                    "is_voided": pt.is_voided,
                    "void_reason": pt.void_reason,
                    "version": pt.version,
                    "updated_at": now.isoformat(),
                },
                origin_device_id=ws_ctx.device.id,
            )
        )
    elif conflict.entity_type == "recitation_record" and req.strategy in (
        "apply_client_as_new_revision",
        "manual_merge",
    ):
        rec_task_id = await db_scalar_one_or_none(
            db,
            select(RecitationRecord.task_id).where(
                RecitationRecord.id == conflict.entity_id,
                RecitationRecord.workspace_id == ws_ctx.workspace.id,
            ),
        )
        if rec_task_id is None:
            raise AppError("RESOURCE_NOT_FOUND", "目标背书记录不存在", status_code=404)
        parent_task = await db_scalar_one_or_none(
            db,
            select(RecitationTask).where(RecitationTask.id == rec_task_id).with_for_update(),
        )
        if parent_task is None or parent_task.deleted_at is not None or parent_task.workspace_id != ws_ctx.workspace.id:
            raise AppError("RESOURCE_NOT_FOUND", "目标背书任务不存在或已删除", status_code=404)
        rc = await db_scalar_one_or_none(
            db,
            select(RecitationRecord)
            .where(RecitationRecord.id == conflict.entity_id, RecitationRecord.workspace_id == ws_ctx.workspace.id)
            .with_for_update(),
        )
        if rc is None:
            raise AppError("RESOURCE_NOT_FOUND", "目标背书记录不存在", status_code=404)
        if is_delete_op:
            next_ver = (rc.version or 1) + 1
            rc_id = rc.id
            rc_task_id = rc.task_id
            rc_student_id = rc.student_id
            await db.delete(rc)
            new_version = next_ver
            db.add(
                SyncChange(
                    workspace_id=ws_ctx.workspace.id,
                    class_id=conflict.class_id,
                    entity_type="recitation_record",
                    entity_id=rc_id,
                    change_type="delete",
                    entity_version=next_ver,
                    payload={
                        "task_id": str(rc_task_id),
                        "student_id": str(rc_student_id),
                        "deleted_at": now.isoformat(),
                    },
                    origin_device_id=ws_ctx.device.id,
                )
            )
        else:
            chosen = req.merged_payload if req.strategy == "manual_merge" and req.merged_payload else (conflict.local_payload or {})
            target_status = str(chosen.get("status", rc.status)).strip()
            if target_status not in ("pending", "passed", "needs_retry"):
                raise AppError("VALIDATION_ERROR", f"非法背书状态: {target_status}", status_code=422)
            rc.status = target_status
            if "remark" in chosen:
                raw_remark = chosen.get("remark")
                rc.remark = str(raw_remark).strip()[:200] if raw_remark is not None else None
            rc.completed_at = now if rc.status == "passed" else None
            rc.version = (rc.version or 1) + 1
            new_version = rc.version
            db.add(
                SyncChange(
                    workspace_id=ws_ctx.workspace.id,
                    class_id=conflict.class_id,
                    entity_type="recitation_record",
                    entity_id=rc.id,
                    change_type="upsert",
                    entity_version=rc.version,
                    payload={
                        "task_id": str(rc.task_id),
                        "student_id": str(rc.student_id),
                        "status": rc.status,
                        "remark": rc.remark,
                        "version": rc.version,
                        "updated_at": now.isoformat(),
                    },
                    origin_device_id=ws_ctx.device.id,
                )
            )
    elif req.strategy in ("apply_client_as_new_revision", "manual_merge"):
        raise AppError(
            "INVALID_OPERATION",
            f"暂不支持对 {conflict.entity_type} 类型冲突覆盖服务端数据，请使用保留服务端策略",
            status_code=400,
        )

    conflict.status = "resolved"
    conflict.resolution_strategy = req.strategy
    conflict.resolution_note = req.note
    conflict.resolved_by = ws_ctx.user.id
    conflict.resolved_at = now
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="sync.resolve_conflict",
            entity_type="sync_conflict",
            entity_id=str(conflict.id),
            details={
                "strategy": req.strategy,
                "resolution": req.strategy,
                "entity_type": conflict.entity_type,
                "entity_id": str(conflict.entity_id),
                "entity_version": new_version,
                "note": req.note,
            },
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(
        {
            "conflict_id": str(conflict.id),
            "status": "resolved",
            "strategy": req.strategy,
            "entity_version": new_version,
        },
        "冲突已解决并留痕",
        getattr(request.state, "request_id", ""),
    )
