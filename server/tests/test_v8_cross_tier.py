"""Comprehensive regression tests for Track A (v8 cross-tier remediation: 12 backend items)."""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.aes_transport import (
    AES_ACCEPT_HEADER,
    AES_HEADER,
    AES_KEY_ID_HEADER,
    AES_VERSION,
    decrypt_json_envelope,
    get_aes_policy_store,
)
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.models.ai import AITaskResult
from app.models.audit import AuditLog
from app.models.core_business import AttendanceRecord


async def _register(client: AsyncClient, username: str, email: str, password: str = "Password123") -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": email, "password": password, "display_name": f"User {username}"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _auth_headers(sess: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {sess['access_token']}", "X-Workspace-Id": sess["workspaces"][0]["id"]}


async def _create_class_and_student(client: AsyncClient, h: dict[str, str], cls_name: str, stu_name: str, sno: str = "01") -> tuple[str, str]:
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": cls_name})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": stu_name, "student_no": sno})
    ).json()["data"]["id"]
    return cls_id, stu_id


def _sync_op(
    class_id: str,
    entity_type: str,
    entity_id: str,
    operation_type: str,
    payload: dict[str, Any],
    base_version: int = 0,
) -> dict[str, Any]:
    return {
        "operation_id": str(uuid.uuid4()),
        "class_id": class_id,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "operation_type": operation_type,
        "base_version": base_version,
        "payload": payload,
    }


# 1. X-P0-2: Offline sync rejects non-active students & links approved leaves
@pytest.mark.asyncio
async def test_x_p0_2_offline_sync_rejects_non_active_student_and_links_approved_leave(client: AsyncClient):
    sess = await _register(client, "v8_xp0_2", "v8_xp0_2@example.com")
    h = _auth_headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "七年1班"})).json()["data"]["id"]

    stu_active = (await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "在读生", "student_no": "01"})).json()["data"]["id"]
    stu_leave = (await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "请假生", "student_no": "02"})).json()["data"]["id"]
    stu_transferred = (await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "转学生", "student_no": "03"})).json()["data"]["id"]
    stu_graduated = (await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "毕业生", "student_no": "04"})).json()["data"]["id"]

    assert (await client.patch(f"/api/v1/students/{stu_transferred}", headers=h, json={"status": "transferred"})).status_code == 200
    assert (await client.patch(f"/api/v1/students/{stu_graduated}", headers=h, json={"status": "graduated"})).status_code == 200

    lv_resp = await client.post(
        f"/api/v1/classes/{cls_id}/leaves",
        headers=h,
        json={"student_id": stu_leave, "leave_type": "sick", "start_at": "2026-05-10T01:00:00Z", "end_at": "2026-05-10T18:00:00Z", "reason": "发烧就医"},
    )
    assert lv_resp.status_code == 200
    leave_id = lv_resp.json()["data"]["id"]
    assert (await client.post(f"/api/v1/leaves/{leave_id}/approve", headers=h)).status_code == 200

    sess_id = str(uuid.uuid4())
    push_resp = await client.post(
        "/api/v1/sync/push",
        headers={**h, "Accept-Language": "en-US"},
        json={
            "operations": [
                _sync_op(cls_id, "attendance_session", sess_id, "create", {"session_date": "2026-05-10", "period_label": "早读"}),
                _sync_op(cls_id, "attendance_record", str(uuid.uuid4()), "create", {"session_id": sess_id, "student_id": stu_transferred, "status": "present"}),
                _sync_op(cls_id, "attendance_record", str(uuid.uuid4()), "create", {"session_id": sess_id, "student_id": stu_graduated, "status": "present"}),
                _sync_op(cls_id, "attendance_record", str(uuid.uuid4()), "create", {"session_id": sess_id, "student_id": stu_leave, "status": "present"}),
                _sync_op(cls_id, "attendance_record", str(uuid.uuid4()), "create", {"session_id": sess_id, "student_id": stu_active, "status": "present"}),
            ]
        },
    )
    assert push_resp.status_code == 200, push_resp.text
    results = push_resp.json()["data"]["results"]
    assert results[0]["status"] == "applied"
    assert results[1]["status"] == "rejected" and results[1]["error"]["code"] == "STUDENT_NOT_ACTIVE"
    assert "no longer active" in results[1]["error"]["message"].lower()
    assert results[2]["status"] == "rejected" and results[2]["error"]["code"] == "STUDENT_NOT_ACTIVE"
    assert results[3]["status"] == "applied" and results[4]["status"] == "applied"

    async with get_session_factory()() as db:
        rows = (await db.execute(select(AttendanceRecord).where(AttendanceRecord.session_id == uuid.UUID(sess_id)))).scalars().all()
        by_stu = {str(r.student_id): r for r in rows}
        assert stu_transferred not in by_stu and stu_graduated not in by_stu
        assert by_stu[stu_leave].status == "leave" and str(by_stu[stu_leave].leave_request_id) == leave_id
        assert by_stu[stu_active].status == "present" and by_stu[stu_active].leave_request_id is None

    # Explicit 'absent' is not forced to 'leave'
    sess2_id = str(uuid.uuid4())
    push2 = await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={
            "operations": [
                _sync_op(cls_id, "attendance_session", sess2_id, "create", {"session_date": "2026-05-10", "period_label": "午休"}),
                _sync_op(cls_id, "attendance_record", str(uuid.uuid4()), "create", {"session_id": sess2_id, "student_id": stu_leave, "status": "absent"}),
            ]
        },
    )
    assert push2.status_code == 200
    async with get_session_factory()() as db:
        r2 = (
            await db.execute(
                select(AttendanceRecord).where(
                    AttendanceRecord.session_id == uuid.UUID(sess2_id),
                    AttendanceRecord.student_id == uuid.UUID(stu_leave),
                )
            )
        ).scalar_one()
        assert r2.status == "absent" and r2.leave_request_id is None


# 2. X-P1-1: Logout accepts refresh_token when bearer is expired/invalid/missing
@pytest.mark.asyncio
async def test_x_p1_1_logout_with_expired_or_missing_bearer_via_refresh_token(client: AsyncClient):
    sess = await _register(client, "v8_xp1_1", "v8_xp1_1@example.com")
    refresh_tok, access_tok = sess["refresh_token"], sess["access_token"]

    # Missing bearer + valid refresh_token -> 200 revoked
    resp_no_bearer = await client.post("/api/v1/auth/logout", json={"refresh_token": refresh_tok})
    assert resp_no_bearer.status_code == 200 and resp_no_bearer.json()["data"]["revoked"] is True
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_tok}"})).status_code == 401
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_tok})).status_code == 401

    # Re-login on same device -> expired bearer + old revoked refresh_token must NOT revoke new session
    login2 = (
        await client.post(
            "/api/v1/auth/login",
            json={"username_or_email": "v8_xp1_1", "password": "Password123", "device_identifier": "web-default"},
        )
    ).json()["data"]
    settings = get_settings()
    expired_jwt = jwt.encode(
        {
            "sub": login2["user"]["id"],
            "did": login2["device_id"],
            "iat": int((datetime.now(UTC) - timedelta(hours=2)).timestamp()),
            "exp": int((datetime.now(UTC) - timedelta(hours=1)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    assert (
        await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {expired_jwt}"}, json={"refresh_token": refresh_tok})
    ).status_code == 401
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {login2['access_token']}"})).status_code == 200

    # Expired bearer + valid refresh_token revokes session 2
    exp_resp = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {expired_jwt}"},
        json={"refresh_token": login2["refresh_token"]},
    )
    assert exp_resp.status_code == 200 and exp_resp.json()["data"]["revoked"] is True
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {login2['access_token']}"})).status_code == 401

    # Neither valid bearer nor valid refresh_token -> 401
    assert (await client.post("/api/v1/auth/logout", json={})).status_code == 401
    assert (await client.post("/api/v1/auth/logout", json={"refresh_token": "not-a-real-token"})).status_code == 401


# 3. X-P1-3: Default AES encrypted paths include /api/v1/auth/qr-login/*
@pytest.mark.asyncio
async def test_x_p1_3_qr_login_polling_in_default_aes_encrypted_paths(client: AsyncClient):
    policy = get_aes_policy_store().reset_from_settings()
    assert "/api/v1/auth/qr-login/*" in policy.encrypted_paths

    pol_resp = await client.get("/api/v1/security/crypto-policy")
    assert pol_resp.status_code == 200 and "/api/v1/auth/qr-login/*" in pol_resp.json()["data"]["encrypted_paths"]

    hs_data = (await client.post("/api/v1/security/handshake", json={"mode": "compat"})).json()["data"]
    session_key = base64.b64decode(hs_data["session_key"])
    qr = (
        await client.post("/api/v1/auth/qr-login/create", json={"device_identifier": "web-qr-aes-test", "device_name": "Chrome"})
    ).json()["data"]

    poll_resp = await client.get(
        f"/api/v1/auth/qr-login/{qr['ticket']}",
        params={"poll_secret": qr["poll_secret"]},
        headers={AES_ACCEPT_HEADER: AES_VERSION, AES_KEY_ID_HEADER: hs_data["key_id"]},
    )
    assert poll_resp.status_code == 200 and poll_resp.headers.get(AES_HEADER.lower()) == AES_VERSION
    decoded = json.loads(decrypt_json_envelope(poll_resp.content, session_key).decode("utf-8"))
    assert decoded["code"] == "OK" and decoded["data"]["status"] == "pending"


# 4. X-P1-8: Approving leave backfills open AttendanceSessions & emits SyncChange
@pytest.mark.asyncio
async def test_x_p1_8_approve_leave_backfills_open_attendance_sessions_and_sync_change(client: AsyncClient):
    sess = await _register(client, "v8_xp1_8", "v8_xp1_8@example.com")
    h = _auth_headers(sess)
    cls_id, stu_id = await _create_class_and_student(client, h, "八年2班", "林小雨", "11")

    s_day1 = (await client.post(f"/api/v1/classes/{cls_id}/attendance/sessions", headers=h, json={"session_date": "2026-06-01", "period_label": "上午"})).json()["data"]["id"]
    s_day2 = (await client.post(f"/api/v1/classes/{cls_id}/attendance/sessions", headers=h, json={"session_date": "2026-06-02", "period_label": "上午"})).json()["data"]["id"]
    s_submitted = (await client.post(f"/api/v1/classes/{cls_id}/attendance/sessions", headers=h, json={"session_date": "2026-06-01", "period_label": "下午"})).json()["data"]["id"]
    assert (await client.post(f"/api/v1/attendance/sessions/{s_submitted}/submit", headers=h)).status_code == 200
    s_outside = (await client.post(f"/api/v1/classes/{cls_id}/attendance/sessions", headers=h, json={"session_date": "2026-06-05", "period_label": "上午"})).json()["data"]["id"]

    prev_cursor = (await client.get("/api/v1/sync/pull", params={"cursor": 0}, headers=h)).json()["data"]["next_cursor"]
    lv = (
        await client.post(
            f"/api/v1/classes/{cls_id}/leaves",
            headers=h,
            json={"student_id": stu_id, "leave_type": "personal", "start_at": "2026-06-01T00:00:00Z", "end_at": "2026-06-02T23:59:59Z", "reason": "家事请假两天"},
        )
    ).json()["data"]

    lock_calls: list[uuid.UUID] = []

    async def _spy_lock(_db, ws_id: uuid.UUID) -> None:
        lock_calls.append(ws_id)

    with patch("app.modules.leave.router.acquire_workspace_sync_cursor_lock", side_effect=_spy_lock):
        app_resp = await client.post(f"/api/v1/leaves/{lv['id']}/approve", headers=h)
    assert app_resp.status_code == 200 and len(lock_calls) == 1

    async with get_session_factory()() as db:
        for sid in (s_day1, s_day2):
            rec = (await db.execute(select(AttendanceRecord).where(AttendanceRecord.session_id == uuid.UUID(sid), AttendanceRecord.student_id == uuid.UUID(stu_id)))).scalar_one()
            assert rec.status == "leave" and str(rec.leave_request_id) == lv["id"] and rec.version == 2
        for sid in (s_submitted, s_outside):
            rec = (await db.execute(select(AttendanceRecord).where(AttendanceRecord.session_id == uuid.UUID(sid), AttendanceRecord.student_id == uuid.UUID(stu_id)))).scalar_one()
            assert rec.status == "present" and rec.leave_request_id is None

    after_pull = (await client.get("/api/v1/sync/pull", params={"cursor": prev_cursor}, headers=h)).json()["data"]
    att_changes = [c for c in after_pull["changes"] if c["entity_type"] == "attendance_record"]
    assert len(att_changes) == 2
    assert {c["payload"]["session_id"] for c in att_changes} == {s_day1, s_day2}
    assert all(c["payload"]["status"] == "leave" and c["payload"]["leave_request_id"] == lv["id"] for c in att_changes)


# 5. X-P1-10: Point rule response fields, point record rule_id, sync 300-char reason
@pytest.mark.asyncio
async def test_x_p1_10_points_rule_fields_record_rule_id_and_offline_sync(client: AsyncClient):
    sess = await _register(client, "v8_xp1_10", "v8_xp1_10@example.com")
    h = _auth_headers(sess)
    cls_id, stu_id = await _create_class_and_student(client, h, "九年3班", "陈小飞", "21")

    rule_data = (
        await client.post("/api/v1/point-rules", headers=h, json={"class_id": cls_id, "name": "主动板演", "category": "classroom", "default_delta": 3})
    ).json()["data"]
    assert rule_data["class_id"] == cls_id and rule_data["category"] == "classroom"
    rule_id = rule_data["id"]

    add_id = (
        await client.post(f"/api/v1/classes/{cls_id}/points", headers=h, json={"student_id": stu_id, "rule_id": rule_id, "delta": 3, "reason": "课堂主动板演解题"})
    ).json()["data"]["id"]

    long_reason = "积极发言并帮助同学分析几何辅助线思路" * 12  # 204 chars (>120, <=300)
    sync_rec_id = str(uuid.uuid4())
    push_resp = await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={"operations": [_sync_op(cls_id, "point_record", sync_rec_id, "create", {"student_id": stu_id, "rule_id": rule_id, "delta": 2, "reason": long_reason})]},
    )
    assert push_resp.status_code == 200 and push_resp.json()["data"]["results"][0]["status"] == "applied"

    items = (await client.get(f"/api/v1/classes/{cls_id}/points", headers=h)).json()["data"]["items"]
    by_id = {it["id"]: it for it in items}
    assert by_id[add_id]["rule_id"] == rule_id
    assert by_id[sync_rec_id]["rule_id"] == rule_id and by_id[sync_rec_id]["reason"] == long_reason


# 6. X-P1-11: Student profile & report card points scoped to current class + workspace_points_total
@pytest.mark.asyncio
async def test_x_p1_11_student_profile_and_report_card_points_scoped_to_current_class(client: AsyncClient):
    sess = await _register(client, "v8_xp1_11", "v8_xp1_11@example.com")
    h = _auth_headers(sess)
    cls_a, stu_id = await _create_class_and_student(client, h, "一年1班", "周转班", "05")
    cls_b = (await client.post("/api/v1/classes", headers=h, json={"name": "一年2班"})).json()["data"]["id"]

    assert (await client.post(f"/api/v1/classes/{cls_a}/points", headers=h, json={"student_id": stu_id, "delta": 10, "reason": "一班优异"})).status_code == 200
    assert (await client.patch(f"/api/v1/students/{stu_id}", headers=h, json={"class_id": cls_b})).status_code == 200
    assert (await client.post(f"/api/v1/classes/{cls_b}/points", headers=h, json={"student_id": stu_id, "delta": 5, "reason": "二班全优"})).status_code == 200

    lb = (await client.get(f"/api/v1/classes/{cls_b}/points/leaderboard", headers=h)).json()["data"]["items"]
    assert next(it["total_points"] for it in lb if it["student_id"] == stu_id) == 5

    prof = (await client.get(f"/api/v1/students/{stu_id}/profile", headers=h)).json()["data"]
    assert prof["points_total"] == 5 and prof["workspace_points_total"] == 15

    share = (await client.post(f"/api/v1/students/{stu_id}/report-card/share", headers=h, json={"expires_in_hours": 24})).json()["data"]
    assert share["report"]["total_points"] == 5 and share["report"]["workspace_points_total"] == 15


# 7. X-P1-12: Evaluation duplicate dimension 409 & empty/unmatched publish 422
@pytest.mark.asyncio
async def test_x_p1_12_evaluation_duplicate_dimension_and_empty_publish_validation(client: AsyncClient):
    sess = await _register(client, "v8_xp1_12", "v8_xp1_12@example.com")
    h = _auth_headers(sess)
    cls_id, stu_id = await _create_class_and_student(client, h, "五年1班", "孙小敏", "08")

    assert (await client.post("/api/v1/evaluation-dimensions", headers=h, json={"name": "Leadership", "weight": 2})).status_code == 200
    dup = await client.post("/api/v1/evaluation-dimensions", headers={**h, "Accept-Language": "en-US"}, json={"name": "  leadership  ", "weight": 1})
    assert dup.status_code == 409 and dup.json()["code"] == "DIMENSION_EXISTS" and "already exists" in dup.json()["message"].lower()

    empty_pub = await client.post(f"/api/v1/classes/{cls_id}/evaluations", headers=h, json={"student_id": stu_id, "term_label": "2026春", "dimension_scores": {}, "status": "published"})
    assert empty_pub.status_code == 422 and empty_pub.json()["code"] == "VALIDATION_ERROR"

    unmatched_pub = await client.post(f"/api/v1/classes/{cls_id}/evaluations", headers=h, json={"student_id": stu_id, "term_label": "2026春", "dimension_scores": {"Unknown": 95}, "status": "published"})
    assert unmatched_pub.status_code == 422 and unmatched_pub.json()["code"] == "VALIDATION_ERROR"

    assert (await client.post(f"/api/v1/classes/{cls_id}/evaluations", headers=h, json={"student_id": stu_id, "term_label": "2026春", "dimension_scores": {}, "status": "draft"})).status_code == 200
    pub_ok = await client.post(f"/api/v1/classes/{cls_id}/evaluations", headers=h, json={"student_id": stu_id, "term_label": "2026春", "dimension_scores": {"Leadership": 94}, "status": "published"})
    assert pub_ok.status_code == 200 and pub_ok.json()["data"]["final_grade"] == "A"


# 8. X-P1-13: Homework submission partial update preserves omitted score/feedback
@pytest.mark.asyncio
async def test_x_p1_13_homework_submission_partial_update_preserves_score_and_feedback(client: AsyncClient):
    sess = await _register(client, "v8_xp1_13", "v8_xp1_13@example.com")
    h = _auth_headers(sess)
    cls_id, stu_id = await _create_class_and_student(client, h, "四年1班", "赵小强", "12")
    hw_id = (await client.post(f"/api/v1/classes/{cls_id}/homeworks", headers=h, json={"title": "分数加减练习", "subject": "数学"})).json()["data"]["id"]

    assert (await client.put(f"/api/v1/homeworks/{hw_id}/submissions", headers=h, json={"submissions": [{"student_id": stu_id, "status": "graded", "score": 96.5, "feedback": "计算准确"}]})).status_code == 200
    assert (await client.put(f"/api/v1/homeworks/{hw_id}/submissions", headers=h, json={"submissions": [{"student_id": stu_id, "status": "submitted"}]})).status_code == 200
    subs = (await client.get(f"/api/v1/homeworks/{hw_id}/submissions", headers=h)).json()["data"]["items"]
    assert subs[0]["status"] == "submitted" and subs[0]["score"] == 96.5 and subs[0]["feedback"] == "计算准确"

    assert (await client.put(f"/api/v1/homeworks/{hw_id}/submissions", headers=h, json={"submissions": [{"student_id": stu_id, "status": "pending", "score": None, "feedback": None}]})).status_code == 200
    subs2 = (await client.get(f"/api/v1/homeworks/{hw_id}/submissions", headers=h)).json()["data"]["items"]
    assert subs2[0]["score"] is None and subs2[0]["feedback"] is None


# 9. X-P1-14: Recitation record partial update preserves omitted remark
@pytest.mark.asyncio
async def test_x_p1_14_recitation_record_partial_update_preserves_remark(client: AsyncClient):
    sess = await _register(client, "v8_xp1_14", "v8_xp1_14@example.com")
    h = _auth_headers(sess)
    cls_id, stu_id = await _create_class_and_student(client, h, "三年2班", "李小华", "09")
    task_id = (await client.post(f"/api/v1/classes/{cls_id}/recitations", headers=h, json={"title": "岳阳楼记", "subject": "语文"})).json()["data"]["id"]

    assert (await client.put(f"/api/v1/recitations/{task_id}/record", headers=h, json={"student_id": stu_id, "status": "needs_retry", "remark": "第三段需加强"})).status_code == 200
    assert (await client.put(f"/api/v1/recitations/{task_id}/record", headers=h, json={"student_id": stu_id, "status": "passed"})).status_code == 200
    recs = (await client.get(f"/api/v1/recitations/{task_id}/records", headers=h)).json()["data"]["items"]
    assert recs[0]["status"] == "passed" and recs[0]["remark"] == "第三段需加强"

    assert (await client.put(f"/api/v1/recitations/{task_id}/record", headers=h, json={"student_id": stu_id, "status": "passed", "remark": None})).status_code == 200
    recs2 = (await client.get(f"/api/v1/recitations/{task_id}/records", headers=h)).json()["data"]["items"]
    assert recs2[0]["remark"] is None


# 10. X-P1-19: AI task review preserves question metadata keys omitted by client
@pytest.mark.asyncio
async def test_x_p1_19_ai_task_review_preserves_question_metadata(client: AsyncClient):
    sess = await _register(client, "v8_xp1_19", "v8_xp1_19@example.com")
    h = _auth_headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "六年1班"})).json()["data"]["id"]
    task_id = (await client.post("/api/v1/ai/tasks", headers=h, json={"task_type": "exam_grading", "class_id": cls_id})).json()["data"]["id"]

    raw_json = json.dumps(
        {
            "total_score": 18,
            "full_score": 20,
            "overall_comment": "不错",
            "questions": [
                {"no": 1, "question": "计算 3 * 7", "result": "correct", "score": 10, "full_score": 10, "confidence": 0.95, "comment": "正确"},
                {"no": 2, "question": "解方程 2x = 16", "result": "partial", "score": 8, "full_score": 10, "confidence": 0.72, "comment": "步骤略简"},
            ],
        },
        ensure_ascii=False,
    )
    assert (await client.post(f"/api/v1/ai/tasks/{task_id}/ingest-result", headers=h, json={"raw_model_text": raw_json})).status_code == 200

    async with get_session_factory()() as db:
        res = (await db.execute(select(AITaskResult).where(AITaskResult.task_id == uuid.UUID(task_id)))).scalar_one()
        updated_raw = dict(res.raw_ai_output or {})
        qs = [dict(q) for q in updated_raw.get("questions", [])]
        qs[0]["math_verify"], qs[0]["crop_data_url"] = {"verified": True, "expr": "3*7=21"}, "data:image/jpeg;base64,Q1CROP"
        qs[1]["math_verify"], qs[1]["crop_data_url"] = {"verified": False, "expr": "2x=16"}, "data:image/jpeg;base64,Q2CROP"
        updated_raw["questions"] = qs
        res.raw_ai_output = updated_raw
        await db.commit()

    rev1 = await client.put(
        f"/api/v1/ai/tasks/{task_id}/review",
        headers=h,
        json={
            "total_score": 19,
            "overall_comment": "复核后 19 分",
            "questions": [
                {"no": 1, "score": 10, "full_score": 10, "comment": "满分"},
                {"no": "2", "score": 9, "full_score": 10, "comment": "加回 1 分"},
            ],
        },
    )
    assert rev1.status_code == 200, rev1.text
    edited_qs = (await client.get(f"/api/v1/ai/tasks/{task_id}", headers=h)).json()["data"]["result"]["teacher_edited_output"]["questions"]
    assert edited_qs[0]["question"] == "计算 3 * 7" and edited_qs[0]["result"] == "correct"
    assert edited_qs[0]["math_verify"] == {"verified": True, "expr": "3*7=21"} and edited_qs[0]["crop_data_url"] == "data:image/jpeg;base64,Q1CROP"
    assert edited_qs[1]["question"] == "解方程 2x = 16" and edited_qs[1]["result"] == "partial"
    assert edited_qs[1]["math_verify"] == {"verified": False, "expr": "2x=16"} and edited_qs[1]["crop_data_url"] == "data:image/jpeg;base64,Q2CROP"


# 11. X-P2-10: Exam summary includes pass_score and excellent_score
@pytest.mark.asyncio
async def test_x_p2_10_exam_summary_includes_pass_and_excellent_scores(client: AsyncClient):
    sess = await _register(client, "v8_xp2_10", "v8_xp2_10@example.com")
    h = _auth_headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "高一1班"})).json()["data"]["id"]
    exam_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            headers=h,
            json={"title": "数学月考", "subject": "数学", "exam_date": "2026-04-20", "full_score": 150, "pass_score": 90, "excellent_score": 127.5},
        )
    ).json()["data"]["id"]
    summary = (await client.get(f"/api/v1/exams/{exam_id}/summary", headers=h)).json()["data"]
    assert summary["exam"]["full_score"] == 150.0 and summary["exam"]["pass_score"] == 90.0 and summary["exam"]["excellent_score"] == 127.5


# 12. X-P2-12: Resolving sync conflict writes AuditLog entry
@pytest.mark.asyncio
async def test_x_p2_12_resolve_conflict_writes_audit_log(client: AsyncClient):
    sess = await _register(client, "v8_xp2_12", "v8_xp2_12@example.com")
    h = _auth_headers(sess)
    cls_id, stu_id = await _create_class_and_student(client, h, "高二2班", "周冲突", "31")
    att_sess_id = (await client.post(f"/api/v1/classes/{cls_id}/attendance/sessions", headers=h, json={"session_date": "2026-04-21", "period_label": "第一节"})).json()["data"]["id"]

    assert (await client.put(f"/api/v1/attendance/sessions/{att_sess_id}/records", headers=h, json={"records": [{"student_id": stu_id, "status": "late", "remark": "迟到3分钟"}]})).status_code == 200
    push = await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={"operations": [_sync_op(cls_id, "attendance_record", str(uuid.uuid4()), "update", {"session_id": att_sess_id, "student_id": stu_id, "status": "absent"}, base_version=1)]},
    )
    res0 = push.json()["data"]["results"][0]
    assert res0["status"] == "conflict"
    conflict_id = res0["conflict"]["conflict_id"]

    resolve = await client.post(
        "/api/v1/sync/resolve-conflict",
        headers=h,
        json={"conflict_id": conflict_id, "strategy": "apply_client_as_new_revision", "note": "以离线端记录为准"},
    )
    assert resolve.status_code == 200, resolve.text

    async with get_session_factory()() as db:
        log = (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.action == "sync.resolve_conflict",
                    AuditLog.entity_type == "sync_conflict",
                    AuditLog.entity_id == conflict_id,
                )
            )
        ).scalar_one_or_none()
        assert log is not None and str(log.workspace_id) == sess["workspaces"][0]["id"] and str(log.actor_id) == sess["user"]["id"]
        assert log.details is not None
        assert log.details["resolution"] == "apply_client_as_new_revision"
        assert log.details["strategy"] == "apply_client_as_new_revision"
        assert log.details["entity_type"] == "attendance_record"


@pytest.mark.asyncio
async def test_post_v8_expired_refresh_token_cannot_logout_live_session(client: AsyncClient):
    from datetime import timedelta

    from app.core.security import hash_token
    from app.models.auth import RefreshToken
    from app.models.base import utcnow

    sess1 = await _register(client, "exp_logout_t", "exp_logout_t@example.com")
    old_refresh = sess1["refresh_token"]
    async with get_session_factory()() as db:
        row = (
            await db.execute(select(RefreshToken).where(RefreshToken.token_hash == hash_token(old_refresh)))
        ).scalar_one()
        row.expires_at = utcnow() - timedelta(days=1)
        await db.commit()

    # Re-login on same device creates an active session
    login2 = await client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "exp_logout_t", "password": "Password123", "device_identifier": "web-default"},
    )
    assert login2.status_code == 200
    sess2 = login2.json()["data"]

    # Expired old_refresh MUST be rejected (401) and MUST NOT revoke sess2
    bad_logout = await client.post("/api/v1/auth/logout", json={"refresh_token": old_refresh})
    assert bad_logout.status_code == 401
    assert bad_logout.json()["code"] == "AUTH_TOKEN_EXPIRED"

    me = await client.get("/api/v1/auth/me", headers=_auth_headers(sess2))
    assert me.status_code == 200


@pytest.mark.asyncio
async def test_post_v8_profile_point_records_scoped_to_current_class(client: AsyncClient):
    sess = await _register(client, "pts_scope_t", "pts_scope_t@example.com")
    h = _auth_headers(sess)
    cls_a, stu_id = await _create_class_and_student(client, h, "高三A班", "陈转班", "88")
    cls_b = (await client.post("/api/v1/classes", headers=h, json={"name": "高三B班", "grade_name": "高三"})).json()["data"]["id"]

    assert (await client.post(f"/api/v1/classes/{cls_a}/points", headers=h, json={"student_id": stu_id, "delta": 10, "reason": "A班机密备注"})).status_code == 200
    assert (await client.patch(f"/api/v1/students/{stu_id}", headers=h, json={"class_id": cls_b})).status_code == 200
    assert (await client.post(f"/api/v1/classes/{cls_b}/points", headers=h, json={"student_id": stu_id, "delta": 5, "reason": "B班积极回答"})).status_code == 200

    prof = (await client.get(f"/api/v1/students/{stu_id}/profile", headers=h)).json()["data"]
    assert prof["points_total"] == 5
    assert prof["workspace_points_total"] == 15
    assert len(prof["point_records"]) == 1
    assert prof["point_records"][0]["reason"] == "B班积极回答"
