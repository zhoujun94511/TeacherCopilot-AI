"""Standalone self-hosted ASR microservice for TeacherCopilot-AI.

Engine: faster-whisper (CTranslate2 int8, MIT License) with built-in PyAV decoding
(supports .wav, .mp3, .m4a, .webm, .ogg, .aac, .flac without external ffmpeg).
Exposes an OpenAI-compatible POST /v1/audio/transcriptions endpoint.
"""

from __future__ import annotations

import asyncio
import gc
import logging
import os
import tempfile
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

logger = logging.getLogger("tc.asr")

_MODEL_LOCK = threading.Lock()
_ASR_INFER_SEM = threading.Semaphore(2)
_MODEL: Any = None
_MODEL_LAST_USED: float = 0.0
_STOP_EVENT = threading.Event()
_MODEL_SIZE = os.environ.get("ASR_MODEL_SIZE", "base").strip() or "base"
_COMPUTE_TYPE = os.environ.get("ASR_COMPUTE_TYPE", "int8").strip() or "int8"
_CPU_THREADS = max(1, int(os.environ.get("ASR_CPU_THREADS", str(min(4, os.cpu_count() or 2))) or "2"))
_PREWARM_ENABLED = os.environ.get("ASR_PREWARM", "true").strip().lower() not in ("0", "false", "no")
_IDLE_RELEASE_SECONDS = max(0, int(os.environ.get("ASR_IDLE_RELEASE_SECONDS", "0") or "0"))
_MAX_AUDIO_BYTES = 15 * 1024 * 1024


def release_asr_model() -> bool:
    """Release faster-whisper / CTranslate2 model references and reclaim memory."""
    global _MODEL
    with _MODEL_LOCK:
        if _MODEL is None:
            return False
        _MODEL = None
    gc.collect()
    logger.info("faster-whisper model resources released (%s/%s)", _MODEL_SIZE, _COMPUTE_TYPE)
    return True


def _idle_reaper_loop() -> None:
    interval = max(15.0, min(60.0, _IDLE_RELEASE_SECONDS / 3.0))
    while not _STOP_EVENT.wait(interval):
        if _MODEL is None:
            continue
        if (time.monotonic() - _MODEL_LAST_USED) >= _IDLE_RELEASE_SECONDS:
            if _ASR_INFER_SEM.acquire(blocking=False):
                try:
                    if (time.monotonic() - _MODEL_LAST_USED) >= _IDLE_RELEASE_SECONDS:
                        release_asr_model()
                finally:
                    _ASR_INFER_SEM.release()


def _prewarm_asr_model() -> None:
    try:
        _get_model()
        logger.info("Background faster-whisper pre-warm complete (%s/%s)", _MODEL_SIZE, _COMPUTE_TYPE)
    except Exception as exc:
        logger.warning("Background faster-whisper pre-warm deferred: %s", exc)


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    _STOP_EVENT.clear()
    if _PREWARM_ENABLED:
        threading.Thread(target=_prewarm_asr_model, name="asr-prewarm", daemon=True).start()
    if _IDLE_RELEASE_SECONDS > 0:
        threading.Thread(target=_idle_reaper_loop, name="asr-idle-reaper", daemon=True).start()
    try:
        yield
    finally:
        _STOP_EVENT.set()
        release_asr_model()


app = FastAPI(title="TeacherCopilot Self-Hosted ASR Service", version="1.0.0", lifespan=_lifespan)


def _get_model() -> Any:
    global _MODEL, _MODEL_LAST_USED
    if _MODEL is None:
        with _MODEL_LOCK:
            if _MODEL is None:
                from faster_whisper import WhisperModel

                _MODEL = WhisperModel(
                    _MODEL_SIZE,
                    device="cpu",
                    compute_type=_COMPUTE_TYPE,
                    cpu_threads=_CPU_THREADS,
                )
    _MODEL_LAST_USED = time.monotonic()
    return _MODEL


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "engine": f"faster-whisper ({_MODEL_SIZE}/{_COMPUTE_TYPE})",
        "model_loaded": _MODEL is not None,
    }


@app.post("/v1/audio/transcriptions")
async def transcribe_audio(
    file: UploadFile = File(...),
    language: str = Form(default="zh"),
    model: str = Form(default=""),
) -> dict[str, Any]:
    _ = model
    raw_bytes = await file.read(_MAX_AUDIO_BYTES + 1)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty audio payload")
    if len(raw_bytes) > _MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio payload exceeds 15 MB limit")

    t0 = time.perf_counter()
    suffix = Path(file.filename or "audio.webm").suffix.lower() or ".webm"

    def _run_transcribe() -> tuple[str, str]:
        with _ASR_INFER_SEM:
            whisper_model = _get_model()
            tmp_path: str | None = None
            try:
                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                    tmp.write(raw_bytes)
                    tmp.flush()
                    tmp_path = tmp.name
                lang_arg = language.strip() or None
                segments, info = whisper_model.transcribe(
                    tmp_path,
                    language=lang_arg,
                    vad_filter=True,
                    beam_size=3,
                )
                out_text = "".join(seg.text for seg in segments).strip()
                out_lang = str(getattr(info, "language", language) or language)
                return out_text, out_lang
            finally:
                if tmp_path:
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass

    try:
        text, detected_lang = await asyncio.to_thread(_run_transcribe)
    except Exception as exc:
        exc_name = type(exc).__name__
        exc_msg = str(exc).lower()
        # Short / muted / truncated browser MediaRecorder blobs produce PyAV InvalidDataError / EOFError.
        # Return an empty transcript (200) so clients show "no clear speech detected" instead of a 502 error.
        if exc_name in ("InvalidDataError", "EOFError", "ValueError") or "invalid data found" in exc_msg or "end of file" in exc_msg:
            logger.warning("ASR skipped unreadable/short audio (%s, %d bytes): %s", suffix, len(raw_bytes), exc)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            return {
                "text": "",
                "language": language,
                "engine": f"faster-whisper:{_MODEL_SIZE}",
                "duration_ms": elapsed_ms,
            }
        logger.exception("ASR transcription failed (%s, %d bytes)", suffix, len(raw_bytes))
        raise HTTPException(status_code=500, detail=f"ASR transcription failed: {exc}") from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "text": text,
        "language": detected_lang,
        "engine": f"faster-whisper:{_MODEL_SIZE}",
        "duration_ms": elapsed_ms,
    }
