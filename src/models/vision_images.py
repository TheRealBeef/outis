"""Vision image sizing."""
from __future__ import annotations

import base64
import copy
import io
import hashlib
import logging
import math
import re
import threading
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterable

from src.constants import (
    DEFAULT_VISION_MAX_IMAGE_SIDE, VISION_FIT_CACHE_BYTES, VISION_IMAGE_SIDES, VISION_MAX_DECODE_PIXELS,
    VISION_RESIZE_STEPS, VISION_TOKEN_FIT_MARGIN, VISION_TOKEN_OVERHEAD, VISION_TOKEN_PATCH_PX,
)
from src.settings.read import setting, setting_bool

logger = logging.getLogger(__name__)

_IMAGE_SIZE_ERROR_TERMS = (
    "resolution", "dimension", "width", "height", "pixel", "image size",
    "too large", "too big", "exceed", "maximum image", "max image",
)
_DATA_URL = re.compile(r"^data:(image/[^;,]+);base64,(.+)$", re.I | re.S)
# resize would damage: send as uploaded
_KEEP_FORMATS = ("image/gif", "image/svg+xml")

_ORIGINAL_IDS: ContextVar[frozenset] = ContextVar("vision_original_ids", default=frozenset())


@contextmanager
def original_size_ids(ids: Iterable[str]):
    token = _ORIGINAL_IDS.set(frozenset(str(i) for i in ids or ()))
    try:
        yield
    finally:
        _ORIGINAL_IDS.reset(token)


def set_original_size_ids(ids: Iterable[str]) -> None:
    _ORIGINAL_IDS.set(frozenset(str(i) for i in ids or ()))


def sends_original(upload_id: str) -> bool:
    return str(upload_id) in _ORIGINAL_IDS.get()


def max_image_side() -> int:
    """Vision max side (0 = original); bad values -> default."""
    try:
        value = setting("vision_max_image_side")
    except Exception:
        value = DEFAULT_VISION_MAX_IMAGE_SIDE
    if isinstance(value, bool) or value not in VISION_IMAGE_SIDES:
        return DEFAULT_VISION_MAX_IMAGE_SIDE
    return int(value)


def resize_retry_enabled() -> bool:
    return setting_bool("vision_resize_retry")


def image_tokens(width: int, height: int) -> int:
    """Qwen3-VL vision tokens as ninfer counts (32x32 px cell + 2)."""
    cell = VISION_TOKEN_PATCH_PX
    return math.ceil(max(1, int(width)) / cell) * math.ceil(max(1, int(height)) / cell) + VISION_TOKEN_OVERHEAD


def token_fit_size(width: int, height: int, max_tokens: int):
    """Largest same-aspect ``(w, h)`` under ``max_tokens``; None when fits / unknown."""
    if max_tokens <= 0 or image_tokens(width, height) <= max_tokens:
        return None
    budget = int(max_tokens * VISION_TOKEN_FIT_MARGIN)
    if budget <= VISION_TOKEN_OVERHEAD:
        return None
    cells = budget - VISION_TOKEN_OVERHEAD
    scale = min(1.0, math.sqrt(cells * VISION_TOKEN_PATCH_PX ** 2 / (width * height)))
    while True:
        size = (max(1, int(width * scale)), max(1, int(height * scale)))
        if image_tokens(*size) <= budget or size == (1, 1):
            return size
        scale *= 0.99


def _resize_image_bytes(raw: bytes, mime: str, fit):
    """``(bytes, mime, (w, h),)`` fitted into ``fit``; None when kept."""
    if str(mime or "").lower() in _KEEP_FORMATS:
        return None
    try:
        from PIL import Image, ImageOps
        from src.gallery import image_worker
        with Image.open(io.BytesIO(raw)) as opened:
            if getattr(opened, "is_animated", False):
                return None
            width, height = opened.size
            if opened.getexif().get(0x0112) in (5, 6, 7, 8):
                width, height = height, width
            box = fit(width, height)
            if not box:
                return None
            if width * height > VISION_MAX_DECODE_PIXELS:
                logger.info("Chat photo %sx%s too large to resize; sent as uploaded", width, height)
                return None
            image_worker.check(raw)
            opened.draft("RGB", tuple(box) if opened.size == (width, height) else (box[1], box[0]))
            image = ImageOps.exif_transpose(opened)
            if image.mode in ("P", "1", "LA", "PA", "I;16"):
                image = image.convert("RGBA") if "A" in image.getbands() or "transparency" in image.info \
                    else image.convert("RGB")
            image.thumbnail(tuple(box), Image.Resampling.LANCZOS)
            frame = image.convert("RGBA") if "A" in image.getbands() else image.convert("RGB")
            output = io.BytesIO()
            if frame.mode == "RGBA":
                frame.save(output, format="PNG", optimize=True)
                out_mime = "image/png"
            else:
                frame.save(output, format="JPEG", quality=90, optimize=True)
                out_mime = "image/jpeg"
        return output.getvalue(), out_mime, frame.size, (width, height)
    except Exception as exc:
        logger.debug("Could not shrink image: %s", exc)
        return None


def shrink_image_bytes(raw: bytes, mime: str, longest_side: int):
    """``(bytes, mime, (w, h),)`` fitted to ``longest_side``; None if fits / can't."""
    if not longest_side:
        return None
    return _resize_image_bytes(
        raw, mime, lambda w, h: None if max(w, h) <= longest_side else (longest_side, longest_side))


def fit_image_bytes(raw: bytes, mime: str, max_tokens: int):
    """shrink_image_bytes for per-image token limit; None if fits."""
    if not max_tokens or max_tokens <= 0:
        return None
    return _resize_image_bytes(raw, mime, lambda w, h: token_fit_size(w, h, max_tokens))


def chat_image_data_url(raw: bytes, mime: str, upload_id: str) -> str:
    """Chat photo data URL as sent (capped unless original chosen)."""
    side = 0 if sends_original(upload_id) else max_image_side()
    shrunk = shrink_image_bytes(raw, mime, side)
    if shrunk is not None:
        raw, mime, size, original = shrunk
        logger.info("Chat photo %s sent at %sx%s (uploaded %sx%s)", upload_id, *size, *original)
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def is_image_size_error(text: Any) -> bool:
    marker = str(text or "").lower()
    return (
        any(word in marker for word in ("image", "vision", "multimodal"))
        and any(word in marker for word in _IMAGE_SIZE_ERROR_TERMS)
    )


def _image_parts(messages):
    for message in messages or []:
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            continue
        for part in content:
            if isinstance(part, dict) and part.get("type") == "image_url":
                image_url = part.get("image_url")
                url = image_url.get("url") if isinstance(image_url, dict) else None
                if isinstance(url, str) and _DATA_URL.match(url):
                    yield image_url


def has_inline_images(messages) -> bool:
    return next(_image_parts(messages), None) is not None


def shrink_inline_images(messages, longest_side: int):
    """``(copy, changed, sizes)`` with images over ``longest_side`` resized."""
    resized = copy.deepcopy(messages)
    changed = False
    sizes = []
    for image_url in _image_parts(resized):
        match = _DATA_URL.match(image_url["url"])
        try:
            raw = base64.b64decode(match.group(2))
        except Exception:
            continue
        shrunk = shrink_image_bytes(raw, match.group(1), longest_side)
        if shrunk is None:
            continue
        data, mime, size, original = shrunk
        image_url["url"] = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
        sizes.append({"from": list(original), "to": list(size)})
        changed = True
    return resized, changed, sizes


class _FitCache:
    """(sha256, limit) -> fitted data URL ("" = fits as sent), LRU within a byte budget."""

    _KEY_BYTES = 128

    def __init__(self, budget: int):
        self.budget, self.used = int(budget), 0
        self._data: "OrderedDict[tuple, str]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            hit = self._data.get(key)
            if hit is not None:
                self._data.move_to_end(key)
            return hit

    def put(self, key, value: str) -> str:
        with self._lock:
            old = self._data.pop(key, None)
            if old is not None:
                self.used -= len(old) + self._KEY_BYTES
            self._data[key] = value
            self.used += len(value) + self._KEY_BYTES
            while self.used > self.budget and len(self._data) > 1:
                _k, gone = self._data.popitem(last=False)
                self.used -= len(gone) + self._KEY_BYTES
        return value

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self.used = 0


_FIT_CACHE = _FitCache(VISION_FIT_CACHE_BYTES)


def _fitted_url(url: str, max_tokens: int) -> str:
    key = (hashlib.sha256(url.encode("utf-8", "surrogatepass")).hexdigest(), int(max_tokens))
    hit = _FIT_CACHE.get(key)
    if hit is not None:
        return hit
    out = ""
    match = _DATA_URL.match(url)
    try:
        raw = base64.b64decode(match.group(2))
    except Exception:
        raw = None
    fitted = fit_image_bytes(raw, match.group(1), max_tokens) if raw else None
    if fitted is not None:
        data, mime, size, original = fitted
        out = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
        logger.info("Vision image %sx%s (%s tokens) shrunk to %sx%s (%s tokens) for the host's %s",
                    *original, image_tokens(*original), *size, image_tokens(*size), max_tokens)
    return _FIT_CACHE.put(key, out)


def fit_inline_images(messages, max_tokens: int):
    """Images over ``max_tokens`` resized; input never mutated."""
    if not max_tokens or max_tokens <= 0 or not has_inline_images(messages):
        return messages
    fitted = [_fitted_url(part["url"], max_tokens) for part in _image_parts(messages)]
    if not any(fitted):
        return messages
    out = copy.deepcopy(messages)
    for part, url in zip(list(_image_parts(out)), fitted):
        if url:
            part["url"] = url
    return out


def fit_for_host(url: str, messages):
    """``fit_inline_images`` with host's vision_max_tokens (unknown: unchanged). Never raises."""
    if not has_inline_images(messages):
        return messages
    try:
        from src.models.hosts import host_option_for_url
        limit = int(host_option_for_url(url, "vision_max_tokens") or 0)
    except Exception:
        limit = 0
    if limit <= 0:
        return messages
    try:
        return fit_inline_images(messages, limit)
    except Exception:
        logger.debug("vision fit failed; sent as given", exc_info=True)
        return messages


def resize_steps_for(messages) -> list[int]:
    """Retry steps ([] when off or no images)."""
    return list(VISION_RESIZE_STEPS) if resize_retry_enabled() and has_inline_images(messages) else []
