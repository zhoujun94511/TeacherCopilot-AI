"""Standalone self-hosted ASR microservice for TeacherCopilot-AI.

Engine: faster-whisper (CTranslate2 int8, MIT License) with built-in PyAV decoding
(supports .wav, .mp3, .m4a, .webm, .ogg, .aac, .flac without external ffmpeg).
Exposes an OpenAI-compatible POST /v1/audio/transcriptions endpoint.
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

logger = logging.getLogger("tc.asr")
app = FastAPI(title="TeacherCopilot Self-Hosted ASR Service", version="1.0.0")

_MODEL_LOCK = threading.Lock()
_ASR_INFER_SEM = threading.Semaphore(2)
_MODEL: Any = None
_MODEL_SIZE = os.environ.get("ASR_MODEL_SIZE", "base").strip() or "base"
_COMPUTE_TYPE = os.environ.get("ASR_COMPUTE_TYPE", "int8").strip() or "int8"
_MAX_AUDIO_BYTES = 15 * 1024 * 1024


def _get_model() -> Any:
    global _MODEL
    if _MODEL is None:
        with _MODEL_LOCK:
            if _MODEL is None:
                from faster_whisper import WhisperModel

                _MODEL = WhisperModel(
                    _MODEL_SIZE,
                    device="cpu",
                    compute_type=_COMPUTE_TYPE,
                )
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
