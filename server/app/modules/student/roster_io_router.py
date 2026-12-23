"""Student roster CSV/XLSX export and import endpoints (split from student/router.py to keep modules <= 800 lines)."""

from __future__ import annotations

import asyncio
import uuid

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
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
    parse_tabular_upload,
)
from app.models.audit import AuditLog
from app.models.core_business import Student
from app.models.workspace import Classroom

router = APIRouter(tags=["students"])


@router.get("/classes/{class_id}/students/export")
async def export_students_roster(
    class_id: uuid.UUID,
    request: Request,
    export_format: str = Query(default="csv", alias="format", pattern="^(csv|xlsx)$"),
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
    classroom = await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    rows = (
        await db.execute(
            select(Student)
            .where(
                Student.workspace_id == ws_ctx.workspace.id,
                Student.class_id == class_id,
                Student.deleted_at.is_(None),
            )
            .order_by(Student.student_no.asc().nulls_last(), Student.name.asc())
        )
    ).scalars().all()
    en = is_english_request(request)
    headers = ["student_no", "name", "gender", "group_name", "teacher_note"] if en else ["学号", "姓名", "性别", "分组", "备注"]
    data_rows = [[s.student_no or "", s.name, s.gender or "", s.group_name or "", s.teacher_note or ""] for s in rows]
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="student.export_roster",
            entity_type="class",
            entity_id=str(class_id),
            details={"format": export_format, "count": len(data_rows)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    file_label = f"{classroom.name}-{'Roster' if en else '学生花名册'}.{export_format}"
    disposition = build_content_disposition("attachment", file_label, fallback=f"students_roster.{export_format}")

    if export_format == "xlsx":
        xlsx_bytes = await asyncio.to_thread(build_xlsx_bytes, "Student Roster" if en else "学生花名册", headers, data_rows)
        return Response(
            content=xlsx_bytes,
            media_type=XLSX_MEDIA_TYPE,
            headers={"Content-Disposition": disposition},
        )
    csv_bytes = await asyncio.to_thread(build_csv_bytes, headers, data_rows)
    return Response(
        content=csv_bytes,
        media_type=CSV_MEDIA_TYPE,
        headers={"Content-Disposition": disposition},
    )


@router.post("/classes/{class_id}/students/import")
async def import_students_roster(
    class_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await enforce_actor_rate_limit(
        request,
        scope="data_import",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=15,
        workspace_limit=40,
        window_seconds=60,
    )
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    # Release DB connection before reading upload stream & parsing Excel/CSV (BE-P0-01)
    ws_id = ws_ctx.workspace.id
    user_id = ws_ctx.user.id
    device_id = ws_ctx.device.id
    await db.rollback()

    raw = await file.read(10 * 1024 * 1024 + 1)
    if len(raw) > 10 * 1024 * 1024:
        raise AppError("FILE_TOO_LARGE", "导入表格不能超过 10MB", status_code=413)
    try:
        parsed_rows = await asyncio.to_thread(parse_tabular_upload, raw, file.filename)
    except AppError:
        raise
    except Exception as exc:
        raise AppError("VALIDATION_ERROR", f"表格解析失败，请确认文件格式正确：{exc}", status_code=422) from exc

    # Lock parent Classroom FOR UPDATE to serialize concurrent student roster imports
    await db.execute(select(Classroom.id).where(Classroom.id == class_id).with_for_update())
    existing_students = (
        await db.execute(
            select(Student).where(
                Student.workspace_id == ws_id,
                Student.class_id == class_id,
                Student.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    by_sno = {s.student_no.strip(): s for s in existing_students if s.student_no and s.student_no.strip()}

    created = 0
    updated = 0
    skipped = 0
    for row in parsed_rows:
        name = (row.get("姓名") or row.get("name") or "").strip()[:64]
        if not name:
            skipped += 1
            continue
        sno = ((row.get("学号") or row.get("student_no") or "").strip()[:32]) or None
        raw_gender = (row.get("性别") or row.get("gender") or "").strip()
        gender_lower = raw_gender.lower()
        if gender_lower in ("male", "female", "other"):
            gender = gender_lower
        elif raw_gender == "男":
            gender = "male"
        elif raw_gender == "女":
            gender = "female"
        else:
            gender = None
        group_name = ((row.get("分组") or row.get("group_name") or "").strip()[:64]) or None
        note = (row.get("备注") or row.get("teacher_note") or "").strip() or None
        if sno and sno in by_sno:
            existing = by_sno[sno]
            existing.name = name
            if gender is not None:
                existing.gender = gender
            if group_name is not None:
                existing.group_name = group_name
            if note is not None:
                existing.teacher_note = note
            existing.version = (existing.version or 1) + 1
            updated += 1
        else:
            new_stu = Student(
                workspace_id=ws_id,
                class_id=class_id,
                student_no=sno,
                name=name,
                gender=gender,
                group_name=group_name,
                teacher_note=note,
                version=1,
            )
            db.add(new_stu)
            if sno:
                by_sno[sno] = new_stu
            created += 1
    imported = created + updated
    db.add(
        AuditLog(
            workspace_id=ws_id,
            actor_id=user_id,
            device_id=device_id,
            action="student.import_roster",
            entity_type="class",
            entity_id=str(class_id),
            details={"imported": imported, "created": created, "updated": updated, "skipped": skipped, "filename": file.filename},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("RESOURCE_CONFLICT", "导入花名册时检测到并发学号冲突，请重试", status_code=409) from exc
    return ok_response(
        {"imported": imported, "created": created, "updated": updated, "skipped": skipped},
        f"成功导入 {imported} 名学生",
        getattr(request.state, "request_id", ""),
    )
