import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import WorkspaceContext, ensure_class_access, get_workspace_context
from app.core.exceptions import AppError, ok_response
from app.core.rate_limit import enforce_actor_rate_limit
from app.core.spreadsheet import (
    CSV_MEDIA_TYPE,
    build_content_disposition,
    build_csv_bytes,
    is_english_request,
)
from app.models.ai import AITask, AITaskResult
from app.models.audit import AuditLog
from app.models.core_business import Exam, Student
from app.models.extended_business import Homework, HomeworkSubmission

router = APIRouter()


class GeneratePracticeRequest(BaseModel):
    exam_id: uuid.UUID | None = None
    student_id: uuid.UUID | None = None
    title: str = Field(default="", max_length=120)
    subject: str = Field(default="", max_length=64)
    question_nos: list[str] = Field(default_factory=list, max_length=100)
    include_unconfirmed: bool = False


def _safe_float(val: Any) -> float:
    try:
        return float(val or 0)
    except (ValueError, TypeError):
        return 0.0


def _extract_questions_from_outputs(raw_ai_output: Any, teacher_edited_output: Any) -> list[dict[str, Any]]:
    edited = teacher_edited_output if isinstance(teacher_edited_output, dict) else None
    raw = raw_ai_output if isinstance(raw_ai_output, dict) else None
    raw_qs = (raw or {}).get("questions") or []
    edited_qs = (edited or {}).get("questions") or []
    if not edited_qs:
        return [q for q in raw_qs if isinstance(q, dict)]
    raw_stems = {
        str(q.get("question_no") or q.get("no") or ""): str(q.get("question") or q.get("stem") or "").strip()
        for q in raw_qs
        if isinstance(q, dict)
    }
    merged: list[dict[str, Any]] = []
    for q in edited_qs:
        if not isinstance(q, dict):
            continue
        q_no = str(q.get("question_no") or q.get("no") or "")
        if not (q.get("question") or q.get("stem")) and raw_stems.get(q_no):
            q_copy = dict(q)
            q_copy["question"] = raw_stems[q_no]
            merged.append(q_copy)
        else:
            merged.append(q)
    return merged


async def _collect_wrong_questions(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    class_id: uuid.UUID,
    *,
    exam_id: uuid.UUID | None = None,
    student_id: uuid.UUID | None = None,
    include_unconfirmed: bool = False,
    limit: int = 500,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    statuses = ("review_required", "completed") if include_unconfirmed else ("completed",)
    stmt = (
        select(
            AITask.id,
            AITask.source_id,
            AITask.student_id,
            AITaskResult.raw_ai_output,
            AITaskResult.teacher_edited_output,
            Student.name,
            Student.student_no,
            Exam.title,
            Exam.subject,
        )
        .join(AITaskResult, AITaskResult.task_id == AITask.id)
        .outerjoin(Student, (Student.id == AITask.student_id) & Student.deleted_at.is_(None))
        .outerjoin(Exam, (AITask.source_type == "exam") & (Exam.id == AITask.source_id) & Exam.deleted_at.is_(None))
        .where(
            AITask.workspace_id == workspace_id,
            AITask.class_id == class_id,
            AITask.status.in_(statuses),
            or_(AITask.student_id.is_(None), Student.id.is_not(None)),
            or_(AITask.source_type != "exam", AITask.source_id.is_(None), Exam.id.is_not(None)),
        )
        .order_by(AITask.created_at.desc())
        .limit(limit)
    )
    if exam_id is not None:
        stmt = stmt.where(AITask.source_type == "exam", AITask.source_id == exam_id)
    if student_id is not None:
        stmt = stmt.where(AITask.student_id == student_id)

    rows = (await db.execute(stmt)).all()
    agg: dict[tuple[str, str], dict[str, Any]] = {}
    student_items: list[dict[str, Any]] = []

    for task_id_val, source_id_val, student_id_val, raw_out, edited_out, stu_name, stu_no, ex_title, ex_subject in rows:
        qs = _extract_questions_from_outputs(raw_out, edited_out)
        for q in qs:
            full_s = _safe_float(q.get("full_score"))
            score_s = _safe_float(q.get("score"))
            if full_s <= 0 or score_s >= full_s:
                continue
            q_no = str(q.get("question_no") or q.get("no") or "?")
            stem = str(q.get("question") or q.get("stem") or "").strip()
            ex_key = str(source_id_val or task_id_val)
            ex_label = ex_title or "测验"
            subj_label = ex_subject or "综合"
            std_ans = str(q.get("standard_answer") or q.get("reference_answer") or "")
            comment = str(q.get("comment") or q.get("reason") or "")
            stu_ans = str(q.get("student_answer") or "")

            bucket = agg.setdefault(
                (ex_key, q_no),
                {
                    "exam_id": str(source_id_val) if source_id_val else None,
                    "exam_title": ex_label,
                    "subject": subj_label,
                    "question_no": q_no,
                    "question": stem,
                    "stem": stem,
                    "full_score": full_s,
                    "standard_answer": std_ans,
                    "wrong_count": 0,
                    "score_sum": 0.0,
                    "sample_reasons": [],
                    "students": [],
                },
            )
            bucket["wrong_count"] += 1
            bucket["score_sum"] += score_s
            if not bucket["question"] and stem:
                bucket["question"] = stem
                bucket["stem"] = stem
            if not bucket["standard_answer"] and std_ans:
                bucket["standard_answer"] = std_ans
            if comment and comment not in bucket["sample_reasons"] and len(bucket["sample_reasons"]) < 3:
                bucket["sample_reasons"].append(comment)
            if stu_name and stu_name not in bucket["students"]:
                bucket["students"].append(stu_name)

            student_items.append(
                {
                    "task_id": str(task_id_val),
                    "exam_title": ex_label,
                    "subject": subj_label,
                    "student_id": str(student_id_val) if student_id_val else None,
                    "student_name": stu_name or "",
                    "student_no": stu_no or "",
                    "question_no": q_no,
                    "question": stem,
                    "stem": stem,
                    "score": score_s,
                    "full_score": full_s,
                    "student_answer": stu_ans,
                    "standard_answer": std_ans,
                    "comment": comment,
                }
            )

    summary_items = []
    for b in agg.values():
        cnt = b["wrong_count"]
        avg_score = round(b["score_sum"] / cnt, 2) if cnt else 0.0
        rate = round(avg_score / b["full_score"] * 100, 1) if b["full_score"] > 0 else 0.0
        summary_items.append(
            {
                "exam_id": b["exam_id"],
                "exam_title": b["exam_title"],
                "subject": b["subject"],
                "question_no": b["question_no"],
                "question": b["question"],
                "stem": b["stem"],
                "full_score": b["full_score"],
                "wrong_count": cnt,
                "avg_score": avg_score,
                "score_rate": rate,
                "standard_answer": b["standard_answer"],
                "sample_reasons": b["sample_reasons"],
                "students": b["students"][:10],
            }
        )
    summary_items.sort(key=lambda x: (-x["wrong_count"], x["score_rate"]))
    return summary_items, student_items


@router.get("/classes/{class_id}/wrong-questions")
async def list_class_wrong_questions(
    class_id: uuid.UUID,
    request: Request,
    exam_id: uuid.UUID | None = Query(default=None),
    student_id: uuid.UUID | None = Query(default=None),
    include_unconfirmed: bool = Query(default=False),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Aggregate high-frequency wrong questions (defaults to teacher-adopted completed tasks only)."""
    classroom = await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    summary_items, student_items = await _collect_wrong_questions(
        db,
        ws_ctx.workspace.id,
        class_id,
        exam_id=exam_id,
        student_id=student_id,
        include_unconfirmed=include_unconfirmed,
        limit=500,
    )
    return ok_response(
        {
            "class_id": str(classroom.id),
            "class_name": classroom.name,
            "include_unconfirmed": include_unconfirmed,
            "total_wrong_entries": len(student_items),
            "items": summary_items,
            "records": student_items[:80],
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/classes/{class_id}/wrong-questions/generate-practice")
async def generate_wrong_question_practice(
    class_id: uuid.UUID,
    req: GeneratePracticeRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Generate a targeted practice homework directly from high-frequency wrong questions with stems preserved."""
    classroom = await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    summary_items, _ = await _collect_wrong_questions(
        db,
        ws_ctx.workspace.id,
        class_id,
        exam_id=req.exam_id,
        student_id=req.student_id,
        include_unconfirmed=req.include_unconfirmed,
        limit=500,
    )
    wanted = {q.strip() for q in req.question_nos if q.strip()}
    filtered = [item for item in summary_items if not wanted or item["question_no"] in wanted]
    if not filtered:
        raise AppError("RESOURCE_NOT_FOUND", "当前班级暂无可生成巩固练习的错题记录", status_code=404)

    top_qs = filtered[:10]
    inferred_subject = req.subject.strip() or next((i["subject"] for i in top_qs if i.get("subject")), "综合")
    inferred_exam = next((i["exam_title"] for i in top_qs if i.get("exam_title")), "")
    hw_title = (req.title.strip() or f"{classroom.name} {inferred_exam or '近期'} 高频错题巩固练习")[:120]

    lines = [f"# {hw_title}", "", "请同学们认真阅读题干并独立完成以下高频错题订正与巩固练习：", ""]
    answer_ref_items: list[dict[str, Any]] = []
    for idx, item in enumerate(top_qs, start=1):
        stem = (item.get("question") or "").strip()
        ans = (item.get("standard_answer") or "").strip()
        reason = "；".join(item.get("sample_reasons") or [])
        header = f"{idx}. 第 {item['question_no']} 题（原卷《{item['exam_title']}》，失分 {item['wrong_count']} 人次）"
        lines.append(header)
        if stem:
            lines.append(f"   题目：{stem}")
        if reason:
            lines.append(f"   易错提示：{reason}")
        if ans:
            lines.append(f"   参考答案：{ans}")
        lines.append("")
        answer_ref_items.append(
            {
                "no": str(idx),
                "source_question_no": item["question_no"],
                "question": stem,
                "standard_answer": ans,
                "reason": reason,
            }
        )

    hw = Homework(
        workspace_id=ws_ctx.workspace.id,
        class_id=class_id,
        subject=inferred_subject or "综合",
        title=hw_title,
        content="\n".join(lines).strip(),
        answer_ref={"questions": answer_ref_items},
        created_by=ws_ctx.user.id,
    )
    db.add(hw)
    await db.flush()
    stu_ids = (
        await db.execute(
            select(Student.id).where(
                Student.workspace_id == ws_ctx.workspace.id,
                Student.class_id == class_id,
                Student.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    for sid in stu_ids:
        db.add(HomeworkSubmission(workspace_id=ws_ctx.workspace.id, homework_id=hw.id, student_id=sid, status="pending"))
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="wrong_questions.generate_practice",
            entity_type="homework",
            entity_id=str(hw.id),
            details={"class_id": str(class_id), "question_count": len(top_qs)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(
        {"homework_id": str(hw.id), "title": hw.title, "question_count": len(top_qs)},
        "已生成错题巩固作业",
        getattr(request.state, "request_id", ""),
    )


@router.get("/classes/{class_id}/wrong-questions/export")
async def export_class_wrong_questions(
    class_id: uuid.UUID,
    request: Request,
    exam_id: uuid.UUID | None = Query(default=None),
    student_id: uuid.UUID | None = Query(default=None),
    include_unconfirmed: bool = Query(default=False),
    export_format: str = Query(default="md", alias="format", pattern="^(md|csv)$"),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Export class wrong questions as a printable Markdown worksheet or CSV spreadsheet."""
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
    summary_items, _ = await _collect_wrong_questions(
        db,
        ws_ctx.workspace.id,
        class_id,
        exam_id=exam_id,
        student_id=student_id,
        include_unconfirmed=include_unconfirmed,
        limit=500,
    )
    en = is_english_request(request)
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="wrong_questions.export",
            entity_type="class",
            entity_id=str(class_id),
            details={"format": export_format, "count": len(summary_items)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()

    file_label = f"{classroom.name}-{'WrongQuestions' if en else '高频错题卷'}.{export_format}"
    disposition = build_content_disposition("attachment", file_label, fallback=f"wrong_questions.{export_format}")

    if export_format == "csv":
        headers = (
            [
                "exam_title",
                "subject",
                "question_no",
                "question",
                "wrong_count",
                "avg_score",
                "full_score",
                "score_rate",
                "standard_answer",
                "sample_reasons",
                "students",
            ]
            if en
            else ["考试名称", "学科", "题号", "题干", "失分人次", "均分", "满分", "得分率(%)", "参考答案", "典型错因", "失分学生"]
        )
        data_rows = [
            [
                item["exam_title"],
                item["subject"],
                item["question_no"],
                item["question"],
                item["wrong_count"],
                item["avg_score"],
                item["full_score"],
                item["score_rate"],
                item["standard_answer"],
                "；".join(item["sample_reasons"]),
                "、".join(item["students"]),
            ]
            for item in summary_items
        ]
        csv_bytes = await asyncio.to_thread(build_csv_bytes, headers, data_rows)
        return Response(
            content=csv_bytes,
            media_type=CSV_MEDIA_TYPE,
            headers={"Content-Disposition": disposition},
        )

    title_line = f"# {classroom.name} {'Wrong Question Practice Sheet' if en else '高频错题巩固讲义'}"
    md_lines = [title_line, ""]
    if not summary_items:
        md_lines.append("暂无已采纳的错题记录。" if not en else "No confirmed wrong questions found.")
    else:
        answer_lines: list[str] = ["---", "", "## 参考答案与易错点解析" if not en else "## Answer Key & Notes", ""]
        for idx, item in enumerate(summary_items, start=1):
            stem = item["question"] or f"（见原卷《{item['exam_title']}》第 {item['question_no']} 题）"
            md_lines.append(
                f"### {idx}. [{item['exam_title']}] 第 {item['question_no']} 题（失分 {item['wrong_count']} 人次 · 得分率 {item['score_rate']}%）"
            )
            md_lines.append("")
            md_lines.append(stem)
            md_lines.append("")
            ans_txt = item["standard_answer"] or "—"
            reason_txt = "；".join(item["sample_reasons"]) or "—"
            answer_lines.append(f"{idx}. **第 {item['question_no']} 题** · 参考答案：{ans_txt} · 典型错因：{reason_txt}")
        md_lines.extend(answer_lines)

    return Response(
        content=("\n".join(md_lines) + "\n").encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": disposition},
    )
