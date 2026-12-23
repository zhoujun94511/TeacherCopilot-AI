"""Security & PII Audit Remediation Regression Tests (H4, M1, M2, M4, M6, L3)."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import Settings, validate_runtime_security
from app.core.database import get_session_factory
from app.models.audit import AuditLog
from app.models.core_business import Student, StudentGuardian


async def _register(client: AsyncClient, username: str, email: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": "Password123!",
            "display_name": username,
            "device_identifier": f"dev-{username}",
            "platform": "web",
        },
    )
    assert resp.status_code == 200, resp.text
    d = resp.json()["data"]
    return {
        "Authorization": f"Bearer {d['access_token']}",
        "X-Workspace-Id": d["workspaces"][0]["id"],
        "user_id": d["user"]["id"],
    }


def _auth_headers(ctx: dict[str, str]) -> dict[str, str]:
    return {"Authorization": ctx["Authorization"], "X-Workspace-Id": ctx["X-Workspace-Id"]}


def test_m2_validate_runtime_security_blocks_insecure_production():
    bad_prod = Settings(
        app_env="production",
        jwt_secret_key="dev-only-secret-key-change-in-production-32bytes",
        app_encryption_key="",
    )
    with pytest.raises(RuntimeError, match="不安全的生产配置"):
        validate_runtime_security(bad_prod)

    good_prod = Settings(
        app_env="production",
        jwt_secret_key="a" * 40,
        app_encryption_key="b" * 40,
    )
    validate_runtime_security(good_prod)


@pytest.mark.asyncio
async def test_h4_cascade_delete_and_full_anonymize(client: AsyncClient):
    owner = await _register(client, "sec_h4_owner", "sec_h4_owner@school.edu.cn")
    h = _auth_headers(owner)

    cls_id = (await client.post("/api/v1/classes", json={"name": "五年级2班"}, headers=h)).json()["data"]["id"]
    stu_a = (
        await client.post(
            f"/api/v1/classes/{cls_id}/students",
            json={"name": "测试小明", "student_no": "202601", "teacher_note": "家长情绪敏感"},
            headers=h,
        )
    ).json()["data"]["id"]
    stu_b = (
        await client.post(
            f"/api/v1/classes/{cls_id}/students",
            json={"name": "测试小红", "student_no": "202602"},
            headers=h,
        )
    ).json()["data"]["id"]

    await client.post(
        f"/api/v1/students/{stu_a}/guardians",
        json={"name": "小明妈妈", "relation": "母亲", "phone": "13800138001", "address": "阳光小区1栋"},
        headers=h,
    )
    await client.post(
        f"/api/v1/students/{stu_b}/guardians",
        json={"name": "小红爸爸", "relation": "父亲", "phone": "13800138002"},
        headers=h,
    )

    # 1. Soft-delete stu_b must cascade soft-delete its guardian
    del_resp = await client.delete(f"/api/v1/students/{stu_b}", headers=h)
    assert del_resp.status_code == 200
    async with get_session_factory()() as db:
        g_b = (
            await db.execute(select(StudentGuardian).where(StudentGuardian.student_id == uuid.UUID(stu_b)))
        ).scalars().all()
        assert len(g_b) == 1 and g_b[0].deleted_at is not None

    # 2. Anonymize stu_a must scrub student PII and hard-delete guardian rows
    anon_resp = await client.post(f"/api/v1/students/{stu_a}/anonymize", headers=h)
    assert anon_resp.status_code == 200
    async with get_session_factory()() as db:
        s_row = await db.get(Student, uuid.UUID(stu_a))
        assert s_row is not None
        assert s_row.name == "已注销学生"
        assert s_row.student_no is None
        assert s_row.teacher_note is None
        assert s_row.deleted_at is not None
        g_a = (
            await db.execute(select(StudentGuardian).where(StudentGuardian.student_id == uuid.UUID(stu_a)))
        ).scalars().all()
        assert len(g_a) == 0


@pytest.mark.asyncio
async def test_m1_report_card_post_passcode_and_owner_checked_revoke(client: AsyncClient):
    owner = await _register(client, "sec_m1_owner", "sec_m1_owner@school.edu.cn")
    h = _auth_headers(owner)

    cls_id = (await client.post("/api/v1/classes", json={"name": "三年级1班"}, headers=h)).json()["data"]["id"]
    stu1 = (await client.post(f"/api/v1/classes/{cls_id}/students", json={"name": "林一"}, headers=h)).json()["data"]["id"]
    stu2 = (await client.post(f"/api/v1/classes/{cls_id}/students", json={"name": "林二"}, headers=h)).json()["data"]["id"]

    share_resp = await client.post(
        f"/api/v1/students/{stu1}/report-card/share",
        json={"expires_in_hours": 24, "passcode": "654321"},
        headers=h,
    )
    assert share_resp.status_code == 200
    token = share_resp.json()["data"]["token"]

    # POST without passcode -> 403 PASSCODE_REQUIRED
    r_no = await client.post(f"/api/v1/public/report-cards/{token}", json={})
    assert r_no.status_code == 403

    # POST with JSON body passcode -> 200
    r_ok = await client.post(f"/api/v1/public/report-cards/{token}", json={"passcode": "654321"})
    assert r_ok.status_code == 200
    assert r_ok.json()["data"]["report"]["student_name"] == "林一"

    # GET with X-Report-Passcode header -> 200 (never in URL query string)
    r_hdr = await client.get(f"/api/v1/public/report-cards/{token}", headers={"X-Report-Passcode": "654321"})
    assert r_hdr.status_code == 200

    # Revoking token using stu2's student_id must fail with 404 (ownership check!)
    r_wrong = await client.delete(f"/api/v1/students/{stu2}/report-card/share/{token}", headers=h)
    assert r_wrong.status_code == 404

    # Revoking token using stu1's student_id succeeds and invalidates link immediately
    r_rev = await client.delete(f"/api/v1/students/{stu1}/report-card/share/{token}", headers=h)
    assert r_rev.status_code == 200
    assert r_rev.json()["data"]["revoked"] is True

    r_after = await client.post(f"/api/v1/public/report-cards/{token}", json={"passcode": "654321"})
    assert r_after.status_code == 404


@pytest.mark.asyncio
async def test_m4_viewer_contact_masking_roster_export_block_and_profile_audit(client: AsyncClient):
    owner = await _register(client, "sec_m4_owner", "sec_m4_owner@school.edu.cn")
    viewer = await _register(client, "sec_m4_viewer", "sec_m4_viewer@school.edu.cn")
    oh = _auth_headers(owner)

    cls_id = (await client.post("/api/v1/classes", json={"name": "四年级3班"}, headers=oh)).json()["data"]["id"]
    stu_id = (await client.post(f"/api/v1/classes/{cls_id}/students", json={"name": "周同学"}, headers=oh)).json()["data"]["id"]
    await client.post(
        f"/api/v1/students/{stu_id}/guardians",
        json={"name": "周父", "relation": "父亲", "phone": "13912345678", "wechat": "zhou_wx_99", "address": "幸福路88号"},
        headers=oh,
    )

    # Invite viewer to workspace with viewer role and grant read-only class membership
    inv = await client.post(
        f"/api/v1/workspaces/{owner['X-Workspace-Id']}/members",
        json={"identifier": "sec_m4_viewer", "role": "viewer"},
        headers=oh,
    )
    assert inv.status_code == 200, inv.text
    cls_mem = await client.post(
        f"/api/v1/classes/{cls_id}/members",
        json={"user_id": viewer["user_id"], "role": "viewer"},
        headers=oh,
    )
    assert cls_mem.status_code == 200, cls_mem.text
    vh = {"Authorization": viewer["Authorization"], "X-Workspace-Id": owner["X-Workspace-Id"]}

    # Viewer cannot export student roster
    exp = await client.get(f"/api/v1/classes/{cls_id}/students/export?format=csv", headers=vh)
    assert exp.status_code == 403

    # Viewer sees masked guardian contacts on profile
    prof = await client.get(f"/api/v1/students/{stu_id}/profile", headers=vh)
    assert prof.status_code == 200
    g_list = prof.json()["data"]["guardians"]
    assert len(g_list) == 1
    assert g_list[0]["phone"] == "139****78"
    assert g_list[0]["address"] == "（已隐藏）"

    # Profile view must be recorded in AuditLog
    async with get_session_factory()() as db:
        logs = (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.action == "student.profile_view",
                    AuditLog.entity_id == stu_id,
                )
            )
        ).scalars().all()
        assert len(logs) >= 1


@pytest.mark.asyncio
async def test_l3_non_streaming_chat_hides_raw_upstream_exception(client: AsyncClient):
    owner = await _register(client, "sec_l3_owner", "sec_l3_owner@school.edu.cn")
    h = _auth_headers(owner)

    await client.post(
        "/api/v1/ai/providers",
        json={"name": "FailLLM", "provider_type": "openai", "api_key": "sk-secret-key-999", "model_name": "gpt-4o"},
        headers=h,
    )
    conv_id = (
        await client.post("/api/v1/ai/conversations", json={"skill_name": "lesson-planning", "title": "测试"}, headers=h)
    ).json()["data"]["id"]

    fake_adapter = AsyncMock()
    fake_adapter.chat_completion.side_effect = RuntimeError("INTERNAL_SECRET_UPSTREAM_HOST:10.0.0.99")
    with patch("app.modules.ai.chat_router.get_provider_adapter", return_value=fake_adapter):
        resp = await client.post(f"/api/v1/ai/conversations/{conv_id}/chat", json={"prompt": "你好"}, headers=h)
    assert resp.status_code == 502
    assert "INTERNAL_SECRET_UPSTREAM_HOST" not in resp.text
    assert "模型调用失败" in resp.json()["message"]
