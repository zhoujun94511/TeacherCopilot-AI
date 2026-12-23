import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.guardrails import redact_minor_pii
from app.core.config import get_settings
from app.core.database import db_get
from app.core.dependencies import WorkspaceContext, ensure_class_access
from app.models.ai import AITask, AITaskResult
from app.models.base import utcnow
from app.models.core_business import (
    AttendanceRecord,
    AttendanceSession,
    Exam,
    ExamScore,
    LeaveRequest,
    PointRecord,
    Student,
)
from app.models.extended_business import Homework, HomeworkSubmission


def _safe_float(val: Any) -> float:
    try:
        return float(val or 0)
    except (ValueError, TypeError):
        return 0.0


async def _build_recent_exams_summary(db: AsyncSession, class_id: uuid.UUID) -> tuple[str, str]:
    recent_exams = (
        await db.execute(
            select(Exam)
            .where(Exam.class_id == class_id, Exam.deleted_at.is_(None))
            .order_by(Exam.exam_date.desc(), Exam.created_at.desc())
            .limit(3)
        )
    ).scalars().all()
    if not recent_exams:
        return "暂无考试记录", ""

    exam_ids = [e.id for e in recent_exams]
    score_rows = (
        await db.execute(
            select(ExamScore.exam_id, ExamScore.score)
            .join(Student, Student.id == ExamScore.student_id)
            .where(ExamScore.exam_id.in_(exam_ids), Student.deleted_at.is_(None))
        )
    ).all()
    scores_by_exam: dict[uuid.UUID, list[float]] = {}
    for eid, sc in score_rows:
        scores_by_exam.setdefault(eid, []).append(float(sc))

    latest_exam = recent_exams[0]
    latest_vals = scores_by_exam.get(latest_exam.id, [])
    if latest_vals:
        avg = sum(latest_vals) / len(latest_vals)
        pass_cnt = sum(1 for v in latest_vals if v >= float(latest_exam.pass_score))
        below_80 = sum(1 for v in latest_vals if v < float(latest_exam.full_score) * 0.8)
        exam_line = (
            f"最近考试《{latest_exam.title}》（{latest_exam.subject}，满分{float(latest_exam.full_score):.0f}）："
            f"实考{len(latest_vals)}人，均分{avg:.1f}，最高{max(latest_vals):.1f}，最低{min(latest_vals):.1f}，"
            f"及格率{pass_cnt / len(latest_vals) * 100:.0f}%，80%以下{below_80}人"
        )
    else:
        exam_line = f"最近考试《{latest_exam.title}》（{latest_exam.subject}），暂未录入成绩"

    trend_parts: list[str] = []
    for ex in reversed(recent_exams):
        vals = scores_by_exam.get(ex.id, [])
        if vals:
            ex_avg = sum(vals) / len(vals)
            ex_pass = sum(1 for v in vals if v >= float(ex.pass_score)) / len(vals) * 100
            trend_parts.append(f"《{ex.title}》({ex.exam_date.isoformat()})均分{ex_avg:.1f}/及格率{ex_pass:.0f}%")
        else:
            trend_parts.append(f"《{ex.title}》({ex.exam_date.isoformat()})未录分")
    trend_line = " → ".join(trend_parts) if len(trend_parts) >= 2 else ""
    return exam_line, trend_line


async def _build_homework_stats_line(db: AsyncSession, class_id: uuid.UUID) -> str:
    recent_hws = (
        await db.execute(
            select(Homework.id, Homework.title, Homework.subject)
            .where(Homework.class_id == class_id, Homework.deleted_at.is_(None))
            .order_by(Homework.created_at.desc())
            .limit(3)
        )
    ).all()
    if not recent_hws:
        return "暂无"

    hw_ids = [hid for hid, _, _ in recent_hws]
    sub_rows = (
        await db.execute(
            select(HomeworkSubmission.homework_id, HomeworkSubmission.status, func.count(HomeworkSubmission.id))
            .join(Student, Student.id == HomeworkSubmission.student_id)
            .where(HomeworkSubmission.homework_id.in_(hw_ids), Student.deleted_at.is_(None))
            .group_by(HomeworkSubmission.homework_id, HomeworkSubmission.status)
        )
    ).all()
    stats_map: dict[uuid.UUID, dict[str, int]] = {}
    for hid, st, cnt in sub_rows:
        bucket = stats_map.setdefault(hid, {"done": 0, "unsubmitted": 0})
        if st in ("submitted", "graded"):
            bucket["done"] += int(cnt or 0)
        else:
            bucket["unsubmitted"] += int(cnt or 0)

    parts: list[str] = []
    for hid, title, subj in recent_hws:
        st_info = stats_map.get(hid)
        if st_info:
            total = st_info["done"] + st_info["unsubmitted"]
            parts.append(f"{title}({subj}, 已交{st_info['done']}/{total}, 未交{st_info['unsubmitted']}人)")
        else:
            parts.append(f"{title}({subj})")
    return "；".join(parts)


async def _build_wrong_question_hotspots(
    db: AsyncSession, workspace_id: uuid.UUID, class_id: uuid.UUID
) -> str:
    rows = (
        await db.execute(
            select(AITaskResult.raw_ai_output, AITaskResult.teacher_edited_output, Exam.title)
            .join(AITask, AITask.id == AITaskResult.task_id)
            .outerjoin(Exam, (AITask.source_type == "exam") & (Exam.id == AITask.source_id) & Exam.deleted_at.is_(None))
            .where(
                AITask.workspace_id == workspace_id,
                AITask.class_id == class_id,
                AITask.status == "completed",
            )
            .order_by(AITask.created_at.desc())
            .limit(80)
        )
    ).all()
    counts: dict[tuple[str, str], dict[str, Any]] = {}
    for raw_out, edited_out, ex_title in rows:
        src = edited_out if isinstance(edited_out, dict) and edited_out.get("questions") else raw_out
        if not isinstance(src, dict):
            continue
        for q in src.get("questions") or []:
            if not isinstance(q, dict):
                continue
            full_s = _safe_float(q.get("full_score"))
            score_s = _safe_float(q.get("score"))
            if full_s <= 0 or score_s >= full_s:
                continue
            q_no = str(q.get("question_no") or q.get("no") or "?")
            label = ex_title or "测验"
            bucket = counts.setdefault(
                (label, q_no),
                {
                    "exam": label,
                    "q_no": q_no,
                    "count": 0,
                    "reason": str(q.get("comment") or q.get("reason") or "")[:40],
                },
            )
            bucket["count"] += 1
    if not counts:
        return ""
    top3 = sorted(counts.values(), key=lambda x: -x["count"])[:3]
    return "；".join(
        f"《{item['exam']}》第{item['q_no']}题(错{item['count']}人{('·' + item['reason']) if item['reason'] else ''})"
        for item in top3
    )


async def build_class_context_block(
    db: AsyncSession,
    ws_ctx: WorkspaceContext,
    class_id: uuid.UUID,
    student_id: uuid.UUID | None = None,
) -> str:
    """Assemble real, PII-redacted class/student context for AI grounding (Fail-Closed RBAC)."""
    classroom = await ensure_class_access(db, ws_ctx, class_id, require_write=False)

    student_count = int(
        (
            await db.execute(
                select(func.count(Student.id)).where(
                    Student.class_id == class_id,
                    Student.deleted_at.is_(None),
                )
            )
        ).scalar_one()
    )

    pending_leaves = int(
        (
            await db.execute(
                select(func.count(LeaveRequest.id))
                .join(Student, Student.id == LeaveRequest.student_id)
                .where(
                    LeaveRequest.class_id == class_id,
                    LeaveRequest.status == "pending",
                    LeaveRequest.deleted_at.is_(None),
                    Student.deleted_at.is_(None),
                )
            )
        ).scalar_one()
    )

    since_date = (utcnow() - timedelta(days=14)).date()
    anomaly_rows = (
        await db.execute(
            select(AttendanceRecord.status, func.count(AttendanceRecord.id))
            .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
            .where(
                AttendanceRecord.class_id == class_id,
                AttendanceRecord.deleted_at.is_(None),
                AttendanceSession.deleted_at.is_(None),
                AttendanceSession.session_date >= since_date,
                AttendanceRecord.status != "present",
            )
            .group_by(AttendanceRecord.status)
        )
    ).all()
    anomaly_summary = ", ".join(f"{st}:{cnt}" for st, cnt in anomaly_rows) if anomaly_rows else "无异常"

    exam_line, trend_line = await _build_recent_exams_summary(db, class_id)
    hw_line = await _build_homework_stats_line(db, class_id)
    hotspots_line = await _build_wrong_question_hotspots(db, ws_ctx.workspace.id, class_id)

    lines = [
        "[当前班级实时教学数据上下文 - 请优先基于以下真实数据作答，勿编造未提供数字]",
        f"- 班级：{classroom.name}（{classroom.grade_level or '未设年级'}），在籍学生 {student_count} 人",
        f"- 待审批请假：{pending_leaves} 条；近14天考勤非全勤统计：{anomaly_summary}",
        f"- 成绩概况：{exam_line}",
    ]
    if trend_line:
        lines.append(f"- 近期考试趋势：{trend_line}")
    lines.append(f"- 近期作业与未交统计：{hw_line}")
    if hotspots_line:
        lines.append(f"- 高频错题热点：{hotspots_line}")

    if student_id is not None:
        stu = await db_get(db, Student, student_id)
        if stu is not None and stu.deleted_at is None and stu.class_id == class_id and stu.workspace_id == ws_ctx.workspace.id:
            pt_sum = (
                await db.execute(
                    select(func.coalesce(func.sum(PointRecord.delta), 0)).where(
                        PointRecord.workspace_id == ws_ctx.workspace.id,
                        PointRecord.class_id == class_id,
                        PointRecord.student_id == stu.id,
                        PointRecord.is_voided.is_(False),
                    )
                )
            ).scalar_one()
            stu_scores = (
                await db.execute(
                    select(Exam.title, ExamScore.score)
                    .join(Exam, Exam.id == ExamScore.exam_id)
                    .where(
                        ExamScore.workspace_id == ws_ctx.workspace.id,
                        ExamScore.class_id == class_id,
                        ExamScore.student_id == stu.id,
                        Exam.deleted_at.is_(None),
                    )
                    .order_by(Exam.exam_date.desc())
                    .limit(3)
                )
            ).all()
            sc_txt = "、".join(f"{t}:{float(v):.1f}" for t, v in stu_scores) if stu_scores else "暂无"
            share_identity = get_settings().ai_send_student_identity
            who = f"{stu.name}（学号{stu.student_no or '-'}）" if share_identity else "（姓名已隐去，请称“该学生”）"
            lines.append(f"- 指定学生：{who}，累计积分 {int(pt_sum)}，近期成绩：{sc_txt}")
            if share_identity and stu.teacher_note:
                lines.append(f"- 教师备注：{stu.teacher_note[:200]}")

    return redact_minor_pii("\n".join(lines))
