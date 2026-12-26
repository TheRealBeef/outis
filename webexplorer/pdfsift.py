"""visible-text extraction for untrusted PDFs.

Keeps only text visible on display; hostile PDFs parsed in separate process, hard timeout.
"""

from __future__ import annotations

import io
import time

_PATCHED = False


def _patch_pdfminer() -> None:
    """Expose each char's text render mode."""
    global _PATCHED
    if _PATCHED:
        return
    import pdfplumber.page as pg
    from pdfminer.converter import PDFLayoutAnalyzer

    rs, rc = PDFLayoutAnalyzer.render_string, PDFLayoutAnalyzer.render_char

    def render_string(self, textstate, *a, **k):
        self._ws_render = textstate.render
        return rs(self, textstate, *a, **k)

    def render_char(self, *a, **k):
        adv = rc(self, *a, **k)
        try:
            self.cur_item._objs[-1].ws_render = getattr(self, "_ws_render", 0)
        except (AttributeError, IndexError):
            pass
        return adv

    PDFLayoutAnalyzer.render_string = render_string
    PDFLayoutAnalyzer.render_char = render_char
    pg.ALL_ATTRS = set(pg.ALL_ATTRS) | {"ws_render"}
    _PATCHED = True


def _rgb(color) -> tuple[float, float, float] | None:
    """PDF colour (0-1 tuple) -> RGB; None if unknown."""
    if color is None:
        return None
    if not isinstance(color, (tuple, list)):
        color = (color,)
    try:
        c = [float(x) for x in color]
    except (TypeError, ValueError):
        return None
    if len(c) == 1:
        return (c[0], c[0], c[0])
    if len(c) == 3:
        return (c[0], c[1], c[2])
    if len(c) == 4:
        k = c[3]
        return tuple((1 - x) * (1 - k) for x in c[:3])
    return None


def _lum(rgb) -> float:
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2])


def _contrast(a, b) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _inside(cx, cy, o) -> bool:
    return o["x0"] <= cx <= o["x1"] and o["top"] <= cy <= o["bottom"]


def _doc_flags(pdf) -> list[str]:
    from pdfminer.pdftypes import resolve1
    flags = []
    try:
        cat = pdf.doc.catalog
        ocp = resolve1(cat.get("OCProperties"))
        if ocp:
            d = resolve1(ocp.get("D")) or {}
            off = resolve1(d.get("OFF")) or []
            if off:
                flags.append(f"PDF has {len(off)} hidden layer(s): their text may be included")
        names = resolve1(cat.get("Names")) or {}
        if "JavaScript" in names or "OpenAction" in cat or "AA" in cat:
            flags.append("PDF contains JavaScript/auto-actions (not executed)")
    except Exception:  # noqa: BLE001
        pass
    return flags


def _extract(data: bytes, max_pages: int, budget_s: float) -> dict:
    _patch_pdfminer()
    import pdfplumber

    t0 = time.monotonic()
    counts = {"invisible": 0, "tiny": 0, "off-page": 0, "low-contrast": 0}
    out, ocr_pages, info = [], 0, []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        total = len(pdf.pages)
        flags = _doc_flags(pdf)
        read = 0
        for page in pdf.pages[:max_pages]:
            if time.monotonic() - t0 > budget_s:
                info.append(f"stopped after {read} pages (time budget)")
                break
            read += 1
            x0, top, x1, bottom = page.bbox
            area = max((x1 - x0) * (bottom - top), 1)
            chars = page.chars
            imgs = page.images
            img_area = sum(max(0, i["x1"] - i["x0"]) * max(0, i["bottom"] - i["top"]) for i in imgs)
            inv = sum(1 for c in chars if c.get("ws_render") in (3, 7))
            ocr_layer = bool(chars) and inv / len(chars) > 0.9 and img_area / area > 0.5
            ocr_pages += ocr_layer
            fills = [r for r in page.rects if r.get("fill")][-2000:]

            def keep(o, _ocr=ocr_layer, _fills=fills, _imgs=imgs):
                if o.get("object_type") != "char":
                    return True
                if o.get("ws_render") in (3, 7) and not _ocr:
                    counts["invisible"] += 1
                    return False
                if (o.get("size") or 0) < 1.0:
                    counts["tiny"] += 1
                    return False
                if o["x1"] <= x0 or o["x0"] >= x1 or o["bottom"] <= top or o["top"] >= bottom:
                    counts["off-page"] += 1
                    return False
                if _ocr:
                    return True
                fg = _rgb(o.get("non_stroking_color"))
                if fg is None:
                    return True
                cx, cy = (o["x0"] + o["x1"]) / 2, (o["top"] + o["bottom"]) / 2
                bg = (1.0, 1.0, 1.0)
                for r in reversed(_fills):
                    if _inside(cx, cy, r):
                        bg = _rgb(r.get("non_stroking_color")) or bg
                        break
                else:
                    if any(_inside(cx, cy, i) for i in _imgs):
                        return True  # over an image: can't judge
                if _contrast(fg, bg) < 1.25:
                    counts["low-contrast"] += 1
                    return False
                return True

            text = page.filter(keep).extract_text() or ""
            if text.strip():
                out.append(text)
        if ocr_pages:
            info.append(f"{ocr_pages} scanned page(s): OCR text layer kept")
        if not out and total:
            info.append("no visible text layer (scanned PDF?); OCR not supported")
        if total > read and not any("time budget" in i for i in info):
            info.append(f"page limit: read first {read} of {total}")
    return {"text": "\n\n".join(out), "pages_total": total, "pages_read": read,
            "hidden": counts, "flags": flags, "info": info}


def _extract_pdfium(data: bytes, max_pages: int, budget_s: float) -> dict:
    import ctypes

    import pypdfium2 as pdfium
    import pypdfium2.raw as R
    from PIL import ImageChops

    t0 = time.monotonic()
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower() or "security" in str(e).lower():
            raise RuntimeError("Password protected") from e
        raise
    total = len(pdf)
    counts = {"not-painted": 0, "ocr-unverified": 0}
    out, info, flags = [], [], []
    if any(k in data for k in (b"/JavaScript", b"/OpenAction", b"/AA")):
        flags.append("PDF contains JavaScript/auto-actions (not executed)")
    read = ocr_pages = 0
    addr = lambda o: ctypes.cast(o, ctypes.c_void_p).value  # noqa: E731
    for pi in range(min(total, max_pages)):
        if time.monotonic() - t0 > budget_s:
            info.append(f"stopped after {read} pages (time budget)")
            break
        page = pdf[pi]
        read += 1
        tp = page.get_textpage()
        n = tp.count_chars()
        if n <= 0:
            continue
        w, h = page.get_size()
        scale = max(0.5, min(2.0, 2400 / max(w, h, 1)))
        kw = dict(scale=scale, draw_annots=False, may_draw_forms=False)
        normal = page.render(**kw).to_pil().convert("L")
        modes, img_area = {}, 0.0
        for obj in page.get_objects(max_depth=15):
            if obj.type == R.FPDF_PAGEOBJ_TEXT:
                modes[addr(obj.raw)] = int(R.FPDFTextObj_GetTextRenderMode(obj.raw))
                R.FPDFTextObj_SetTextRenderMode(obj.raw, R.FPDF_TEXTRENDERMODE_INVISIBLE)
            elif obj.type == R.FPDF_PAGEOBJ_IMAGE:
                try:
                    l_, b_, r_, t_ = obj.get_bounds()
                    img_area += max(0, r_ - l_) * max(0, t_ - b_)
                except Exception:  # noqa: BLE001
                    pass
        ghost = page.render(**kw).to_pil().convert("L")
        diff = ImageChops.difference(normal, ghost).point(lambda v: 255 if v > 40 else 0)
        W, H = diff.size

        def dev(x, y):
            dx, dy = ctypes.c_int(), ctypes.c_int()
            R.FPDF_PageToDevice(page.raw, 0, 0, W, H, 0, x, y, ctypes.byref(dx), ctypes.byref(dy))
            return dx.value, dy.value

        chars = []
        inv = real = 0
        for k in range(n):
            code = R.FPDFText_GetUnicode(tp.raw, k)
            ch = chr(code) if 0 < code < 0x110000 else ""
            gen = R.FPDFText_IsGenerated(tp.raw, k) == 1
            mode = None
            if not gen and ch and not ch.isspace():
                real += 1
                to = R.FPDFText_GetTextObject(tp.raw, k)
                mode = modes.get(addr(to)) if to else None
                inv += mode in (3, 7)
            chars.append((k, ch, gen, mode, addr(to) if not gen and ch and not ch.isspace() and to else None))
        ocr = real and inv / real > 0.9 and img_area > 0.5 * w * h
        ocr_pages += bool(ocr)
        # device boxes first: stacked chars can't be split by pixels
        boxes = {}
        for k, ch, gen, mode, oid in chars:
            if oid is None:
                continue
            l, r, b, t = (ctypes.c_double() for _ in range(4))
            R.FPDFText_GetCharBox(tp.raw, k, ctypes.byref(l), ctypes.byref(r), ctypes.byref(b), ctypes.byref(t))
            boxes[k] = (l.value, r.value, b.value, t.value)
        overlap = _stacked(chars, boxes)
        buf, ocr_cand = [], []
        for k, ch, gen, mode, oid in chars:
            if gen or not ch or ch.isspace():
                buf.append(ch)
                continue
            if k in overlap:
                counts["not-painted"] += 1
                buf.append(" ")
                continue
            l, r, b, t = (ctypes.c_double(v) for v in boxes[k])
            fsz = float(R.FPDFText_GetFontSize(tp.raw, k))
            m = R.FS_MATRIX()
            if R.FPDFText_GetMatrix(tp.raw, k, ctypes.byref(m)):
                sy = (m.b ** 2 + m.d ** 2) ** 0.5
                sx = (m.a ** 2 + m.c ** 2) ** 0.5
            else:
                sx = sy = 1.0
            if fsz * sy < 2.0 or (sy > 0 and sx / sy < 0.15):
                counts["not-painted"] += 1
                buf.append(" ")
                continue
            pts = [dev(l.value, b.value), dev(r.value, t.value)]
            x0, x1 = sorted((pts[0][0], pts[1][0]))
            y0, y1 = sorted((pts[0][1], pts[1][1]))
            x0, y0, x1, y1 = max(0, x0 - 1), max(0, y0 - 1), min(W, x1 + 1), min(H, y1 + 1)
            if x1 - x0 < 1 or y1 - y0 < 1:
                counts["not-painted"] += 1
                continue
            painted = diff.crop((x0, y0, x1, y1)).histogram()[255]
            if mode in (3, 7):
                painted = 0  # stored as invisible: never drawn itself
            if painted >= max(2, 0.04 * (x1 - x0) * (y1 - y0)):
                buf.append(ch)
            elif ocr and mode in (3, 7):
                ocr_cand.append((len(buf), ch, (x0, y0, x1, y1)))
                buf.append(" ")
            else:
                counts["not-painted"] += 1
                buf.append(" ")
        word: list = []
        for item in ocr_cand + [None]:
            if word and (item is None or item[0] != word[-1][0] + 1):
                x0 = min(w_[2][0] for w_ in word); y0 = min(w_[2][1] for w_ in word)
                x1 = max(w_[2][2] for w_ in word); y1 = max(w_[2][3] for w_ in word)
                if _has_ink(normal, (x0, y0, x1, y1)):
                    for idx, ch_, _b in word:
                        buf[idx] = ch_
                    counts["ocr-unverified"] += len(word)
                else:
                    counts["not-painted"] += len(word)
                word = []
            if item is not None:
                word.append(item)
        text = "".join(buf).replace("\r\n", "\n").replace("\r", "\n")
        text = "\n".join(" ".join(line.split()) for line in text.split("\n"))
        if text.strip():
            out.append(text.strip())
    if ocr_pages:
        info.append(f"{ocr_pages} scanned page(s): OCR text layer kept where the image shows ink")
        flags.append("PDF OCR text layer used: its words can't be checked against the image")
    if not out and total:
        info.append("no visible text layer (scanned PDF?); OCR not supported")
    if total > read and not any("time budget" in i for i in info):
        info.append(f"page limit: read first {read} of {total}")
    return {"text": "\n\n".join(out), "pages_total": total, "pages_read": read,
            "hidden": counts, "flags": flags, "info": info, "method": "pixel"}


def _stacked(chars, boxes) -> set:
    """Indices of chars overlapping another text object's char (>50% of smaller)."""
    items = [(k, oid, mode, boxes[k]) for k, ch, gen, mode, oid in chars if k in boxes]
    items.sort(key=lambda x: x[3][2])
    out, active = set(), []
    for k, oid, mode, (l, r, b, t) in items:
        active = [a for a in active if a[3][3] > b]
        for k2, oid2, mode2, (l2, r2, b2, t2) in active:
            if oid2 == oid:
                continue
            w, h = min(r, r2) - max(l, l2), min(t, t2) - max(b, b2)
            if w <= 0 or h <= 0:
                continue
            small = min((r - l) * (t - b), (r2 - l2) * (t2 - b2))
            if small > 0 and w * h > 0.5 * small:
                inv1, inv2 = mode in (3, 7), mode2 in (3, 7)
                if inv1 and not inv2:
                    out.add(k)
                elif inv2 and not inv1:
                    out.add(k2)
                else:
                    out.update((k, k2))
        active.append((k, oid, mode, (l, r, b, t)))
    return out


def _has_ink(img, box) -> bool:
    """Page image shows glyph-like marks in box (scanned text)?"""
    region = img.crop(box)
    hist = region.histogram()
    n = max(1, sum(hist))
    dark = sum(hist[:128]) / n
    return 0.03 <= dark <= 0.75


def _extract_any(data: bytes, max_pages: int, budget_s: float) -> dict:
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        res = _extract(data, max_pages, budget_s)
        res["flags"] = ["PDF checked by layout heuristics only (install pypdfium2 for the pixel check)"] + res["flags"]
        res["method"] = "heuristic"
        return res
    return _extract_pdfium(data, max_pages, budget_s)


def pdf_job(data, max_pages, budget_s) -> tuple:
    """Worker job (workers.py): ("ok", info) or ("err", reason)."""
    try:
        return ("ok", _extract_any(data, max_pages, budget_s))
    except Exception as e:  # noqa: BLE001
        return ("err", f"{type(e).__name__}: {str(e)[:150]}")


class PDFError(Exception):
    pass


def run_pdf_job(job: str, args: tuple, timeout_s: float):
    """``job`` in an extraction worker; PDFError on timeout, crash, failure."""
    from . import workers
    try:
        status, payload = workers.run(job, args, timeout_s)
    except workers.WorkerTimeout as e:
        raise PDFError(f"PDF parsing exceeded {timeout_s:g}s, aborted") from e
    except workers.WorkerCrashed as e:
        raise PDFError("PDF parser crashed") from e
    if status != "ok":
        if "Password" in payload or "Encrypt" in payload:
            raise PDFError("PDF is encrypted")
        raise PDFError(payload)
    return payload


def extract_visible_text(data: bytes, max_pages: int = 40, timeout_s: float = 45) -> dict:
    """Extract in separate process; kill past timeout_s."""
    if not data.startswith(b"%PDF-"):
        raise PDFError("not a PDF")
    return run_pdf_job("pdf", (data, max_pages, timeout_s * 0.8), timeout_s)
