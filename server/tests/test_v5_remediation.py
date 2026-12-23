"""Targeted regression tests for Track A (Backend & Microservices) v5 remediation items."""

from __future__ import annotations

import asyncio
import io
import os
import tempfile
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.ai.guardrails import normalize_confidence, parse_and_normalize_grading_json
from app.ai.math_verifier import verify_answer_equivalence
from app.ai.providers.base import ProviderConfig
from app.ai.providers.dify_provider import DifyProvider
from app.ai.providers.openai_compat import OpenAICompatibleProvider
from app.ai.url_guard import validate_provider_base_url
from app.core.config import get_settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.database import get_session_factory
from app.core.exceptions import AppError
from app.core.rate_limit import is_trusted_proxy
from app.core.spreadsheet import sanitize_sheet_title
from app.main import create_app
from app.models.ai import AIProvider
from app.models.core_business import Student
from app.modules.ai.batch_grading_router import match_student_from_text


async def _register(client: AsyncClient, username: str, email: str) -> dict[str, str]:
    r = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": email, "password": "Password123", "display_name": username},
    )
    assert r.status_code == 200
    d = r.json()["data"]
    return {
        "access_token": d["access_token"],
        "workspace_id": d["workspaces"][0]["id"],
        "user_id": d["user"]["id"],
    }


def _headers(sess: dict[str, str], lang: str = "zh-CN") -> dict[str, str]:
    return {
        "Authorization": f"Bearer {sess['access_token']}",
        "X-Workspace-Id": sess["workspace_id"],
        "Accept-Language": lang,
        "X-Sync-Protocol-Version": "1.0",
    }


@pytest.mark.asyncio
async def test_be_p0_1_cross_tenant_source_id_blocked(client: AsyncClient):
    s_a = await _register(client, "tenant_a", "ta@example.com")
    s_b = await _register(client, "tenant_b", "tb@example.com")
    ha, hb = _headers(s_a), _headers(s_b)

    cls_a = (await client.post("/api/v1/classes", json={"name": "A班"}, headers=ha)).json()["data"]["id"]
    exam_a = (
        await client.post(
            f"/api/v1/classes/{cls_a}/exams",
            json={"title": "机密期中考试", "subject": "数学", "exam_date": "2026-10-01", "full_score": 100},
            headers=ha,
        )
    ).json()["data"]
    # BE-P2-18: create_exam returns complete schema
    assert exam_a["exam_date"] == "2026-10-01"
    assert exam_a["pass_score"] == 60.0
    assert exam_a["excellent_score"] == 85.0
    assert exam_a["exam_type"] == "quiz"

    cls_b = (await client.post("/api/v1/classes", json={"name": "B班"}, headers=hb)).json()["data"]["id"]
    idor = await client.post(
        "/api/v1/ai/tasks",
        json={
            "task_type": "exam_grading",
            "class_id": cls_b,
            "source_type": "exam",
            "source_id": exam_a["id"],
        },
        headers=hb,
    )
    assert idor.status_code == 404


@pytest.mark.asyncio
async def test_be_p0_2_api_key_encryption_and_provider_schema(client: AsyncClient):
    cipher = encrypt_secret("  sk-live-secret-9876543210  \n")
    assert cipher.startswith("enc:v1:")
    assert "sk-live-secret" not in cipher
    assert decrypt_secret(cipher) == "sk-live-secret-9876543210"
    assert decrypt_secret("legacy-plain-key") == "legacy-plain-key"

    sess = await _register(client, "enc_owner", "enc@example.com")
    h = _headers(sess)
    res = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Test OpenAI",
            "provider_type": "openai",
            "base_url": "https://api.openai.com/v1",
            "api_key": "  sk-test-1234567890abcd  ",
            "model_name": "gpt-4o-mini",
        },
        headers=h,
    )
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["api_key_set"] is True
    assert data["api_key_masked"] == "sk-t****abcd"
    assert "capabilities" in data and "default_params" in data and data["is_active"] is True

    async with get_session_factory()() as db:
        row = (await db.execute(select(AIProvider).where(AIProvider.id == uuid.UUID(data["id"])))).scalar_one()
        assert row.api_key_encrypted.startswith("enc:v1:")
        assert "sk-test-1234567890abcd" not in row.api_key_encrypted
        assert decrypt_secret(row.api_key_encrypted) == "sk-test-1234567890abcd"


@pytest.mark.asyncio
async def test_be_p0_3_demoted_viewer_cannot_approve_leave_and_removed_member_hidden_tasks(client: AsyncClient):
    owner = await _register(client, "rbac_owner_v5", "ro5@example.com")
    teacher = await _register(client, "rbac_teacher_v5", "rt5@example.com")
    ho = _headers(owner)

    cls_id = (await client.post("/api/v1/classes", json={"name": "三班"}, headers=ho)).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", json={"name": "张三"}, headers=ho)
    ).json()["data"]["id"]

    # Invite teacher to owner's workspace & assign as homeroom_teacher with leave approval
    add_ws = await client.post(
        f"/api/v1/workspaces/{owner['workspace_id']}/members",
        json={"identifier": "rbac_teacher_v5", "role": "teacher"},
        headers=ho,
    )
    assert add_ws.status_code == 200
    ws_member_id = add_ws.json()["data"]["id"]

    add_cm = await client.post(
        f"/api/v1/classes/{cls_id}/members",
        json={"user_id": teacher["user_id"], "role": "homeroom_teacher", "can_approve_leave": True},
        headers=ho,
    )
    assert add_cm.status_code == 200
    cm_id = add_cm.json()["data"]["id"]

    ht = {
        "Authorization": f"Bearer {teacher['access_token']}",
        "X-Workspace-Id": owner["workspace_id"],
    }
    # Teacher creates a class AI task
    t_res = await client.post(
        "/api/v1/ai/tasks",
        json={"task_type": "exam_grading", "class_id": cls_id},
        headers=ht,
    )
    assert t_res.status_code == 200
    task_id = t_res.json()["data"]["id"]

    # Create a pending leave request
    now = datetime.now(UTC)
    lv_res = await client.post(
        f"/api/v1/classes/{cls_id}/leaves",
        json={
            "student_id": stu_id,
            "leave_type": "sick",
            "start_at": now.isoformat(),
            "end_at": (now + timedelta(hours=4)).isoformat(),
            "reason": "发烧请假",
        },
        headers=ho,
    )
    assert lv_res.status_code == 200
    leave_id = lv_res.json()["data"]["id"]

    # Demote teacher to workspace viewer (ClassMember still exists!)
    demote = await client.patch(
        f"/api/v1/workspaces/{owner['workspace_id']}/members/{ws_member_id}",
        json={"role": "viewer"},
        headers=ho,
    )
    assert demote.status_code == 200

    # Demoted viewer MUST be blocked from approving leave
    approve = await client.post(f"/api/v1/leaves/{leave_id}/approve", headers=ht)
    assert approve.status_code == 403

    # Remove teacher from class -> teacher MUST no longer see the class AI task they created
    rem = await client.delete(f"/api/v1/classes/{cls_id}/members/{cm_id}", headers=ho)
    assert rem.status_code == 200
    tasks_list = await client.get("/api/v1/ai/tasks", headers=ht)
    assert tasks_list.status_code == 200
    assert all(item["id"] != task_id for item in tasks_list.json()["data"]["items"])


@pytest.mark.asyncio
async def test_be_p1_4_online_points_recitation_emit_sync_and_immutable_point_update(client: AsyncClient):
    sess = await _register(client, "sync_v5_user", "sv5@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", json={"name": "四班"}, headers=h)).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", json={"name": "李四"}, headers=h)
    ).json()["data"]["id"]

    pt_res = await client.post(
        f"/api/v1/classes/{cls_id}/points",
        json={"student_id": stu_id, "delta": 5, "reason": "认真笔记"},
        headers=h,
    )
    assert pt_res.status_code == 200
    pt_id = pt_res.json()["data"]["id"]

    rec_task = (
        await client.post(f"/api/v1/classes/{cls_id}/recitations", json={"title": "古诗背诵"}, headers=h)
    ).json()["data"]["id"]
    rec_upd = await client.put(
        f"/api/v1/recitations/{rec_task}/record",
        json={"student_id": stu_id, "status": "passed"},
        headers=h,
    )
    assert rec_upd.status_code == 200

    pull = await client.get("/api/v1/sync/pull?cursor=0", headers=h)
    changes = pull.json()["data"]["changes"]
    assert any(c["entity_type"] == "point_record" and c["entity_id"] == pt_id for c in changes)
    assert any(c["entity_type"] == "recitation_record" for c in changes)

    # Sync update on immutable point_record is rejected; delete without student_id succeeds
    push_res = await client.post(
        "/api/v1/sync/push",
        json={
            "protocol_version": "1.0",
            "operations": [
                {
                    "operation_id": str(uuid.uuid4()),
                    "class_id": cls_id,
                    "entity_type": "point_record",
                    "entity_id": pt_id,
                    "operation_type": "update",
                    "base_version": 1,
                    "payload": {"student_id": stu_id, "delta": 9, "reason": "tamper"},
                },
                {
                    "operation_id": str(uuid.uuid4()),
                    "class_id": cls_id,
                    "entity_type": "point_record",
                    "entity_id": pt_id,
                    "operation_type": "delete",
                    "base_version": 1,
                    "payload": {"void_reason": "误操作作废"},
                },
            ],
        },
        headers=_headers(sess, lang="en-US"),
    )
    assert push_res.status_code == 200
    res_items = push_res.json()["data"]["results"]
    assert res_items[0]["status"] == "rejected"
    assert res_items[0]["error"]["code"] == "INVALID_OPERATION"
    assert all(ord(c) < 128 for c in res_items[0]["error"]["message"])
    assert res_items[1]["status"] == "applied"
    assert res_items[1]["entity_version"] == 2


@pytest.mark.asyncio
async def test_be_p1_6_and_p1_8_ai_adoption_guards(client: AsyncClient):
    sess = await _register(client, "adopt_v5", "adopt5@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", json={"name": "五班"}, headers=h)).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", json={"name": "王五"}, headers=h)
    ).json()["data"]["id"]
    exam_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            json={"title": "小测", "subject": "数学", "exam_date": "2026-10-02", "full_score": 50, "pass_score": 30, "excellent_score": 45},
            headers=h,
        )
    ).json()["data"]["id"]

    # Task with score > exam.full_score cannot be adopted
    t1 = (
        await client.post(
            "/api/v1/ai/tasks",
            json={"task_type": "exam_grading", "class_id": cls_id, "source_type": "exam", "source_id": exam_id, "student_id": stu_id},
            headers=h,
        )
    ).json()["data"]["id"]
    await client.post(
        f"/api/v1/ai/tasks/{t1}/ingest-result",
        json={"raw_model_text": '{"total_score": 80, "full_score": 100, "overall_comment": "ok", "questions": []}'},
        headers=h,
    )
    bad_adopt = await client.post(f"/api/v1/ai/tasks/{t1}/adopt", headers=h)
    assert bad_adopt.status_code == 422

    # Fix review score to valid 42 and adopt -> subsequent review/ingest blocked with 409
    rev = await client.put(
        f"/api/v1/ai/tasks/{t1}/review",
        json={"total_score": 42, "overall_comment": "不错", "questions": []},
        headers=h,
    )
    assert rev.status_code == 200
    ok_adopt = await client.post(f"/api/v1/ai/tasks/{t1}/adopt", headers=h)
    assert ok_adopt.status_code == 200

    blocked_ingest = await client.post(
        f"/api/v1/ai/tasks/{t1}/ingest-result",
        json={"raw_model_text": '{"total_score": 10, "full_score": 50, "overall_comment": "stale", "questions": []}'},
        headers=h,
    )
    assert blocked_ingest.status_code == 409
    blocked_review = await client.put(
        f"/api/v1/ai/tasks/{t1}/review",
        json={"total_score": 10, "overall_comment": "stale", "questions": []},
        headers=h,
    )
    assert blocked_review.status_code == 409


def test_be_p1_9_p1_10_p1_15_p2_16_p2_18_pure_unit_hardening():
    # BE-P1-9: SymPy malformed / DoS inputs safely return "unknown"
    assert verify_answer_equivalence("(2x+1", "2x+1") == "unknown"
    assert verify_answer_equivalence("9^9^9", "1") == "unknown"
    assert verify_answer_equivalence("factorial(999999)", "1") == "unknown"
    assert verify_answer_equivalence("2x + 4", "2*(x+2)") == "equivalent"

    # BE-P1-10: Guardrails NaN/Inf/string safety
    assert normalize_confidence(float("nan")) is None
    assert normalize_confidence("inf") is None
    parsed = parse_and_normalize_grading_json(
        '{"total_score": "NaN", "full_score": "abc", "questions": [{"no": 1, "score": "bad", "full_score": 1e9, "confidence": "inf"}]}'
    )
    assert parsed["total_score"] == 0.0
    assert parsed["full_score"] <= 9999.99

    # BE-P1-15: OpenAICompatibleProvider & DifyProvider
    oai = OpenAICompatibleProvider()
    assert oai.extract_text({"choices": [{"message": {"content": None}}]}) == ""
    with pytest.raises(ValueError):
        oai.extract_text({"choices": []})
    with pytest.raises(ValueError):
        oai.extract_text({"error": {"message": "rate limit"}})

    dify = DifyProvider()
    cfg = ProviderConfig(provider_type="dify", base_url="https://api.dify.ai/v1", api_key="k", model_name="m")
    _, _, body = dify.build_request(
        cfg,
        [
            {"role": "system", "content": "班级平均分88"},
            {"role": "user", "content": "分析一下"},
        ],
    )
    assert "班级平均分88" in body["query"]
    assert body["inputs"]["system_prompt"] == "班级平均分88"
    with pytest.raises(ValueError):
        dify.build_request(
            cfg,
            [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AA=="}}]}],
        )

    # BE-P2-16: SSRF hardening
    for bad_url in ("http://localhost.:8000", "http://ocr:8866", "http://minio:9000", "http://redis:6379"):
        with pytest.raises(AppError):
            asyncio.run(validate_provider_base_url(bad_url, "openai_compatible"))
    assert asyncio.run(validate_provider_base_url("http://localhost:11434/v1", "ollama")) == "http://localhost:11434/v1"

    # BE-P2-18: Proxy CIDR, spreadsheet trailing quote, digit-boundary student_no
    assert is_trusted_proxy("172.20.0.5") is True
    assert is_trusted_proxy("172.2.0.5") is False
    title = sanitize_sheet_title("a" * 30 + "'extra")
    assert len(title) <= 31 and not title.endswith("'")

    s1 = Student(workspace_id=uuid.uuid4(), class_id=uuid.uuid4(), name="甲", student_no="1")
    s12 = Student(workspace_id=uuid.uuid4(), class_id=uuid.uuid4(), name="乙", student_no="12")
    assert match_student_from_text("IMG_20260501.jpg", [s1, s12]) is None
    assert match_student_from_text("数学卷_12_乙.jpg", [s1, s12]) is s12


@pytest.mark.asyncio
async def test_be_p2_17_and_p2_18_auth_codes_report_card_early_leave_and_spa_api_404(client: AsyncClient):
    # Weak password -> AUTH_PASSWORD_WEAK
    weak = await client.post(
        "/api/v1/auth/register",
        json={"username": "weak_u", "email": "weak@example.com", "password": "onlyletters", "display_name": "W"},
        headers={"Accept-Language": "en-US"},
    )
    assert weak.status_code == 422
    assert weak.json()["code"] == "AUTH_PASSWORD_WEAK"

    sess = await _register(client, "rc_v5_teacher", "rcv5@example.com")
    h_en = _headers(sess, lang="en-US")

    # Wrong old password -> AUTH_OLD_PASSWORD_WRONG
    bad_pw = await client.put(
        "/api/v1/auth/password",
        json={"old_password": "WrongPassword9", "new_password": "NewPassword99"},
        headers=h_en,
    )
    assert bad_pw.status_code == 400
    assert bad_pw.json()["code"] == "AUTH_OLD_PASSWORD_WRONG"

    # Report card early_leave + localized English SVG with wrapped <tspan>
    cls_id = (await client.post("/api/v1/classes", json={"name": "Grade 5"}, headers=h_en)).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", json={"name": "Alice", "student_no": "01"}, headers=h_en)
    ).json()["data"]["id"]
    att_sess = (
        await client.post(
            f"/api/v1/classes/{cls_id}/attendance/sessions",
            json={"session_date": "2026-10-05", "period_label": "Period 1"},
            headers=h_en,
        )
    ).json()["data"]["id"]
    await client.put(
        f"/api/v1/attendance/sessions/{att_sess}/records",
        json={"records": [{"student_id": stu_id, "status": "early_leave"}]},
        headers=h_en,
    )
    share = await client.post(
        f"/api/v1/students/{stu_id}/report-card/share",
        json={"teacher_note": "Very diligent student who participates actively every single class and helps peers constantly."},
        headers=h_en,
    )
    assert share.status_code == 200
    assert share.json()["data"]["report"]["attendance"]["early_leave"] == 1

    svg_res = await client.get(f"/api/v1/students/{stu_id}/report-card/svg", headers=h_en)
    assert svg_res.status_code == 200
    assert "Progress Report Card" in svg_res.text
    assert "<tspan" in svg_res.text

    # Case-insensitive gender import & duplicate name detection in score import
    csv_roster = b"student_no,name,gender\n101,DupeName,Male\n102,DupeName,Female\n"
    imp_stu = await client.post(
        f"/api/v1/classes/{cls_id}/students/import",
        files={"file": ("roster.csv", io.BytesIO(csv_roster), "text/csv")},
        headers=h_en,
    )
    assert imp_stu.status_code == 200
    assert imp_stu.json()["data"]["created"] == 2

    ex_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            json={"title": "Midterm", "subject": "Math", "exam_date": "2026-10-06", "full_score": 100},
            headers=h_en,
        )
    ).json()["data"]["id"]
    csv_scores = b"name,score\nDupeName,95\n"
    imp_sc = await client.post(
        f"/api/v1/exams/{ex_id}/scores/import",
        files={"file": ("scores.csv", io.BytesIO(csv_scores), "text/csv")},
        headers=h_en,
    )
    assert imp_sc.status_code == 200
    assert imp_sc.json()["data"]["imported"] == 0
    assert imp_sc.json()["data"]["error_count"] == 1
    assert "Duplicate student name" in imp_sc.json()["data"]["errors"][0]["reason"]

    # BE-P2-18: serve_spa returns 404 JSON for unknown /api/* path
    with tempfile.TemporaryDirectory() as tmp_dist:
        with open(os.path.join(tmp_dist, "index.html"), "w", encoding="utf-8") as f:
            f.write("<html><body>SPA</body></html>")
        prev_serve = os.environ.get("SERVE_WEB_DIST")
        prev_dir = os.environ.get("WEB_DIST_DIR")
        try:
            os.environ["SERVE_WEB_DIST"] = "true"
            os.environ["WEB_DIST_DIR"] = tmp_dist
            get_settings.cache_clear()
            spa_app = create_app()
            async with AsyncClient(transport=ASGITransport(app=spa_app), base_url="http://test") as ac:
                r_api = await ac.get("/api/v1/nonexistent-endpoint")
                assert r_api.status_code == 404
                assert r_api.json()["code"] == "RESOURCE_NOT_FOUND"
                r_ui = await ac.get("/dashboard")
                assert r_ui.status_code == 200
        finally:
            if prev_serve is None:
                os.environ.pop("SERVE_WEB_DIST", None)
            else:
                os.environ["SERVE_WEB_DIST"] = prev_serve
            if prev_dir is None:
                os.environ.pop("WEB_DIST_DIR", None)
            else:
                os.environ["WEB_DIST_DIR"] = prev_dir
            get_settings.cache_clear()
