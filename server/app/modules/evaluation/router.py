import asyncio
import math
import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_scalar_one_or_none, get_db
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
from app.models.core_business import Student
from app.models.extended_business import EvaluationDimension, EvaluationRecord

router = APIRouter(tags=["evaluation"])


class CreateDimensionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    weight: Decimal = Field(default=Decimal("1.00"), gt=0, le=100)
    sort_order: int = 0


class UpdateDimensionRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    weight: Decimal | None = Field(default=None, gt=0, le=100)
    sort_order: int | None = None
    is_active: bool | None = None


class UpsertEvaluationRequest(BaseModel):
    student_id: uuid.UUID
    term_label: str = Field(min_length=1, max_length=32)
    dimension_scores: dict[str, float]
    teacher_comment: str | None = None
    status: str = Field(default="draft", pattern=r"^(draft|published)$")


def _compute_grade(score: float) -> str:
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 60:
        return "C"
    return "D"


@router.get("/evaluation-dimensions")
async def list_dimensions(
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(select(EvaluationDimension)
            .where(
                EvaluationDimension.workspace_id == ws_ctx.workspace.id,
                EvaluationDimension.is_active.is_(True),
            )
            .order_by(EvaluationDimension.sort_order.asc())
        )
    ).scalars().all()
    return ok_response(
        {"items": [{"id": str(d.id), "name": d.name, "weight": float(d.weight)} for d in rows]},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/evaluation-dimensions")
async def create_dimension(
    req: CreateDimensionRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权配置评价维度", status_code=403)
    clean_name = req.name.strip()
    if not clean_name:
        raise AppError("VALIDATION_ERROR", "评价维度名称不能为空", status_code=422)
    dup = await db_scalar_one_or_none(
        db,
        select(EvaluationDimension.id)
        .where(
            EvaluationDimension.workspace_id == ws_ctx.workspace.id,
            EvaluationDimension.is_active.is_(True),
            func.lower(func.trim(EvaluationDimension.name)) == clean_name.lower(),
        )
        .limit(1),
    )
    if dup is not None:
        raise AppError("DIMENSION_EXISTS", f"评价维度「{clean_name}」已存在", status_code=409)
    dim = EvaluationDimension(
        workspace_id=ws_ctx.workspace.id,
        name=clean_name,
        weight=req.weight,
        sort_order=req.sort_order,
    )
    db.add(dim)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("DIMENSION_EXISTS", f"评价维度「{clean_name}」已存在", status_code=409) from exc
    return ok_response(
        {"id": str(dim.id), "name": dim.name, "weight": float(dim.weight)},
        "评价维度已创建",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/evaluation-dimensions/{dim_id}")
async def update_dimension(
    dim_id: uuid.UUID,
    req: UpdateDimensionRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权修改评价维度", status_code=403)
    dim = await db_scalar_one_or_none(
        db,
        select(EvaluationDimension)
        .where(EvaluationDimension.id == dim_id, EvaluationDimension.workspace_id == ws_ctx.workspace.id)
        .with_for_update(),
    )
    if dim is None:
        raise AppError("RESOURCE_NOT_FOUND", "评价维度不存在", status_code=404)
    new_name = dim.name
    if req.name is not None:
        clean_name = req.name.strip()
        if not clean_name:
            raise AppError("VALIDATION_ERROR", "评价维度名称不能为空", status_code=422)
        new_name = clean_name
    target_active = req.is_active if req.is_active is not None else dim.is_active
    if target_active and (req.name is not None or req.is_active is True):
        dup = await db_scalar_one_or_none(
            db,
            select(EvaluationDimension.id)
            .where(
                EvaluationDimension.workspace_id == ws_ctx.workspace.id,
                EvaluationDimension.is_active.is_(True),
                EvaluationDimension.id != dim.id,
                func.lower(func.trim(EvaluationDimension.name)) == new_name.lower(),
            )
            .limit(1),
        )
        if dup is not None:
            raise AppError("DIMENSION_EXISTS", f"评价维度「{new_name}」已存在", status_code=409)
    dim.name = new_name
    if req.weight is not None:
        dim.weight = req.weight
    if req.sort_order is not None:
        dim.sort_order = req.sort_order
    if req.is_active is not None:
        dim.is_active = req.is_active
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("DIMENSION_EXISTS", f"评价维度「{new_name}」已存在", status_code=409) from exc
    return ok_response(
        {
            "id": str(dim.id),
            "name": dim.name,
            "weight": float(dim.weight),
            "sort_order": dim.sort_order,
            "is_active": dim.is_active,
        },
        "评价维度已更新",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/evaluation-dimensions/{dim_id}")
async def delete_dimension(
    dim_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权停用评价维度", status_code=403)
    dim = await db_scalar_one_or_none(
        db,
        select(EvaluationDimension)
        .where(EvaluationDimension.id == dim_id, EvaluationDimension.workspace_id == ws_ctx.workspace.id)
        .with_for_update(),
    )
    if dim is None:
        raise AppError("RESOURCE_NOT_FOUND", "评价维度不存在", status_code=404)
    dim.is_active = False
    await db.commit()
    return ok_response(
        {"deleted": True, "id": str(dim.id)},
        "评价维度已停用",
        getattr(request.state, "request_id", ""),
    )


@router.get("/classes/{class_id}/evaluations")
async def list_evaluations(
    class_id: uuid.UUID,
    request: Request,
    term_label: str | None = Query(default=None, max_length=32),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    stmt = (
        select(EvaluationRecord, Student.name, Student.student_no)
        .join(Student, Student.id == EvaluationRecord.student_id)
        .where(
            EvaluationRecord.workspace_id == ws_ctx.workspace.id,
            EvaluationRecord.class_id == class_id,
            Student.deleted_at.is_(None),
        )
    )
    if term_label is not None and term_label.strip():
        stmt = stmt.where(EvaluationRecord.term_label == term_label.strip())
    rows = (await db.execute(stmt.order_by(EvaluationRecord.updated_at.desc()).limit(500))).all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(rec.id),
                    "student_id": str(rec.student_id),
                    "student_name": student_name,
                    "student_no": sno,
                    "term_label": rec.term_label,
                    "dimension_scores": rec.dimension_scores,
                    "total_score": float(rec.total_score),
                    "final_grade": rec.final_grade,
                    "teacher_comment": rec.teacher_comment,
                    "status": rec.status,
                }
                for rec, student_name, sno in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.get("/classes/{class_id}/evaluations/export")
async def export_evaluations(
    class_id: uuid.UUID,
    request: Request,
    export_format: str = Query(default="xlsx", alias="format", pattern="^(csv|xlsx)$"),
    term_label: str | None = Query(default=None, max_length=32),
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
    dims = (
        await db.execute(
            select(EvaluationDimension)
            .where(
                EvaluationDimension.workspace_id == ws_ctx.workspace.id,
                EvaluationDimension.is_active.is_(True),
            )
            .order_by(EvaluationDimension.sort_order.asc())
        )
    ).scalars().all()
    stmt = (
        select(EvaluationRecord, Student.name, Student.student_no)
        .join(Student, Student.id == EvaluationRecord.student_id)
        .where(
            EvaluationRecord.workspace_id == ws_ctx.workspace.id,
            EvaluationRecord.class_id == class_id,
            Student.deleted_at.is_(None),
        )
    )
    clean_term = term_label.strip() if term_label and term_label.strip() else None
    if clean_term:
        stmt = stmt.where(EvaluationRecord.term_label == clean_term)
    rows = (await db.execute(stmt.order_by(Student.student_no.asc().nulls_last(), Student.name.asc()).limit(5000))).all()

    en = is_english_request(request)
    dim_names = [d.name for d in dims]
    headers = (
        ["student_no", "name", "term", *dim_names, "total_score", "final_grade", "status", "comment"]
        if en
        else ["学号", "姓名", "学期", *dim_names, "综合总分", "等级", "状态", "教师评语"]
    )
    data_rows = []
    for rec, student_name, sno in rows:
        scores = rec.dimension_scores or {}
        data_rows.append(
            [
                sno or "",
                student_name,
                rec.term_label,
                *[scores.get(dn, "") for dn in dim_names],
                float(rec.total_score),
                rec.final_grade,
                rec.status,
                rec.teacher_comment or "",
            ]
        )
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="evaluation.export",
            entity_type="class",
            entity_id=str(class_id),
            details={"format": export_format, "term_label": clean_term, "count": len(data_rows)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    term_suffix = f"-{clean_term}" if clean_term else ""
    file_label = f"{classroom.name}{term_suffix}-{'Evaluations' if en else '综合素质评价'}.{export_format}"
    disposition = build_content_disposition("attachment", file_label, fallback=f"evaluations.{export_format}")
    if export_format == "xlsx":
        xlsx_bytes = await asyncio.to_thread(
            build_xlsx_bytes, "Evaluations" if en else "综合素质评价", headers, data_rows
        )
        return Response(content=xlsx_bytes, media_type=XLSX_MEDIA_TYPE, headers={"Content-Disposition": disposition})
    csv_bytes = await asyncio.to_thread(build_csv_bytes, headers, data_rows)
    return Response(content=csv_bytes, media_type=CSV_MEDIA_TYPE, headers={"Content-Disposition": disposition})


@router.post("/classes/{class_id}/evaluations")
async def upsert_evaluation(
    class_id: uuid.UUID,
    req: UpsertEvaluationRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    for dim_key, dim_val in req.dimension_scores.items():
        if not math.isfinite(dim_val) or dim_val < 0 or dim_val > 9999.99:
            raise AppError("VALIDATION_ERROR", f"维度分数无效 ({dim_key})，须为 0 至 9999.99 的有限数值", status_code=422)

    stu = await db_scalar_one_or_none(db, select(Student).where(Student.id == req.student_id).with_for_update())
    if stu is None or stu.deleted_at is not None or stu.class_id != class_id or stu.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在于该班级", status_code=404)

    dims = (
        await db.execute(
            select(EvaluationDimension).where(
                EvaluationDimension.workspace_id == ws_ctx.workspace.id,
                EvaluationDimension.is_active.is_(True),
            )
        )
    ).scalars().all()

    if req.status == "published":
        if not req.dimension_scores:
            raise AppError("VALIDATION_ERROR", "发布综合评价前请至少填写一项维度评分", status_code=422)
        if dims and not any(d.name in req.dimension_scores for d in dims):
            raise AppError("VALIDATION_ERROR", "发布综合评价时至少需包含一项当前启用的评价维度评分", status_code=422)

    if dims:
        total_weight = sum(float(d.weight) for d in dims)
        weighted = sum(float(req.dimension_scores.get(d.name, 0.0)) * float(d.weight) for d in dims)
        total_score = round(weighted / total_weight, 2) if total_weight > 0 else 0.0
    else:
        vals = list(req.dimension_scores.values())
        total_score = round(sum(vals) / len(vals), 2) if vals else 0.0

    if not math.isfinite(total_score) or total_score < 0 or total_score > 9999.99:
        raise AppError("VALIDATION_ERROR", "综合评价总分超出合法范围", status_code=422)

    grade = _compute_grade(total_score)

    eval_stmt = (
        select(EvaluationRecord)
        .where(
            EvaluationRecord.class_id == class_id,
            EvaluationRecord.student_id == req.student_id,
            EvaluationRecord.term_label == req.term_label,
        )
        .with_for_update()
    )
    existing = await db_scalar_one_or_none(db, eval_stmt)
    rec: Any = None
    if existing is None:
        try:
            async with db.begin_nested():
                rec = EvaluationRecord(
                    workspace_id=ws_ctx.workspace.id,
                    class_id=class_id,
                    student_id=req.student_id,
                    term_label=req.term_label,
                    dimension_scores=req.dimension_scores,
                    total_score=Decimal(str(total_score)),
                    final_grade=grade,
                    teacher_comment=req.teacher_comment,
                    status=req.status,
                    evaluated_by=ws_ctx.user.id,
                )
                db.add(rec)
                await db.flush()
        except IntegrityError:
            existing = await db_scalar_one_or_none(db, eval_stmt)
            if existing is None:
                raise
            rec = existing
            rec.dimension_scores = req.dimension_scores
            rec.total_score = Decimal(str(total_score))
            rec.final_grade = grade
            rec.teacher_comment = req.teacher_comment
            rec.status = req.status
            rec.evaluated_by = ws_ctx.user.id
    else:
        rec = existing
        rec.dimension_scores = req.dimension_scores
        rec.total_score = Decimal(str(total_score))
        rec.final_grade = grade
        rec.teacher_comment = req.teacher_comment
        rec.status = req.status
        rec.evaluated_by = ws_ctx.user.id

    await db.commit()
    return ok_response(
        {
            "id": str(rec.id),
            "student_id": str(rec.student_id),
            "total_score": float(rec.total_score),
            "final_grade": rec.final_grade,
            "status": rec.status,
        },
        "综合素质评价已保存",
        getattr(request.state, "request_id", ""),
    )
