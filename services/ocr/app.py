import base64
import gc
import io
import logging
import os
import re
import threading
import time
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from typing import Any

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from rapidocr import EngineType, ModelType, OCRVersion, RapidOCR

logger = logging.getLogger(__name__)
Image.MAX_IMAGE_PIXELS = 40_000_000
_ocr_engine: RapidOCR | None = None
_ocr_engine_lock = threading.Lock()
_ocr_infer_sem = threading.Semaphore(2)
_ocr_last_used: float = 0.0
_ocr_stop_event = threading.Event()
_IDLE_RELEASE_SECONDS = max(0, int(os.environ.get("OCR_IDLE_RELEASE_SECONDS", "0") or "0"))
_MIN_IMAGE_SIDE = 16


def release_ocr_engine() -> bool:
    """Release RapidOCR / ONNXRuntime session references and reclaim memory."""
    global _ocr_engine
    with _ocr_engine_lock:
        if _ocr_engine is None:
            return False
        _ocr_engine = None
    gc.collect()
    logger.info("RapidOCR model resources released")
    return True


def _idle_reaper_loop() -> None:
    interval = max(15.0, min(60.0, _IDLE_RELEASE_SECONDS / 3.0))
    while not _ocr_stop_event.wait(interval):
        if _ocr_engine is None:
            continue
        if (time.monotonic() - _ocr_last_used) >= _IDLE_RELEASE_SECONDS:
            if _ocr_infer_sem.acquire(blocking=False):
                try:
                    if (time.monotonic() - _ocr_last_used) >= _IDLE_RELEASE_SECONDS:
                        release_ocr_engine()
                finally:
                    _ocr_infer_sem.release()


def _prewarm_ocr_engine() -> None:
    try:
        get_ocr_engine()
    except Exception as exc:
        logger.warning("Background RapidOCR pre-warm deferred: %s", exc)


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    _ocr_stop_event.clear()
    threading.Thread(target=_prewarm_ocr_engine, name="ocr-prewarm", daemon=True).start()
    if _IDLE_RELEASE_SECONDS > 0:
        threading.Thread(target=_idle_reaper_loop, name="ocr-idle-reaper", daemon=True).start()
    try:
        yield
    finally:
        _ocr_stop_event.set()
        release_ocr_engine()


app = FastAPI(title="TeacherCopilot OCR Service (PP-OCRv5 ONNX)", version="0.3.0", lifespan=_lifespan)


def get_ocr_engine() -> RapidOCR:
    global _ocr_engine, _ocr_last_used
    if _ocr_engine is None:
        with _ocr_engine_lock:
            if _ocr_engine is None:
                _ocr_engine = RapidOCR(
                    params={
                        "Det.engine_type": EngineType.ONNXRUNTIME,
                        "Det.ocr_version": OCRVersion.PPOCRV5,
                        "Det.model_type": ModelType.MOBILE,
                        "Rec.engine_type": EngineType.ONNXRUNTIME,
                        "Rec.ocr_version": OCRVersion.PPOCRV5,
                        "Rec.model_type": ModelType.MOBILE,
                    }
                )
    _ocr_last_used = time.monotonic()
    engine = _ocr_engine
    assert engine is not None
    return engine


class OCRRequest(BaseModel):
    image_base64: str = Field(max_length=20_000_000)
    filename: str = Field(default="exam.jpg", max_length=255)
    dual_pass: bool = True


def _decode_exif_corrected_bgr(raw_bytes: bytes) -> np.ndarray:
    """Decode image with EXIF orientation correction (fixes rotated iPhone/Android photos)."""
    pil_img = Image.open(io.BytesIO(raw_bytes))
    orig_w, orig_h = pil_img.size
    if orig_w < _MIN_IMAGE_SIDE or orig_h < _MIN_IMAGE_SIDE:
        raise ValueError(f"Image too small ({orig_w}x{orig_h}); minimum is {_MIN_IMAGE_SIDE}x{_MIN_IMAGE_SIDE}")
    pil_img = ImageOps.exif_transpose(pil_img).convert("RGB")
    # Limit extreme resolution while preserving small handwriting legibility
    max_side = 2200
    w, h = pil_img.size
    if w < _MIN_IMAGE_SIDE or h < _MIN_IMAGE_SIDE:
        raise ValueError(f"Image too small ({w}x{h}); minimum is {_MIN_IMAGE_SIDE}x{_MIN_IMAGE_SIDE}")
    if max(w, h) > max_side:
        scale = max_side / float(max(w, h))
        pil_img = pil_img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    rgb = np.array(pil_img)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def _assess_image_quality(bgr: np.ndarray) -> dict[str, Any]:
    """Compute brightness, contrast, and Laplacian blur metrics to flag risky classroom photos."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    brightness = float(np.mean(gray)) if gray.size else 0.0
    contrast = float(np.std(gray)) if gray.size else 0.0
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var()) if gray.size else 0.0

    # 2x2 quadrant illumination spread to detect uneven desk shadows
    h, w = int(gray.shape[0]), int(gray.shape[1])
    min_side = min(h, w)
    if h < 2 or w < 2:
        shadow_spread = 0.0
    else:
        mh, mw = h // 2, w // 2
        quad_means = [
            float(np.mean(gray[:mh, :mw])),
            float(np.mean(gray[:mh, mw:])),
            float(np.mean(gray[mh:, :mw])),
            float(np.mean(gray[mh:, mw:])),
        ]
        shadow_spread = max(quad_means) - min(quad_means)

    warnings: list[str] = []
    if min_side < 550:
        warnings.append(f"分辨率偏低（{w}×{h}），密排公式与小字易漏检，已自动启用 2× 超分增强")
    if blur_score < 55.0:
        warnings.append("图片偏模糊，字迹边缘不清晰，建议教师重点复核")
    if brightness < 75.0:
        warnings.append("拍摄光线偏暗，已自动执行阴影补偿，建议核对原图")
    elif brightness > 238.0 and contrast < 22.0:
        warnings.append("图片存在过曝泛白，浅色铅笔字迹可能漏识")
    if shadow_spread >= 45.0:
        warnings.append(f"检测到局部阴影/光照不均（明暗差 {round(shadow_spread)}），已自动启用去阴影补偿")
    if contrast < 25.0:
        warnings.append("对比度偏低，已自动增强对比度")

    return {
        "width": w,
        "height": h,
        "min_side": min_side,
        "brightness": round(brightness, 1),
        "contrast": round(contrast, 1),
        "blur_score": round(blur_score, 1),
        "shadow_spread": round(shadow_spread, 1),
        "warnings": warnings,
    }


def _enhance_classroom_exam(bgr: np.ndarray) -> np.ndarray:
    """
    Illumination- & resolution-robust preprocessing for student exam papers:
    0. Adaptive 2x bicubic super-resolution when short side < 1100px (rescues small math formulas & subscripts)
    1. Morphological background estimation -> removes uneven desk shadows & warm lamp cast
    2. CLAHE local contrast enhancement -> lifts faint pencil handwriting
    3. Gentle bilateral denoise + unsharp mask -> sharpens strokes without paper grain noise
    """
    work = bgr
    h, w = int(work.shape[0]), int(work.shape[1])
    if min(h, w) < 1100:
        scale = min(2.0, 2200.0 / float(max(h, w)))
        if scale > 1.1:
            work = cv2.resize(work, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)

    lab = cv2.cvtColor(work, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)

    # 1. Estimate smooth background illumination and divide out shadows
    kernel_size = max(31, (min(work.shape[:2]) // 20) | 1)
    bg_blur = cv2.GaussianBlur(l_chan, (kernel_size, kernel_size), 0)
    bg_blur = np.maximum(bg_blur, 1)
    shadow_free = np.clip((l_chan.astype(np.float32) / bg_blur.astype(np.float32)) * 230.0, 0, 255).astype(np.uint8)

    # 2. CLAHE to lift faint handwriting strokes
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    enhanced_l = clahe.apply(shadow_free)

    # 3. Gentle denoise + unsharp mask
    denoised = cv2.bilateralFilter(enhanced_l, d=5, sigmaColor=25, sigmaSpace=25)
    blurred = cv2.GaussianBlur(denoised, (0, 0), 1.2)
    sharpened = cv2.addWeighted(denoised, 1.35, blurred, -0.35, 0)

    merged = cv2.merge([sharpened, a_chan, b_chan])
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


_Q_ANCHOR_RE = re.compile(r"^\s*(?:第\s*)?(\d{1,2})\s*[.、)）题]")


def _segment_question_crops(img_bgr: np.ndarray, blocks: list[dict[str, Any]], max_crops: int = 20) -> list[dict[str, Any]]:
    """Segment page into per-question cropped strips based on detected question number anchors."""
    h, w = img_bgr.shape[:2]
    if h < 100 or w < 100 or not blocks:
        return []

    anchors: list[tuple[str, float]] = []
    seen_nos: set[str] = set()
    for b in blocks:
        m = _Q_ANCHOR_RE.match(b.get("text", ""))
        bbox = b.get("bbox") or []
        if not m or len(bbox) < 8:
            continue
        q_no = m.group(1)
        if q_no in seen_nos:
            continue
        ys = [bbox[1], bbox[3], bbox[5], bbox[7]]
        y_top = min(ys)
        seen_nos.add(q_no)
        anchors.append((q_no, y_top))

    if not anchors:
        return []
    anchors.sort(key=lambda x: x[1])

    crops: list[dict[str, Any]] = []
    for idx, (q_no, y_start) in enumerate(anchors[:max_crops]):
        y_end = anchors[idx + 1][1] if idx + 1 < len(anchors) else float(h)
        y1 = max(0, int(y_start) - 14)
        y2 = min(h, max(y1 + 60, int(y_end) + 8))
        strip = img_bgr[y1:y2, 0:w]
        if strip.size == 0:
            continue
        # Resize crop thumbnail width <= 800px for fast Web drawer preview
        if strip.shape[1] > 800:
            s = 800.0 / float(strip.shape[1])
            strip = cv2.resize(strip, (800, max(20, int(strip.shape[0] * s))), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", strip, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            continue
        # Gather OCR lines inside this strip
        q_lines = [
            b["text"]
            for b in blocks
            if len(b.get("bbox") or []) >= 8 and y1 <= ((b["bbox"][1] + b["bbox"][5]) / 2.0) <= y2
        ]
        crops.append(
            {
                "no": q_no,
                "y_ratio_start": round(y1 / float(h), 4),
                "y_ratio_end": round(y2 / float(h), 4),
                "ocr_text": "\n".join(q_lines),
                "crop_data_url": "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii"),
            }
        )
    return crops


def _run_rapid_ocr(img_bgr: np.ndarray) -> list[dict[str, Any]]:
    engine = get_ocr_engine()
    with _ocr_infer_sem:
        output = engine(img_bgr)
    blocks: list[dict[str, Any]] = []
    if output is None:
        return blocks

    # RapidOCR v2/v3 returns RapidOCROutput(boxes, txts, scores)
    boxes = getattr(output, "boxes", None)
    texts = getattr(output, "txts", None)
    scores = getattr(output, "scores", None)
    if isinstance(boxes, Iterable) and isinstance(texts, Iterable) and isinstance(scores, Iterable):
        for bbox_pts, text_raw, conf_raw in zip(boxes, texts, scores, strict=False):
            text = str(text_raw).strip()
            if not text:
                continue
            conf = float(conf_raw)
            flat_bbox = [round(float(coord), 1) for pt in bbox_pts for coord in pt]
            blocks.append(
                {
                    "text": text,
                    "confidence": round(conf, 4),
                    "bbox": flat_bbox,
                    "low_confidence": conf < 0.80,
                }
            )
        return blocks

    # Legacy tuple (result, elapse) fallback
    raw_list = output[0] if isinstance(output, tuple) else output
    if not isinstance(raw_list, Iterable):
        return blocks
    for item in raw_list:
        bbox_pts, text, conf = item[0], str(item[1]).strip(), float(item[2])
        if not text:
            continue
        flat_bbox = [round(float(coord), 1) for pt in bbox_pts for coord in pt]
        blocks.append(
            {
                "text": text,
                "confidence": round(conf, 4),
                "bbox": flat_bbox,
                "low_confidence": conf < 0.80,
            }
        )
    return blocks


def _score_pass(blocks: list[dict[str, Any]]) -> float:
    if not blocks:
        return 0.0
    total_chars = sum(len(b["text"]) for b in blocks)
    avg_conf = sum(b["confidence"] for b in blocks) / len(blocks)
    return avg_conf * 100.0 + min(total_chars, 1200) * 0.08 + min(len(blocks), 100) * 0.25


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "engine": "rapidocr (PP-OCRv5 ONNX)",
        "engine_loaded": _ocr_engine is not None,
    }


@app.post("/quality-check")
def quality_check(req: OCRRequest) -> dict[str, Any]:
    """Millisecond pre-upload photo quality gate (blur, dim lighting, shadow spread, overexposure)."""
    t0 = time.perf_counter()
    try:
        raw_bytes = base64.b64decode(req.image_base64)
        original_bgr = _decode_exif_corrected_bgr(raw_bytes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image payload: {exc}") from exc

    quality = _assess_image_quality(original_bgr)
    blur = float(quality.get("blur_score", 100.0))
    brightness = float(quality.get("brightness", 150.0))
    shadow_spread = float(quality.get("shadow_spread", 0.0))
    warnings = list(quality.get("warnings") or [])

    if blur < 30.0 or brightness < 55.0:
        pass_level = "retake"
        recommendation = "照片过暗或严重虚焦，建议在明亮处重新拍摄后再提交批改"
    elif warnings or shadow_spread >= 45.0:
        pass_level = "warn"
        recommendation = "检测到轻微光线不均或对比度偏低，可继续批改（系统将自动去阴影补偿）"
    else:
        pass_level = "good"
        recommendation = "画面清晰、光线均匀，适合直接批改"

    return {
        "status": "ok",
        "pass_level": pass_level,
        "recommendation": recommendation,
        "quality": quality,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


@app.post("/ocr")
def recognize(req: OCRRequest) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        raw_bytes = base64.b64decode(req.image_base64)
        original_bgr = _decode_exif_corrected_bgr(raw_bytes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image payload: {exc}") from exc

    quality = _assess_image_quality(original_bgr)
    enhanced_bgr = _enhance_classroom_exam(original_bgr)

    # Dual-pass OCR when requested; single enhanced pass when dual_pass=False
    enhanced_blocks = _run_rapid_ocr(enhanced_bgr)
    if req.dual_pass:
        orig_blocks = _run_rapid_ocr(original_bgr)
        if _score_pass(enhanced_blocks) >= _score_pass(orig_blocks):
            chosen_blocks = enhanced_blocks
            chosen_bgr = enhanced_bgr
            selected_pass = "enhanced_shadow_free"
        else:
            chosen_blocks = orig_blocks
            chosen_bgr = original_bgr
            selected_pass = "original_exif_corrected"
    else:
        chosen_blocks = enhanced_blocks
        chosen_bgr = enhanced_bgr
        selected_pass = "enhanced_shadow_free"

    question_crops = _segment_question_crops(chosen_bgr, chosen_blocks)

    avg_conf = (
        round(sum(b["confidence"] for b in chosen_blocks) / len(chosen_blocks), 4)
        if chosen_blocks
        else 0.0
    )
    low_conf_count = sum(1 for b in chosen_blocks if b["confidence"] < 0.80)

    if low_conf_count > 0:
        quality["warnings"].append(f"有 {low_conf_count} 处手写识别置信度低于 80%，已标记供 AI 与教师重点复核")

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "status": "ok",
        "filename": req.filename,
        "selected_pass": selected_pass,
        "elapsed_ms": elapsed_ms,
        "avg_confidence": avg_conf,
        "low_confidence_blocks": low_conf_count,
        "quality": quality,
        "blocks": chosen_blocks,
        "question_crops": question_crops,
        "full_text": "\n".join(b["text"] for b in chosen_blocks),
    }
