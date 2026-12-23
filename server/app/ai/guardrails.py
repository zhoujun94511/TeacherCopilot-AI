import json
import math
import pathlib
import re
from typing import Any

from app.core.exceptions import AppError

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
_ID_CARD_RE = re.compile(r"(?<!\d)(\d{17}[\dXx])(?!\d)")


def mask_api_key(raw: str) -> str:
    if not raw:
        return ""
    if len(raw) <= 8:
        return "****"
    return f"{raw[:4]}****{raw[-4:]}"


def validate_image_filenames(filenames: list[str]) -> None:
    for name in filenames:
        ext = pathlib.Path(name).suffix.lower()
        if ext == ".heic" or ext == ".heif":
            raise AppError(
                "FILE_TYPE_NOT_ALLOWED",
                "暂不支持 iPhone HEIC/HEIF 格式，请先转换为 JPG 或 PNG 后再上传",
                status_code=400,
            )
        if ext not in ALLOWED_IMAGE_EXTENSIONS:
            raise AppError(
                "FILE_TYPE_NOT_ALLOWED",
                f"不支持的图片格式 ({ext or '未知'})，仅支持 JPG/PNG/WEBP/BMP",
                status_code=400,
            )


def redact_minor_pii(text: str) -> str:
    """Strip sensitive phone numbers and ID numbers before sending context to external LLMs."""
    redacted = _PHONE_RE.sub("[PHONE_REDACTED]", text)
    redacted = _ID_CARD_RE.sub("[ID_REDACTED]", redacted)
    return redacted


def frame_untrusted_reference(label: str, content: str) -> str:
    """Wrap reference answers or student text as untrusted data to mitigate prompt injection."""
    safe = redact_minor_pii(content)
    return f"<DATA_ONLY label=\"{label}\">\n{safe}\n</DATA_ONLY>"


def _safe_nonneg_score(val: Any, default: float = 0.0, cap: float = 9999.99) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        n = float(val)
    except (ValueError, TypeError):
        return default
    if not math.isfinite(n):
        return default
    return round(max(0.0, min(cap, n)), 2)


def normalize_confidence(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        n = float(val)
        if not math.isfinite(n):
            return None
        if 0 < n <= 1:
            n *= 100
        return max(0, min(100, round(n)))
    s = str(val).strip().lower().replace("%", "")
    mapping = {"high": 85, "medium": 60, "low": 35, "高": 85, "中": 60, "低": 35}
    if s in mapping:
        return mapping[s]
    try:
        parsed = float(s)
    except ValueError:
        return None
    if not math.isfinite(parsed):
        return None
    return normalize_confidence(parsed)


def parse_and_normalize_grading_json(raw_text: str) -> dict[str, Any]:
    """Multi-level JSON parser with trailing-comma repair and low-confidence flagging."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    partial_salvaged = False
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        # Level 2 repair: remove trailing commas before } or ]
        repaired = re.sub(r",\s*([}\]])", r"\1", cleaned)
        start = repaired.find("{")
        end = repaired.rfind("}")
        if start != -1 and end != -1 and end > start:
            parsed = json.loads(repaired[start : end + 1])
            partial_salvaged = True
        else:
            raise ValueError("Unable to parse grading JSON from model output") from None

    if not isinstance(parsed, dict):
        raise ValueError("Grading JSON root must be a JSON object")

    raw_qs = parsed.get("questions") or []
    questions: list[dict[str, Any]] = []
    low_conf = 0
    for idx, q in enumerate(raw_qs or []):
        if not isinstance(q, dict):
            continue
        score = _safe_nonneg_score(q.get("score"), default=0.0)
        full = _safe_nonneg_score(q.get("full_score"), default=0.0)
        if full > 0:
            score = min(score, full)
        conf = normalize_confidence(q.get("confidence"))
        if conf is not None and conf < 60:
            low_conf += 1
        q_entry: dict[str, Any] = {
            "no": str(q.get("no", idx + 1)),
            "question": str(q.get("question", "")),
            "student_answer": str(q.get("student_answer", "")),
            "score": score,
            "full_score": full,
            "result": str(q.get("result", "unknown")),
            "confidence": conf,
            "comment": str(q.get("comment", "")),
        }
        if q.get("standard_answer") is not None:
            q_entry["standard_answer"] = str(q.get("standard_answer", ""))
        questions.append(q_entry)

    total_score = (
        _safe_nonneg_score(sum(q["score"] for q in questions), default=0.0)
        if questions
        else _safe_nonneg_score(parsed.get("total_score"), default=0.0)
    )
    full_score = (
        _safe_nonneg_score(sum(q["full_score"] for q in questions), default=100.0)
        if questions
        else _safe_nonneg_score(parsed.get("full_score"), default=100.0)
    )
    return {
        "total_score": total_score,
        "full_score": full_score,
        "overall_comment": str(parsed.get("overall_comment", "")),
        "questions": questions,
        "low_confidence_count": low_conf,
        "partial_salvaged": partial_salvaged,
    }


class RepetitionCircuitBreaker:
    """Detects degenerate repeating loops in model output and halts generation cleanly in O(1) time/space."""

    def __init__(self, window_size: int = 24, max_repeats: int = 4) -> None:
        self.window_size = window_size
        self.max_repeats = max_repeats
        self._max_buffer_len = max(window_size * (max_repeats * 2 + 2), 256)
        self._buffer = ""
        self.halted = False

    def feed(self, chunk: str) -> tuple[str, bool]:
        if self.halted or not chunk:
            return "", self.halted
        self._buffer += chunk
        if len(self._buffer) > self._max_buffer_len:
            self._buffer = self._buffer[-self._max_buffer_len :]
        if len(self._buffer) >= self.window_size * self.max_repeats:
            tail = self._buffer[-self.window_size :]
            if tail.strip() and self._buffer.count(tail) >= self.max_repeats:
                self.halted = True
                return "", True
        return chunk, False
