from unittest.mock import AsyncMock, patch

import pytest

from app.ai.guardrails import RepetitionCircuitBreaker
from app.ai.ocr_adapter import PaddleOCRAdapter
from app.ai.providers.adapter import ProviderConfig, get_provider_adapter


def test_repetition_circuit_breaker_halts_degenerate_loop():
    breaker = RepetitionCircuitBreaker(window_size=10, max_repeats=3)
    out = []
    for _ in range(6):
        piece, halted = breaker.feed("重复内容测试ABC!")
        if piece:
            out.append(piece)
        if halted:
            break
    assert breaker.halted is True
    assert len(out) < 6


def test_dify_provider_contract_and_paddle_ocr_parser():
    adapter = get_provider_adapter("dify")
    cfg = ProviderConfig(
        provider_type="dify",
        base_url="http://dify.local/v1",
        api_key="app-dify-secret",
        model_name="teaching-workflow",
    )
    url, headers, body = adapter.build_request(cfg, [{"role": "user", "content": "生成语文教案"}])
    assert url == "http://dify.local/v1/chat-messages"
    assert headers["Authorization"] == "Bearer app-dify-secret"
    assert body["query"] == "生成语文教案"
    assert adapter.extract_text({"answer": "教学目标如下"}) == "教学目标如下"
    assert adapter.extract_text({"data": {"outputs": {"text": "工作流结果"}}}) == "工作流结果"

    parsed = PaddleOCRAdapter.parse_response(
        {"blocks": [{"text": "第一题 计算 12+8=20", "confidence": 0.98, "bbox": [0, 0, 100, 20]}]}
    )
    assert parsed.status == "ok"
    assert "12+8=20" in parsed.full_text
    assert len(parsed.blocks) == 1


@pytest.mark.asyncio
async def test_paddle_ocr_unconfigured_fallback():
    ocr = PaddleOCRAdapter(endpoint="")
    res = await ocr.recognize_image_bytes(b"fake-png")
    assert res.status == "not_configured"


@pytest.mark.asyncio
async def test_ai_conversation_sse_streaming_endpoint(client):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "b8_sse",
            "email": "b8_sse@example.com",
            "password": "Password123",
            "display_name": "流式测试老师",
        },
    )
    data = reg.json()["data"]
    h = {"Authorization": f"Bearer {data['access_token']}", "X-Workspace-Id": data["workspaces"][0]["id"]}

    await client.post(
        "/api/v1/ai/providers",
        headers=h,
        json={
            "name": "DeepSeek V4.1-Flash",
            "provider_type": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-test-ds",
            "model_name": "deepseek-flash",
            "is_default": True,
        },
    )
    conv = (
        await client.post(
            "/api/v1/ai/conversations",
            headers=h,
            json={"title": "教案流式对话", "skill_name": "lesson-planning"},
        )
    ).json()["data"]

    with patch(
        "app.ai.providers.base.BaseLLMProvider.chat_completion",
        new=AsyncMock(return_value="一、教学目标：掌握分数加减法。\n二、课堂互动：小组讨论。"),
    ):
        resp = await client.post(
            f"/api/v1/ai/conversations/{conv['id']}/chat/stream",
            headers=h,
            json={"prompt": "帮我写一份五年级数学教案，家长电话 13900139000 不要保留"},
        )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers.get("content-type", "")
    assert "event: delta" in resp.text
    assert "event: done" in resp.text
    assert "掌握分数加减法" in resp.text
