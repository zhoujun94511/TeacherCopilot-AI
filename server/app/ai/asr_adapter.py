"""Decoupled ASR (Automatic Speech Recognition) adapter for TeacherCopilot-AI.

Supports:
1. Self-hosted / OpenAI-compatible HTTP ASR endpoints (e.g., SenseVoice-Small FastAPI,
   faster-whisper-server, Whisper.cpp server, or OpenAI /v1/audio/transcriptions).
2. Local in-process faster-whisper if installed in the Python environment.
3. Explicit capability reporting via `get_asr_status()` for graceful client fallback.
"""

from __future__ import annotations

import gc
import os
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.http_pool import get_shared_http_client

ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".webm", ".ogg", ".aac", ".flac"}
MAX_AUDIO_BYTES = 15 * 1024 * 1024  # 15 MB (~10 min compressed teacher voice note)


@dataclass(frozen=True)
class ASRResult:
    text: str
    language: str
    engine: str
    duration_ms: float


_WHISPER_LOCK = threading.Lock()
_LOCAL_ASR_SEM = threading.Semaphore(2)


def release_local_whisper_model() -> bool:
    """Release cached in-process faster-whisper model (if loaded) on app shutdown."""
    with _WHISPER_LOCK:
        if getattr(ASRAdapter, "_cached_whisper_model", None) is None:
            return False
        ASRAdapter._cached_whisper_model = None  # type: ignore[attr-defined]
        ASRAdapter._cached_whisper_size = None  # type: ignore[attr-defined]
    gc.collect()
    return True


class ASRAdapter:
    def __init__(
        self,
        endpoint: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 45.0,
    ) -> None:
        self.endpoint = (endpoint if endpoint is not None else os.environ.get("ASR_ENDPOINT", "")).strip()
        self.api_key = (api_key if api_key is not None else os.environ.get("ASR_API_KEY", "")).strip()
        self.model = (model if model is not None else os.environ.get("ASR_MODEL", "SenseVoiceSmall")).strip()
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def _has_local_faster_whisper() -> bool:
        try:
            import faster_whisper  # noqa: F401

            return True
        except ImportError:
            return False

    def get_status(self) -> dict[str, Any]:
        if self.endpoint:
            return {
                "available": True,
                "engine": f"http_asr ({self.model})",
                "endpoint_configured": True,
                "supported_formats": sorted(ALLOWED_AUDIO_EXTENSIONS),
                "max_bytes": MAX_AUDIO_BYTES,
            }
        if self._has_local_faster_whisper():
            return {
                "available": True,
                "engine": "local_faster_whisper",
                "endpoint_configured": False,
                "supported_formats": sorted(ALLOWED_AUDIO_EXTENSIONS),
                "max_bytes": MAX_AUDIO_BYTES,
            }
        return {
            "available": False,
            "engine": "unconfigured (clients use on-device OS speech recognition)",
            "endpoint_configured": False,
            "supported_formats": sorted(ALLOWED_AUDIO_EXTENSIONS),
            "max_bytes": MAX_AUDIO_BYTES,
        }

    async def transcribe_bytes(
        self,
        audio_bytes: bytes,
        filename: str,
        language: str = "zh",
    ) -> ASRResult:
        t0 = time.perf_counter()
        if self.endpoint:
            headers: dict[str, str] = {}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            files = {"file": (filename, audio_bytes, "application/octet-stream")}
            data = {"model": self.model, "language": language}
            client = get_shared_http_client()
            resp = await client.post(
                self.endpoint,
                headers=headers,
                files=files,
                data=data,
                timeout=self.timeout_seconds,
            )
            resp.raise_for_status()
            payload = resp.json()
            text = str(payload.get("text") or payload.get("transcript") or "").strip()
            detected_lang = str(payload.get("language") or language)
            elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
            return ASRResult(
                text=text,
                language=detected_lang,
                engine=f"http_asr:{self.model}",
                duration_ms=elapsed,
            )

        if self._has_local_faster_whisper():
            import asyncio

            from faster_whisper import WhisperModel

            model_size = os.environ.get("LOCAL_WHISPER_SIZE", "base")

            def _get_or_load_model():
                with _WHISPER_LOCK:
                    if (
                        getattr(ASRAdapter, "_cached_whisper_model", None) is None
                        or getattr(ASRAdapter, "_cached_whisper_size", None) != model_size
                    ):
                        ASRAdapter._cached_whisper_model = WhisperModel(model_size, device="cpu", compute_type="int8")  # type: ignore[attr-defined]
                        ASRAdapter._cached_whisper_size = model_size  # type: ignore[attr-defined]
                return ASRAdapter._cached_whisper_model  # type: ignore[attr-defined]

            def _run_local_transcribe() -> tuple[str, str]:
                with _LOCAL_ASR_SEM:
                    model = _get_or_load_model()
                    suffix = Path(filename).suffix.lower() or ".wav"
                    tmp_path: str | None = None
                    try:
                        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                            tmp.write(audio_bytes)
                            tmp.flush()
                            tmp_path = tmp.name
                        segments, info = model.transcribe(tmp_path, language=language or None)
                        out_text = "".join(seg.text for seg in segments).strip()
                        out_lang = str(getattr(info, "language", language) or language)
                        return out_text, out_lang
                    finally:
                        if tmp_path:
                            try:
                                os.unlink(tmp_path)
                            except OSError:
                                pass

            text, detected_lang = await asyncio.to_thread(_run_local_transcribe)
            elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
            return ASRResult(
                text=text,
                language=detected_lang,
                engine="local_faster_whisper",
                duration_ms=elapsed,
            )

        raise RuntimeError(
            "服务端尚未配置 ASR_ENDPOINT（推荐接入开源 SenseVoice-Small / faster-whisper），"
            "请优先使用设备端原生语音输入或在 .env 中配置 ASR_ENDPOINT。"
        )
