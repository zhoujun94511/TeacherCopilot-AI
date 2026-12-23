import pytest
from httpx import AsyncClient

from app.ai.providers.anthropic import AnthropicProvider


@pytest.mark.asyncio
async def test_batch2_ai_conversation_pii_redaction_and_task_detail(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    captured_messages = []

    async def fake_chat(_self, config, messages):
        captured_messages.extend(messages)
        return f"[{config.provider_type}:{config.model_name}] 教案草稿：分数乘法单元教学设计"

    monkeypatch.setattr(AnthropicProvider, "chat_completion", fake_chat)

    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "b2_ai_user",
            "email": "b2@school.edu.cn",
            "password": "Password123",
            "display_name": "林老师",
        },
    )
    data = reg.json()["data"]
    headers = {"Authorization": f"Bearer {data['access_token']}", "X-Workspace-Id": data["workspaces"][0]["id"]}
    cls_id = (await client.post("/api/v1/classes", json={"name": "六年级1班"}, headers=headers)).json()["data"]["id"]

    # Configure Anthropic provider
    await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "Anthropic Claude",
            "provider_type": "anthropic",
            "api_key": "sk-ant-test-1234",
            "model_name": "claude-sonnet-4-20250514",
        },
        headers=headers,
    )

    # Create conversation & send prompt containing minor's parent phone -> must be redacted!
    conv_id = (
        await client.post(
            "/api/v1/ai/conversations",
            json={"skill_name": "lesson-planning", "title": "分数乘法教案", "class_id": cls_id},
            headers=headers,
        )
    ).json()["data"]["id"]

    chat = await client.post(
        f"/api/v1/ai/conversations/{conv_id}/chat",
        json={"prompt": "帮我写一节分数乘法教案，家长联系电话 13900139000 不要发出去"},
        headers=headers,
    )
    assert chat.status_code == 200
    body = chat.json()["data"]
    assert body["provider_type"] == "anthropic"
    assert "13900139000" not in body["redacted_prompt"]
    assert "[PHONE_REDACTED]" in body["redacted_prompt"]
    assert all("13900139000" not in m["content"] for m in captured_messages)

    msgs = (await client.get(f"/api/v1/ai/conversations/{conv_id}/messages", headers=headers)).json()["data"]["items"]
    assert len(msgs) == 2
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"

    # Task detail endpoint returns full result & logs for review drawer
    task_id = (
        await client.post(
            "/api/v1/ai/tasks",
            json={"task_type": "exam_grading", "class_id": cls_id, "image_filenames": ["p1.jpg"]},
            headers=headers,
        )
    ).json()["data"]["id"]
    await client.post(
        f"/api/v1/ai/tasks/{task_id}/ingest-result",
        json={
            "raw_model_text": '{"full_score":100,"total_score":88,"overall_comment":"不错","questions":[{"no":"1","score":88,"full_score":100,"result":"partial","confidence":55,"comment":"需复核"}]}'
        },
        headers=headers,
    )
    detail = (await client.get(f"/api/v1/ai/tasks/{task_id}", headers=headers)).json()["data"]
    assert detail["status"] == "review_required"
    assert detail["result"]["low_confidence_count"] == 1
    assert len(detail["logs"]) >= 2
