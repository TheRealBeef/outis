"""``code`` template: QR, Data Matrix, Aztec, PDF417 and linear barcodes, plus a code reader.

Writer: zxing-cpp (Apache-2.0; zint inside) gives each symbol as SVG modules with its own quiet zones and, for
linear codes, the human-readable text layout (EAN / UPC digit groups). ``symbol()`` parses that into module
rectangles + text items in module units, so the card draws vector modules at any size (``draw_canvas`` for
templates, ``scene_elements`` for scenes / recipes). QR also works without zxing-cpp (qrcode fallback).
Reader: ``read(image)`` -> [{format, text, xy, box, corners, orientation}] for extract_text mode=codes.
Payload kinds (url, wifi, vcard, text) build the encoded text for 2-D formats.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import unescape
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals import text as T
from src.gallery.visuals import units as U
from src.gallery.visuals.schema import VisualError
from src.gallery.visuals.theme import SPACE, TYPE
from src.gallery.visuals.words import snake as _snake

_ZX = {"qr": "QRCode", "datamatrix": "DataMatrix", "aztec": "Aztec", "pdf417": "PDF417", "code128": "Code128",
       "code39": "Code39", "ean13": "EAN13", "ean8": "EAN8", "upca": "UPCA", "itf": "ITF"}
NAMES = {"qr": "QR code", "datamatrix": "Data Matrix", "aztec": "Aztec code", "pdf417": "PDF417",
         "code128": "Code 128", "code39": "Code 39", "ean13": "EAN-13", "ean8": "EAN-8", "upca": "UPC-A",
         "itf": "ITF"}
LINEAR = ("code128", "code39", "ean13", "ean8", "upca", "itf")
_ALIASES = {"qrcode": "qr", "qr_code": "qr", "data_matrix": "datamatrix", "dm": "datamatrix", "dmc": "datamatrix",
            "aztec_code": "aztec", "pdf_417": "pdf417", "code_128": "code128", "c128": "code128",
            "code_39": "code39", "c39": "code39", "ean": "ean13", "ean_13": "ean13", "ean_8": "ean8",
            "upc": "upca", "upc_a": "upca", "interleaved_2_of_5": "itf", "i2of5": "itf"}
_CONTENT = {"ean13": "12 digits (check digit added) or 13 with a valid check digit",
            "ean8": "7 digits (check digit added) or 8 with a valid check digit",
            "upca": "11 digits (check digit added) or 12 with a valid check digit",
            "itf": "digits only, an even count", "code39": "A-Z, 0-9, space and - . $ / + %",
            "code128": "printable ASCII", "qr": "any text", "datamatrix": "any text", "aztec": "any text",
            "pdf417": "any text"}
QR_QUIET = 4
MIN_QUIET_2D = 2
LINEAR_MARGIN = 4
_EC = {"L": 1, "M": 0, "Q": 3, "H": 2}
MISSING = ("{fmt} needs the zxing-cpp package (requirements.txt: pip install 'zxing-cpp>=3.1.1,<3.2'); "
           "qr works without it")


def format_name(value: Any) -> str:
    """Canonical format id (qr, datamatrix, ...) or ""."""
    key = _snake(value)
    key = _ALIASES.get(key, key)
    return key if key in _ZX else ""


def zxing():
    """The zxingcpp module or None."""
    try:
        import zxingcpp
    except ImportError:
        return None
    return zxingcpp


# ── payload (2-D kinds) ───────────────────────────────────────────────────

def _wifi_escape(s: str) -> str:
    return "".join("\\" + ch if ch in '\\;,:"' else ch for ch in str(s or ""))


def _vc(s: str) -> str:
    return str(s or "").replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def vcard_text(d: Dict) -> str:
    """Compact vCard 3.0 (contact fields only)."""
    name = d.get("name") or ""
    parts = name.rsplit(" ", 1)
    family, given = (parts[1], parts[0]) if len(parts) == 2 else (name, "")
    lines = ["BEGIN:VCARD", "VERSION:3.0", f"N:{_vc(family)};{_vc(given)};;;", f"FN:{_vc(name)}"]
    if d.get("org"):
        lines.append(f"ORG:{_vc(d['org'])}")
    if d.get("job_title"):
        lines.append(f"TITLE:{_vc(d['job_title'])}")
    for phone in d.get("phones") or []:
        lines.append(f"TEL;TYPE=CELL:{_vc(phone)}")
    for email in d.get("emails") or []:
        lines.append(f"EMAIL:{_vc(email)}")
    if d.get("address"):
        lines.append(f"ADR:;;{_vc(d['address'])};;;;")
    if d.get("website"):
        lines.append(f"URL:{_vc(d['website'])}")
    lines.append("END:VCARD")
    return "\r\n".join(lines)


def payload(d: Dict) -> str:
    """Encoded text for ``format`` + ``kind``; VisualError when a needed field is missing."""
    fmt = d.get("format") or "qr"
    kind = d.get("kind") or ("url" if fmt == "qr" else "text")
    if fmt in LINEAR and kind in ("wifi", "vcard"):
        raise VisualError(f"kind={kind} needs a 2-D format (qr, datamatrix, aztec, pdf417), not {fmt}.")
    if kind == "wifi":
        if not d.get("ssid"):
            raise VisualError("kind=wifi needs ssid (and password unless security=nopass).")
        sec = d.get("security") or "WPA"
        out = f"WIFI:T:{sec};S:{_wifi_escape(d['ssid'])};"
        if sec != "nopass":
            if not d.get("password"):
                raise VisualError("kind=wifi needs password (or security=nopass).")
            out += f"P:{_wifi_escape(d['password'])};"
        if d.get("hidden"):
            out += "H:true;"
        return out + ";"
    if kind == "vcard":
        if not d.get("name"):
            raise VisualError("kind=vcard needs name (or entity_id of a person).")
        return vcard_text(d)
    data = str(d.get("data") or "").strip()
    if not data:
        raise VisualError(f"{fmt} needs data (the {'URL' if kind == 'url' else 'text'} to encode; "
                          f"{NAMES[fmt]}: {_CONTENT[fmt]}).")
    if kind == "url" and "://" not in data and not data.lower().startswith(("mailto:", "tel:", "geo:", "sms:")):
        data = "https://" + data
    return data


# ── symbol geometry ───────────────────────────────────────────────────────

@dataclass
class Symbol:
    """Module geometry in module units; (0, 0) = top-left of the quiet zone."""
    fmt: str
    text: str
    width: float
    height: float
    rects: List[Tuple[float, float, float, float]] = field(default_factory=list)
    texts: List[Tuple[float, float, str, float, str]] = field(default_factory=list)

    @property
    def linear(self) -> bool:
        return self.fmt in LINEAR


_PATH = re.compile(r"M(-?[\d.]+) (-?[\d.]+)h(-?[\d.]+)v(-?[\d.]+)h-?[\d.]+Z")
_TEXT = re.compile(r"<text([^>]*)>(.*?)</text>", re.S)
_ATTR = re.compile(r'([a-z-]+)="([^"]*)"')
_ANCHOR = {"start": "start", "middle": "middle", "end": "end"}


def _parse_svg(svg: str, fmt: str, text: str) -> Symbol:
    m = re.search(r'<svg width="([\d.]+)" height="([\d.]+)"', svg)
    if not m:
        raise VisualError(f"{NAMES[fmt]}: the writer returned no symbol.")
    sym = Symbol(fmt, text, float(m.group(1)), float(m.group(2)))
    for d in re.findall(r'<path d="([^"]*)"', svg):
        for x, y, w, h in _PATH.findall(d):
            sym.rects.append((float(x), float(y), float(w), float(h)))
    for attrs, body in _TEXT.findall(svg):
        a = dict(_ATTR.findall(attrs))
        s = unescape(body).strip()
        if s:
            sym.texts.append((float(a.get("x", 0)), float(a.get("y", 0)), _ANCHOR.get(a.get("text-anchor"), "start"),
                              float(a.get("font-size", 10)), s))
    if not sym.rects:
        raise VisualError(f"{NAMES[fmt]}: the writer returned no modules.")
    return sym


def _fallback_qr(content: str, ec: str) -> Symbol:
    try:
        import qrcode
    except ImportError:
        raise VisualError(MISSING.format(fmt="qr"))
    qr = qrcode.QRCode(error_correction=_EC.get(ec, 0), border=0)
    qr.add_data(content)
    try:
        qr.make(fit=True)
    except Exception:
        raise VisualError("Too much data for one QR code; shorten it.")
    m = qr.get_matrix()
    n = len(m)
    sym = Symbol("qr", content, n + 2 * QR_QUIET, n + 2 * QR_QUIET)
    for r, row in enumerate(m):
        col = 0
        while col < n:
            if row[col]:
                start = col
                while col < n and row[col]:
                    col += 1
                sym.rects.append((QR_QUIET + start, QR_QUIET + r, col - start, 1))
            else:
                col += 1
    return sym


def _pad(sym: Symbol, q: float) -> Symbol:
    """Add a light margin of ``q`` modules (formats without a quiet zone)."""
    sym.rects = [(x + q, y + q, w, h) for x, y, w, h in sym.rects]
    sym.texts = [(x + q, y + q, a, s, t) for x, y, a, s, t in sym.texts]
    sym.width += 2 * q
    sym.height += 2 * q
    return sym


def symbol(content: str, fmt: str = "qr", *, ec: Optional[str] = None, hrt: bool = True) -> Symbol:
    """Module geometry for ``content`` in ``fmt`` (quiet zones per format; ``hrt`` = human-readable text under
    linear codes). VisualError names what the format takes."""
    fmt = format_name(fmt) or fmt
    if fmt not in _ZX:
        raise VisualError(f"unknown code format {fmt!r}: one of {', '.join(_ZX)}")
    zx = zxing()
    if zx is None:
        if fmt == "qr":
            return _fallback_qr(content, ec or "M")
        raise VisualError(MISSING.format(fmt=NAMES[fmt]))
    kw: Dict[str, Any] = {"ec_level": ec} if fmt == "qr" and ec else {}
    if fmt == "datamatrix":
        kw["force_square"] = True
    try:
        b = zx.create_barcode(content, getattr(zx.BarcodeFormat, _ZX[fmt]), **kw)
        svg = b.to_svg(scale=1, add_hrt=bool(hrt and fmt in LINEAR), add_quiet_zones=True)
    except Exception as exc:
        raise VisualError(f"{NAMES[fmt]} cannot encode {content[:60]!r} ({str(exc).strip() or 'rejected'}); "
                          f"it takes {_CONTENT[fmt]}.")
    sym = _parse_svg(svg, fmt, b.text or content)
    if fmt in LINEAR:
        return _pad(sym, LINEAR_MARGIN)
    q = min(min(r[0] for r in sym.rects), min(r[1] for r in sym.rects))
    return _pad(sym, MIN_QUIET_2D - q) if q < MIN_QUIET_2D else sym


# ── drawing ───────────────────────────────────────────────────────────────

def module_px(sym: Symbol, width: float) -> float:
    """Module size for ``width`` px: whole pixels when a module is 2 px or more (crisp edges)."""
    u = width / sym.width
    return float(int(u)) if u >= 2 else u


def draw_canvas(c, p, x: float, y: float, width: float, sym: Symbol, family: str = "mono") -> Tuple[float, float]:
    """Light panel + dark modules + human-readable text on a template canvas; returns (w, h) drawn."""
    u = module_px(sym, width)
    w, h = sym.width * u, sym.height * u
    x += (width - w) / 2
    c.rect(x, y, w, h, fill=p.on_dark, r=min(12.0, u * 2))
    for rx, ry, rw, rh in sym.rects:
        c.rect(x + rx * u, y + ry * u, rw * u, rh * u, fill=p.on_light)
    for tx, ty, anchor, size, s in sym.texts:
        c.text(x + tx * u, y + ty * u, s, size * u, p.on_light, 400, anchor, family)
    return w, h


def scene_elements(sym: Symbol, x: float, y: float, width: float, *, ink: str = "#111418", paper: str = "#ffffff",
                   max_height: Optional[float] = None) -> Tuple[List[Dict[str, Any]], float, float]:
    """Scene elements (rect / text) for ``sym`` at (x, y) fitted in ``width`` (and ``max_height``); returns
    (elements, w, h). Linear codes keep the full width and get shorter bars; 2-D codes keep their shape."""
    u = width / sym.width
    v = u
    if max_height and sym.height * u > max_height:
        v = max_height / sym.height
        if not sym.linear:
            u = v
    w, h = sym.width * u, sym.height * v
    els: List[Dict[str, Any]] = [{"type": "rect", "x": round(x, 2), "y": round(y, 2), "w": round(w, 2),
                                  "h": round(h, 2), "r": round(min(6.0, v * 2), 2), "fill": paper}]
    for rx, ry, rw, rh in sym.rects:
        els.append({"type": "rect", "x": round(x + rx * u, 3), "y": round(y + ry * v, 3), "w": round(rw * u, 3),
                    "h": round(rh * v, 3), "fill": ink})
    for tx, ty, anchor, size, s in sym.texts:
        els.append({"type": "text", "x": round(x + tx * u, 2), "y": round(y + ty * v, 2), "text": s,
                    "size": round(max(1.0, size * min(u, v * 1.4)), 2), "anchor": U.word_for_text(anchor, "baseline"), "font": "mono",
                    "colour": ink})
    return els, w, h


# ── template ──────────────────────────────────────────────────────────────

def describe(d: Dict) -> str:
    """Alt-text detail; never the Wi-Fi password."""
    fmt = d.get("format") or "qr"
    kind = d.get("kind") or ("url" if fmt == "qr" else "text")
    if kind == "wifi":
        return f"Wi-Fi network {d.get('ssid', '')}"
    if kind == "vcard":
        return f"contact card for {d.get('name', '')}"
    data = str(d.get("data") or "")
    return data[:160] + ("..." if len(data) > 160 else "")


def kind_name(d: Dict) -> str:
    return NAMES.get(d.get("format") or "qr", "Code")


def render_code(ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    fmt = d.get("format") or "qr"
    sym = symbol(payload(d), fmt, ec=d.get("ec"), hrt=d.get("hrt") is not False)
    side = min(ctx.width, 640 if sym.linear or fmt == "pdf417" else 560)
    _w, h = draw_canvas(c, p, ctx.x0 + (ctx.width - side) / 2, ctx.y, side, sym)
    ctx.y += h
    label = d.get("label") or ""
    if not label:
        kind = d.get("kind") or ("url" if fmt == "qr" else "text")
        label = {"url": str(d.get("data") or ""), "wifi": f"Wi-Fi: {d.get('ssid', '')}",
                 "vcard": str(d.get("name") or "")}.get(kind, "")
        if sym.linear and sym.texts:
            label = ""
    if label:
        ctx.y += SPACE["m"]
        size = TYPE["body"]
        lines = ctx.wrap(label, ctx.width, size, 400, max_lines=3)
        ctx.y = c.lines(ctx.x0 + ctx.width / 2, ctx.y, lines, size, p.text2, 400, anchor="middle",
                        lh=T.line_height(size))
    return ""


# ── reader ────────────────────────────────────────────────────────────────

def _fmt_id(f) -> str:
    """Our id for a zxing format (qr, datamatrix, ...), else its own name in snake case."""
    name = str(getattr(f, "name", "") or f).split(".")[-1]
    for ours, theirs in _ZX.items():
        if theirs == name:
            return ours
    return _snake(re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name))


def read(image, *, limit: int = 0) -> List[Dict[str, Any]]:
    """RuntimeError when zxing-cpp is missing."""
    zx = zxing()
    if zx is None:
        raise RuntimeError("reading codes needs the zxing-cpp package (requirements.txt)")
    img = image.convert("L") if image.mode not in ("L", "RGB") else image
    out = []
    for b in zx.read_barcodes(img):
        if not b.valid:
            continue
        pos = b.position
        corners = [(int(pt.x), int(pt.y)) for pt in (pos.top_left, pos.top_right, pos.bottom_right, pos.bottom_left)]
        xs, ys = [q[0] for q in corners], [q[1] for q in corners]
        out.append({"format": _fmt_id(b.format), "text": b.text,
                    "xy": [round(sum(xs) / 4), round(sum(ys) / 4)], "box": [min(xs), min(ys), max(xs), max(ys)],
                    "corners": [list(q) for q in corners], "orientation": int(b.orientation)})
    out.sort(key=lambda r: (r["box"][1], r["box"][0]))
    return out[:limit] if limit else out
