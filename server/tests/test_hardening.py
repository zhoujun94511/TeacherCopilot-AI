import pytest

from app.core.rate_limit import reset_memory_rate_limiter


@pytest.mark.asyncio
async def test_health_ready_probe_succeeds(client):
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["status"] == "ready"
    assert body["checks"]["database"] == "ok"


@pytest.mark.asyncio
async def test_login_rate_limit_blocks_excessive_attempts(client):
    reset_memory_rate_limiter()
    # 20 attempts are allowed within the 60s sliding window; the 21st must return 429
    for _ in range(20):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"username_or_email": "ratelimit_probe", "password": "wrong-password"},
        )
        assert resp.status_code == 401

    blocked = await client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "ratelimit_probe", "password": "wrong-password"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "RATE_LIMITED"
    reset_memory_rate_limiter()
