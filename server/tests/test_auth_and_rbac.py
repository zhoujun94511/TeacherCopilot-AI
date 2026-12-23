import uuid

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_endpoint(client: AsyncClient):
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == "OK"
    assert body["data"]["status"] == "ok"
    assert resp.headers.get("X-Request-Id")


@pytest.mark.asyncio
async def test_register_login_refresh_rotation_and_replay_revocation(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "teacher_li",
            "email": "li@school.edu.cn",
            "password": "Password123",
            "display_name": "李老师",
            "device_identifier": "ios-iphone16",
            "platform": "ios",
        },
    )
    assert reg.status_code == 200
    reg_data = reg.json()["data"]
    access_1 = reg_data["access_token"]
    refresh_1 = reg_data["refresh_token"]
    assert len(reg_data["workspaces"]) == 1

    # Me endpoint works
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_1}"})
    assert me.status_code == 200
    assert me.json()["data"]["user"]["username"] == "teacher_li"

    # Refresh rotates token
    ref = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert ref.status_code == 200
    refresh_2 = ref.json()["data"]["refresh_token"]
    assert refresh_2 != refresh_1

    # Replaying old refresh_1 revokes entire family including refresh_2
    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert replay.status_code == 401
    assert replay.json()["code"] == "AUTH_TOKEN_REVOKED"

    after_replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2})
    assert after_replay.status_code == 401
    assert after_replay.json()["code"] == "AUTH_TOKEN_REVOKED"


@pytest.mark.asyncio
async def test_logout_revokes_device_access(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "teacher_wang",
            "email": "wang@school.edu.cn",
            "password": "Password123",
            "display_name": "王老师",
            "device_identifier": "android-pixel",
            "platform": "android",
        },
    )
    token = reg.json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    out = await client.post("/api/v1/auth/logout", json={}, headers=headers)
    assert out.status_code == 200

    # Access token from revoked device must immediately fail closed
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 401
    assert me.json()["code"] == "AUTH_TOKEN_REVOKED"


@pytest.mark.asyncio
async def test_fail_closed_workspace_and_class_isolation(client: AsyncClient):
    # User A registers & creates a class in Workspace A
    reg_a = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "teacher_a",
            "email": "a@school.edu.cn",
            "password": "Password123",
            "display_name": "张老师",
        },
    )
    token_a = reg_a.json()["data"]["access_token"]
    ws_a = reg_a.json()["data"]["workspaces"][0]["id"]

    # Missing X-Workspace-Id fails closed (400), never falls back
    no_ws = await client.get("/api/v1/classes", headers={"Authorization": f"Bearer {token_a}"})
    assert no_ws.status_code == 400
    assert no_ws.json()["code"] == "WORKSPACE_HEADER_REQUIRED"

    # Create class in Workspace A
    cls_resp = await client.post(
        "/api/v1/classes",
        json={"name": "三年级2班", "grade_level": "三年级", "enrollment_year": 2024},
        headers={"Authorization": f"Bearer {token_a}", "X-Workspace-Id": ws_a},
    )
    assert cls_resp.status_code == 200
    class_a_id = cls_resp.json()["data"]["id"]

    # User B registers in separate Workspace B
    reg_b = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "teacher_b",
            "email": "b@school.edu.cn",
            "password": "Password123",
            "display_name": "陈老师",
        },
    )
    token_b = reg_b.json()["data"]["access_token"]
    ws_b = reg_b.json()["data"]["workspaces"][0]["id"]

    # User B attempting to access Workspace A -> 403
    cross_ws = await client.get(
        "/api/v1/classes",
        headers={"Authorization": f"Bearer {token_b}", "X-Workspace-Id": ws_a},
    )
    assert cross_ws.status_code == 403
    assert cross_ws.json()["code"] == "WORKSPACE_ACCESS_DENIED"

    # User B attempting to access Class A via Workspace B -> 403
    cross_cls = await client.get(
        f"/api/v1/classes/{class_a_id}",
        headers={"Authorization": f"Bearer {token_b}", "X-Workspace-Id": ws_b},
    )
    assert cross_cls.status_code == 403
    assert cross_cls.json()["code"] == "CLASS_ACCESS_DENIED"

    # Non-existent class ID -> 403 (never falls back to default class)
    bad_cls = await client.get(
        f"/api/v1/classes/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {token_a}", "X-Workspace-Id": ws_a},
    )
    assert bad_cls.status_code == 403
    assert bad_cls.json()["code"] == "CLASS_ACCESS_DENIED"


@pytest.mark.asyncio
async def test_qr_login_full_lifecycle_and_cancel(client: AsyncClient):
    from app.core.rate_limit import reset_memory_rate_limiter

    reset_memory_rate_limiter()
    # Register a mobile user (iOS)
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "qr_teacher",
            "email": "qr@school.edu.cn",
            "password": "Password123",
            "display_name": "扫码老师",
            "platform": "ios",
            "device_identifier": "ios-device-qr-1",
            "device_name": "iPhone 15 Pro Max",
        },
    )
    assert reg.status_code == 200
    mobile_token = reg.json()["data"]["access_token"]
    mobile_headers = {"Authorization": f"Bearer {mobile_token}"}

    # 1. Web creates QR login session
    created = await client.post(
        "/api/v1/auth/qr-login/create",
        json={"device_identifier": "web-chrome-1", "device_name": "Chrome on macOS"},
    )
    assert created.status_code == 200
    qr = created.json()["data"]
    ticket = qr["ticket"]
    poll_secret = qr["poll_secret"]
    assert qr["qr_content"] == f"teachercopilot://qr-login?ticket={ticket}"

    # 2. Wrong poll_secret is rejected (403)
    bad_poll = await client.get(f"/api/v1/auth/qr-login/{ticket}", params={"poll_secret": "wrong_secret_12345"})
    assert bad_poll.status_code == 403

    # 3. Initial poll -> pending
    p1 = await client.get(f"/api/v1/auth/qr-login/{ticket}", params={"poll_secret": poll_secret})
    assert p1.status_code == 200
    assert p1.json()["data"]["status"] == "pending"

    # 4. Mobile scans QR
    scanned = await client.post(f"/api/v1/auth/qr-login/{ticket}/scan", headers=mobile_headers)
    assert scanned.status_code == 200
    assert scanned.json()["data"]["web_device_name"] == "Chrome on macOS"
    assert scanned.json()["data"]["account_name"] == "扫码老师"

    # 5. Web poll sees scanned state + mobile platform
    p2 = await client.get(f"/api/v1/auth/qr-login/{ticket}", params={"poll_secret": poll_secret})
    assert p2.status_code == 200
    assert p2.json()["data"]["status"] == "scanned"
    assert p2.json()["data"]["scanned_platform"] == "ios"

    # 6. Mobile confirms Web sign-in
    confirmed = await client.post(f"/api/v1/auth/qr-login/{ticket}/confirm", headers=mobile_headers)
    assert confirmed.status_code == 200
    assert confirmed.json()["data"]["status"] == "confirmed"

    # 7. Web poll receives token_pair and consumes ticket (single-use)
    p3 = await client.get(f"/api/v1/auth/qr-login/{ticket}", params={"poll_secret": poll_secret})
    assert p3.status_code == 200
    assert p3.json()["data"]["status"] == "confirmed"
    web_tokens = p3.json()["data"]["token_pair"]
    assert web_tokens["user"]["username"] == "qr_teacher"

    # Verify issued web token actually authenticates /auth/me
    me_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {web_tokens['access_token']}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["data"]["user"]["username"] == "qr_teacher"

    # Replay poll -> expired (ticket already consumed)
    p4 = await client.get(f"/api/v1/auth/qr-login/{ticket}", params={"poll_secret": poll_secret})
    assert p4.status_code == 200
    assert p4.json()["data"]["status"] == "expired"

    # 8. Cancel flow
    created2 = await client.post(
        "/api/v1/auth/qr-login/create",
        json={"device_identifier": "web-safari-1", "device_name": "Safari"},
    )
    t2 = created2.json()["data"]["ticket"]
    s2 = created2.json()["data"]["poll_secret"]
    await client.post(f"/api/v1/auth/qr-login/{t2}/scan", headers=mobile_headers)
    cancel = await client.post(f"/api/v1/auth/qr-login/{t2}/cancel", headers=mobile_headers)
    assert cancel.status_code == 200
    p_cancel = await client.get(f"/api/v1/auth/qr-login/{t2}", params={"poll_secret": s2})
    assert p_cancel.json()["data"]["status"] == "cancelled"
