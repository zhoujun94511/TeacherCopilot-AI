import pytest
from httpx import AsyncClient

from app.ai.providers.adapter import ProviderConfig, get_provider_adapter, infer_vendor_from_model


def test_vendor_inference_and_protocol_adapters():
    assert infer_vendor_from_model("claude-sonnet-5-5") == "anthropic"
    assert infer_vendor_from_model("qwen-flash") == "qwen"
    assert infer_vendor_from_model("gemini-3.8-flash") == "gemini"
    assert infer_vendor_from_model("deepseek-flash") == "deepseek"
    assert infer_vendor_from_model("gpt-5") == "openai"
    assert infer_vendor_from_model("llama3.2-vision") == "ollama"

    # Anthropic Claude 5.5 native /v1/messages protocol (MUST omit temperature/top_p/top_k)
    anth = get_provider_adapter("anthropic")
    url, headers, body = anth.build_request(
        ProviderConfig("anthropic", "https://api.anthropic.com/v1", "sk-ant-123", "claude-sonnet-5-5"),
        [{"role": "system", "content": "你是语文老师"}, {"role": "user", "content": "批改作文"}],
    )
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["x-api-key"] == "sk-ant-123"
    assert headers["anthropic-version"] == "2023-06-01"
    assert body["model"] == "claude-sonnet-5-5"
    assert "temperature" not in body
    assert body["system"] == "你是语文老师"
    assert anth.extract_text({"content": [{"type": "text", "text": "优秀"}]}) == "优秀"

    # OpenAI GPT-5 protocol (MUST use max_completion_tokens + verbosity + reasoning_effort, omit temperature/max_tokens)
    oai = get_provider_adapter("openai")
    o_url, o_headers, o_body = oai.build_request(
        ProviderConfig("openai", "https://api.openai.com/v1", "sk-oai-123", "gpt-5", max_tokens=4000),
        [{"role": "user", "content": "生成期中试卷"}],
    )
    assert o_url == "https://api.openai.com/v1/chat/completions"
    assert o_headers["Authorization"] == "Bearer sk-oai-123"
    assert o_body["model"] == "gpt-5"
    assert o_body["max_completion_tokens"] == 4000
    assert o_body["verbosity"] == "low"
    assert o_body["reasoning_effort"] == "low"
    assert "max_tokens" not in o_body
    assert "temperature" not in o_body

    # DeepSeek V4.1-Flash (deepseek-flash) over /v1/chat/completions
    ds = get_provider_adapter("deepseek")
    d_url, d_headers, d_body = ds.build_request(
        ProviderConfig("deepseek", "https://api.deepseek.com/v1", "sk-ds-123", "deepseek-flash", thinking_mode="suppress"),
        [{"role": "user", "content": "解析几何题"}],
    )
    assert d_url == "https://api.deepseek.com/v1/chat/completions"
    assert d_headers["Authorization"] == "Bearer sk-ds-123"
    assert d_body["model"] == "deepseek-flash"
    assert d_body["enable_thinking"] is False

    # Gemini 3.8 Flash native generateContent protocol
    gem = get_provider_adapter("gemini")
    g_url, g_headers, g_body = gem.build_request(
        ProviderConfig("gemini", "https://generativelanguage.googleapis.com/v1beta", "AIza-test", "gemini-3.8-flash"),
        [{"role": "system", "content": "严谨判分"}, {"role": "user", "content": "第1题"}],
    )
    assert g_url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
    assert g_headers["x-goog-api-key"] == "AIza-test"
    assert g_body["systemInstruction"]["parts"][0]["text"] == "严谨判分"
    assert gem.extract_text({"candidates": [{"content": {"parts": [{"text": "95分"}]}}]}) == "95分"

    # Qwen OpenAI-compatible protocol with thinking suppress
    qwen = get_provider_adapter("qwen")
    q_url, q_headers, q_body = qwen.build_request(
        ProviderConfig(
            "qwen",
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "sk-qwen-123",
            "qwen-flash",
            thinking_mode="suppress",
        ),
        [{"role": "user", "content": "识别试卷"}],
    )
    assert q_url == "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    assert q_headers["Authorization"] == "Bearer sk-qwen-123"
    assert q_body["enable_thinking"] is False


@pytest.mark.asyncio
async def test_multi_vendor_provider_lifecycle_api(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "multi_vendor_admin",
            "email": "mv@school.edu.cn",
            "password": "Password123",
            "display_name": "模型管理员",
        },
    )
    data = reg.json()["data"]
    headers = {"Authorization": f"Bearer {data['access_token']}", "X-Workspace-Id": data["workspaces"][0]["id"]}

    # 1. Presets cover all 5 cloud vendors + Ollama with latest 2026 default models
    presets = (await client.get("/api/v1/ai/presets", headers=headers)).json()["data"]["items"]
    by_key = {p["key"]: p for p in presets}
    assert by_key["anthropic"]["default_model"] == "claude-sonnet-5-5"
    assert by_key["qwen"]["default_model"] == "qwen-flash"
    assert by_key["gemini"]["default_model"] == "gemini-3.8-flash"
    assert by_key["deepseek"]["default_model"] == "deepseek-flash"
    assert by_key["openai"]["default_model"] == "gpt-5"
    assert by_key["ollama"]["default_model"] == "qwen2.5vl"

    # 2. Add Anthropic (auto-default) + Gemini
    p_anth = (
        await client.post(
            "/api/v1/ai/providers",
            json={
                "name": "Anthropic Claude 5.5",
                "provider_type": "anthropic",
                "api_key": "sk-ant-real-secret-9999",
                "model_name": "claude-sonnet-5-5",
            },
            headers=headers,
        )
    ).json()["data"]
    assert p_anth["is_default"] is True
    assert p_anth["base_url"] == "https://api.anthropic.com/v1"

    p_gem = (
        await client.post(
            "/api/v1/ai/providers",
            json={
                "name": "Google Gemini 3.8",
                "provider_type": "gemini",
                "api_key": "AIzaSy-secret-8888",
                "model_name": "gemini-3.8-flash",
            },
            headers=headers,
        )
    ).json()["data"]
    assert p_gem["is_default"] is False

    # 3. Protocol test verifies native auth header & real HTTP probe without leaking key
    from unittest.mock import AsyncMock, patch

    import httpx

    mock_probe_resp = httpx.Response(200, json={"id": "ok", "content": [{"text": "pong"}]})
    mock_probe_client = AsyncMock()
    mock_probe_client.__aenter__.return_value = mock_probe_client
    mock_probe_client.post.return_value = mock_probe_resp

    with patch("app.modules.ai.providers_router.httpx.AsyncClient", return_value=mock_probe_client):
        t_anth = (await client.post(f"/api/v1/ai/providers/{p_anth['id']}/test", headers=headers)).json()["data"]
        assert t_anth["auth_header"] == "x-api-key"
        assert t_anth["resolved_endpoint"] == "https://api.anthropic.com/v1/messages"
        assert t_anth["ready"] is True
        assert t_anth["status_code"] == 200

        t_gem = (await client.post(f"/api/v1/ai/providers/{p_gem['id']}/test", headers=headers)).json()["data"]
        assert t_gem["auth_header"] == "x-goog-api-key"
        assert "gemini-3.8-flash:generateContent" in t_gem["resolved_endpoint"]
        assert t_gem["ready"] is True

    # 4. Masked edit preserves original API key
    upd = await client.put(
        f"/api/v1/ai/providers/{p_anth['id']}",
        json={"name": "Anthropic 备课主力", "api_key": "sk-a****9999"},
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["data"]["api_key_masked"] == "sk-a****9999"

    # 5. Activate Gemini as default, then delete Gemini -> Anthropic promoted back to default
    act = await client.post(f"/api/v1/ai/providers/{p_gem['id']}/activate", headers=headers)
    assert act.status_code == 200
    del_resp = await client.delete(f"/api/v1/ai/providers/{p_gem['id']}", headers=headers)
    assert del_resp.status_code == 200

    remaining = (await client.get("/api/v1/ai/providers", headers=headers)).json()["data"]["items"]
    assert len(remaining) == 1
    assert remaining[0]["id"] == p_anth["id"]
    assert remaining[0]["is_default"] is True

    # 6. Simplified key-only creation auto-fills name, base_url, model_name from preset
    quick_resp = await client.post(
        "/api/v1/ai/providers",
        json={
            "provider_type": "qwen",
            "api_key": "sk-qwen-key-only-7777",
        },
        headers=headers,
    )
    assert quick_resp.status_code == 200
    q_data = quick_resp.json()["data"]
    assert q_data["name"] == "通义千问 Qwen"
    assert q_data["model_name"] == "qwen-flash"
    assert q_data["base_url"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert q_data["api_key_set"] is True
    assert q_data["capabilities"]["vision"] is True


@pytest.mark.asyncio
async def test_native_sse_streaming_anthropic_gemini_dify():
    from unittest.mock import patch

    class _FakeSSEResp:
        def __init__(self, sse_lines: list[str]) -> None:
            self.headers = {"content-type": "text/event-stream"}
            self._lines = sse_lines

        @staticmethod
        def raise_for_status() -> None:
            return None

        async def aiter_lines(self):
            for ln in self._lines:
                yield ln

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

    class _FakeClient:
        def __init__(self, sse_lines: list[str]) -> None:
            self._lines = sse_lines
            self.captured_url = ""
            self.captured_body: dict = {}

        def stream(self, _method: str, url: str, **_kwargs):
            self.captured_url = url
            self.captured_body = dict(_kwargs.get("json") or {})
            return _FakeSSEResp(self._lines)

    # 1. Anthropic native SSE
    anth_client = _FakeClient(
        [
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"你好"}}',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"，老师"}}',
            'data: {"type":"message_stop"}',
        ]
    )
    anth_cfg = ProviderConfig("anthropic", "https://api.anthropic.com/v1", "sk-ant", "claude-sonnet-5-5", stream=True)
    with patch("app.ai.providers.anthropic.get_shared_http_client", return_value=anth_client):
        chunks = [c async for c in get_provider_adapter("anthropic").stream_chat_completion(anth_cfg, [{"role": "user", "content": "hi"}])]
    assert "".join(chunks) == "你好，老师"
    assert anth_client.captured_body.get("stream") is True

    # 2. Gemini native SSE (:streamGenerateContent?alt=sse)
    gem_client = _FakeClient(
        [
            'data: {"candidates":[{"content":{"parts":[{"text":"教案"}]}}]}',
            'data: {"candidates":[{"content":{"parts":[{"text":"已完成"}]}}]}',
        ]
    )
    gem_cfg = ProviderConfig("gemini", "https://generativelanguage.googleapis.com/v1beta", "AIza", "gemini-3.8-flash", stream=True)
    with patch("app.ai.providers.gemini.get_shared_http_client", return_value=gem_client):
        chunks = [c async for c in get_provider_adapter("gemini").stream_chat_completion(gem_cfg, [{"role": "user", "content": "hi"}])]
    assert "".join(chunks) == "教案已完成"
    assert ":streamGenerateContent?alt=sse" in gem_client.captured_url

    # 3. Dify native SSE (response_mode="streaming")
    dify_client = _FakeClient(
        [
            'data: {"event":"message","answer":"评语"}',
            'data: {"event":"message","answer":"草稿"}',
            'data: {"event":"message_end"}',
        ]
    )
    dify_cfg = ProviderConfig("dify", "https://dify.school.local/v1", "app-key", "dify-bot", stream=True)
    with patch("app.ai.providers.dify_provider.get_shared_http_client", return_value=dify_client):
        chunks = [c async for c in get_provider_adapter("dify").stream_chat_completion(dify_cfg, [{"role": "user", "content": "hi"}])]
    assert "".join(chunks) == "评语草稿"
    assert dify_client.captured_body.get("response_mode") == "streaming"
