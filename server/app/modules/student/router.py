import uuid
from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import (
    WorkspaceContext,
    ensure_class_access,
    get_authorized_class_ids,
    get_workspace_context,
)
from app.core.exceptions import AppError, ok_response
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.core_business import (
    AttendanceRecord,
    AttendanceSession,
    Exam,
    ExamScore,
    LeaveRequest,
    PointRecord,
    Student,
    StudentGuardian,
)
from app.models.extended_business import CommunicationRecord
from app.models.workspace import Classroom
from app.modules.student.report_card_router import router as _report_card_router
from app.modules.student.roster_io_router import router as _roster_io_router

router = APIRouter(tags=["students"])
router.include_router(_report_card_router)
router.include_router(_roster_io_router)


class CreateStudentRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    student_no: str | None = Field(default=None, max_length=32)
    gender: str | None = Field(default=None, pattern=r"^(male|female|other)$")
    birth_date: date | None = None
    group_name: str | None = Field(default=None, max_length=64)
    is_special_attention: bool = False
    special_tags: list[str] = Field(default_factory=list, max_length=20)
    teacher_note: str | None = None


class UpdateStudentRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    student_no: str | None = Field(default=None, max_length=32)
    gender: str | None = Field(default=None, pattern=r"^(male|female|other)$")
    birth_date: date | None = None
    class_id: uuid.UUID | None = None
    group_name: str | None = Field(default=None, max_length=64)
    is_special_attention: bool | None = None
    special_tags: list[str] | None = Field(default=None, max_length=20)
    teacher_note: str | None = None
    status: str | None = Field(default=None, pattern=r"^(active|transferred|graduated)$")


class CreateGuardianRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    relation: str = Field(min_length=1, max_length=32)
    phone: str | None = Field(default=None, max_length=32)
    wechat: str | None = Field(default=None, max_length=64)
    address: str | None = None
    is_primary: bool = False


class UpdateGuardianRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    relation: str | None = Field(default=None, min_length=1, max_length=32)
    phone: str | None = Field(default=None, max_length=32)
    wechat: str | None = Field(default=None, max_length=64)
    address: str | None = None
    is_primary: bool | None = None


def _mask_contact(val: str | None) -> str | None:
    if not val:
        return val
    s = val.strip()
    if len(s) <= 4:
        return "****"
    return f"{s[:3]}****{s[-2:]}"


def _serialize_guardian(g: StudentGuardian, *, mask_contacts: bool = False) -> dict:
    return {
        "id": str(g.id),
        "student_id": str(g.student_id),
        "name": g.name,
        "relation": g.relation,
        "phone": _mask_contact(g.phone) if mask_contacts else g.phone,
        "wechat": _mask_contact(g.wechat) if mask_contacts else g.wechat,
        "address": "（已隐藏）" if (mask_contacts and g.address) else g.address,
        "is_primary": g.is_primary,
    }


def _serialize_student(s: Student) -> dict:
    return {
        "id": str(s.id),
        "workspace_id": str(s.workspace_id),
        "class_id": str(s.class_id),
        "student_no": s.student_no,
        "name": s.name,
        "gender": s.gender,
        "birth_date": s.birth_date.isoformat() if s.birth_date else None,
        "group_name": s.group_name,
        "is_special_attention": s.is_special_attention,
        "special_tags": s.special_tags,
        "teacher_note": s.teacher_note,
        "status": s.status,
        "version": s.version,
    }


@router.get("/classes/{class_id}/students")
async def list_students(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    stmt = (
        select(Student)
        .where(
            Student.workspace_id == ws_ctx.workspace.id,
            Student.class_id == class_id,
            Student.deleted_at.is_(None),
        )
        .order_by(Student.student_no.asc().nulls_last(), Student.name.asc())
    )
    rows = (await db.execute(stmt)).scalars().all()
    return ok_response(
        {"items": [_serialize_student(s) for s in rows]},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/students")
async def create_student(
    class_id: uuid.UUID,
    req: CreateStudentRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    clean_name = req.name.strip()
    if not clean_name:
        raise AppError("VALIDATION_ERROR", "学生姓名不能为空", status_code=422)
    clean_sno = req.student_no.strip() if req.student_no else None
    if clean_sno:
        await db.execute(select(Classroom.id).where(Classroom.id == class_id).with_for_update())
        dup = (
            await db.execute(
                select(Student.id).where(
                    Student.workspace_id == ws_ctx.workspace.id,
                    Student.class_id == class_id,
                    Student.student_no == clean_sno,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AppError("RESOURCE_CONFLICT", f"该班级已存在学号 {clean_sno}", status_code=409)
    student = Student(
        workspace_id=ws_ctx.workspace.id,
        class_id=class_id,
        student_no=clean_sno,
        name=clean_name,
        gender=req.gender,
        birth_date=req.birth_date,
        group_name=req.group_name.strip() if req.group_name else None,
        is_special_attention=req.is_special_attention,
        special_tags=req.special_tags,
        teacher_note=req.teacher_note.strip() if req.teacher_note else None,
    )
    db.add(student)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("RESOURCE_CONFLICT", f"该班级已存在学号 {clean_sno or ''}".strip(), status_code=409) from exc
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="student.create",
            entity_type="student",
            entity_id=str(student.id),
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(_serialize_student(student), "学生已添加", getattr(request.state, "request_id", ""))


@router.patch("/students/{student_id}")
async def update_student(
    student_id: uuid.UUID,
    req: UpdateStudentRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    student = await db_get(db, Student, student_id)
    if student is None or student.deleted_at is not None or student.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, student.class_id, require_write=True)

    changes = req.model_dump(exclude_unset=True)
    for req_field in ("name", "class_id", "is_special_attention", "special_tags", "status"):
        if req_field in changes and changes[req_field] is None:
            raise AppError("VALIDATION_ERROR", f"字段 {req_field} 不能为空 (null)", status_code=422)
    if "name" in changes:
        clean_name = (changes["name"] or "").strip()
        if not clean_name:
            raise AppError("VALIDATION_ERROR", "学生姓名不能为空", status_code=422)
        changes["name"] = clean_name
    if "student_no" in changes:
        changes["student_no"] = changes["student_no"].strip() if changes["student_no"] else None
    if "group_name" in changes:
        changes["group_name"] = changes["group_name"].strip() if changes["group_name"] else None
    if "teacher_note" in changes:
        changes["teacher_note"] = changes["teacher_note"].strip() if changes["teacher_note"] else None

    target_class_id = changes.get("class_id") or student.class_id
    if target_class_id != student.class_id:
        await ensure_class_access(db, ws_ctx, target_class_id, require_write=True)

    target_sno = changes["student_no"] if "student_no" in changes else student.student_no
    if target_sno:
        dup = (
            await db.execute(
                select(Student.id).where(
                    Student.workspace_id == ws_ctx.workspace.id,
                    Student.class_id == target_class_id,
                    Student.student_no == target_sno,
                    Student.id != student.id,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise AppError("RESOURCE_CONFLICT", f"目标班级已存在学号 {target_sno}", status_code=409)

    for field, val in changes.items():
        setattr(student, field, val)
    student.version += 1
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="student.update",
            entity_type="student",
            entity_id=str(student.id),
            details={"fields": sorted(changes.keys())},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("RESOURCE_CONFLICT", f"目标班级已存在学号 {target_sno or ''}".strip(), status_code=409) from exc
    return ok_response(_serialize_student(student), "学生信息已更新", getattr(request.state, "request_id", ""))


@router.delete("/students/{student_id}")
async def delete_student(
    student_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    student = await db_get(db, Student, student_id)
    if student is None or student.deleted_at is not None or student.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, student.class_id, require_write=True)

    now = utcnow()
    student.deleted_at = now
    student.version += 1
    # Cascade soft-delete guardians so minor contact records are not orphaned (H4)
    from sqlalchemy import update as sa_update

    await db.execute(
        sa_update(StudentGuardian)
        .where(
            StudentGuardian.workspace_id == ws_ctx.workspace.id,
            StudentGuardian.student_id == student.id,
            StudentGuardian.deleted_at.is_(None),
        )
        .values(deleted_at=now)
    )
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="student.delete",
            entity_type="student",
            entity_id=str(student.id),
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response({"deleted": True}, "学生已软删除", getattr(request.state, "request_id", ""))


@router.post("/students/{student_id}/anonymize")
async def anonymize_student(
    student_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Irreversibly anonymize student PII and hard-delete guardian contact records (H4, owner/admin only)."""
    if ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可执行彻底匿名化删除", status_code=403)
    student = await db_get(db, Student, student_id)
    if student is None or student.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, student.class_id, require_write=True)

    from app.modules.student.anonymize import anonymize_student_records

    await anonymize_student_records(db, ws_ctx.workspace.id, student)
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="student.anonymize",
            entity_type="student",
            entity_id=str(student.id),
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response({"anonymized": True}, "学生个人信息已彻底匿名化清除", getattr(request.state, "request_id", ""))


@router.post("/students/{student_id}/guardians")
async def add_guardian(
    student_id: uuid.UUID,
    req: CreateGuardianRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    student = await db_get(db, Student, student_id)
    if student is None or student.deleted_at is not None or student.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, student.class_id, require_write=True)

    clean_name = req.name.strip()
    clean_rel = req.relation.strip()
    if not clean_name or not clean_rel:
        raise AppError("VALIDATION_ERROR", "监护人姓名和关系不能为空", status_code=422)

    if req.is_primary:
        # Lock parent Student FOR UPDATE to serialize primary guardian switches (BE-P1-04)
        await db.execute(select(Student.id).where(Student.id == student.id).with_for_update())
        existing = (
            await db.execute(
                select(StudentGuardian)
                .where(
                    StudentGuardian.student_id == student.id,
                    StudentGuardian.deleted_at.is_(None),
                    StudentGuardian.is_primary.is_(True),
                )
                .with_for_update()
            )
        ).scalars().all()
        for item in existing:
            item.is_primary = False

    guardian = StudentGuardian(
        workspace_id=ws_ctx.workspace.id,
        student_id=student.id,
        name=clean_name,
        relation=clean_rel,
        phone=req.phone.strip() if req.phone else None,
        wechat=req.wechat.strip() if req.wechat else None,
        address=req.address.strip() if req.address else None,
        is_primary=req.is_primary,
    )
    db.add(guardian)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("RESOURCE_CONFLICT", "主监护人状态冲突，请重试", status_code=409) from exc
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="student.guardian_create",
            entity_type="student_guardian",
            entity_id=str(guardian.id),
            details={"student_id": str(student.id)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("RESOURCE_CONFLICT", "主监护人状态冲突，请重试", status_code=409) from exc
    return ok_response(
        _serialize_guardian(guardian),
        "监护人已添加",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/guardians/{guardian_id}")
async def update_guardian(
    guardian_id: uuid.UUID,
    req: UpdateGuardianRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    guardian = await db_get(db, StudentGuardian, guardian_id)
    if guardian is None or guardian.deleted_at is not None or guardian.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "监护人不存在", status_code=404)
    student = await db_get(db, Student, guardian.student_id)
    if student is None or student.deleted_at is not None:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, student.class_id, require_write=True)

    changes = req.model_dump(exclude_unset=True)
    for req_field in ("name", "relation", "is_primary"):
        if req_field in changes and changes[req_field] is None:
            raise AppError("VALIDATION_ERROR", f"字段 {req_field} 不能为空 (null)", status_code=422)
    if "name" in changes:
        clean_name = (changes["name"] or "").strip()
        if not clean_name:
            raise AppError("VALIDATION_ERROR", "监护人姓名不能为空", status_code=422)
        changes["name"] = clean_name
    if "relation" in changes:
        clean_rel = (changes["relation"] or "").strip()
        if not clean_rel:
            raise AppError("VALIDATION_ERROR", "监护人关系不能为空", status_code=422)
        changes["relation"] = clean_rel
    for opt_field in ("phone", "wechat", "address"):
        if opt_field in changes:
            changes[opt_field] = changes[opt_field].strip() if changes[opt_field] else None

    if changes.get("is_primary"):
        # Lock parent Student FOR UPDATE to serialize primary guardian switches (BE-P1-04)
        await db.execute(select(Student.id).where(Student.id == guardian.student_id).with_for_update())
        others = (
            await db.execute(
                select(StudentGuardian)
                .where(
                    StudentGuardian.student_id == guardian.student_id,
                    StudentGuardian.id != guardian.id,
                    StudentGuardian.deleted_at.is_(None),
                    StudentGuardian.is_primary.is_(True),
                )
                .with_for_update()
            )
        ).scalars().all()
        for item in others:
            item.is_primary = False

    locked_guardian = await db_scalar_one_or_none(
        db,
        select(StudentGuardian).where(StudentGuardian.id == guardian.id).with_for_update(),
    )
    if locked_guardian is None or locked_guardian.deleted_at is not None:
        raise AppError("RESOURCE_NOT_FOUND", "监护人不存在", status_code=404)
    guardian = locked_guardian
    for field, val in changes.items():
        setattr(guardian, field, val)
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="student.guardian_update",
            entity_type="student_guardian",
            entity_id=str(guardian.id),
            details={"student_id": str(guardian.student_id), "fields": sorted(changes.keys())},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError("RESOURCE_CONFLICT", "主监护人状态冲突，请重试", status_code=409) from exc
    return ok_response(_serialize_guardian(guardian), "监护人信息已更新", getattr(request.state, "request_id", ""))


@router.delete("/guardians/{guardian_id}")
async def delete_guardian(
    guardian_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    guardian = await db_get(db, StudentGuardian, guardian_id)
    if guardian is None or guardian.deleted_at is not None or guardian.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "监护人不存在", status_code=404)
    student = await db_get(db, Student, guardian.student_id)
    if student is None or student.deleted_at is not None:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, student.class_id, require_write=True)

    guardian.deleted_at = utcnow()
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="student.guardian_delete",
            entity_type="student_guardian",
            entity_id=str(guardian.id),
            details={"student_id": str(guardian.student_id)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response({"deleted": True}, "监护人已删除", getattr(request.state, "request_id", ""))


@router.get("/students/{student_id}/profile")
async def get_student_profile(
    student_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Fail-closed 360° student profile aggregating guardians, attendance, leaves, points, exam trends, and communications."""
    student = await db_get(db, Student, student_id)
    if student is None or student.deleted_at is not None or student.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在或无权访问", status_code=404)
    await ensure_class_access(db, ws_ctx, student.class_id, require_write=False)

    guardians = (
        await db.execute(
            select(StudentGuardian)
            .where(
                StudentGuardian.workspace_id == ws_ctx.workspace.id,
                StudentGuardian.student_id == student.id,
                StudentGuardian.deleted_at.is_(None),
            )
            .order_by(StudentGuardian.is_primary.desc(), StudentGuardian.created_at.asc())
        )
    ).scalars().all()

    from sqlalchemy import func as sa_func

    att_agg_rows = (
        await db.execute(
            select(AttendanceRecord.status, sa_func.count(AttendanceRecord.id))
            .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
            .where(
                AttendanceRecord.workspace_id == ws_ctx.workspace.id,
                AttendanceRecord.student_id == student.id,
                AttendanceRecord.class_id == student.class_id,
                AttendanceRecord.deleted_at.is_(None),
                AttendanceSession.deleted_at.is_(None),
            )
            .group_by(AttendanceRecord.status)
        )
    ).all()
    att_summary = {"present": 0, "absent": 0, "late": 0, "leave": 0, "early_leave": 0}
    for st_key, cnt in att_agg_rows:
        if st_key in att_summary:
            att_summary[st_key] = int(cnt or 0)

    leaves = (
        await db.execute(
            select(LeaveRequest)
            .where(
                LeaveRequest.workspace_id == ws_ctx.workspace.id,
                LeaveRequest.student_id == student.id,
                LeaveRequest.class_id == student.class_id,
                LeaveRequest.deleted_at.is_(None),
            )
            .order_by(LeaveRequest.created_at.desc())
            .limit(15)
        )
    ).scalars().all()

    points = (
        await db.execute(
            select(PointRecord)
            .where(
                PointRecord.workspace_id == ws_ctx.workspace.id,
                PointRecord.student_id == student.id,
                PointRecord.class_id == student.class_id,
            )
            .order_by(PointRecord.created_at.desc())
            .limit(30)
        )
    ).scalars().all()
    points_total = int(
        (
            await db.execute(
                select(sa_func.coalesce(sa_func.sum(PointRecord.delta), 0)).where(
                    PointRecord.workspace_id == ws_ctx.workspace.id,
                    PointRecord.student_id == student.id,
                    PointRecord.class_id == student.class_id,
                    PointRecord.is_voided.is_(False),
                )
            )
        ).scalar_one()
        or 0
    )
    auth_cls_ids = await get_authorized_class_ids(db, ws_ctx)
    ws_pts_conds = [
        PointRecord.workspace_id == ws_ctx.workspace.id,
        PointRecord.student_id == student.id,
        PointRecord.is_voided.is_(False),
    ]
    if auth_cls_ids is not None:
        ws_pts_conds.append(PointRecord.class_id.in_(auth_cls_ids))
    workspace_points_total = int(
        (
            await db.execute(
                select(sa_func.coalesce(sa_func.sum(PointRecord.delta), 0)).where(*ws_pts_conds)
            )
        ).scalar_one()
        or 0
    )

    score_rows = (
        await db.execute(
            select(ExamScore, Exam)
            .join(Exam, Exam.id == ExamScore.exam_id)
            .where(
                ExamScore.workspace_id == ws_ctx.workspace.id,
                ExamScore.student_id == student.id,
                ExamScore.class_id == student.class_id,
                Exam.deleted_at.is_(None),
            )
            .order_by(Exam.exam_date.asc().nulls_last(), Exam.created_at.asc())
        )
    ).all()

    comms = (
        await db.execute(
            select(CommunicationRecord)
            .where(
                CommunicationRecord.workspace_id == ws_ctx.workspace.id,
                CommunicationRecord.student_id == student.id,
                CommunicationRecord.class_id == student.class_id,
            )
            .order_by(CommunicationRecord.communicated_at.desc())
            .limit(15)
        )
    ).scalars().all()

    # M4: Audit sensitive student profile reads without logging PII values; mask contacts for viewers
    is_viewer = ws_ctx.membership.role == "viewer"
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="student.profile_view",
            entity_type="student",
            entity_id=str(student.id),
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()

    return ok_response(
        {
            "student": _serialize_student(student),
            "guardians": [_serialize_guardian(g, mask_contacts=is_viewer) for g in guardians],
            "attendance_summary": att_summary,
            "leaves": [
                {
                    "id": str(lv.id),
                    "leave_type": lv.leave_type,
                    "status": lv.status,
                    "reason": lv.reason,
                    "start_at": lv.start_at.isoformat(),
                    "end_at": lv.end_at.isoformat(),
                }
                for lv in leaves
            ],
            "points_total": points_total,
            "workspace_points_total": workspace_points_total,
            "point_records": [
                {
                    "id": str(p.id),
                    "delta": p.delta,
                    "reason": p.reason,
                    "is_voided": p.is_voided,
                    "created_at": p.created_at.isoformat(),
                }
                for p in points[:15]
            ],
            "score_trends": [
                {
                    "exam_id": str(ex.id),
                    "exam_title": ex.title,
                    "exam_date": ex.exam_date.isoformat() if ex.exam_date else None,
                    "score": float(sc.score) if sc.score is not None else None,
                    "full_score": float(ex.full_score),
                    "is_absent": sc.score is None,
                }
                for sc, ex in score_rows
            ],
            "communications": [
                {
                    "id": str(c.id),
                    "channel": c.channel,
                    "content": c.summary,
                    "outcome": c.result,
                    "communicated_at": c.communicated_at.isoformat(),
                }
                for c in comms
            ],
        },
        "success",
        getattr(request.state, "request_id", ""),
    )
