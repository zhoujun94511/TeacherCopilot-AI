import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_backend_error_messages_respect_accept_language_header(client: AsyncClient):
    zh_resp = await client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "nonexistent_user", "password": "wrong"},
        headers={"Accept-Language": "zh-CN"},
    )
    assert zh_resp.status_code == 401
    assert zh_resp.headers.get("content-language") == "zh-CN"
    assert zh_resp.json()["code"] == "AUTH_INVALID_CREDENTIALS"

    en_resp = await client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "nonexistent_user", "password": "wrong"},
        headers={"Accept-Language": "en-US"},
    )
    assert en_resp.status_code == 401
    assert en_resp.headers.get("content-language") == "en-US"
    assert en_resp.json()["code"] == "AUTH_INVALID_CREDENTIALS"
    assert en_resp.json()["message"] == "Invalid username or password."
