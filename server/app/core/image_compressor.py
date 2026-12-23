"""Aspect-ratio-preserving high-quality image compressor strictly capped < 2 MB."""

from __future__ import annotations

import asyncio
import io
from dataclasses import dataclass

from PIL import Image, ImageFile, ImageOps, UnidentifiedImageError

# Guard against decompression bombs (40 MP max) and Pillow JPEG optimize=True buffer exhaustion on noisy images
Image.MAX_IMAGE_PIXELS = 40_000_000
ImageFile.MAXBLOCK = max(ImageFile.MAXBLOCK, 8 * 1024 * 1024)

MAX_MODEL_IMAGE_BYTES = 2 * 1024 * 1024  # 2,097,152 bytes hard ceiling
TARGET_MODEL_IMAGE_BYTES = 1_950_000  # ~1.86 MiB, strictly < 2 MB

_PRIMARY_QUALITIES = (92, 86, 80, 74, 68, 62, 55)
_RESIZE_QUALITIES = (78, 68, 58, 50)
_FALLBACK_QUALITIES = (42, 35, 28, 20)
_MIN_RESIZE_SIDE = 480
_PASSTHROUGH_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
_EXIF_ORIENTATION_TAG = 274
_MAX_CONCURRENT_COMPRESSIONS = 4

_COMPRESS_SEM_PAIR: tuple[asyncio.AbstractEventLoop, asyncio.Semaphore] | None = None


def _get_compress_semaphore() -> asyncio.Semaphore:
    global _COMPRESS_SEM_PAIR
    loop = asyncio.get_running_loop()
    if _COMPRESS_SEM_PAIR is None or _COMPRESS_SEM_PAIR[0] is not loop:
        _COMPRESS_SEM_PAIR = (loop, asyncio.Semaphore(_MAX_CONCURRENT_COMPRESSIONS))
    return _COMPRESS_SEM_PAIR[1]


@dataclass(frozen=True)
class CompressedImageResult:
    data: bytes
    mime_type: str
    original_bytes: int
    compressed_bytes: int
    width: int
    height: int
    original_width: int
    original_height: int
    quality: int
    was_compressed: bool


def _guess_mime(raw: bytes) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def _flatten_to_rgb(img: Image.Image) -> Image.Image:
    """Convert RGBA/LA/P/CMYK/grayscale images cleanly onto a white RGB background."""
    if img.mode == "P":
        converted = img.convert("RGBA") if "transparency" in img.info else img.convert("RGB")
        if converted.mode == "RGB":
            return converted
        rgba = converted
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        rgba.close()
        return background
    if img.mode in ("RGBA", "LA", "RGBa"):
        rgba = img if img.mode == "RGBA" else img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        if rgba is not img:
            rgba.close()
        return background
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def _resize_proportional(img: Image.Image, scale: float) -> Image.Image:
    w, h = img.size
    new_w = max(1, round(w * scale))
    new_h = max(1, round(h * scale))
    return img.resize((new_w, new_h), Image.Resampling.LANCZOS)


def _encode_jpeg(img: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    save_kwargs: dict[str, object] = {
        "format": "JPEG",
        "quality": quality,
        "optimize": True,
    }
    if quality >= 86:
        save_kwargs["subsampling"] = 0
    try:
        img.save(buf, **save_kwargs)
    except OSError:
        # Fallback if libjpeg Huffman 2-pass buffer still suspends on extreme random noise
        buf = io.BytesIO()
        save_kwargs["optimize"] = False
        img.save(buf, **save_kwargs)
    return buf.getvalue()


def compress_image_for_llm(
    raw: bytes,
    *,
    max_bytes: int = TARGET_MODEL_IMAGE_BYTES,
    max_side: int = 2048,
    allow_passthrough_on_decode_error: bool = False,
) -> CompressedImageResult:
    """Compress an image proportionally to strictly < 2 MB while preserving aspect ratio and clarity."""
    if not raw:
        raise ValueError("图像内容为空")
    if max_bytes <= 0:
        raise ValueError("max_bytes 必须为正整数")

    effective_max = min(max_bytes, MAX_MODEL_IMAGE_BYTES - 1)
    orig_len = len(raw)

    try:
        opened = Image.open(io.BytesIO(raw))
        orig_format = (opened.format or "").upper()
        raw_w, raw_h = opened.size
        try:
            orientation = int(opened.getexif().get(_EXIF_ORIENTATION_TAG, 1) or 1)
        except Exception:
            orientation = 1

        # Use JPEG draft downsampling before full load to cut memory peak on huge 40MP JPEGs
        if orig_format == "JPEG" and max(raw_w, raw_h) > max_side * 2:
            opened.draft("RGB", (max_side * 2, max_side * 2))
        opened.load()
    except Image.DecompressionBombError as exc:
        raise ValueError("图像像素尺寸过大，请缩小后重新上传") from exc
    except (UnidentifiedImageError, OSError) as exc:
        if allow_passthrough_on_decode_error and orig_len <= effective_max:
            return CompressedImageResult(
                data=raw,
                mime_type=_guess_mime(raw),
                original_bytes=orig_len,
                compressed_bytes=orig_len,
                width=0,
                height=0,
                original_width=0,
                original_height=0,
                quality=100,
                was_compressed=False,
            )
        raise ValueError("无法识别的图像文件，请上传有效的 JPG/PNG/WebP 图片") from exc

    orig_w, orig_h = (raw_h, raw_w) if orientation in (5, 6, 7, 8) else (raw_w, raw_h)
    img: Image.Image | None = None
    cur_img: Image.Image | None = None
    try:
        img = ImageOps.exif_transpose(opened)
        if img is not opened:
            opened.close()

        # Disallow CMYK JPEG or non-RGB/L passthrough so downstream browsers/LLMs always receive valid RGB/L
        if (
            orig_len <= effective_max
            and max(orig_w, orig_h) <= max_side
            and orig_format in _PASSTHROUGH_FORMATS
            and orientation == 1
            and img.mode in ("RGB", "L")
        ):
            return CompressedImageResult(
                data=raw,
                mime_type=_PASSTHROUGH_FORMATS[orig_format],
                original_bytes=orig_len,
                compressed_bytes=orig_len,
                width=orig_w,
                height=orig_h,
                original_width=orig_w,
                original_height=orig_h,
                quality=100,
                was_compressed=False,
            )

        # Resize BEFORE RGBA flattening when oversized to avoid huge full-res intermediate buffers
        working = img
        if max(working.size) > max_side:
            resized = _resize_proportional(working, max_side / float(max(working.size)))
            working.close()
            working = resized
            img = None

        cur_img = _flatten_to_rgb(working)
        if cur_img is not working:
            working.close()
        img = None

        best_bytes = b""
        best_quality = 55

        # Pass 1: Step JPEG quality while maintaining full/max_side resolution
        for q in _PRIMARY_QUALITIES:
            encoded = _encode_jpeg(cur_img, q)
            best_bytes, best_quality = encoded, q
            if len(encoded) <= effective_max:
                return CompressedImageResult(
                    data=encoded,
                    mime_type="image/jpeg",
                    original_bytes=orig_len,
                    compressed_bytes=len(encoded),
                    width=cur_img.width,
                    height=cur_img.height,
                    original_width=orig_w,
                    original_height=orig_h,
                    quality=q,
                    was_compressed=True,
                )

        # Pass 2: Proportional 0.85x downscale down to 480px max side
        while max(cur_img.size) > _MIN_RESIZE_SIDE:
            longest = max(cur_img.size)
            scale = 0.85
            if round(longest * scale) < _MIN_RESIZE_SIDE:
                scale = _MIN_RESIZE_SIDE / float(longest)
            next_img = _resize_proportional(cur_img, scale)
            cur_img.close()
            cur_img = next_img
            for q in _RESIZE_QUALITIES:
                encoded = _encode_jpeg(cur_img, q)
                best_bytes, best_quality = encoded, q
                if len(encoded) <= effective_max:
                    return CompressedImageResult(
                        data=encoded,
                        mime_type="image/jpeg",
                        original_bytes=orig_len,
                        compressed_bytes=len(encoded),
                        width=cur_img.width,
                        height=cur_img.height,
                        original_width=orig_w,
                        original_height=orig_h,
                        quality=q,
                        was_compressed=True,
                    )
            if max(cur_img.size) <= _MIN_RESIZE_SIDE:
                break

        # Safety net: guarantee strictly <= effective_max < 2MB even for extreme noise or tiny custom caps
        while len(best_bytes) > effective_max:
            for q in _FALLBACK_QUALITIES:
                encoded = _encode_jpeg(cur_img, q)
                best_bytes, best_quality = encoded, q
                if len(encoded) <= effective_max:
                    break
            if len(best_bytes) <= effective_max or max(cur_img.size) <= 64:
                break
            next_img = _resize_proportional(cur_img, 0.75)
            cur_img.close()
            cur_img = next_img

        if len(best_bytes) >= MAX_MODEL_IMAGE_BYTES or len(best_bytes) > effective_max:
            raise ValueError(f"图像无法压缩至目标阈值 {effective_max} 字节以内")

        return CompressedImageResult(
            data=best_bytes,
            mime_type="image/jpeg",
            original_bytes=orig_len,
            compressed_bytes=len(best_bytes),
            width=cur_img.width,
            height=cur_img.height,
            original_width=orig_w,
            original_height=orig_h,
            quality=best_quality,
            was_compressed=True,
        )
    finally:
        for handle in (cur_img, img, opened):
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass


async def compress_image_for_llm_async(
    raw: bytes,
    *,
    max_bytes: int = TARGET_MODEL_IMAGE_BYTES,
    max_side: int = 2048,
    allow_passthrough_on_decode_error: bool = False,
) -> CompressedImageResult:
    """Bounded-concurrency async wrapper around compress_image_for_llm (max 4 concurrent Pillow jobs)."""
    async with _get_compress_semaphore():
        return await asyncio.to_thread(
            compress_image_for_llm,
            raw,
            max_bytes=max_bytes,
            max_side=max_side,
            allow_passthrough_on_decode_error=allow_passthrough_on_decode_error,
        )
