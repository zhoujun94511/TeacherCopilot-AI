import pytest
from httpx import AsyncClient

from app.ai.asr_adapter import ASRAdapter, ASRResult


@pytest.mark.asyncio
async def test_asr_status_and_transcribe_with_pii_redaction(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "asr_teacher",
            "email": "asr_teacher@example.com",
            "password": "Password123",
            "display_name": "语音老师",
        },
    )
    assert reg.status_code == 200
    d = reg.json()["data"]
    headers = {
        "Authorization": f"Bearer {d['access_token']}",
        "X-Workspace-Id": d["workspaces"][0]["id"],
    }

    # 1. Capability status probe
    st = await client.get("/api/v1/ai/asr/status", headers=headers)
    assert st.status_code == 200
    assert "supported_formats" in st.json()["data"]

    # 2. Unsupported extension rejected with 422
    bad_ext = await client.post(
        "/api/v1/ai/asr/transcribe",
        headers=headers,
        files={"file": ("note.txt", b"not audio", "text/plain")},
    )
    assert bad_ext.status_code == 422

    # 3. Unconfigured ASR returns explicit 503 ASR_NOT_CONFIGURED
    monkeypatch.delenv("ASR_ENDPOINT", raising=False)
    monkeypatch.setattr(ASRAdapter, "_has_local_faster_whisper", staticmethod(lambda: False))
    unconfigured = await client.post(
        "/api/v1/ai/asr/transcribe",
        headers=headers,
        files={"file": ("voice.m4a", b"fake-m4a-bytes", "audio/mp4")},
    )
    assert unconfigured.status_code == 503
    assert unconfigured.json()["code"] == "ASR_NOT_CONFIGURED"

    # 4. Configured ASR adapter succeeds and redacts minor PII (phone numbers)
    async def fake_transcribe(_self, audio_bytes: bytes, filename: str, language: str = "zh") -> ASRResult:
        assert len(audio_bytes) > 0
        assert filename.endswith(".wav")
        return ASRResult(
            text="请帮三年级一班写一份分数乘法教案，家长电话 13812345678",
            language=language,
            engine="http_asr:SenseVoiceSmall",
            duration_ms=42.5,
        )

    monkeypatch.setattr(ASRAdapter, "transcribe_bytes", fake_transcribe)
    ok = await client.post(
        "/api/v1/ai/asr/transcribe",
        headers=headers,
        files={"file": ("lesson.wav", b"RIFF....WAVEfmt ", "audio/wav")},
        data={"language": "zh"},
    )
    assert ok.status_code == 200
    body = ok.json()["data"]
    assert "分数乘法教案" in body["text"]
    assert "13812345678" not in body["text"]
    assert body["engine"] == "http_asr:SenseVoiceSmall"
