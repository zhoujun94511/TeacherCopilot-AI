import asyncio
import base64
import logging
import os
from dataclasses import dataclass, field
from typing import Any

from app.core.http_pool import get_shared_http_client

logger = logging.getLogger(__name__)


@dataclass
class OCRBlock:
    text: str
    confidence: float = 0.0
    bbox: list[float] = field(default_factory=list)


@dataclass
class OCRResult:
    status: str  # ok | not_configured | error
    full_text: str = ""
    blocks: list[OCRBlock] = field(default_factory=list)
    selected_pass: str = ""
    avg_confidence: float = 0.0
    low_confidence_blocks: int = 0
    quality: dict[str, Any] = field(default_factory=dict)
    question_crops: list[dict[str, Any]] = field(default_factory=list)
    elapsed_ms: int = 0
    error: str | None = None


class PaddleOCRAdapter:
    """Decoupled HTTP adapter for the local RapidOCR (PP-OCRv4) / PaddleOCR serving endpoint."""

    def __init__(self, endpoint: str | None = None, timeout_sec: float = 45.0) -> None:
        self.endpoint = (endpoint if endpoint is not None else os.environ.get("PADDLE_OCR_ENDPOINT", "")).strip()
        self.timeout_sec = timeout_sec

    async def recognize_image_bytes(self, image_bytes: bytes, filename: str = "exam.png") -> OCRResult:
        if not self.endpoint:
            return OCRResult(
                status="not_configured",
                error="未配置 PADDLE_OCR_ENDPOINT，将回退至多模态大模型直读",
            )
        b64 = await asyncio.to_thread(lambda: base64.b64encode(image_bytes).decode("ascii"))
        try:
            client = get_shared_http_client()
            resp = await client.post(
                self.endpoint,
                json={"image_base64": b64, "filename": filename, "dual_pass": True},
                timeout=self.timeout_sec,
            )
            resp.raise_for_status()
            return self.parse_response(resp.json())
        except Exception as exc:
            return OCRResult(status="error", error=str(exc)[:300])

    async def check_image_quality(self, image_bytes: bytes, filename: str = "exam.jpg") -> dict[str, Any]:
        """Fast pre-upload quality gate (<50ms) to warn teachers about blur/dark shadows before grading."""
        if not self.endpoint:
            return {
                "status": "skipped",
                "pass_level": "good",
                "recommendation": "画质检测服务未启用，可直接提交批改",
                "quality": {"warnings": []},
                "elapsed_ms": 0,
            }
        qc_url = self.endpoint.rstrip("/")
        if qc_url.endswith("/ocr"):
            qc_url = qc_url[: -len("/ocr")] + "/quality-check"
        else:
            qc_url = qc_url + "/quality-check"
        b64 = await asyncio.to_thread(lambda: base64.b64encode(image_bytes).decode("ascii"))
        try:
            client = get_shared_http_client()
            resp = await client.post(
                qc_url,
                json={"image_base64": b64, "filename": filename, "dual_pass": False},
                timeout=8.0,
            )
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            logger.warning("OCR quality check failed (%s): %s", qc_url, exc)
            return {
                "status": "error",
                "pass_level": "good",
                "recommendation": "画质秒检暂时不可用，可直接提交批改",
                "quality": {"warnings": []},
                "elapsed_ms": 0,
            }

    @staticmethod
    def parse_response(payload: dict[str, Any]) -> OCRResult:
        raw_blocks = payload.get("blocks") or payload.get("results") or []
        blocks: list[OCRBlock] = []
        lines: list[str] = []
        for item in raw_blocks:
            if not isinstance(item, dict):
                continue
            txt = str(item.get("text", "")).strip()
            if not txt:
                continue
            conf = float(item.get("confidence", item.get("score", 0.0)) or 0.0)
            raw_bbox = item.get("bbox")
            bbox: list[float] = [float(x) for x in raw_bbox] if isinstance(raw_bbox, list) else []
            blocks.append(OCRBlock(text=txt, confidence=conf, bbox=bbox))
            lines.append(txt)

        avg_conf = payload.get("avg_confidence")
        if avg_conf is None:
            avg_conf = round(sum(b.confidence for b in blocks) / len(blocks), 4) if blocks else 0.0
        low_cnt = payload.get("low_confidence_blocks")
        if low_cnt is None:
            low_cnt = sum(1 for b in blocks if b.confidence < 0.80)
        raw_quality = payload.get("quality")
        quality: dict[str, Any] = dict(raw_quality) if isinstance(raw_quality, dict) else {}
        raw_crops = payload.get("question_crops")
        question_crops: list[dict[str, Any]] = (
            [dict(c) for c in raw_crops if isinstance(c, dict)] if isinstance(raw_crops, list) else []
        )

        return OCRResult(
            status="ok",
            full_text=str(payload.get("full_text") or "\n".join(lines)),
            blocks=blocks,
            selected_pass=str(payload.get("selected_pass") or ""),
            avg_confidence=float(avg_conf),
            low_confidence_blocks=int(low_cnt),
            quality=quality,
            question_crops=question_crops,
            elapsed_ms=int(payload.get("elapsed_ms") or 0),
        )
