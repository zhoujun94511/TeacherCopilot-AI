import time
import uuid
from collections import OrderedDict
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.dependencies import WorkspaceContext, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.models.ai import AITask
from app.models.base import utcnow
from app.models.core_business import AttendanceSession, ClassSchedule, Exam, LeaveRequest, Student
from app.models.workspace import ClassMember, Classroom

router = APIRouter(tags=["dashboard"])

_DASHBOARD_CACHE_TTL_SECONDS = 5.0
_DASHBOARD_CACHE_MAX_ENTRIES = 512
_dashboard_cache: OrderedDict[tuple[str, str, str, str], tuple[float, dict[str, Any]]] = OrderedDict()


def clear_dashboard_summary_cache() -> None:
    _dashboard_cache.clear()


def _get_cached_summary(cache_key: tuple[str, str, str, str]) -> dict[str, Any] | None:
    entry = _dashboard_cache.get(cache_key)
    if entry is None:
        return None
    exp, payload = entry
    if exp <= time.monotonic():
        _dashboard_cache.pop(cache_key, None)
        return None
    _dashboard_cache.move_to_end(cache_key)
    return payload


def _set_cached_summary(cache_key: tuple[str, str, str, str], payload: dict[str, Any]) -> None:
    now = time.monotonic()
    if len(_dashboard_cache) >= _DASHBOARD_CACHE_MAX_ENTRIES:
        stale = [k for k, (exp, _) in _dashboard_cache.items() if exp <= now]
        for k in stale:
            _dashboard_cache.pop(k, None)
        while len(_dashboard_cache) >= _DASHBOARD_CACHE_MAX_ENTRIES:
            _dashboard_cache.popitem(last=False)
    _dashboard_cache[cache_key] = (now + _DASHBOARD_CACHE_TTL_SECONDS, payload)
    _dashboard_cache.move_to_end(cache_key)


@router.get("/dashboard/summary")
async def dashboard_summary(
    request: Request,
    class_id: uuid.UUID | None = Query(default=None),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role in ("owner", "admin"):
        cls_rows = (
            await db.execute(
                select(Classroom.id, Classroom.name).where(
                    Classroom.workspace_id == ws_ctx.workspace.id,
                    Classroom.deleted_at.is_(None),
                )
            )
        ).all()
    else:
        cls_rows = (
            await db.execute(
                select(Classroom.id, Classroom.name)
                .join(ClassMember, ClassMember.class_id == Classroom.id)
                .where(
                    ClassMember.workspace_id == ws_ctx.workspace.id,
                    ClassMember.user_id == ws_ctx.user.id,
                    Classroom.deleted_at.is_(None),
                )
            )
        ).all()

    all_cls_ids = [r[0] for r in cls_rows]
    cls_name_map = {r[0]: r[1] for r in cls_rows}
    if class_id is not None and class_id not in all_cls_ids:
        raise AppError("PERMISSION_DENIED", "无权访问该班级看板数据", status_code=403)
    cls_ids = [class_id] if class_id is not None else all_cls_ids

    use_cache = not get_settings().app_env.startswith("test")
    scope_sig = ",".join(sorted(str(cid) for cid in cls_ids))
    cache_key = (
        str(ws_ctx.workspace.id),
        str(ws_ctx.user.id),
        ws_ctx.membership.role,
        f"{class_id or ''}:{scope_sig}",
    )
    if use_cache:
        cached = _get_cached_summary(cache_key)
        if cached is not None:
            return ok_response(cached, "success", getattr(request.state, "request_id", ""))

    if not cls_ids:
        return ok_response(
            {
                "class_count": len(all_cls_ids),
                "student_count": 0,
                "today_attendance_sessions": 0,
                "pending_leaves": 0,
                "exam_count": 0,
                "pending_ai_review_count": 0,
                "today_schedules": [],
                "recent_pending_leaves": [],
                "caller_role": ws_ctx.membership.role,
            },
            "success",
            getattr(request.state, "request_id", ""),
        )

    today = utcnow().astimezone().date()
    student_count = (
        await db.execute(
            select(func.count(Student.id)).where(
                Student.class_id.in_(cls_ids), Student.deleted_at.is_(None)
            )
        )
    ).scalar_one()
    today_sessions = (
        await db.execute(
            select(func.count(AttendanceSession.id)).where(
                AttendanceSession.class_id.in_(cls_ids),
                AttendanceSession.session_date == today,
                AttendanceSession.deleted_at.is_(None),
            )
        )
    ).scalar_one()
    pending_leaves = (
        await db.execute(
            select(func.count(LeaveRequest.id))
            .join(Student, Student.id == LeaveRequest.student_id)
            .where(
                LeaveRequest.class_id.in_(cls_ids),
                LeaveRequest.status == "pending",
                LeaveRequest.deleted_at.is_(None),
                Student.deleted_at.is_(None),
            )
        )
    ).scalar_one()
    exam_count = (
        await db.execute(
            select(func.count(Exam.id)).where(Exam.class_id.in_(cls_ids), Exam.deleted_at.is_(None))
        )
    ).scalar_one()
    if class_id is not None:
        ai_class_filter = AITask.class_id == class_id
    elif ws_ctx.membership.role in ("owner", "admin"):
        ai_class_filter = AITask.class_id.in_(cls_ids) | AITask.class_id.is_(None)
    else:
        ai_class_filter = AITask.class_id.in_(cls_ids) | (
            AITask.class_id.is_(None) & (AITask.created_by == ws_ctx.user.id)
        )
    pending_ai_reviews = (
        await db.execute(
            select(func.count(AITask.id)).where(
                AITask.workspace_id == ws_ctx.workspace.id,
                AITask.status == "review_required",
                ai_class_filter,
            )
        )
    ).scalar_one()

    schedule_rows = (
        await db.execute(
            select(ClassSchedule)
            .where(
                ClassSchedule.class_id.in_(cls_ids),
                ClassSchedule.week_day == today.isoweekday(),
                ClassSchedule.deleted_at.is_(None),
            )
            .order_by(ClassSchedule.period.asc())
            .limit(12)
        )
    ).scalars().all()

    leave_rows = (
        await db.execute(
            select(LeaveRequest, Student.name)
            .join(Student, Student.id == LeaveRequest.student_id)
            .where(
                LeaveRequest.class_id.in_(cls_ids),
                LeaveRequest.status == "pending",
                LeaveRequest.deleted_at.is_(None),
                Student.deleted_at.is_(None),
            )
            .order_by(LeaveRequest.created_at.desc())
            .limit(5)
        )
    ).all()

    payload = {
        "class_count": len(all_cls_ids),
        "student_count": int(student_count),
        "today_attendance_sessions": int(today_sessions),
        "pending_leaves": int(pending_leaves),
        "exam_count": int(exam_count),
        "pending_ai_review_count": int(pending_ai_reviews),
        "today_schedules": [
            {
                "id": str(s.id),
                "class_id": str(s.class_id),
                "class_name": cls_name_map.get(s.class_id, ""),
                "period": s.period,
                "subject": s.subject,
                "teacher_name": s.teacher_name,
                "room": s.room,
            }
            for s in schedule_rows
        ],
        "recent_pending_leaves": [
            {
                "id": str(lv.id),
                "class_id": str(lv.class_id),
                "class_name": cls_name_map.get(lv.class_id, ""),
                "student_name": stu_name,
                "leave_type": lv.leave_type,
                "reason": lv.reason,
                "start_at": lv.start_at.isoformat(),
                "end_at": lv.end_at.isoformat(),
            }
            for lv, stu_name in leave_rows
        ],
        "caller_role": ws_ctx.membership.role,
    }
    if use_cache:
        _set_cached_summary(cache_key, payload)
    return ok_response(
        payload,
        "success",
        getattr(request.state, "request_id", ""),
    )
