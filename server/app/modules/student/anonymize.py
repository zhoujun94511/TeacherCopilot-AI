"""Shared student PII anonymization helper used by manual API and periodic retention sweep (H4)."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get
from app.models.ai import AITask
from app.models.base import utcnow
from app.models.core_business import (
    AttendanceRecord,
    LeaveRequest,
    PointRecord,
    Student,
    StudentGuardian,
)
from app.models.extended_business import (
    CommunicationFollowup,
    CommunicationRecord,
    EvaluationRecord,
    HomeworkSubmission,
    RecitationRecord,
)
from app.models.sync import SyncChange
from app.models.workspace import Classroom
from app.modules.student.report_card_router import revoke_shares_for_student


async def anonymize_student_records(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    student: Student,
) -> None:
    """Irreversibly scrub student PII across student profile, guardians, and related teaching records."""
    now = utcnow()
    student.name = "已注销学生"
    student.student_no = None
    student.gender = None
    student.birth_date = None
    student.group_name = None
    student.teacher_note = None
    student.special_tags = []
    student.is_special_attention = False
    student.deleted_at = student.deleted_at or now
    student.version += 1

    # 1. Hard-delete guardian contact records
    await db.execute(
        delete(StudentGuardian).where(
            StudentGuardian.workspace_id == workspace_id,
            StudentGuardian.student_id == student.id,
        )
    )

    # 2. Scrub free-text fields in related attendance, leave, points, communication, evaluation, homework, recitation
    await db.execute(
        update(LeaveRequest)
        .where(LeaveRequest.workspace_id == workspace_id, LeaveRequest.student_id == student.id)
        .values(reason="（已匿名化）")
    )
    comm_ids = list(
        (
            await db.execute(
                select(CommunicationRecord.id).where(
                    CommunicationRecord.workspace_id == workspace_id,
                    CommunicationRecord.student_id == student.id,
                )
            )
        ).scalars().all()
    )
    if comm_ids:
        await db.execute(
            delete(CommunicationFollowup).where(
                CommunicationFollowup.workspace_id == workspace_id,
                CommunicationFollowup.communication_id.in_(comm_ids),
            )
        )
    await db.execute(
        update(CommunicationRecord)
        .where(CommunicationRecord.workspace_id == workspace_id, CommunicationRecord.student_id == student.id)
        .values(summary="（已匿名化）", result=None)
    )
    await db.execute(
        update(EvaluationRecord)
        .where(EvaluationRecord.workspace_id == workspace_id, EvaluationRecord.student_id == student.id)
        .values(teacher_comment=None)
    )
    await db.execute(
        update(PointRecord)
        .where(PointRecord.workspace_id == workspace_id, PointRecord.student_id == student.id)
        .values(reason="（已匿名化）")
    )
    await db.execute(
        update(HomeworkSubmission)
        .where(HomeworkSubmission.workspace_id == workspace_id, HomeworkSubmission.student_id == student.id)
        .values(feedback=None)
    )
    await db.execute(
        update(RecitationRecord)
        .where(RecitationRecord.workspace_id == workspace_id, RecitationRecord.student_id == student.id)
        .values(remark=None)
    )
    await db.execute(
        update(AttendanceRecord)
        .where(AttendanceRecord.workspace_id == workspace_id, AttendanceRecord.student_id == student.id)
        .values(remark=None)
    )

    # 3. Decouple AI tasks linked to this student & clear sync change snapshots for student entity
    await db.execute(
        update(AITask)
        .where(AITask.workspace_id == workspace_id, AITask.student_id == student.id)
        .values(student_id=None)
    )
    await db.execute(
        delete(SyncChange).where(
            SyncChange.workspace_id == workspace_id,
            SyncChange.entity_id == student.id,
        )
    )

    # 4. Remove student from classroom seat layout JSON
    cls_row = await db_get(db, Classroom, student.class_id)
    if cls_row is not None and isinstance(cls_row.seat_layout, dict):
        seats = cls_row.seat_layout.get("seats")
        if isinstance(seats, list):
            stu_str = str(student.id)
            cleaned_seats = [
                {**s, "student_id": None} if isinstance(s, dict) and str(s.get("student_id") or "") == stu_str else s
                for s in seats
            ]
            cls_row.seat_layout = {**cls_row.seat_layout, "seats": cleaned_seats}

    # 5. Revoke active in-memory/Redis report card shares for this student
    await revoke_shares_for_student(workspace_id, student.id)
