import asyncio
import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import (
    WorkspaceContext,
    ensure_class_access,
    get_authorized_class_ids,
    get_workspace_context,
)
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
from app.models.core_business import PointRecord, PointRule, Student
from app.models.sync import SyncChange
from app.modules.sync.extended_ops import acquire_workspace_sync_cursor_lock

router = APIRouter(tags=["points"])


class CreatePointRuleRequest(BaseModel):
    class_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=80)
    category: str = Field(default="general", max_length=32)
    default_delta: int = Field(ge=-100, le=100)


class UpdatePointRuleRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    category: str | None = Field(default=None, min_length=1, max_length=32)
    default_delta: int | None = Field(default=None, ge=-100, le=100)
    is_active: bool | None = None


class CreatePointRecordRequest(BaseModel):
    student_id: uuid.UUID
    rule_id: uuid.UUID | None = None
    delta: int = Field(ge=-100, le=100)
    reason: str = Field(min_length=1, max_length=300)


class BatchPointRecordRequest(BaseModel):
    student_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    rule_id: uuid.UUID | None = None
    delta: int = Field(ge=-100, le=100)
    reason: str = Field(min_length=1, max_length=300)


class VoidPointRecordRequest(BaseModel):
    void_reason: str = Field(min_length=1, max_length=300)


@router.get("/point-rules")
async def list_point_rules(
    request: Request,
    include_inactive: bool = Query(default=False),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(PointRule).where(PointRule.workspace_id == ws_ctx.workspace.id)
    if not include_inactive:
        stmt = stmt.where(PointRule.is_active.is_(True))
    auth_ids = await get_authorized_class_ids(db, ws_ctx)
    if auth_ids is not None:
        stmt = stmt.where(or_(PointRule.class_id.is_(None), PointRule.class_id.in_(auth_ids)))
    rows = (await db.execute(stmt.order_by(PointRule.created_at.desc()))).scalars().all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(r.id),
                    "class_id": str(r.class_id) if r.class_id else None,
                    "name": r.name,
                    "category": r.category,
                    "default_delta": r.default_delta,
                    "is_active": r.is_active,
                }
                for r in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/point-rules")
async def create_point_rule(
    req: CreatePointRuleRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if req.class_id:
        await ensure_class_access(db, ws_ctx, req.class_id, require_write=True)
    elif ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权创建积分规则", status_code=403)
    rule = PointRule(
        workspace_id=ws_ctx.workspace.id,
        class_id=req.class_id,
        name=req.name.strip(),
        category=req.category.strip(),
        default_delta=req.default_delta,
    )
    db.add(rule)
    await db.commit()
    return ok_response(
        {
            "id": str(rule.id),
            "class_id": str(rule.class_id) if rule.class_id else None,
            "name": rule.name,
            "category": rule.category,
            "default_delta": rule.default_delta,
        },
        "积分规则已创建",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/point-rules/{rule_id}")
async def update_point_rule(
    rule_id: uuid.UUID,
    req: UpdatePointRuleRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    rule = await db_scalar_one_or_none(db, select(PointRule).where(PointRule.id == rule_id).with_for_update())
    if rule is None or rule.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "积分规则不存在", status_code=404)
    if rule.class_id is not None:
        await ensure_class_access(db, ws_ctx, rule.class_id, require_write=True)
    elif ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权修改积分规则", status_code=403)
    if req.name is not None:
        clean_name = req.name.strip()
        if not clean_name:
            raise AppError("VALIDATION_ERROR", "积分规则名称不能为空", status_code=422)
        rule.name = clean_name
    if req.category is not None:
        clean_category = req.category.strip()
        if not clean_category:
            raise AppError("VALIDATION_ERROR", "积分规则分类不能为空", status_code=422)
        rule.category = clean_category
    if req.default_delta is not None:
        rule.default_delta = req.default_delta
    if req.is_active is not None:
        rule.is_active = req.is_active
    await db.commit()
    return ok_response(
        {
            "id": str(rule.id),
            "class_id": str(rule.class_id) if rule.class_id else None,
            "name": rule.name,
            "category": rule.category,
            "default_delta": rule.default_delta,
            "is_active": rule.is_active,
        },
        "积分规则已更新",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/point-rules/{rule_id}")
async def delete_point_rule(
    rule_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    rule = await db_scalar_one_or_none(db, select(PointRule).where(PointRule.id == rule_id).with_for_update())
    if rule is None or rule.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "积分规则不存在", status_code=404)
    if rule.class_id is not None:
        await ensure_class_access(db, ws_ctx, rule.class_id, require_write=True)
    elif ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权停用积分规则", status_code=403)
    rule.is_active = False
    await db.commit()
    return ok_response(
        {"deleted": True, "id": str(rule.id)},
        "积分规则已停用",
        getattr(request.state, "request_id", ""),
    )


@router.get("/classes/{class_id}/points")
async def list_point_records(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    stmt = (
        select(PointRecord, Student.name)
        .join(Student, Student.id == PointRecord.student_id)
        .where(
            PointRecord.workspace_id == ws_ctx.workspace.id,
            PointRecord.class_id == class_id,
            Student.deleted_at.is_(None),
        )
        .order_by(PointRecord.recorded_at.desc())
        .limit(500)
    )
    rows = (await db.execute(stmt)).all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(pr.id),
                    "student_id": str(pr.student_id),
                    "student_name": sname,
                    "rule_id": str(pr.rule_id) if pr.rule_id else None,
                    "delta": pr.delta,
                    "reason": pr.reason,
                    "is_voided": pr.is_voided,
                    "void_reason": pr.void_reason,
                    "recorded_at": pr.recorded_at.isoformat(),
                }
                for pr, sname in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/points")
async def add_point_record(
    class_id: uuid.UUID,
    req: CreatePointRecordRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    if req.delta == 0:
        raise AppError("VALIDATION_ERROR", "积分变动值不能为 0", status_code=422)
    stu = await db_get(db, Student, req.student_id)
    if stu is None or stu.deleted_at is not None or stu.class_id != class_id or stu.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在于该班级", status_code=404)
    if req.rule_id is not None:
        rule = await db_get(db, PointRule, req.rule_id)
        if rule is None or rule.workspace_id != ws_ctx.workspace.id or (rule.class_id is not None and rule.class_id != class_id):
            raise AppError("RESOURCE_NOT_FOUND", "积分规则不存在", status_code=404)

    await acquire_workspace_sync_cursor_lock(db, ws_ctx.workspace.id)
    rec = PointRecord(
        workspace_id=ws_ctx.workspace.id,
        class_id=class_id,
        student_id=req.student_id,
        rule_id=req.rule_id,
        delta=req.delta,
        reason=req.reason.strip(),
        recorded_by=ws_ctx.user.id,
    )
    db.add(rec)
    await db.flush()
    now = utcnow()
    db.add(
        SyncChange(
            workspace_id=ws_ctx.workspace.id,
            class_id=class_id,
            entity_type="point_record",
            entity_id=rec.id,
            change_type="upsert",
            entity_version=rec.version,
            origin_device_id=ws_ctx.device.id,
            payload={
                "student_id": str(rec.student_id),
                "delta": rec.delta,
                "reason": rec.reason,
                "created_at": now.isoformat(),
            },
        )
    )
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="points.add",
            entity_type="point_record",
            entity_id=str(rec.id),
            details={"delta": rec.delta, "student_id": str(rec.student_id)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(
        {"id": str(rec.id), "student_id": str(rec.student_id), "delta": rec.delta, "reason": rec.reason},
        "积分已记录",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/points/batch")
async def batch_add_point_records(
    class_id: uuid.UUID,
    req: BatchPointRecordRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    if req.delta == 0:
        raise AppError("VALIDATION_ERROR", "积分变动值不能为 0", status_code=422)
    clean_reason = req.reason.strip()
    if not clean_reason:
        raise AppError("VALIDATION_ERROR", "积分变动原因不能为空", status_code=422)
    unique_student_ids = list(dict.fromkeys(req.student_ids))
    valid_ids = set(
        (
            await db.execute(
                select(Student.id).where(
                    Student.id.in_(unique_student_ids),
                    Student.workspace_id == ws_ctx.workspace.id,
                    Student.class_id == class_id,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalars().all()
    )
    if len(valid_ids) != len(unique_student_ids):
        raise AppError("RESOURCE_NOT_FOUND", "包含不属于当前班级的学生", status_code=404)
    if req.rule_id is not None:
        rule = await db_get(db, PointRule, req.rule_id)
        if rule is None or rule.workspace_id != ws_ctx.workspace.id or (rule.class_id is not None and rule.class_id != class_id):
            raise AppError("RESOURCE_NOT_FOUND", "积分规则不存在", status_code=404)

    await acquire_workspace_sync_cursor_lock(db, ws_ctx.workspace.id)
    now = utcnow()
    created_records: list[PointRecord] = []
    for sid in unique_student_ids:
        rec = PointRecord(
            id=uuid.uuid4(),
            workspace_id=ws_ctx.workspace.id,
            class_id=class_id,
            student_id=sid,
            rule_id=req.rule_id,
            delta=req.delta,
            reason=clean_reason,
            recorded_by=ws_ctx.user.id,
        )
        created_records.append(rec)
    db.add_all(created_records)
    await db.flush()
    db.add_all(
        [
            SyncChange(
                workspace_id=ws_ctx.workspace.id,
                class_id=class_id,
                entity_type="point_record",
                entity_id=rec.id,
                change_type="upsert",
                entity_version=rec.version,
                origin_device_id=ws_ctx.device.id,
                payload={
                    "student_id": str(rec.student_id),
                    "delta": rec.delta,
                    "reason": rec.reason,
                    "created_at": now.isoformat(),
                },
            )
            for rec in created_records
        ]
    )
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="points.batch_add",
            entity_type="class",
            entity_id=str(class_id),
            details={"count": len(created_records), "delta": req.delta, "reason": clean_reason},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(
        {"created": len(created_records), "ids": [str(r.id) for r in created_records]},
        f"已批量记录 {len(created_records)} 条积分",
        getattr(request.state, "request_id", ""),
    )


@router.post("/points/{record_id}/void")
async def void_point_record(
    record_id: uuid.UUID,
    req: VoidPointRecordRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    # Auth BEFORE acquiring workspace sync cursor lock (BE-P0-04)
    rec_preview = await db_get(db, PointRecord, record_id)
    if rec_preview is None or rec_preview.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "积分记录不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, rec_preview.class_id, require_write=True)
    if rec_preview.is_voided:
        return ok_response(
            {"id": str(rec_preview.id), "is_voided": True, "version": rec_preview.version},
            "积分记录已撤销",
            getattr(request.state, "request_id", ""),
        )

    await acquire_workspace_sync_cursor_lock(db, ws_ctx.workspace.id)
    rec = await db_scalar_one_or_none(
        db,
        select(PointRecord).where(PointRecord.id == record_id).with_for_update(),
    )
    if rec is None or rec.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "积分记录不存在", status_code=404)
    if rec.is_voided:
        return ok_response(
            {"id": str(rec.id), "is_voided": True, "version": rec.version},
            "积分记录已撤销",
            getattr(request.state, "request_id", ""),
        )
    rec.is_voided = True
    rec.void_reason = req.void_reason.strip()
    rec.version += 1
    now = utcnow()
    db.add(
        SyncChange(
            workspace_id=ws_ctx.workspace.id,
            class_id=rec.class_id,
            entity_type="point_record",
            entity_id=rec.id,
            change_type="delete",
            entity_version=rec.version,
            origin_device_id=ws_ctx.device.id,
            payload={
                "student_id": str(rec.student_id),
                "void_reason": rec.void_reason,
                "updated_at": now.isoformat(),
            },
        )
    )
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="points.void",
            entity_type="point_record",
            entity_id=str(rec.id),
            details={"void_reason": rec.void_reason},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response({"id": str(rec.id), "is_voided": True}, "积分记录已作废", getattr(request.state, "request_id", ""))


@router.get("/classes/{class_id}/points/leaderboard")
async def points_leaderboard(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Deterministic total points computed strictly from non-voided ledger entries."""
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    stmt = (
        select(
            Student.id,
            Student.name,
            Student.student_no,
            func.coalesce(func.sum(PointRecord.delta), 0).label("total_points"),
        )
        .outerjoin(
            PointRecord,
            (PointRecord.student_id == Student.id)
            & (PointRecord.class_id == class_id)
            & (PointRecord.is_voided.is_(False)),
        )
        .where(
            Student.workspace_id == ws_ctx.workspace.id,
            Student.class_id == class_id,
            Student.deleted_at.is_(None),
        )
        .group_by(Student.id, Student.name, Student.student_no)
        .order_by(func.coalesce(func.sum(PointRecord.delta), 0).desc(), Student.name.asc())
    )
    rows = (await db.execute(stmt)).all()
    return ok_response(
        {
            "items": [
                {
                    "student_id": str(sid),
                    "student_name": sname,
                    "student_no": sno,
                    "total_points": int(total),
                }
                for sid, sname, sno, total in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.get("/classes/{class_id}/points/export")
async def export_class_points(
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
        select(PointRecord, Student.student_no, Student.name)
        .join(Student, Student.id == PointRecord.student_id)
        .where(
            PointRecord.workspace_id == ws_ctx.workspace.id,
            PointRecord.class_id == class_id,
            PointRecord.is_voided.is_(False),
            Student.deleted_at.is_(None),
        )
        .order_by(PointRecord.created_at.desc())
        .limit(10000)
    )
    rows = (await db.execute(stmt)).all()
    en = is_english_request(request)
    headers = (
        ["time", "student_no", "name", "delta", "reason"]
        if en
        else ["记录时间", "学号", "姓名", "分值变动", "原因"]
    )
    data_rows = [
        [
            rec.created_at.strftime("%Y-%m-%d %H:%M") if rec.created_at else "",
            sno or "",
            sname,
            int(rec.delta),
            rec.reason or "",
        ]
        for rec, sno, sname in rows
    ]
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="points.export",
            entity_type="class",
            entity_id=str(class_id),
            details={"format": export_format, "count": len(data_rows)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    file_label = f"{classroom.name}-{'Points' if en else '积分流水'}.{export_format}"
    disposition = build_content_disposition("attachment", file_label, fallback=f"points.{export_format}")
    if export_format == "xlsx":
        xlsx_bytes = await asyncio.to_thread(build_xlsx_bytes, "Points Ledger" if en else "积分流水", headers, data_rows)
        return Response(content=xlsx_bytes, media_type=XLSX_MEDIA_TYPE, headers={"Content-Disposition": disposition})
    csv_bytes = await asyncio.to_thread(build_csv_bytes, headers, data_rows)
    return Response(
        content=csv_bytes,
        media_type=CSV_MEDIA_TYPE,
        headers={"Content-Disposition": disposition},
    )
