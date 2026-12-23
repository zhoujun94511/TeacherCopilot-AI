import uuid
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.core.i18n import get_request_locale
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
from app.models.base import utcnow
from app.models.core_business import Course, Exam, ExamScore, Student
from app.modules.grade.wrong_questions_router import router as _wrong_questions_router

router = APIRouter(tags=["grades"])
router.include_router(_wrong_questions_router)


class CreateCourseRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    subject: str = Field(min_length=1, max_length=64)
    term_label: str | None = Field(default=None, max_length=32)


class CreateExamRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=64)
    exam_type: str = Field(default="quiz", max_length=32)
    exam_date: date
    full_score: Decimal = Field(default=Decimal("100.00"), gt=0, le=Decimal("9999.99"))
    pass_score: Decimal = Field(default=Decimal("60.00"), ge=0, le=Decimal("9999.99"))
    excellent_score: Decimal = Field(default=Decimal("85.00"), ge=0, le=Decimal("9999.99"))


class UpdateExamRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    subject: str | None = Field(default=None, min_length=1, max_length=64)
    exam_type: str | None = Field(default=None, min_length=1, max_length=32)
    exam_date: date | None = None
    full_score: Decimal | None = Field(default=None, gt=0, le=Decimal("9999.99"))
    pass_score: Decimal | None = Field(default=None, ge=0, le=Decimal("9999.99"))
    excellent_score: Decimal | None = Field(default=None, ge=0, le=Decimal("9999.99"))


class ScoreUpsertItem(BaseModel):
    student_id: uuid.UUID
    score: Decimal = Field(ge=0, le=Decimal("9999.99"))
    comment: str | None = None


class BatchUpsertScoresRequest(BaseModel):
    scores: list[ScoreUpsertItem] = Field(min_length=1, max_length=500)


@router.get("/classes/{class_id}/courses")
async def list_courses(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    rows = (await db.execute(select(Course).where(
                Course.workspace_id == ws_ctx.workspace.id,
                Course.class_id == class_id,
                Course.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    return ok_response(
        {"items": [{"id": str(c.id), "name": c.name, "subject": c.subject, "term_label": c.term_label} for c in rows]},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/courses")
async def create_course(
    class_id: uuid.UUID,
    req: CreateCourseRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    course = Course(
        workspace_id=ws_ctx.workspace.id,
        class_id=class_id,
        name=req.name.strip(),
        subject=req.subject.strip(),
        teacher_id=ws_ctx.user.id,
        term_label=req.term_label,
    )
    db.add(course)
    await db.commit()
    return ok_response(
        {"id": str(course.id), "name": course.name, "subject": course.subject},
        "课程已创建",
        getattr(request.state, "request_id", ""),
    )


@router.get("/classes/{class_id}/exams")
async def list_exams(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    rows = (
        await db.execute(
            select(Exam)
            .where(Exam.workspace_id == ws_ctx.workspace.id, Exam.class_id == class_id, Exam.deleted_at.is_(None))
            .order_by(Exam.exam_date.desc())
        .limit(500)
        )
    ).scalars().all()
    return ok_response(
        {
            "items": [
                {
                    "id": str(e.id),
                    "title": e.title,
                    "subject": e.subject,
                    "exam_type": e.exam_type,
                    "exam_date": e.exam_date.isoformat(),
                    "full_score": float(e.full_score),
                    "pass_score": float(e.pass_score),
                    "excellent_score": float(e.excellent_score),
                }
                for e in rows
            ]
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/exams")
async def create_exam(
    class_id: uuid.UUID,
    req: CreateExamRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    if req.pass_score > req.full_score or req.excellent_score > req.full_score:
        raise AppError("VALIDATION_ERROR", "及格分与优秀分不能超过满分", status_code=422)
    exam = Exam(
        workspace_id=ws_ctx.workspace.id,
        class_id=class_id,
        title=req.title.strip(),
        subject=req.subject.strip(),
        exam_type=req.exam_type,
        exam_date=req.exam_date,
        full_score=req.full_score,
        pass_score=req.pass_score,
        excellent_score=req.excellent_score,
        created_by=ws_ctx.user.id,
    )
    db.add(exam)
    await db.commit()
    return ok_response(
        {
            "id": str(exam.id),
            "title": exam.title,
            "subject": exam.subject,
            "exam_type": exam.exam_type,
            "exam_date": exam.exam_date.isoformat(),
            "full_score": float(exam.full_score),
            "pass_score": float(exam.pass_score),
            "excellent_score": float(exam.excellent_score),
        },
        "考试已创建",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/exams/{exam_id}")
async def update_exam(
    exam_id: uuid.UUID,
    req: UpdateExamRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    exam = await db_scalar_one_or_none(db, select(Exam).where(Exam.id == exam_id).with_for_update())
    if exam is None or exam.deleted_at is not None or exam.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考试不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, exam.class_id, require_write=True)

    next_full = req.full_score if req.full_score is not None else exam.full_score
    next_pass = req.pass_score if req.pass_score is not None else exam.pass_score
    next_exc = req.excellent_score if req.excellent_score is not None else exam.excellent_score
    if next_pass > next_full or next_exc > next_full:
        raise AppError("VALIDATION_ERROR", "及格分与优秀分不能超过满分", status_code=422)

    if req.title is not None:
        clean_title = req.title.strip()
        if not clean_title:
            raise AppError("VALIDATION_ERROR", "考试标题不能为空", status_code=422)
        exam.title = clean_title
    if req.subject is not None:
        clean_sub = req.subject.strip()
        if not clean_sub:
            raise AppError("VALIDATION_ERROR", "考试学科不能为空", status_code=422)
        exam.subject = clean_sub
    if req.exam_type is not None:
        clean_type = req.exam_type.strip()
        if not clean_type:
            raise AppError("VALIDATION_ERROR", "考试类型不能为空", status_code=422)
        exam.exam_type = clean_type
    if req.exam_date is not None:
        exam.exam_date = req.exam_date
    exam.full_score = next_full
    exam.pass_score = next_pass
    exam.excellent_score = next_exc
    await db.commit()
    return ok_response(
        {
            "id": str(exam.id),
            "title": exam.title,
            "subject": exam.subject,
            "exam_type": exam.exam_type,
            "exam_date": exam.exam_date.isoformat(),
            "full_score": float(exam.full_score),
            "pass_score": float(exam.pass_score),
            "excellent_score": float(exam.excellent_score),
        },
        "考试已更新",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/exams/{exam_id}")
async def delete_exam(
    exam_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    exam = await db_scalar_one_or_none(db, select(Exam).where(Exam.id == exam_id).with_for_update())
    if exam is None or exam.deleted_at is not None or exam.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考试不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, exam.class_id, require_write=True)
    exam.deleted_at = utcnow()
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="grade.delete_exam",
            entity_type="exam",
            entity_id=str(exam.id),
            details={"title": exam.title},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(
        {"deleted": True, "id": str(exam.id)},
        "考试已删除",
        getattr(request.state, "request_id", ""),
    )


@router.put("/exams/{exam_id}/scores")
async def upsert_exam_scores(
    exam_id: uuid.UUID,
    req: BatchUpsertScoresRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    exam = await db_scalar_one_or_none(db, select(Exam).where(Exam.id == exam_id).with_for_update())
    if exam is None or exam.deleted_at is not None or exam.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考试不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, exam.class_id, require_write=True)

    student_ids = {item.student_id for item in req.scores}
    valid_students = {
        s.id
        for s in (
            await db.execute(
                select(Student).where(
                    Student.id.in_(student_ids),
                    Student.class_id == exam.class_id,
                    Student.workspace_id == ws_ctx.workspace.id,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalars().all()
    }
    if len(valid_students) != len(student_ids):
        raise AppError("VALIDATION_ERROR", "存在不属于本班级的学生", status_code=422)

    existing_scores = {
        r.student_id: r
        for r in (
            await db.execute(
                select(ExamScore)
                .where(
                    ExamScore.exam_id == exam.id,
                    ExamScore.student_id.in_(student_ids),
                )
                .order_by(ExamScore.id.asc())
                .with_for_update()
            )
        ).scalars().all()
    }

    count = 0
    for item in req.scores:
        if item.score > exam.full_score:
            raise AppError("VALIDATION_ERROR", f"分数不能超过满分 {exam.full_score}", status_code=422)
        row = existing_scores.get(item.student_id)
        if row is None:
            try:
                async with db.begin_nested():
                    new_row = ExamScore(
                        workspace_id=ws_ctx.workspace.id,
                        class_id=exam.class_id,
                        exam_id=exam.id,
                        student_id=item.student_id,
                        score=item.score,
                        comment=item.comment,
                        recorded_by=ws_ctx.user.id,
                        version=1,
                    )
                    db.add(new_row)
                    await db.flush()
                existing_scores[item.student_id] = new_row
            except IntegrityError:
                row = await db_scalar_one_or_none(
                    db,
                    select(ExamScore)
                    .where(ExamScore.exam_id == exam.id, ExamScore.student_id == item.student_id)
                    .with_for_update(),
                )
                if row is None:
                    raise
                row.score = item.score
                row.comment = item.comment
                row.recorded_by = ws_ctx.user.id
                row.version = (row.version or 1) + 1
                existing_scores[item.student_id] = row
        else:
            row.score = item.score
            row.comment = item.comment
            row.recorded_by = ws_ctx.user.id
            row.version = (row.version or 1) + 1
        count += 1
    await db.commit()
    return ok_response({"saved": count}, "成绩已保存", getattr(request.state, "request_id", ""))


@router.get("/exams/{exam_id}/summary")
async def exam_summary(
    exam_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Deterministic exam statistics calculated strictly in backend code (never by LLM)."""
    exam = await db_get(db, Exam, exam_id)
    if exam is None or exam.deleted_at is not None or exam.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考试不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, exam.class_id, require_write=False)

    stmt = (
        select(ExamScore, Student.name, Student.student_no)
        .join(Student, Student.id == ExamScore.student_id)
        .where(
            ExamScore.workspace_id == ws_ctx.workspace.id,
            ExamScore.exam_id == exam.id,
            Student.deleted_at.is_(None),
        )
        .order_by(ExamScore.score.desc())
        .limit(5000)
    )
    rows = (await db.execute(stmt)).all()
    scores = [float(r.score) for r, _, _ in rows]
    total = len(scores)
    avg = round(sum(scores) / total, 2) if total else 0.0
    pass_cnt = sum(1 for s in scores if s >= float(exam.pass_score))
    exc_cnt = sum(1 for s in scores if s >= float(exam.excellent_score))

    return ok_response(
        {
            "exam": {
                "id": str(exam.id),
                "title": exam.title,
                "full_score": float(exam.full_score),
                "pass_score": float(exam.pass_score),
                "excellent_score": float(exam.excellent_score),
            },
            "stats": {
                "count": total,
                "average": avg,
                "highest": max(scores) if total else 0.0,
                "lowest": min(scores) if total else 0.0,
                "pass_rate": round((pass_cnt / total) * 100, 2) if total else 0.0,
                "excellent_rate": round((exc_cnt / total) * 100, 2) if total else 0.0,
            },
            "items": [
                {
                    "student_id": str(r.student_id),
                    "student_name": student_name,
                    "student_no": sno,
                    "score": float(r.score),
                    "comment": r.comment,
                }
                for r, student_name, sno in rows
            ],
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.get("/exams/{exam_id}/scores/export")
async def export_exam_scores(
    exam_id: uuid.UUID,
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
    exam = await db_get(db, Exam, exam_id)
    if exam is None or exam.deleted_at is not None or exam.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "考试不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, exam.class_id, require_write=False)

    stmt = (
        select(ExamScore, Student.name, Student.student_no)
        .join(Student, Student.id == ExamScore.student_id)
        .where(
            ExamScore.workspace_id == ws_ctx.workspace.id,
            ExamScore.exam_id == exam.id,
            Student.deleted_at.is_(None),
        )
        .order_by(ExamScore.score.desc())
        .limit(5000)
    )
    rows = (await db.execute(stmt)).all()
    en = is_english_request(request)
    headers = ["student_no", "name", "score", "comment"] if en else ["学号", "姓名", "成绩", "评语"]
    data_rows = [
        [sno or "", student_name, float(r.score) if r.score is not None else "", r.comment or ""]
        for r, student_name, sno in rows
    ]
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="grade.export_scores",
            entity_type="exam",
            entity_id=str(exam.id),
            details={"format": export_format, "count": len(data_rows)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    file_label = f"{exam.title}-{'Scores' if en else '成绩单'}.{export_format}"
    disposition = build_content_disposition("attachment", file_label, fallback=f"exam_scores.{export_format}")
    import asyncio

    if export_format == "xlsx":
        sheet_label = f"{exam.title[:22]}-{'Scores' if en else '成绩单'}"
        xlsx_bytes = await asyncio.to_thread(build_xlsx_bytes, sheet_label, headers, data_rows)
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


@router.post("/exams/{exam_id}/scores/import")
async def import_exam_scores(
    exam_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    # Validate exam & class write permission first without holding FOR UPDATE during file read/parse (BE-11)
    await enforce_actor_rate_limit(
        request,
        scope="data_import",
        user_id=ws_ctx.user.id,
        workspace_id=ws_ctx.workspace.id,
        user_limit=15,
        workspace_limit=40,
        window_seconds=60,
    )
    ws_id = ws_ctx.workspace.id
    user_id = ws_ctx.user.id
    exam_check = await db_get(db, Exam, exam_id)
    if exam_check is None or exam_check.deleted_at is not None or exam_check.workspace_id != ws_id:
        raise AppError("RESOURCE_NOT_FOUND", "考试不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, exam_check.class_id, require_write=True)
    await db.rollback()

    import asyncio

    raw_bytes = await file.read(10 * 1024 * 1024 + 1)
    if len(raw_bytes) > 10 * 1024 * 1024:
        raise AppError("FILE_TOO_LARGE", "导入表格不能超过 10MB", status_code=413)
    try:
        parsed_rows = await asyncio.to_thread(parse_tabular_upload, raw_bytes, file.filename)
    except AppError:
        raise
    except Exception as exc:
        raise AppError("VALIDATION_ERROR", f"表格解析失败，请确认文件格式正确：{exc}", status_code=422) from exc

    # Acquire FOR UPDATE locks only after file parsing succeeds, ordered deterministically (BE-15)
    exam = await db_scalar_one_or_none(db, select(Exam).where(Exam.id == exam_id).with_for_update())
    if exam is None or exam.deleted_at is not None or exam.workspace_id != ws_id:
        raise AppError("RESOURCE_NOT_FOUND", "考试不存在", status_code=404)

    students = (
        await db.execute(
            select(Student).where(
                Student.workspace_id == ws_id,
                Student.class_id == exam.class_id,
                Student.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    by_no = {(s.student_no or "").strip(): s for s in students if s.student_no}
    by_name_list: dict[str, list[Student]] = {}
    for s in students:
        by_name_list.setdefault(s.name.strip(), []).append(s)

    existing_scores = (
        await db.execute(
            select(ExamScore)
            .where(ExamScore.exam_id == exam.id)
            .order_by(ExamScore.id.asc())
            .with_for_update()
        )
    ).scalars().all()
    existing_by_student = {r.student_id: r for r in existing_scores}

    is_en = get_request_locale() == "en-US"
    imported = 0
    errors: list[dict] = []

    for row_idx, row in enumerate(parsed_rows, start=2):
        sno = (row.get("学号") or row.get("student_no") or "").strip()
        student_name = (row.get("姓名") or row.get("name") or "").strip()
        raw_score = (row.get("成绩") or row.get("分数") or row.get("score") or "").strip()
        comment = (row.get("评语") or row.get("备注") or row.get("comment") or "").strip() or None

        stu = by_no.get(sno) if sno else None
        if stu is None and student_name:
            name_matches = by_name_list.get(student_name) or []
            if len(name_matches) > 1:
                reason = (
                    f"Duplicate student name ({student_name}); please provide student_no"
                    if is_en
                    else f"班级存在同名学生({student_name})，请补充学号以区分"
                )
                errors.append({"row": row_idx, "reason": reason})
                continue
            if len(name_matches) == 1:
                stu = name_matches[0]
        if stu is None:
            empty_label = "empty" if is_en else "空"
            reason = (
                f"Student not found ({sno or student_name or empty_label})"
                if is_en
                else f"未匹配到学生({sno or student_name or empty_label})"
            )
            errors.append({"row": row_idx, "reason": reason})
            continue

        try:
            score_val = Decimal(raw_score)
            if not score_val.is_finite() or score_val < 0 or score_val > exam.full_score:
                raise InvalidOperation()
        except InvalidOperation:
            reason = f"Invalid score ({raw_score})" if is_en else f"成绩无效({raw_score})"
            errors.append({"row": row_idx, "reason": reason})
            continue

        rec = existing_by_student.get(stu.id)
        if rec is None:
            try:
                async with db.begin_nested():
                    rec = ExamScore(
                        workspace_id=ws_id,
                        class_id=exam.class_id,
                        exam_id=exam.id,
                        student_id=stu.id,
                        score=score_val,
                        comment=comment,
                        recorded_by=user_id,
                        version=1,
                    )
                    db.add(rec)
                    await db.flush()
                existing_by_student[stu.id] = rec
            except IntegrityError:
                rec = await db_scalar_one_or_none(
                    db,
                    select(ExamScore)
                    .where(ExamScore.exam_id == exam.id, ExamScore.student_id == stu.id)
                    .with_for_update(),
                )
                if rec is None:
                    raise
                rec.score = score_val
                rec.comment = comment
                rec.recorded_by = user_id
                rec.version = (rec.version or 1) + 1
                existing_by_student[stu.id] = rec
        else:
            rec.score = score_val
            rec.comment = comment
            rec.recorded_by = user_id
            rec.version = (rec.version or 1) + 1
        imported += 1

    await db.commit()
    return ok_response(
        {"imported": imported, "error_count": len(errors), "errors": errors[:20]},
        f"成功导入 {imported} 条成绩",
        getattr(request.state, "request_id", ""),
    )
