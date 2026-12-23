"""Student growth report card SVG export and expiring passcode-protected share links."""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import secrets
import time
import uuid
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import db_get, get_db
from app.core.dependencies import (
    WorkspaceContext,
    ensure_class_access,
    get_authorized_class_ids,
    get_workspace_context,
)
from app.core.exceptions import AppError, ok_response
from app.core.i18n import get_request_locale
from app.core.rate_limit import check_subject_lockout, enforce_rate_limit, record_subject_failure
from app.models.audit import AuditLog
from app.models.base import utcnow
from app.models.core_business import AttendanceRecord, AttendanceSession, Exam, ExamScore, PointRecord, Student
from app.models.workspace import Classroom

router = APIRouter(tags=["students"])

# In-memory fallback when Redis is unavailable (e.g., local SQLite / pytest)
_MEMORY_SHARES: dict[str, tuple[float, dict[str, Any]]] = {}
_MAX_MEMORY_SHARES = 500
_REDIS_CLIENT: Any = None


def _get_redis_client() -> Any:
    global _REDIS_CLIENT
    settings = get_settings()
    if not settings.redis_url or settings.app_env.startswith("test"):
        return None
    if _REDIS_CLIENT is None:
        import redis.asyncio as aioredis

        _REDIS_CLIENT = aioredis.from_url(settings.redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
    return _REDIS_CLIENT


async def close_report_card_redis() -> None:
    global _REDIS_CLIENT
    client: Any = _REDIS_CLIENT
    _REDIS_CLIENT = None
    if client is not None:
        try:
            await client.aclose()
        except Exception:
            try:
                await client.close()
            except Exception:
                pass


def _prune_memory_shares() -> None:
    now_ts = time.time()
    expired = [k for k, (exp, _) in _MEMORY_SHARES.items() if exp <= now_ts]
    for k in expired:
        _MEMORY_SHARES.pop(k, None)
    if len(_MEMORY_SHARES) > _MAX_MEMORY_SHARES:
        oldest = sorted(_MEMORY_SHARES.items(), key=lambda kv: kv[1][0])[: len(_MEMORY_SHARES) - _MAX_MEMORY_SHARES]
        for k, _ in oldest:
            _MEMORY_SHARES.pop(k, None)


class CreateReportCardShareRequest(BaseModel):
    expires_in_hours: int = Field(default=72, ge=1, le=720)
    passcode: str | None = Field(default=None, max_length=16)
    teacher_note: str | None = Field(default=None, max_length=1000)


def _hash_passcode(code: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{code.strip()}".encode()).hexdigest()


async def _store_share_payload(token: str, ttl_seconds: int, data: dict[str, Any]) -> None:
    client = _get_redis_client()
    if client is not None:
        try:
            await client.setex(f"tc:report_card:{token}", ttl_seconds, json.dumps(data, ensure_ascii=False))
            return
        except Exception:
            pass
    _prune_memory_shares()
    _MEMORY_SHARES[token] = (time.time() + ttl_seconds, data)


async def _delete_share_payload(token: str) -> bool:
    deleted = False
    client = _get_redis_client()
    if client is not None:
        try:
            res = await client.delete(f"tc:report_card:{token}")
            deleted = bool(res)
        except Exception:
            pass
    if _MEMORY_SHARES.pop(token, None) is not None:
        deleted = True
    return deleted


async def revoke_shares_for_student(workspace_id: uuid.UUID, student_id: uuid.UUID) -> int:
    """Revoke all active report card share tokens belonging to a student (used on anonymize, H4)."""
    ws_str, stu_str = str(workspace_id), str(student_id)
    revoked = 0
    matching = [
        tok
        for tok, (_exp, payload) in list(_MEMORY_SHARES.items())
        if payload.get("workspace_id") == ws_str and payload.get("student_id") == stu_str
    ]
    for tok in matching:
        if await _delete_share_payload(tok):
            revoked += 1
    return revoked


async def _load_share_payload(token: str) -> dict[str, Any] | None:
    client = _get_redis_client()
    if client is not None:
        try:
            raw = await client.get(f"tc:report_card:{token}")
            if raw:
                return json.loads(raw)
        except Exception:
            pass
    entry = _MEMORY_SHARES.get(token)
    if entry is None:
        return None
    exp_ts, payload = entry
    if time.time() > exp_ts:
        _MEMORY_SHARES.pop(token, None)
        return None
    return payload


async def _build_report_card_snapshot(
    db: AsyncSession,
    ws_ctx: WorkspaceContext,
    student: Student,
    custom_note: str | None = None,
) -> dict[str, Any]:
    cls = await db_get(db, Classroom, student.class_id)
    att_grouped = (
        await db.execute(
            select(AttendanceRecord.status, func.count(AttendanceRecord.id))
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
    att_counts = {"present": 0, "late": 0, "absent": 0, "leave": 0, "early_leave": 0}
    for st, cnt in att_grouped:
        if st in ("present", "late", "absent", "early_leave"):
            att_counts[st] += int(cnt)
        elif st in ("leave", "excused"):
            att_counts["leave"] += int(cnt)

    total_points = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(PointRecord.delta), 0)).where(
                    PointRecord.workspace_id == ws_ctx.workspace.id,
                    PointRecord.student_id == student.id,
                    PointRecord.class_id == student.class_id,
                    PointRecord.is_voided.is_(False),
                )
            )
        ).scalar()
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
                select(func.coalesce(func.sum(PointRecord.delta), 0)).where(*ws_pts_conds)
            )
        ).scalar()
        or 0
    )

    score_rows = (
        await db.execute(
            select(ExamScore.score, Exam.title, Exam.subject, Exam.full_score, Exam.exam_date)
            .join(Exam, Exam.id == ExamScore.exam_id)
            .where(
                ExamScore.workspace_id == ws_ctx.workspace.id,
                ExamScore.student_id == student.id,
                ExamScore.class_id == student.class_id,
                Exam.deleted_at.is_(None),
            )
            .order_by(Exam.exam_date.desc())
            .limit(8)
        )
    ).all()
    exams = [
        {
            "title": title,
            "subject": subject,
            "score": float(score),
            "full_score": float(full_score or 100),
            "exam_date": exam_date.isoformat() if exam_date else None,
        }
        for score, title, subject, full_score, exam_date in score_rows
    ]
    avg_score = round(sum(e["score"] for e in exams) / len(exams), 1) if exams else None

    # Only the note explicitly written for this report card; student.teacher_note is internal and never shared.
    note = (custom_note or "").strip()
    return {
        "student_name": student.name,
        "class_name": cls.name if cls else "",
        "total_points": total_points,
        "workspace_points_total": workspace_points_total,
        "attendance": att_counts,
        "average_score": avg_score,
        "exams": exams,
        "teacher_note": note,
        "teacher_name": ws_ctx.user.display_name,
        "generated_at": utcnow().isoformat(),
    }


@router.post("/students/{student_id}/report-card/share")
async def create_report_card_share(
    student_id: uuid.UUID,
    req: CreateReportCardShareRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    stu = await db_get(db, Student, student_id)
    if stu is None or stu.deleted_at is not None or stu.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, stu.class_id, require_write=True)

    ws_id = ws_ctx.workspace.id
    user_id = ws_ctx.user.id
    device_id = ws_ctx.device.id
    stu_id = stu.id
    snapshot = await _build_report_card_snapshot(db, ws_ctx, stu, custom_note=req.teacher_note)
    # Release DB connection before Redis setex I/O (BE-P0-01)
    await db.rollback()

    token = secrets.token_urlsafe(18)
    ttl_seconds = req.expires_in_hours * 3600
    expires_at = utcnow() + timedelta(seconds=ttl_seconds)
    passcode_clean = (req.passcode or "").strip()
    passcode_salt = secrets.token_hex(8) if passcode_clean else None
    stored = {
        "workspace_id": str(ws_id),
        "student_id": str(stu_id),
        "report": snapshot,
        "passcode_salt": passcode_salt,
        "passcode_hash": _hash_passcode(passcode_clean, passcode_salt) if (passcode_clean and passcode_salt) else None,
        "expires_at": expires_at.isoformat(),
    }
    await _store_share_payload(token, ttl_seconds, stored)

    db.add(
        AuditLog(
            workspace_id=ws_id,
            actor_id=user_id,
            device_id=device_id,
            action="student.report_card_share",
            entity_type="student",
            entity_id=str(stu_id),
            request_id=getattr(request.state, "request_id", ""),
            details={"expires_in_hours": req.expires_in_hours, "has_passcode": bool(passcode_clean)},
        )
    )
    await db.commit()

    return ok_response(
        {
            "token": token,
            "share_path": f"/share/report/{token}",
            "expires_at": expires_at.isoformat(),
            "has_passcode": bool(passcode_clean),
            "report": snapshot,
        },
        "成长报告卡分享链接已生成",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/students/{student_id}/report-card/share/{token}")
async def revoke_report_card_share(
    student_id: uuid.UUID,
    token: str,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    """Revoke an active public report card share link immediately (M1)."""
    stu = await db_get(db, Student, student_id)
    if stu is None or stu.deleted_at is not None or stu.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在或无权访问", status_code=404)
    await ensure_class_access(db, ws_ctx, stu.class_id, require_write=True)

    stored = await _load_share_payload(token)
    if (
        stored is None
        or stored.get("workspace_id") != str(ws_ctx.workspace.id)
        or stored.get("student_id") != str(stu.id)
    ):
        raise AppError("RESOURCE_NOT_FOUND", "成长报告卡分享链接不存在或不属于该学生", status_code=404)

    revoked = await _delete_share_payload(token)
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="student.report_card_revoke",
            entity_type="student",
            entity_id=str(stu.id),
            request_id=getattr(request.state, "request_id", ""),
            details={"token_prefix": token[:8], "revoked": revoked},
        )
    )
    await db.commit()
    return ok_response({"revoked": revoked}, "成长报告卡分享链接已撤销", getattr(request.state, "request_id", ""))


class VerifyReportCardPasscodeRequest(BaseModel):
    passcode: str | None = Field(default=None, max_length=16)


async def _resolve_public_report_card(token: str, request: Request, passcode: str | None) -> dict[str, Any]:
    # Pure IP limit + (ip, token) dual limit + per-token passcode failure lockout (BE-P0-02)
    await enforce_rate_limit(request, scope="public_report_card_ip", limit=45, window_seconds=60)
    await enforce_rate_limit(request, scope="public_report_card", limit=15, window_seconds=60, subject=token[:12])
    await check_subject_lockout(
        "public_report_card_passcode",
        token[:24],
        max_failures=10,
        window_seconds=900,
        error_message="访问口令连续输入错误次数过多，请 15 分钟后再试",
    )
    stored = await _load_share_payload(token)
    if stored is None:
        raise AppError("RESOURCE_NOT_FOUND", "成长报告卡链接不存在或已过期", status_code=404)

    expected_hash = stored.get("passcode_hash")
    if expected_hash:
        if not passcode or not passcode.strip():
            raise AppError("PASSCODE_REQUIRED", "查看该成长报告卡需要输入访问口令", status_code=403)
        salt = stored.get("passcode_salt") or ""
        candidate = _hash_passcode(passcode, salt)
        if not hmac.compare_digest(candidate, expected_hash):
            await record_subject_failure(
                "public_report_card_passcode",
                token[:24],
                max_failures=10,
                window_seconds=900,
            )
            raise AppError("PASSCODE_INVALID", "访问口令不正确", status_code=403)

    return ok_response(
        {
            "expires_at": stored.get("expires_at"),
            "report": stored["report"],
        },
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/public/report-cards/{token}")
async def post_public_report_card(
    token: str,
    request: Request,
    req: VerifyReportCardPasscodeRequest | None = None,
):
    """Preferred public report card lookup passing passcode in body/header (never in URL logs, M1)."""
    effective_passcode = request.headers.get("X-Report-Passcode") or (req.passcode if req else None)
    return await _resolve_public_report_card(token, request, effective_passcode)


@router.get("/public/report-cards/{token}")
async def get_public_report_card(
    token: str,
    request: Request,
    passcode: str | None = Query(default=None, max_length=16),
):
    effective_passcode = request.headers.get("X-Report-Passcode") or passcode
    return await _resolve_public_report_card(token, request, effective_passcode)


def _wrap_svg_lines(text: str, max_units: int = 58, max_lines: int = 3) -> list[str]:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return []
    lines: list[str] = []
    buf: list[str] = []
    units = 0
    for ch in cleaned:
        ch_u = 2 if ord(ch) > 127 else 1
        if units + ch_u > max_units and buf:
            lines.append("".join(buf).strip())
            if len(lines) >= max_lines:
                lines[-1] = lines[-1].rstrip(".") + "…"
                return lines
            buf = [ch]
            units = ch_u
        else:
            buf.append(ch)
            units += ch_u
    if buf and len(lines) < max_lines:
        lines.append("".join(buf).strip())
    return lines


@router.get("/students/{student_id}/report-card/svg")
async def download_report_card_svg(
    student_id: uuid.UUID,
    teacher_note: str | None = Query(default=None, max_length=1000),
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    stu = await db_get(db, Student, student_id)
    if stu is None or stu.deleted_at is not None or stu.workspace_id != ws_ctx.workspace.id:
        raise AppError("RESOURCE_NOT_FOUND", "学生不存在", status_code=404)
    await ensure_class_access(db, ws_ctx, stu.class_id, require_write=False)

    snap = await _build_report_card_snapshot(db, ws_ctx, stu, custom_note=teacher_note)
    is_en = get_request_locale() == "en-US"
    name = html.escape(snap["student_name"])
    cls_name = html.escape(snap["class_name"])
    default_note = (
        "Keep up the great study habits and steady progress!"
        if is_en
        else "继续保持良好学习习惯，稳步进步！"
    )
    note_lines = _wrap_svg_lines(snap["teacher_note"] or default_note, max_units=60 if is_en else 52, max_lines=3)
    note_tspans = "".join(
        f'<tspan x="48" dy="{"0" if i == 0 else "18"}">{html.escape(line)}</tspan>'
        for i, line in enumerate(note_lines)
    )
    avg_txt = f"{snap['average_score']}" if snap["average_score"] is not None else "—"
    att = snap["attendance"]

    title_suffix = "Progress Report Card" if is_en else "阶段成长报告卡"
    points_label = "Total Points" if is_en else "综合积分"
    avg_label = "Recent Avg" if is_en else "近期均分"
    att_label = "Attendance" if is_en else "考勤统计"
    att_summary_txt = f"{att['present']}P / {att['late']}L" if is_en else f"{att['present']}出 / {att['late']}迟"
    exams_title = "Recent Academic Scores" if is_en else "近期学业成绩"
    exams_empty = "No recent exam records" if is_en else "暂无近期测验记录"
    note_title = "Teacher's Note" if is_en else "教师寄语"

    exam_lines = []
    for idx, ex in enumerate(snap["exams"][:5]):
        y = 330 + idx * 34
        et = html.escape(f"{ex['title']} ({ex['subject']})")
        exam_lines.append(
            f'<text x="48" y="{y}" font-size="14" fill="#1E293B">{et}</text>'
            f'<text x="552" y="{y}" font-size="14" font-weight="700" fill="#1D4ED8" text-anchor="end">'
            f'{ex["score"]:.1f} / {ex["full_score"]:.0f}</text>'
        )
    exams_svg = "\n  ".join(exam_lines) or f'<text x="48" y="330" font-size="14" fill="#64748B">{exams_empty}</text>'

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="600" height="644" viewBox="0 0 600 644">
  <rect width="600" height="644" rx="20" fill="#F8FAFC"/>
  <rect x="0" y="0" width="600" height="120" rx="20" fill="#1D4ED8"/>
  <text x="40" y="54" font-size="24" font-weight="700" fill="#FFFFFF">{name} · {title_suffix}</text>
  <text x="40" y="86" font-size="14" fill="#DBEAFE">{cls_name} · TeacherCopilot-AI</text>
  <rect x="32" y="140" width="168" height="92" rx="12" fill="#FFFFFF" stroke="#E2E8F0"/>
  <text x="116" y="178" font-size="26" font-weight="700" fill="#1D4ED8" text-anchor="middle">{snap['total_points']}</text>
  <text x="116" y="208" font-size="12" fill="#64748B" text-anchor="middle">{points_label}</text>
  <rect x="216" y="140" width="168" height="92" rx="12" fill="#FFFFFF" stroke="#E2E8F0"/>
  <text x="300" y="178" font-size="26" font-weight="700" fill="#059669" text-anchor="middle">{avg_txt}</text>
  <text x="300" y="208" font-size="12" fill="#64748B" text-anchor="middle">{avg_label}</text>
  <rect x="400" y="140" width="168" height="92" rx="12" fill="#FFFFFF" stroke="#E2E8F0"/>
  <text x="484" y="178" font-size="22" font-weight="700" fill="#0F172A" text-anchor="middle">{att_summary_txt}</text>
  <text x="484" y="208" font-size="12" fill="#64748B" text-anchor="middle">{att_label}</text>
  <rect x="32" y="252" width="536" height="240" rx="12" fill="#FFFFFF" stroke="#E2E8F0"/>
  <text x="48" y="286" font-size="15" font-weight="700" fill="#0F172A">{exams_title}</text>
  {exams_svg}
  <rect x="32" y="510" width="536" height="108" rx="12" fill="#EFF6FF" stroke="#BFDBFE"/>
  <text x="48" y="536" font-size="13" font-weight="700" fill="#1E40AF">{note_title}</text>
  <text x="48" y="560" font-size="13" fill="#1E293B">{note_tspans}</text>
</svg>"""
    return Response(content=svg.encode("utf-8"), media_type="image/svg+xml; charset=utf-8")
