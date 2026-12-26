"""Bounded local OCR primitives for media tools."""

from __future__ import annotations

from pathlib import Path
import re

_OCR_QUERY_RE = re.compile(r"(?:\b(?:ocr|text|words?|labels?|numbers?|numbered|subtitle|receipt)\b|文字|文本|字幕|编号|数字|标签|票据)", re.I)
_NUMERIC_QUERY_RE = re.compile(r"(?:\b(?:numbers?|numbered|digits?)\b|编号|数字)", re.I)

def query_requests_ocr(query: object) -> bool:
    return bool(_OCR_QUERY_RE.search(str(query or "")))

def query_requests_numbers(query: object) -> bool:
    return bool(_NUMERIC_QUERY_RE.search(str(query or "")))

def _load():
    try:
        from src.models.onnx_runtime import quiet
        quiet()
        from rapidocr import RapidOCR
    except ImportError as exc:
        raise RuntimeError("local OCR requires the optional rapidocr and onnxruntime packages") from exc
    return RapidOCR()

def _engine():
    from src.models.cache import OCR_MODELS
    return OCR_MODELS.get_or_load("rapidocr", _load)

def extract_image_text(path: Path, *, include_layout: bool = False, numeric_only: bool = False,
                       min_confidence: float = 0.5, max_results: int = 512) -> dict:
    from src.models.cache import OCR_MODELS
    engine = _engine()
    with OCR_MODELS.hold_model(engine):
        result = engine(str(path))
    lines, accepted = [], 0
    boxes = [] if result.boxes is None else result.boxes
    texts = [] if result.txts is None else result.txts
    scores = [] if result.scores is None else result.scores
    for box, raw_text, raw_score in zip(boxes, texts, scores):
        text, score = str(raw_text).strip(), float(raw_score)
        if not text or score < min_confidence or (numeric_only and not any(c.isdigit() for c in text)):
            continue
        accepted += 1
        if len(lines) >= max_results:
            continue
        points = [[round(float(x), 1), round(float(y), 1)] for x, y in box]
        line = {"t": text, "p": round(score, 3), "xy": [round(sum(p[0] for p in points)/len(points), 1), round(sum(p[1] for p in points)/len(points), 1)]}
        if include_layout:
            line["box"] = points
        lines.append(line)
    return {"legend": {"t": "text", "p": "confidence", "xy": "pixel center"}, "count": accepted,
            "returned": len(lines), "truncated": accepted > len(lines), "lines": lines}


class OcrUnavailable(RuntimeError):
    """RapidOCR / onnxruntime not installed."""


class PageTooLarge(ValueError):
    """A PDF page over the pixel budget even at the minimum scale."""


def render_scale(width_pt: float, height_pt: float, scale: float, *, max_pixels: int, min_scale: float) -> float:
    """``scale`` lowered so width x height x scale^2 stays within ``max_pixels``; PageTooLarge below ``min_scale``
    (a tiny PDF can declare a huge MediaBox)."""
    area = max(float(width_pt), 0.0) * max(float(height_pt), 0.0)
    if area <= 0:
        return scale
    fit = min(scale, (max_pixels / area) ** 0.5)
    if fit < min_scale:
        raise PageTooLarge(f"{width_pt:.0f} x {height_pt:.0f} pt is too large to render "
                           f"(over {max_pixels} pixels even at scale {min_scale})")
    return fit


def render_page(page, scale: float, *, max_pixels: int, min_scale: float, number: int = 0):
    """One pypdfium2 page as a PIL image within the pixel budget."""
    width, height = page.get_size()
    try:
        fit = render_scale(width, height, scale, max_pixels=max_pixels, min_scale=min_scale)
    except PageTooLarge as exc:
        raise PageTooLarge(f"page {number}: {exc}" if number else str(exc)) from None
    return page.render(scale=fit).to_pil()


def ocr_available() -> bool:
    import importlib.util
    return all(importlib.util.find_spec(m) is not None for m in ("rapidocr", "onnxruntime"))


def _reading_order(boxes, texts, scores, min_confidence: float) -> tuple[str, list[float]]:
    """Lines top-to-bottom, left-to-right: boxes whose centres share a row (half a line height) join with spaces."""
    items = []
    for box, raw_text, raw_score in zip(boxes, texts, scores):
        text, score = str(raw_text).strip(), float(raw_score)
        if not text or score < min_confidence:
            continue
        ys = [float(p[1]) for p in box]
        xs = [float(p[0]) for p in box]
        items.append((sum(ys) / len(ys), min(xs), max(ys) - min(ys), text, score))
    if not items:
        return "", []
    items.sort(key=lambda i: (i[0], i[1]))
    heights = sorted(i[2] for i in items)
    tolerance = max(1.0, heights[len(heights) // 2] / 2)
    rows, row = [], [items[0]]
    for item in items[1:]:
        if abs(item[0] - row[-1][0]) <= tolerance:
            row.append(item)
        else:
            rows.append(row)
            row = [item]
    rows.append(row)
    lines = [" ".join(i[3] for i in sorted(r, key=lambda i: i[1])) for r in rows]
    return "\n".join(lines), [i[4] for i in items]


def _ocr_image(image, min_confidence: float) -> tuple[str, float | None]:
    import numpy as np
    from src.models.cache import OCR_MODELS
    try:
        engine = _engine()
    except RuntimeError as exc:
        raise OcrUnavailable(str(exc)) from exc
    with OCR_MODELS.hold_model(engine):
        result = engine(np.asarray(image.convert("RGB")))
    text, scores = _reading_order(
        [] if result.boxes is None else result.boxes, [] if result.txts is None else result.txts,
        [] if result.scores is None else result.scores, min_confidence)
    return text, (round(sum(scores) / len(scores), 3) if scores else None)


def ocr_document(data: bytes, media_type: str, *, max_pages: int, scale: float, text_layer_min_chars: int,
                 max_chars: int, min_confidence: float = 0.5, max_pixels: int = 0, min_scale: float = 0.0) -> dict:
    """``{"pages": [{page, source, text, confidence}], "text", "truncated"}`` for a PDF or an image.

    PDF pages with >= ``text_layer_min_chars`` of own text use it (confidence None); others are rendered at
    ``scale`` (lowered to stay within ``max_pixels``; PageTooLarge below ``min_scale``) and OCRed. Pages past
    ``max_pages`` or text past ``max_chars`` set ``truncated``."""
    if max_pixels <= 0:
        from src.constants import RUN_API_PDF_MAX_PAGE_PIXELS, RUN_API_PDF_MIN_RENDER_SCALE
        max_pixels, min_scale = RUN_API_PDF_MAX_PAGE_PIXELS, min_scale or RUN_API_PDF_MIN_RENDER_SCALE
    import io
    from PIL import Image
    pages, truncated = [], False
    if media_type == "application/pdf":
        import pypdfium2 as pdfium
        document = pdfium.PdfDocument(data)
        try:
            total = len(document)
            truncated = total > max_pages
            for index in range(min(total, max_pages)):
                page = document[index]
                textpage = page.get_textpage()
                try:
                    own = (textpage.get_text_range() or "").replace("\r\n", "\n").strip()
                finally:
                    textpage.close()
                if len(own) >= text_layer_min_chars:
                    pages.append({"page": index + 1, "source": "text_layer", "text": own, "confidence": None})
                    continue
                image = render_page(page, scale, max_pixels=max_pixels, min_scale=min_scale, number=index + 1)
                text, confidence = _ocr_image(image, min_confidence)
                pages.append({"page": index + 1, "source": "ocr", "text": text, "confidence": confidence})
        finally:
            document.close()
    else:
        with Image.open(io.BytesIO(data)) as image:
            image.seek(0)
            text, confidence = _ocr_image(image, min_confidence)
        pages.append({"page": 1, "source": "ocr", "text": text, "confidence": confidence})
    joined = "\f".join(p["text"] for p in pages)
    if len(joined) > max_chars:
        joined, truncated = joined[:max_chars], True
    return {"pages": pages, "text": joined, "truncated": truncated}
