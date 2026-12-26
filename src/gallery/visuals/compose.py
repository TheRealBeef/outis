"""Turn a resolved look (``looks.resolve_look``) and block text into scene elements.

Pieces, each picked by a part ``kind`` and driven by its params: layouts (centred, asymmetric, split, giant,
vertical, diagonal, corner, radial, ticker, cards, grid), text motion per role (unit char / word / line / block,
order, effect), text treatments, backgrounds (generative fields are rasterised once with numpy into an in-memory
picture), picture treatments, graphics, camera, transitions in / out, finish layers and name-strap plates.

Design checks (each switchable, ``checks``): text / ground contrast raised to ``guard.contrast``, every line fitted inside the title-safe area
(wrap, shrink, ellipsis), the built frame held for ``guard.min_hold`` before any exit, layer counts capped.
"""
from __future__ import annotations

import hashlib
import math
import random
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals import text as T
from src.gallery.visuals import units as U
from src.gallery.visuals.looks import palette_for

_BASE = {"title_card": (132, 40, 27, 30, 230, 210), "end_card": (100, 36, 27, 44, 230, 170),
         "bumper": (104, 34, 27, 30, 230, 120), "lower_third": (69, 40, 20, 26, 60, 0)}
_ROLE_IX = {"title": 0, "subtitle": 1, "kicker": 2, "item": 3, "number": 4}


def _ly(lay: Dict[str, Any], H: float, kind: str) -> float:
    """The layout's y (px, "NN%", y words) as a share of the card height."""
    from src.gallery.visuals import looks as LK
    spec = LK._PARTS["layout"][kind][-1]["y"]
    return LK.y_share(lay.get("y"), H, spec["default"], spec["min"], spec["max"])


def _bg_centre(p: Dict[str, Any], kind: str, W: float, H: float) -> Tuple[float, float]:
    """A background's centre (cx, cy: px, "NN%", words) in px of a W x H card."""
    from src.gallery.visuals import looks as LK
    spec = LK._PARTS["background"][kind][-1]
    return tuple(LK.pos_share(p.get(k), k[1], side, spec[k]["default"], spec[k]["min"], spec[k]["max"]) * side
                 for k, side in (("cx", W), ("cy", H)))

def _k(*pairs) -> List[List[Any]]:
    by: Dict[float, list] = {}
    for p in pairs:
        t = round(max(0.0, float(p[0])), 3)
        by[t] = [t, p[1]] + ([p[2]] if len(p) > 2 and p[2] else [])
    return [by[t] for t in sorted(by)]


def _r(x: float) -> float:
    return round(float(x), 2)


# ── context ───────────────────────────────────────────────────────────────

class Ctx:
    def __init__(self, v, fr, kind: str, look: Dict[str, Any], user_palette: Any, transparent: bool, picture: Any):
        self.v, self.fr, self.kind, self.look = v, fr, kind, look
        self.W, self.H = fr["width"], fr["height"]
        self.u = min(self.H / 1080.0, self.W / 1920.0 * 1.25)
        self.body = fr["font"]
        self.head, self.head_w = T.heading(self.body)
        self.transparent, self.picture = transparent, picture
        self.seed = int(look.get("seed") or 0)
        self.rnd = random.Random(self.seed * 7919 + len(kind))
        self.speed = float(look["timing"].get("speed", 1.0))
        g = look["guard"]
        self.checks = look["checks"]
        self.safe = float(g["safe"]) if self.checks["safe_area"] else 0.02
        box = [f.get("height", 0.11) for f in look["finish"] if f["kind"] == "letterbox"]
        self.safe_y = max(self.safe, box[0] + 0.04) if box and self.checks["safe_area"] else self.safe
        self.unit = self.px(look["layout"].get("spacing", 8))
        self.pal = self._palette(user_palette)
        self.gen = 0

    def px(self, n: float) -> float:
        return round(float(n) * self.u, 2)

    def t(self, s: float) -> float:
        """Duration scaled by timing.speed."""
        return float(s) / max(0.3, self.speed)

    def _palette(self, user: Any) -> Dict[str, str]:
        from src.gallery.visuals.theme import palette as theme_palette
        base = palette_for(self.look["colour"], self.seed)
        base.update(self.look.get("palette") or {})
        if isinstance(user, str) and user.strip().lower() in ("theme", "app"):
            base.update(palette_for({"kind": "theme"}))
        elif isinstance(user, dict):
            for k, val in user.items():
                key = {"background": "bg", "foreground": "text", "ink": "text", "secondary": "accent2",
                       "primary": "accent"}.get(str(k).lower(), str(k).lower())
                if key in base:
                    base[key] = val
                else:
                    self.v.err(f"palette.{k}", "unknown key: use " + ", ".join(base))
        elif isinstance(user, list) and user:
            for key, val in zip(("bg", "text", "accent", "accent2"), user):
                base[key] = val
        elif user not in (None, ""):
            self.v.err("palette", 'theme, a dict like {"accent": "#ff2a6d"} or a list [bg, text, accent, accent2]')
        from src.gallery.visuals.scene import _V as SV, resolve_colour
        chk = SV()
        tp = theme_palette(self.fr.get("theme") or "dark")
        out = {}
        for k, val in base.items():
            c = chk.colour(f"palette.{k}", val, allow_none=False)
            if c is None:
                self.v.err(f"palette.{k}", f"{val!r} is not a colour")
                c = "accent"
            out[k] = resolve_colour(tp, c) or "#888888"
        if not self.look["checks"]["contrast"]:
            return out
        g = float(self.look["guard"]["contrast"])
        out["text"] = _contrast(out["text"], out["bg"], g)
        out["muted"] = _contrast(out["muted"], out["bg"], max(3.0, g * 0.66))
        out["plate_text"] = _contrast(out["plate_text"], out["plate"], g)
        out["plate_muted"] = _contrast(out["plate_muted"], out["plate"], max(3.0, g * 0.66))
        return out

    def c(self, key: Any) -> str:
        if key in self.pal:
            return self.pal[key]
        s = str(key or "")
        if s.startswith("#"):
            return s
        from src.gallery.visuals.scene import resolve_colour
        from src.gallery.visuals.theme import palette as theme_palette
        try:
            return resolve_colour(theme_palette(self.fr.get("theme") or "dark"), s) or self.pal["accent"]
        except AttributeError:
            return self.pal["accent"]

    def fam(self, face: str) -> str:
        return {"heading": self.head, "body": self.body, "serif": "serif", "mono": "mono"}.get(face, self.body)

    def measure(self, text: str, size: float, fam: str, weight: int, tracking: float = 0.0) -> float:
        wt = T.norm_weight(fam, weight)
        if not tracking:
            return T.measure(text, size, wt, fam)
        return sum(T.measure(ch, size, wt, fam) for ch in text) + tracking * size * max(0, len(text) - 1)

    def picture_ref(self, key: str, make) -> str:
        """Cache an in-memory picture (generated field / treated photo) under a stable ref."""
        ref = "gen:" + hashlib.sha1(key.encode()).hexdigest()[:16]
        if ref not in self.v.images:
            self.v.images[ref] = make()
        return ref


def _lum(hexc: str) -> float:
    from src.gallery.visuals.theme import hex_rgb
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = hex_rgb(hexc)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast_ratio(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _contrast(fg: str, bg: str, want: float) -> str:
    """``fg`` nudged lighter / darker (keeping its hue) until it reaches ``want`` against ``bg``."""
    import colorsys
    from src.gallery.visuals.theme import hex_rgb
    if contrast_ratio(fg, bg) >= want:
        return fg
    r, g, b = [x / 255 for x in hex_rgb(fg)]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    up = _lum(bg) < 0.4
    for _ in range(24):
        l = min(1.0, l + 0.04) if up else max(0.0, l - 0.04)
        rr, gg, bb = colorsys.hls_to_rgb(h, l, s)
        out = "#%02x%02x%02x" % (round(rr * 255), round(gg * 255), round(bb * 255))
        if contrast_ratio(out, bg) >= want:
            return out
    return "#ffffff" if up else "#000000"


def plate_ink(c: "Ctx", fg: str, plate: str, opacity: float, weight: int = 700) -> str:
    """``fg`` text colour that reads on a part-see-through ``plate`` (palette key or hex) at
    ``opacity``: checked against the plate as seen over black and over white (what lies under an overlay is not
    known), to the look's ``guard.contrast`` (thin strokes, ``weight`` under 500, a step more). ``checks.contrast``
    off: ``fg`` as given."""
    from src.constants import VISUAL_BLOCK_THIN_CONTRAST_STEP
    from src.gallery.visuals.theme import mix
    if not c.checks["contrast"]:
        return fg
    base = c.c(plate)
    seen = [mix(under, base, opacity) for under in ("#000000", "#ffffff")]
    worst = min(seen, key=lambda b: contrast_ratio(fg, b))
    want = float(c.look["guard"]["contrast"]) + (VISUAL_BLOCK_THIN_CONTRAST_STEP if weight < 500 else 0.0)
    return _contrast(fg, worst, want)


# ── lines ─────────────────────────────────────────────────────────────────

class Line:
    def __init__(self, c: Ctx, role: str, text: str, size: float):
        ty = c.look["type"][role]
        self.role, self.text, self.size = role, text, size
        self.fam = c.fam(ty["face"])
        self.weight = int(ty["weight"])
        self.tracking = float(ty["tracking"])
        self.colour = ty["colour"]
        self.upper = ty["case"] in ("upper", "small_caps")
        self.w = c.measure(text, size, self.fam, self.weight, self.tracking)
        self.x = 0.0
        self.y = 0.0
        self.anchor = "start"
        self.rotate = 0.0

    def left(self) -> float:
        return self.x - {"start": 0.0, "middle": self.w / 2, "end": self.w}[self.anchor]

    def top(self) -> float:
        return self.y - self.size * (0.72 if self.upper else 0.76)

    def bottom(self) -> float:
        return self.y + self.size * (0.05 if self.upper else 0.22)

    def el(self, c: Ctx, **extra) -> Dict[str, Any]:
        el = {"type": "text", "text": self.text, "x": _r(self.x), "y": _r(self.y), "size": _r(self.size),
              "font": self.fam, "weight": self.weight, "colour": c.c(self.colour), "anchor": U.word_for_text(self.anchor, "baseline")}
        if self.tracking:
            el["tracking"] = self.tracking
        if "colour" in extra:
            extra["colour"] = c.c(extra["colour"])
        if extra.get("anchor") in ("start", "middle", "end"):
            extra["anchor"] = U.word_for_text(extra["anchor"], "baseline")
        el.update(extra)
        return el

    def box(self, pad: float = 0.0) -> Tuple[float, float, float, float]:
        x0 = self.left()
        return (x0 - pad, self.top() - pad, self.w + 2 * pad, self.bottom() - self.top() + 2 * pad)


def _case(c: Ctx, role: str, text: str) -> str:
    case = c.look["type"][role]["case"]
    return text.upper() if case in ("upper", "small_caps") else text.lower() if case == "lower" else text


def _wrap(c: Ctx, text: str, max_w: float, size: float, fam: str, weight: int, tracking: float, n: int) -> List[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if cur and c.measure(cand, size, fam, weight, tracking) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines if len(lines) <= n else lines[:n - 1] + [" ".join(lines[n - 1:])]


def fit(c: Ctx, role: str, text: str, size: float, min_size: float, max_w: float, max_lines: int = 2) -> List[Line]:
    """Lines at the largest size <= ``size`` within ``max_w`` / ``max_lines``; then an ellipsis."""
    ty = c.look["type"][role]
    text = _case(c, role, text)
    fam, weight, tracking = c.fam(ty["face"]), int(ty["weight"]), float(ty["tracking"])
    s = size * float(ty["size"])
    lo = min_size * float(ty["size"])
    mode = c.checks["fit"]
    if mode == "clip":
        return [Line(c, role, text, round(s, 2))]
    if mode == "wrap":
        from src.constants import VISUAL_TITLE_WRAP_LINES
        lo, max_lines = s, max(max_lines, VISUAL_TITLE_WRAP_LINES)
    safe_w = c.W * 0.9
    while True:
        lines = _wrap(c, text, max_w, s, fam, weight, tracking, max_lines)
        if len(lines) > 1 and len(lines[-1].split()) == 1 and role == "title" \
                and (c.look.get("layout") or {}).get("kind") == "centred" \
                and c.measure(text, s, fam, weight, tracking) <= safe_w:
            lines, max_w = [text], safe_w
            break
        widest = max(c.measure(ln, s, fam, weight, tracking) for ln in lines) if lines else 0
        if widest <= max_w or s <= lo:
            break
        s = max(lo, s * 0.92)
    out = []
    for ln in lines:
        if c.measure(ln, s, fam, weight, tracking) > max_w:
            while len(ln) > 1 and c.measure(ln + "…", s, fam, weight, tracking) > max_w:
                ln = ln[:-1].rstrip()
            ln += "…"
        out.append(Line(c, role, ln, round(s, 2)))
    return out


# ── layouts ───────────────────────────────────────────────────────────────

class Layout:
    def __init__(self):
        self.lines: List[Line] = []
        self.logo: Optional[Tuple[float, float, float]] = None
        self.box = (0.0, 0.0, 0.0, 0.0)
        self.under: List[Dict[str, Any]] = []
        self.wrap: Optional[Dict[str, Any]] = None
        self.giant = False

    def role(self, name: str) -> List[Line]:
        return [ln for ln in self.lines if ln.role == name]


_GAPS = {"kicker": 3, "number": 1, "title": 5, "subtitle": 4, "item": 2}


def _rows(c: Ctx, F: Dict[str, Any], max_w: float, title_size: Optional[float] = None) -> List[Tuple[str, List[Line]]]:
    big, sub_s, kick_s, item_s, num_s, _logo = (c.px(n) for n in _BASE[c.kind])
    fine = 0.0
    if c.kind == "end_card":  # Fine print never below a share of the frame's short side
        from src.constants import VISUAL_BLOCK_MIN_CREDIT_SHARE
        fine = VISUAL_BLOCK_MIN_CREDIT_SHARE * min(c.W, c.H)
        item_s = max(item_s, fine / 0.78)
    if getattr(c, "overlay", False):
        big, sub_s = big * 0.5, sub_s * 0.85
    lay = c.look["layout"]
    rows: List[Tuple[str, List[Line]]] = []
    if F.get("kicker"):
        rows.append(("kicker", fit(c, "kicker", F["kicker"], kick_s, kick_s, max_w, 1)))
    if F.get("number"):
        rows.append(("number", fit(c, "number", F["number"], num_s, num_s * 0.5, max_w, 1)))
    words = F["title"].split()
    if lay.get("stack_words") and c.kind in ("title_card", "end_card") and 1 < len(words) <= 4:
        other = sum(c.px(n) * 1.3 for n, on in ((24, F.get("kicker")), (36, F.get("subtitle"))) if on) + \
            len(F.get("items") or []) * c.px(44) + c.unit * 12
        stack = min(c.px(250), (c.H * (1 - 2 * c.safe_y) - other) / (len(words) * 0.95))
        title = [ln for w in words for ln in fit(c, "title", w, stack, big * 0.5, max_w * 0.92, 1)]
    else:
        title = fit(c, "title", F["title"], title_size or big, big * 0.45, max_w, 2)
    rows.append(("title", title))
    if F.get("subtitle"):
        rows.append(("subtitle", fit(c, "subtitle", F["subtitle"], sub_s, sub_s * 0.7, max_w * 0.9, 2)))
    for item in F.get("items") or []:
        text, kind = item if isinstance(item, tuple) else (item, "link")
        size = item_s * {"next": 1.3, "credit": 0.78}.get(kind, 1.0)
        floor = size * 0.7
        if kind == "credit":
            from src.constants import VISUAL_BLOCK_MIN_CREDIT_PX
            size = floor = max(size, c.px(VISUAL_BLOCK_MIN_CREDIT_PX), fine)
        lines = fit(c, "item", text, size, floor, max_w * 0.9, 1)
        for ln in lines:
            ln.kind = kind
            if kind == "next":
                ln.colour = "accent" if contrast_ratio(c.c("accent"), c.c("bg")) >= 3 else "text"
                ln.fam = c.fam("heading")
                ln.weight = max(ln.weight, 600)
                ln.w = c.measure(ln.text, ln.size, ln.fam, ln.weight, ln.tracking)
                if ln.w > max_w * 0.9:
                    ln.size *= max_w * 0.9 / ln.w
                    ln.w = c.measure(ln.text, ln.size, ln.fam, ln.weight, ln.tracking)
            elif kind == "credit":
                ln.colour = _contrast(c.c("muted"), c.c("bg"), 4.5) if not c.transparent else "muted"
        rows.append(("item", lines))
    return rows


def _between_title(c: Ctx) -> float:
    """Extra rhythm units between title and subtitle when a rule / bar / wave sits there."""
    kinds = {g["kind"] for g in c.look["graphics"]}
    return 3 if kinds & {"rule", "bar", "wave", "dots"} else 0


def _stack(c: Ctx, rows, x: float, anchor: str, top: float) -> Tuple[List[Line], float]:
    """Place rows from ``top`` with box metrics and rhythm-unit gaps; -> (lines, bottom)."""
    y = top
    out: List[Line] = []
    for i, (role, lines) in enumerate(rows):
        lead = c.look["type"][role]["leading"]
        for j, ln in enumerate(lines):
            if j:
                y += ln.size * 0.14 * lead
            ln.anchor = anchor
            ln.x = x
            ln.y = y + ln.size * (0.72 if ln.upper else 0.76)
            y = ln.bottom()
            out.append(ln)
        if i < len(rows) - 1:
            units = _GAPS.get(role, 3) + (_between_title(c) if role == "title" else 0)
            nxt = rows[i + 1][1]
            if role == "item" and lines and nxt and getattr(lines[0], "kind", None) != getattr(nxt[0], "kind", None):
                units += 3
            y += c.unit * units
    return out, y


def _height(c: Ctx, rows) -> float:
    probe, bottom = _stack(c, rows, 0, "start", 0.0)
    return bottom


def layout(c: Ctx, F: Dict[str, Any]) -> Layout:
    L = Layout()
    lay = c.look["layout"]
    kind = lay["kind"]
    W, H, sx = c.W, c.H, c.W * c.safe
    sy = H * c.safe_y
    max_w = W - 2 * sx
    logo_mode = lay.get("logo", "above")
    logo_size = c.px(_BASE[c.kind][5]) * float(lay.get("logo_scale", 1)) if F.get("logo") and logo_mode != "none" else 0
    align = lay.get("align", "auto")

    def anchor_x(default: str) -> Tuple[float, str]:
        a = default if align == "auto" else align
        return {"left": (sx, "start"), "centre": (W / 2, "middle"), "right": (W - sx, "end")}[a]

    if kind in ("centred", "diagonal"):
        rows = _rows(c, F, max_w * 0.86)
        x, anchor = anchor_x("centre")
        h = _height(c, rows) + (logo_size + c.unit * 5 if logo_size and logo_mode == "above" else 0)
        top = H * _ly(lay, H, "centred") - h / 2
        if logo_size and logo_mode == "above":
            L.logo = (x - logo_size / 2 if anchor == "middle" else x if anchor == "start" else x - logo_size, top, logo_size)
            top += logo_size + c.unit * 5
        L.lines, bottom = _stack(c, rows, x, anchor, top)
        if kind == "diagonal":
            L.wrap = {"rotate": float(lay.get("rotate", -8)), "origin": [_r(W / 2), _r(H / 2)]}
    elif kind == "asymmetric":
        col = int(lay.get("column", 2))
        x0 = sx + (col - 1) * (max_w / 12)
        rows = _rows(c, F, W - sx - x0)
        h = _height(c, rows)
        top = H * _ly(lay, H, "asymmetric") - h / 2
        if logo_size and logo_mode == "above":
            top = max(sy + logo_size + c.unit * 5, top)
            L.logo = (x0, top - logo_size - c.unit * 5, logo_size)
        L.lines, bottom = _stack(c, rows, x0, "start", top)
    elif kind == "split":
        side = lay.get("side", "left")
        pw = W * float(lay.get("ratio", 0.38))
        px0 = 0 if side == "left" else W - pw
        L.under.append({"type": "rect", "x": _r(px0), "y": 0, "w": _r(pw), "h": H, "fill": c.c(lay.get("panel", "accent")),
                        "clip_x": _r(px0 if side == "left" else W), "clip_y": -2, "clip_h": H + 4, "clip_w": 0,
                        "animate": {"clip_w": _k((0.05, 0, "expo"), (0.05 + c.t(0.7), _r(pw))),
                                    **({"clip_x": _k((0.05, _r(W), "expo"), (0.05 + c.t(0.7), _r(px0)))} if side == "right" else {})}})
        side_rows = [r for r in _rows(c, {"title": F["title"], "kicker": F.get("kicker"), "number": F.get("number")},
                                      pw - 2 * c.unit * 4) if r[0] in ("kicker", "number")]
        text_x0 = (pw + c.unit * 8) if side == "left" else sx
        text_w = (W - sx - text_x0) if side == "left" else (W - pw - c.unit * 8 - sx)
        rows = [r for r in _rows(c, {**F, "kicker": "", "number": ""}, text_w)]
        h = _height(c, rows)
        L.lines, _b = _stack(c, rows, text_x0, "start", H * 0.5 - h / 2)
        if side_rows:
            for _role, lns in side_rows:
                for ln in lns:
                    ln.colour = "bg"
            sh = _height(c, side_rows)
            more, _b2 = _stack(c, side_rows, px0 + pw / 2, "middle", H * 0.5 - sh / 2)
            L.lines = more + L.lines
        if logo_size:
            L.logo = (px0 + pw / 2 - logo_size / 2, sy, logo_size * 0.8)
    elif kind == "giant":
        L.giant = True
        title = fit(c, "title", F["title"], H * 0.42, c.px(60), max_w, 1)
        t = title[0]
        corner = lay.get("corner", "bottom_left")
        rest = [r for r in _rows(c, {**F, "title": "x"}, max_w * 0.45) if r[0] != "title"]
        h = _height(c, rest) if rest else 0
        left = corner.endswith("left")
        top_y = sy if corner.startswith("top") else H - sy - h
        free0, free1 = (top_y + h + c.unit * 4, H - sy) if corner.startswith("top") else (sy, top_y - c.unit * 4)
        from src.constants import VISUAL_SCENE_TEXT_SIZE_MAX
        t.size = min(t.size, max(c.px(48), (free1 - free0) * 0.9))
        t = fit(c, "title", F["title"], t.size, c.px(48), max_w, 1)[0]
        if t.size > VISUAL_SCENE_TEXT_SIZE_MAX:
            t.size = VISUAL_SCENE_TEXT_SIZE_MAX
            t.w = c.measure(t.text, t.size, t.fam, t.weight, t.tracking)
        t.anchor, t.x = ("start", sx) if left else ("end", W - sx)
        t.y = (free0 + t.size * 0.74) if corner.startswith("top") else (free1 - t.size * 0.22)
        L.lines = [t]
        if rest:
            more, _b = _stack(c, rest, sx if left else W - sx, "start" if left else "end", top_y)
            L.lines += more
        if logo_size:
            L.logo = ((W - sx - logo_size) if left else sx, sy, logo_size * 0.6)
    elif kind == "vertical":
        edge = lay.get("edge", "left")
        title = fit(c, "title", F["title"], c.px(150), c.px(48), H * (1 - 2 * c.safe), 1)[0]
        tx = sx + title.size * 0.8 if edge == "left" else W - sx - title.size * 0.8
        title.anchor = "middle"
        title.x, title.y = tx, H / 2 + title.size * 0.35
        title.vertical = (tx, H / 2)
        rows = [r for r in _rows(c, {**F}, max_w - title.size * 2.2) if r[0] != "title"]
        x0 = sx + title.size * 1.6 if edge == "left" else sx
        h = _height(c, rows) if rows else 0
        L.lines = [title]
        if rows:
            more, _b = _stack(c, rows, x0, "start", H / 2 - h / 2)
            L.lines += more
        if logo_size:
            L.logo = (W - sx - logo_size * 0.6 if edge == "left" else sx, sy, logo_size * 0.6)
    elif kind == "corner":
        corner = lay.get("corner", "bottom_left")
        left = corner.endswith("left")
        rows = _rows(c, F, max_w * 0.6)
        h = _height(c, rows)
        top = sy if corner.startswith("top") else H - sy - h
        L.lines, _b = _stack(c, rows, sx if left else W - sx, "start" if left else "end", top)
        if logo_size:
            L.logo = ((W - sx - logo_size * 0.7) if left else sx, sy if corner.startswith("bottom") else H - sy - logo_size * 0.7,
                      logo_size * 0.7)
    elif kind == "radial":
        R = H * float(lay.get("radius", 0.3))
        rows = [r for r in _rows(c, F, 2 * R * 0.86) if r[0] != "kicker"]
        h = _height(c, rows)
        L.lines, _b = _stack(c, rows, W / 2, "middle", H / 2 - h / 2)
        L.under.append({"type": "circle", "anchor": "centre", "x": _r(W / 2), "y": _r(H / 2), "r": _r(R), "fill": "none",
                        "stroke": c.c("accent"), "stroke_width": max(1.0, c.px(2)),
                        "animate": {"opacity": _k((0.1, 0), (0.1 + c.t(0.8), 0.8))}})
        if F.get("kicker"):
            ring = _case(c, "kicker", F["kicker"])
            ring = (ring + "  •  ") * max(1, int(2 * math.pi * R / max(1, c.measure(ring + "  •  ", c.px(22), c.fam("body"), 600, 0.2))))
            L.radial_text = (ring, R + c.px(26), float(lay.get("spin", 8)))
        if logo_size:
            L.logo = (W / 2 - logo_size * 0.4, H / 2 - R - logo_size * 0.9, logo_size * 0.8)
    elif kind == "ticker":
        yb = H * _ly(lay, H, "ticker")
        tsize = c.px(84)
        band_h = tsize * 1.5
        L.under.append({"type": "rect", "x": 0, "y": _r(yb - band_h / 2), "w": W, "h": _r(band_h),
                        "fill": c.c(lay.get("band", "accent2")),
                        "clip_x": 0, "clip_y": _r(yb - band_h / 2 - 2), "clip_h": _r(band_h + 4), "clip_w": 0,
                        "animate": {"clip_w": _k((0.05, 0, "expo"), (0.05 + c.t(0.6), W))}})
        t = fit(c, "title", F["title"], tsize, tsize * 0.6, W * 4, 1)[0]
        t.colour = "bg"
        t.anchor = "start"
        t.x = 0
        t.y = yb + t.size * 0.3
        t.ticker = (float(lay.get("speed", 120)) * c.u, t.w + c.unit * 8)
        rest = [r for r in _rows(c, F, max_w) if r[0] != "title"]
        h = _height(c, rest) if rest else 0
        L.lines = [t]
        if rest:
            more, _b = _stack(c, rest, sx, "start", yb - band_h / 2 - c.unit * 4 - h)
            L.lines += more
        if logo_size:
            L.logo = (W - sx - logo_size * 0.6, sy, logo_size * 0.6)
    elif kind == "cards":
        rows = _rows(c, F, max_w * 0.7)
        off = c.px(lay.get("offset", 28))
        pad = c.unit * 2.5
        y = H * 0.5 - (_height(c, rows) + len(rows) * pad * 2) / 2
        lines = []
        for i, (role, lns) in enumerate(rows):
            x = sx + i * off
            placed, bottom = _stack(c, [(role, lns)], x + pad, "start", y + pad)
            wmax = max(ln.w for ln in placed)
            L.under.append({"type": "rect", "x": _r(x), "y": _r(y), "w": _r(wmax + 2 * pad), "h": _r(bottom - y + pad),
                            "r": c.px(lay.get("radius", 6)), "fill": c.c(lay.get("card", "bg2")), "_card": i})
            L.under.append({"type": "rect", "x": _r(x), "y": _r(y), "w": c.px(5), "h": _r(bottom - y + pad), "fill": c.c("accent"),
                            "_card": i})
            lines += placed
            y = bottom + pad + c.unit * 1.5
        L.lines = lines
        if logo_size:
            L.logo = (W - sx - logo_size * 0.7, sy, logo_size * 0.7)
    elif kind == "grid":
        cols, rws = int(lay.get("cols", 4)), int(lay.get("rows", 3))
        gap = c.px(lay.get("gap", 6))
        gx0, gy0, gw, gh = sx, sy, max_w, H - 2 * sy
        cw, ch = (gw - gap * (cols - 1)) / cols, (gh - gap * (rws - 1)) / rws
        span_c = max(2, cols - 1)
        span_r = max(1, rws - 1)
        rows = _rows(c, F, span_c * cw + (span_c - 1) * gap - c.unit * 6)
        cells = [(i, j) for j in range(rws) for i in range(cols) if not (i < span_c and j < span_r)]
        rnd = random.Random(c.seed + 3)
        for n, (i, j) in enumerate(cells):
            filled = rnd.random() < float(lay.get("fill", 0.35))
            col = rnd.choice(["accent", "accent2", "bg2"]) if filled else "bg2"
            L.under.append({"type": "rect", "x": _r(gx0 + i * (cw + gap)), "y": _r(gy0 + j * (ch + gap)), "w": _r(cw), "h": _r(ch),
                            "fill": c.c(col), "opacity": 1 if filled else 0.55, "_cell": n})
        L.under.append({"type": "rect", "x": _r(gx0), "y": _r(gy0), "w": _r(span_c * cw + (span_c - 1) * gap),
                        "h": _r(span_r * ch + (span_r - 1) * gap), "fill": c.c("bg2"), "_cell": -1})
        h = _height(c, rows)
        L.lines, _b = _stack(c, rows, gx0 + c.unit * 3, "start", gy0 + (span_r * ch - h) / 2)
        if logo_size:
            L.logo = (gx0 + (cols - 1) * (cw + gap) + cw / 2 - min(cw, ch) * 0.3, gy0 + (rws - 1) * (ch + gap) + ch / 2 - min(cw, ch) * 0.3,
                      min(cw, ch) * 0.6)
    lines = L.lines
    if lines:
        x0 = min(ln.left() for ln in lines if not getattr(ln, "vertical", None) and not getattr(ln, "ticker", None)) if any(
            not getattr(ln, "vertical", None) and not getattr(ln, "ticker", None) for ln in lines) else sx
        x1 = max(ln.left() + ln.w for ln in lines if not getattr(ln, "ticker", None) and not getattr(ln, "vertical", None)) if any(
            not getattr(ln, "ticker", None) and not getattr(ln, "vertical", None) for ln in lines) else W - sx
        y0, y1 = min(ln.top() for ln in lines), max(ln.bottom() for ln in lines)
        L.box = (x0, y0, x1 - x0, y1 - y0)
    for p in c.look["graphics"]:
        if p["kind"] == "block_wipe" and c.checks["contrast"]:
            block = c.c(p["colour"])
            for ln in L.role("title"):
                ln.colour = max(("text", "bg"), key=lambda k: contrast_ratio(c.c(k), block))
    if logo_size and logo_mode == "corner" and L.logo is None:
        L.logo = (W - sx - logo_size * 0.6, sy, logo_size * 0.6)
    if logo_size and logo_mode == "corner" and kind in ("centred", "asymmetric"):
        L.logo = (W - sx - logo_size * 0.6, sy, logo_size * 0.6)
    return L


def layout_strap(c: Ctx, F: Dict[str, Any]) -> Layout:
    """Name strap: name over role on one plate sized to the text, title-safe lower left / right."""
    L = Layout()
    st = c.look["strap"]
    big, sub_s, *_ = (c.px(n) for n in _BASE["lower_third"])
    W, H = c.W, c.H
    right = F.get("side") == "right"
    sx, bottom = W * c.safe, H * (1 - max(c.safe * 1.4, c.safe_y))
    pad_x, pad_y = c.px(st.get("pad_x", 28)), c.px(st.get("pad_y", 16))
    logo = c.px(78) if F.get("logo") else 0.0
    max_w = W * 0.62 - 2 * pad_x - (logo + pad_x if logo else 0)
    name = fit(c, "title", F["title"], big, big * 0.62, max_w, 1)[0]
    name.colour = "plate_text"
    lines = [name]
    if F.get("subtitle"):
        role = fit(c, "subtitle", F["subtitle"], sub_s, sub_s * 0.75, max_w, 1)[0]
        role.colour = "plate_muted"
        lines.append(role)
    inner = max(ln.w for ln in lines)
    gap = c.unit
    text_h = (name.bottom() - name.top()) + ((lines[1].bottom() - lines[1].top()) + gap if len(lines) > 1 else 0)
    plate_h = max(text_h + 2 * pad_y, logo + 1.5 * pad_y if logo else 0)
    if st["kind"] == "pill":
        pad_x = max(pad_x, plate_h / 2 + name.size * 0.5)
    top = bottom - plate_h
    y = top + (plate_h - text_h) / 2
    name.y = y + (name.y - name.top())
    if len(lines) > 1:
        lines[1].y = name.bottom() + gap + (lines[1].y - lines[1].top())
    plate_w = inner + 2 * pad_x + (logo + pad_x * 0.75 if logo else 0.0)
    plate_w = max(plate_w, W * 0.30)
    plate_x = sx if not right else W - sx - plate_w
    text_x = plate_x + pad_x + (logo + pad_x * 0.75 if logo else 0.0)
    for ln in lines:
        ln.anchor = "start"
        ln.x = text_x
    L.lines = lines
    L.box = (plate_x, top, plate_w, plate_h)
    if logo:
        L.logo = (plate_x + pad_x * 0.75, top + (plate_h - logo) / 2, logo)
    return L


# ── text motion ───────────────────────────────────────────────────────────

def _pieces(c: Ctx, ln: Line, unit: str) -> List[Tuple[str, float]]:
    """(text, x of its left edge) per unit of a line."""
    if unit in ("line", "block"):
        return [(ln.text, ln.left())]
    out = []
    x = ln.left()
    if unit == "word":
        space = c.measure(" ", ln.size, ln.fam, ln.weight) + ln.tracking * ln.size
        for w in ln.text.split(" "):
            out.append((w, x))
            x += c.measure(w, ln.size, ln.fam, ln.weight, ln.tracking) + space
        return out
    for ch in ln.text:
        out.append((ch, x))
        x += c.measure(ch, ln.size, ln.fam, ln.weight) + ln.tracking * ln.size
    return out


def _order(n: int, order: str, rnd: random.Random) -> List[int]:
    idx = list(range(n))
    if order == "reverse":
        return [n - 1 - i for i in idx]
    if order == "random":
        perm = idx[:]
        rnd.shuffle(perm)
        rank = [0] * n
        for r, i in enumerate(perm):
            rank[i] = r
        return rank
    if order == "centre_out":
        mid = (n - 1) / 2
        ranked = sorted(idx, key=lambda i: (abs(i - mid), i))
        rank = [0] * n
        for r, i in enumerate(ranked):
            rank[i] = r
        return rank
    return idx


_SCRAMBLE = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789#%&*+=?/<>"


def text_motion(c: Ctx, ln: Line, t0: float, k: int) -> Tuple[List[Dict[str, Any]], float]:
    """Elements for one line with its role's motion; -> (elements, time the line is fully in)."""
    mot = c.look["motion"].get(ln.role) or c.look["motion"]["default"]
    eff, unit, ease = mot["effect"], mot["unit"], mot["ease"]
    d, stg = c.t(mot["duration"]), c.t(mot["stagger"])
    t0 = t0 + c.t(mot["delay"])
    dist = float(mot["distance"])
    if eff in ("typewriter", "scramble", "split_flap", "counter"):
        unit = "char"
    if eff in ("tracking_in", "tracking_out", "colour_sweep", "outline_fill", "underline", "highlight", "glitch", "jitter",
               "typewriter"):
        unit = "line" if eff != "typewriter" else "char"
    if getattr(ln, "vertical", None) is not None or getattr(ln, "ticker", None) is not None:
        unit = "line"
    parts = _pieces(c, ln, unit)
    rank = _order(len(parts), mot["order"], random.Random(c.seed * 31 + k))
    out: List[Dict[str, Any]] = []
    end = t0
    if eff == "typewriter":
        dd = min(d, 1.2)
        el = ln.el(c, animate={"reveal": _k((t0, 0, "linear"), (t0 + dd, 1))})
        cur_x = f"{ln.left():g} + {ln.w:g}*clamp((t - {t0:g})/{dd:g}, 0, 1)"
        cursor = {"type": "rect", "x": cur_x, "y": _r(ln.top()), "w": max(1.5, ln.size * 0.06), "h": _r(ln.size * 0.82),
                  "fill": c.c("accent"),
                  "opacity": f"(1 - floor(t*4) % 2)*clamp(({t0 + dd + 1.0:g} - t)*4, 0, 1)*clamp((t - {t0:g})*20, 0, 1)"}
        return [el, cursor], t0 + dd
    if eff in ("glitch", "jitter"):
        from src.gallery.visuals.blocks import _glitch_line, _jitter
        f = _glitch_line if eff == "glitch" else _jitter
        return f(c, ln, t0, k), t0 + d
    for i, (txt, x) in enumerate(parts):
        if not txt.strip():
            continue
        ts = t0 + rank[i] * stg
        end = max(end, ts + d)
        w = c.measure(txt, ln.size, ln.fam, ln.weight, ln.tracking if unit != "char" else 0)
        el = ln.el(c, text=txt, x=_r(x), anchor="start") if unit != "line" else ln.el(c)
        if unit == "char":
            el.pop("tracking", None)
        cx, cy = x + w / 2, ln.y - ln.size * 0.35
        box = (x - c.px(4), ln.top() - ln.size * 0.15, w + c.px(8), ln.bottom() - ln.top() + ln.size * 0.3)
        clip = [_r(box[0] - c.px(30)), _r(box[1]), _r(box[2] + c.px(60)), _r(box[3])]
        a: Dict[str, Any] = {}
        if eff == "rise":
            a = {"y": _k((ts, _r(ln.y + ln.size * dist), ease), (ts + d, _r(ln.y))), "opacity": _k((ts, 0), (ts + d * 0.3, 1))}
            el["animate"] = a
            el = {"type": "group", "clip": clip, "children": [el]}
        elif eff == "drop":
            a = {"y": _k((ts, _r(ln.y - ln.size * dist), ease), (ts + d, _r(ln.y))), "opacity": _k((ts, 0), (ts + d * 0.3, 1))}
            el["animate"] = a
            el = {"type": "group", "clip": clip, "children": [el]}
        elif eff == "scale":
            el["origin"] = [_r(cx), _r(cy)]
            el["animate"] = {"scale": _k((ts, 0.0, ease if ease != "linear" else "back"), (ts + d, 1.0)),
                             "opacity": _k((ts, 0), (ts + d * 0.25, 1))}
        elif eff == "rotate":
            el["origin"] = [_r(x), _r(ln.y)]
            el["animate"] = {"rotate": _k((ts, -35 * dist, ease), (ts + d, 0)), "opacity": _k((ts, 0), (ts + d * 0.4, 1)),
                             "y": _k((ts, _r(ln.y + ln.size * 0.3), ease), (ts + d, _r(ln.y)))}
        elif eff == "blur":
            el["animate"] = {"blur": _k((ts, c.px(16) * dist, "out"), (ts + d, 0)), "opacity": _k((ts, 0, "in_out"), (ts + d * 0.7, 1))}
        elif eff.startswith("wipe_"):
            bx, by, bw, bh = box
            if eff in ("wipe_left", "wipe_right"):
                el.update({"clip_x": _r(bx), "clip_y": _r(by), "clip_h": _r(bh), "clip_w": 0})
                el["animate"] = {"clip_w": _k((ts, 0, ease), (ts + d, _r(bw)))}
                if eff == "wipe_right":
                    el["clip_x"] = _r(bx + bw)
                    el["animate"]["clip_x"] = _k((ts, _r(bx + bw), ease), (ts + d, _r(bx)))
            else:
                el.update({"clip_x": _r(bx), "clip_y": _r(by + bh if eff == "wipe_up" else by), "clip_w": _r(bw), "clip_h": 0})
                el["animate"] = {"clip_h": _k((ts, 0, ease), (ts + d, _r(bh)))}
                if eff == "wipe_up":
                    el["animate"]["clip_y"] = _k((ts, _r(by + bh), ease), (ts + d, _r(by)))
        elif eff == "split_flap":
            tile = {"type": "rect", "x": _r(x - c.px(1)), "y": _r(ln.top() - ln.size * 0.1), "w": _r(w + c.px(2)),
                    "h": _r(ln.size * 1.0), "r": c.px(2), "fill": c.c("plate"), "opacity": 0.9,
                    "animate": {"opacity": _k((ts, 0), (ts + 0.05, 0.9))}}
            el["animate"] = {"y": _k((ts, _r(ln.y - ln.size * 0.6), "bounce"), (ts + d, _r(ln.y))),
                             "opacity": _k((ts, 0), (ts + 0.05, 1))}
            out.append(tile)
            el = {"type": "group", "clip": [_r(x - c.px(2)), _r(ln.top() - ln.size * 0.12), _r(w + c.px(4)), _r(ln.size * 1.04)],
                  "children": [el]}
        elif eff == "scramble":
            rnd = random.Random(c.seed * 97 + k * 13 + i)
            steps = 5
            times = [ts + d * s / steps for s in range(steps + 1)]
            texts = [rnd.choice(_SCRAMBLE) for _ in range(steps)] + [txt]
            for s, (tt, glyph) in enumerate(zip(times, texts)):
                g = dict(el, text=glyph)
                keys = [(0, 0, "step"), (tt, 1, "step")]
                if s < steps:
                    keys.append((times[s + 1], 0, "step"))
                    g["colour"] = c.c("accent")
                g["animate"] = {"opacity": _k(*keys)}
                out.append(g)
            continue
        elif eff == "tracking_in" or eff == "tracking_out":
            start_tr = ln.tracking + (0.5 if eff == "tracking_in" else -0.05) * dist
            el["animate"] = {"tracking": _k((ts, start_tr, ease), (ts + d * 1.4, ln.tracking)), "opacity": _k((ts, 0), (ts + d * 0.6, 1))}
            if eff == "tracking_out":
                el["animate"]["tracking"] = _k((ts, max(-0.05, ln.tracking - 0.05), ease), (ts + d * 1.4, ln.tracking + 0.1 * dist))
        elif eff == "colour_sweep":
            el["animate"] = {"opacity": _k((ts, 0), (ts + d * 0.3, 1))}
            band = ln.el(c, colour="accent")
            bx, by, bw, bh = box
            sw = max(bw * 0.25, ln.size)
            band.update({"clip_x": _r(bx - sw), "clip_y": _r(by), "clip_w": _r(sw), "clip_h": _r(bh),
                         "animate": {"clip_x": _k((ts, _r(bx - sw), "in_out"), (ts + d * 1.6, _r(bx + bw)))}})
            out += [el, band]
            end = max(end, ts + d * 1.6)
            continue
        elif eff == "outline_fill":
            ring = []
            o = max(1.0, ln.size * 0.03)
            for dx, dy in ((o, 0), (-o, 0), (0, o), (0, -o), (o * 0.7, o * 0.7), (-o * 0.7, -o * 0.7), (o * 0.7, -o * 0.7), (-o * 0.7, o * 0.7)):
                ring.append(ln.el(c, colour="accent", x=_r(ln.x + dx), y=_r(ln.y + dy)))
            out.append({"type": "group", "children": ring, "animate": {"opacity": _k((ts, 0), (ts + d * 0.4, 1), (ts + d, 1), (ts + d * 1.5, 0))}})
            el["animate"] = {"opacity": _k((ts + d * 0.6, 0), (ts + d * 1.3, 1))}
            end = max(end, ts + d * 1.5)
        elif eff == "underline":
            el["animate"] = {"opacity": _k((ts, 0), (ts + d * 0.5, 1))}
            uy = _r(ln.bottom() + c.unit * 0.6)
            out.append({"type": "line", "x": _r(ln.left()), "y": uy, "x2": _r(ln.left() + ln.w), "y2": uy, "stroke": c.c("accent"),
                        "stroke_width": max(1.5, ln.size * 0.05), "animate": {"reveal": _k((ts + d * 0.3, 0, "expo"), (ts + d * 1.2, 1))}})
            end = max(end, ts + d * 1.2)
        elif eff == "highlight":
            bx, by, bw, bh = ln.box(c.px(6))
            out.append({"type": "rect", "x": _r(bx), "y": _r(by + bh * 0.15), "w": _r(bw), "h": _r(bh * 0.8), "fill": c.c("accent"),
                        "opacity": 0.85, "clip_x": _r(bx), "clip_y": _r(by), "clip_h": _r(bh), "clip_w": 0,
                        "animate": {"clip_w": _k((ts, 0, "expo"), (ts + d, _r(bw)))}})
            el["animate"] = {"opacity": _k((ts + d * 0.2, 0), (ts + d * 0.7, 1))}
        elif eff == "counter":
            if txt.isdigit():
                col = []
                start = (int(txt) + 1) % 10
                seq = [(start + j) % 10 for j in range(10)][:-1] + [int(txt)]
                for j, dgt in enumerate(seq):
                    col.append(dict(el, text=str(dgt), y=_r(ln.y + j * ln.size * 1.1)))
                out.append({"type": "group", "clip": clip, "children": col,
                            "animate": {"y": _k((ts, 0, "out"), (ts + d * 1.5, _r(-(len(seq) - 1) * ln.size * 1.1)))}})
                end = max(end, ts + d * 1.5)
                continue
            el["animate"] = {"y": _k((ts, _r(ln.y + ln.size), ease), (ts + d, _r(ln.y))), "opacity": _k((ts, 0), (ts + d * 0.3, 1))}
            el = {"type": "group", "clip": clip, "children": [el]}
        elif eff == "fade":
            el["animate"] = {"opacity": _k((ts, 0, "in_out"), (ts + d, 1))}
        elif eff == "slam":
            el["origin"] = [_r(cx), _r(cy)]
            el["animate"] = {"scale": _k((ts, 1.0 + 0.7 * dist, "expo"), (ts + d, 1.0)), "opacity": _k((ts, 0), (ts + 0.08, 1)),
                             "blur": _k((ts, c.px(6), "out"), (ts + d * 0.7, 0))}
        out.append(el)
    return out, end


def _vertical(c: Ctx, els: List[Dict[str, Any]], ln: Line) -> List[Dict[str, Any]]:
    """Turn a line's elements 90 degrees about the line's centre (the vertical title)."""
    tx, ty = ln.vertical
    return [{"type": "group", "rotate": -90, "origin": [_r(tx), _r(ty)], "children": els}]


def _ticker(c: Ctx, els: List[Dict[str, Any]], ln: Line) -> List[Dict[str, Any]]:
    """Copies of the title running as a marquee band."""
    speed, period = ln.ticker
    n = int(c.W / max(1.0, period)) + 2
    kids = []
    for j in range(n):
        kids.append({"type": "group", "x": _r(j * period), "children": els})
    return [{"type": "group", "x": f"-((t*{speed:g}) % {period:g})", "children": kids,
             "clip": [0, _r(ln.top() - ln.size * 0.4), c.W, _r(ln.size * 1.6)]}]


def _ring_text(c: Ctx, ring: Tuple[str, float, float], t0: float) -> List[Dict[str, Any]]:
    """Kicker set round a circle (one element per character), turning slowly."""
    text, R, spin = ring
    ty = c.look["type"]["kicker"]
    fam, wt, size = c.fam(ty["face"]), int(ty["weight"]), c.px(22)
    total = sum(c.measure(ch, size, fam, wt) + size * 0.2 for ch in text)
    circ = 2 * math.pi * R
    scale = circ / max(1.0, total)
    a = -math.pi / 2
    kids = []
    cx, cy = c.W / 2, c.H / 2
    for ch in text:
        w = (c.measure(ch, size, fam, wt) + size * 0.2) * scale
        mid = a + (w / 2) / R
        x, y = cx + R * math.cos(mid), cy + R * math.sin(mid)
        if ch.strip():
            kids.append({"type": "text", "text": ch, "x": _r(x), "y": _r(y + size * 0.35), "size": _r(size), "font": fam,
                         "weight": wt, "anchor": "baseline", "colour": c.c(ty["colour"]), "rotate": _r(math.degrees(mid) + 90),
                         "origin": [_r(x), _r(y)]})
        a += w / R
    return [{"type": "group", "children": kids, "origin": [_r(cx), _r(cy)], "rotate": f"{spin:g}*t",
             "animate": {"opacity": _k((t0, 0), (t0 + c.t(0.8), 1))}}]


def treatments(c: Ctx, ln: Line, t_in: float) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(under, over) elements for the role's treatment parts, fading in with the line."""
    under: List[Dict[str, Any]] = []
    over: List[Dict[str, Any]] = []
    fade = {"opacity": _k((t_in, 0), (t_in + c.t(0.4), 1))}
    for p in c.look["treatment"].get(ln.role, []):
        k = p["kind"]
        if k == "plate":
            bx, by, bw, bh = ln.box(c.px(p["pad"]))
            under.append({"type": "rect", "x": _r(bx), "y": _r(by), "w": _r(bw), "h": _r(bh), "fill": c.c(p["colour"]),
                          "opacity": p["opacity"], "clip_x": _r(bx), "clip_y": _r(by - 1), "clip_h": _r(bh + 2), "clip_w": 0,
                          "animate": {"clip_w": _k((t_in - 0.1, 0, "expo"), (t_in + c.t(0.4), _r(bw)))}})
        elif k == "highlight":
            bx, by, bw, bh = ln.box(c.px(4))
            under.append({"type": "rect", "x": _r(bx), "y": _r(by + bh * 0.45), "w": _r(bw), "h": _r(bh * 0.45),
                          "fill": c.c(p["colour"]), "opacity": p["opacity"], "clip_x": _r(bx), "clip_y": _r(by), "clip_h": _r(bh),
                          "clip_w": 0, "animate": {"clip_w": _k((t_in + 0.1, 0, "expo"), (t_in + c.t(0.6), _r(bw)))}})
        elif k == "box":
            bx, by, bw, bh = ln.box(c.px(p["pad"]))
            over.append({"type": "rect", "x": _r(bx), "y": _r(by), "w": _r(bw), "h": _r(bh), "fill": "none",
                         "stroke": c.c(p["colour"]), "stroke_width": c.px(p["thickness"]), "animate": dict(fade)})
        elif k in ("underline", "strike"):
            yy = _r(ln.bottom() + c.unit * 0.5) if k == "underline" else _r(ln.y - ln.size * 0.3)
            over.append({"type": "line", "x": _r(ln.left()), "y": yy, "x2": _r(ln.left() + ln.w), "y2": yy,
                         "stroke": c.c(p["colour"]), "stroke_width": c.px(p["thickness"]),
                         "animate": {"reveal": _k((t_in + 0.2, 0, "expo"), (t_in + c.t(0.9), 1))}})
        elif k == "shadow":
            under.append(ln.el(c, colour=p["colour"], x=_r(ln.x + c.px(p["offset"])), y=_r(ln.y + c.px(p["offset"])),
                               blur=c.px(p["blur"]), opacity=p["opacity"], animate=dict(fade)))
        elif k == "glow":
            under.append(ln.el(c, colour=p["colour"], blur=c.px(p["blur"]), blend="screen", opacity=p["strength"],
                               animate=dict(fade)))
        elif k == "outline":
            o = c.px(p["width"])
            ring = [ln.el(c, colour=p["colour"], x=_r(ln.x + dx), y=_r(ln.y + dy))
                    for dx, dy in ((o, 0), (-o, 0), (0, o), (0, -o), (o * 0.7, o * 0.7), (-o * 0.7, -o * 0.7),
                                   (o * 0.7, -o * 0.7), (-o * 0.7, o * 0.7))]
            under.append({"type": "group", "children": ring, "animate": dict(fade)})
            if p.get("hollow"):
                ln.hollow = True
        elif k == "gradient":
            bx, by, bw, bh = ln.box()
            over.append({**ln.el(c, colour="accent"), "clip_x": _r(bx), "clip_y": _r(by + bh * 0.5), "clip_w": _r(bw),
                         "clip_h": _r(bh * 0.6), "opacity": p["strength"], "animate": dict(fade)})
    return under, over


# ── backgrounds and picture treatments ────────────────────────────────────

def _rgb(c: Ctx, key) -> Tuple[int, int, int]:
    from src.gallery.visuals.theme import hex_rgb
    return hex_rgb(c.c(key))


def _field_picture(c: Ctx, p: Dict[str, Any]):
    """Generative field rendered once (half size, RGBA)."""
    import numpy as np
    from PIL import Image, ImageDraw
    w, h = max(64, int(c.W * 0.5)), max(64, int(c.H * 0.5))
    s = w / c.W
    col = _rgb(c, p.get("colour", "accent"))
    a = float(p.get("strength", 0.3))
    rnd = np.random.default_rng(c.seed + 17)
    kind = p["kind"]
    if kind in ("grid", "dots", "rings", "waves", "flow", "voronoi", "halftone", "stripes"):
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        alpha = int(255 * min(1.0, a))
        fill = col + (alpha,)
        if kind == "grid":
            sp = max(4, c.px(p["spacing"]) * s)
            for x in np.arange(0, w, sp):
                d.line([(x, 0), (x, h)], fill=fill, width=1)
            for y in np.arange(0, h, sp):
                d.line([(0, y), (w, y)], fill=fill, width=1)
        elif kind == "dots":
            sp, r = max(3, c.px(p["spacing"]) * s), max(0.6, c.px(p["size"]) * s)
            for x in np.arange(sp / 2, w, sp):
                for y in np.arange(sp / 2, h, sp):
                    d.ellipse([x - r, y - r, x + r, y + r], fill=fill)
        elif kind == "rings":
            sp = max(3, c.px(p["spacing"]) * s)
            cx, cy = _bg_centre(p, "rings", w, h)
            for r in np.arange(sp, math.hypot(w, h), sp):
                d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=fill, width=1)
        elif kind == "stripes":
            sp = max(3, c.px(p["width"]) * s)
            ang = math.radians(p["rotate"])
            L = math.hypot(w, h)
            for k in np.arange(-L, L, sp * 2):
                x0, y0 = w / 2 + k * math.cos(ang + math.pi / 2), h / 2 + k * math.sin(ang + math.pi / 2)
                pts = [(x0 - L * math.cos(ang), y0 - L * math.sin(ang)), (x0 + L * math.cos(ang), y0 + L * math.sin(ang))]
                d.line(pts, fill=fill, width=max(1, int(sp)))
        elif kind == "waves":
            n, amp = int(p["count"]), c.px(p["amplitude"]) * s
            for i in range(n):
                y0 = h * (i + 0.5) / n
                pts = [(x, y0 + amp * math.sin(x / w * 2 * math.pi * 2 + i * 0.6)) for x in range(0, w + 8, 8)]
                d.line(pts, fill=fill, width=1)
        elif kind == "flow":
            n, length = int(p["count"]), int(p["length"])
            for _ in range(n):
                x, y = rnd.uniform(0, w), rnd.uniform(0, h)
                pts = [(x, y)]
                for _s in range(length):
                    ang = math.sin(x * 0.012 + c.seed) * 2.1 + math.cos(y * 0.015) * 1.7
                    x, y = x + math.cos(ang) * 2.2, y + math.sin(ang) * 2.2
                    pts.append((x, y))
                d.line(pts, fill=fill, width=1)
        elif kind == "voronoi":
            n = int(p["cells"])
            pts = rnd.uniform(0, 1, (n, 2)) * [w, h]
            yy, xx = np.mgrid[0:h, 0:w]
            dist = (xx[..., None] - pts[:, 0]) ** 2 + (yy[..., None] - pts[:, 1]) ** 2
            lab = dist.argmin(axis=2)
            edge = (np.diff(lab, axis=0, prepend=lab[:1]) != 0) | (np.diff(lab, axis=1, prepend=lab[:, :1]) != 0)
            arr = np.zeros((h, w, 4), np.uint8)
            arr[edge] = col + (alpha,)
            img = Image.fromarray(arr, "RGBA")
        elif kind == "halftone":
            sp = max(4, c.px(p["spacing"]) * s)
            dirn = p.get("direction", "left")
            for x in np.arange(sp / 2, w, sp):
                for y in np.arange(sp / 2, h, sp):
                    u = {"left": x / w, "right": 1 - x / w, "up": 1 - y / h, "down": y / h}[dirn]
                    r = sp * 0.48 * u
                    if r > 0.3:
                        d.ellipse([x - r, y - r, x + r, y + r], fill=fill)
        return img
    if kind == "mesh":
        yy, xx = np.mgrid[0:h, 0:w] / max(w, h)
        arr = np.zeros((h, w, 3), float)
        base = np.array(_rgb(c, "bg"), float)
        arr[:] = base
        for key, (bx, by) in (("accent", (0.2, 0.3)), ("accent2", (0.8, 0.7)), ("bg2", (0.6, 0.15))):
            cc = np.array(_rgb(c, key), float)
            g = np.exp(-(((xx - bx * w / max(w, h)) ** 2 + (yy - by * h / max(w, h)) ** 2) / 0.06))[..., None]
            arr = arr * (1 - g * a) + cc * g * a
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    return Image.new("RGBA", (w, h), (0, 0, 0, 0))


def background(c: Ctx) -> List[Dict[str, Any]]:
    p = c.look["background"]
    k = p["kind"]
    W, H = c.W, c.H
    full = {"x": 0, "y": 0, "w": W, "h": H}
    if c.transparent or k == "none":
        return []
    out: List[Dict[str, Any]] = [{"type": "rect", **full, "fill": c.c("bg")}]
    if k == "solid":
        out = [{"type": "rect", **full, "fill": c.c(p["colour"])}]
    elif k == "gradient":
        out = [{"type": "gradient", **full, "direction": p["direction"], "stops": [c.c(p["from"]), c.c(p["to"])]}]
    elif k == "radial":
        out = [{"type": "gradient", **full, "shape": "radial", "centre": dict(zip(("dx", "dy"), _bg_centre(p, "radial", W, H)), anchor="top_left"),
                "spread": p["spread"],
                "stops": [c.c(p["inner"]), c.c(p["outer"])]}]
    elif k == "paper":
        out = [{"type": "rect", **full, "fill": c.c(p["colour"])},
               {"type": "gradient", **full, "shape": "radial", "centre": ["35%", "40%"], "spread": 1.2,
                "stops": [[0, c.c(p["colour"]), 0], [1, c.c(p["shade"]), p["strength"]]]}]
    elif k == "noise":
        out.append({"type": "noise", **full, "amount": p["strength"], "grain": p["scale"], "fps": p["fps"], "seed": c.seed,
                    "colour": c.c("accent")})
    elif k == "mesh":
        ref = c.picture_ref(f"mesh{c.seed}{c.pal}{p}{W}x{H}", lambda: _field_picture(c, p))
        drift = c.px(60) * p["drift"]
        out = [{"type": "image", "ref": ref, "x": f"-{drift:g} + {drift:g}*sin(t*0.4)", "y": f"-{drift:g}*0.5",
                "w": _r(W + 2 * drift), "h": _r(H + drift), "fit": "stretch"}]
    else:
        ref = c.picture_ref(f"{k}{c.seed}{c.pal}{p}{W}x{H}", lambda: _field_picture(c, p))
        img = {"type": "image", "ref": ref, **full, "fit": "stretch"}
        if k == "waves" and p.get("speed"):
            img.update({"x": f"-{c.px(40):g} + {c.px(40):g}*sin(t*{p['speed']:g})", "w": _r(W + c.px(80))})
        if k == "grid" and p.get("perspective"):
            img.update({"y": _r(H * 0.5), "h": _r(H * 0.5)})
        out.append(img)
    return out


def treated_picture(c: Ctx, ref: str) -> Tuple[str, List[Dict[str, Any]], Dict[str, Any]]:
    """Apply image parts to a decoded picture -> (new ref, extra layers, motion props for the picture)."""
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    pic = c.v.images.get(ref)
    motion: Dict[str, Any] = {}
    layers: List[Dict[str, Any]] = []
    if pic is None:
        return ref, layers, motion
    ops = [p for p in c.look["image"] if p["kind"] not in ("ken_burns", "parallax", "dim", "scanlines")]
    key = f"{ref}|{ops}|{c.pal}"

    def make():
        im = pic.convert("RGB")
        for p in ops:
            k = p["kind"]
            if k == "duotone":
                im = ImageOps.colorize(ImageOps.grayscale(im), _rgb(c, p["dark"]), _rgb(c, p["light"]))
            elif k == "gradient_map":
                im = ImageOps.colorize(ImageOps.grayscale(im), _rgb(c, p["low"]), _rgb(c, p["high"]), _rgb(c, p["mid"]))
            elif k == "posterise":
                im = ImageOps.posterize(im, max(1, int(round(math.log2(max(2, p["levels"]))))))
            elif k == "blur":
                im = im.filter(ImageFilter.GaussianBlur(p["radius"]))
            elif k == "mosaic":
                sz = max(2, int(p["size"]))
                im = im.resize((max(1, im.width // sz), max(1, im.height // sz)), Image.BILINEAR).resize(im.size, Image.NEAREST)
            elif k == "grade":
                im = ImageEnhance.Brightness(im).enhance(p["brightness"])
                im = ImageEnhance.Contrast(im).enhance(p["contrast"])
                im = ImageEnhance.Color(im).enhance(p["saturation"])
                tint = Image.new("RGB", im.size, _rgb(c, p["tint"]))
                im = Image.blend(im, tint, p["tint_strength"])
            elif k == "halftone":
                g = ImageOps.grayscale(im)
                sp = max(3, int(p["spacing"]))
                small = g.resize((max(1, g.width // sp), max(1, g.height // sp)))
                out = Image.new("RGB", im.size, _rgb(c, "bg"))
                from PIL import ImageDraw
                d = ImageDraw.Draw(out)
                col = _rgb(c, p["colour"])
                for yy in range(small.height):
                    for xx in range(small.width):
                        r = sp * 0.5 * (small.getpixel((xx, yy)) / 255)
                        cx, cy = xx * sp + sp / 2, yy * sp + sp / 2
                        if r > 0.4:
                            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
                im = out
        return im.convert("RGBA")
    new = c.picture_ref(key, make) if ops else ref
    for p in c.look["image"]:
        if p["kind"] == "ken_burns":
            motion["scale"] = f"1 + {p['zoom']:g}*t/max(dur, 0.01)"
            motion["x"] = f"-{c.px(p['drift']):g}*t/max(dur, 0.01)"
        elif p["kind"] == "parallax":
            motion["x"] = f"-{c.px(60) * p['depth']:g}*t/max(dur, 0.01)"
            motion["scale"] = motion.get("scale", f"{1 + p['depth'] * 0.08:g}")
        elif p["kind"] == "dim":
            layers.append({"type": "rect", "x": 0, "y": 0, "w": c.W, "h": c.H, "fill": "#000000", "opacity": p["strength"]})
        elif p["kind"] == "scanlines":
            gap = max(2.0, c.px(p["spacing"]))
            layers.append({"type": "repeat", "count": int(c.H / gap), "element": {
                "type": "rect", "x": 0, "y": f"i*{gap:g}", "w": c.W, "h": max(1.0, gap * 0.4), "fill": "#000000",
                "opacity": p["strength"]}})
    return new, layers, motion


# ── graphics ──────────────────────────────────────────────────────────────

def _rule_y(c: Ctx, L: Layout) -> Optional[float]:
    title = L.role("title")
    if not title:
        return None
    t_last = title[-1]
    nxt = [ln for ln in (L.role("subtitle") or L.role("item")) if ln.top() > t_last.bottom()]
    below = t_last.bottom()
    return _r((below + nxt[0].top()) / 2 if nxt else below + c.unit * 3)


def graphics(c: Ctx, L: Layout, t_title: float) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(under the text, over everything) graphic layers."""
    under: List[Dict[str, Any]] = []
    over: List[Dict[str, Any]] = []
    title = [ln for ln in L.role("title") if getattr(ln, "ticker", None) is None and getattr(ln, "vertical", None) is None]
    W, H = c.W, c.H
    bx, by, bw, bh = L.box
    cx, cy = bx + bw / 2, by + bh / 2
    for i, p in enumerate(c.look["graphics"]):
        k = p["kind"]
        t0 = t_title + 0.2 + i * 0.1
        if k in ("rule", "bar", "wave", "dots") and title:
            t_last = title[-1]
            lw = max(ln.w for ln in title)
            y = _rule_y(c, L)
            centre = t_last.anchor == "middle"
            x0 = t_last.left() if not centre else t_last.x - lw * p.get("width", 0.5) / 2
            if k == "rule":
                w = lw * p["width"]
                x0 = t_last.left() if not centre else t_last.x - w / 2
                under.append({"type": "line", "x": _r(x0), "y": y, "x2": _r(x0 + w), "y2": y, "stroke": c.c(p["colour"]),
                              "stroke_width": c.px(p["thickness"]), "animate": {"reveal": _k((t0, 0, "expo"), (t0 + c.t(1.0), 1))}})
            elif k == "bar":
                w = lw * p["width"]
                th = max(2.0, t_last.size * p["thickness"])
                x0 = t_last.left() if not centre else t_last.x - w / 2
                under.append({"type": "rect", "x": _r(x0), "y": _r(y - th / 2), "w": _r(w), "h": _r(th), "fill": c.c(p["colour"]),
                              "animate": {"w": _k((t0, 0, "expo"), (t0 + c.t(0.6), _r(w)))}})
            elif k == "wave":
                w = lw * 0.6
                x0 = t_last.left() if not centre else t_last.x - w / 2
                amp, cyc = c.px(p["amplitude"]) * 0.5, p["cycles"]
                pts = " L".join(f"{x0 + w * j / 60:.1f} {y + amp * math.sin(j / 60 * cyc * 2 * math.pi):.1f}" for j in range(61))
                under.append({"type": "path", "d": "M" + pts, "stroke": c.c(p["colour"]), "stroke_width": c.px(p["thickness"]),
                              "animate": {"reveal": _k((t0, 0, "out"), (t0 + c.t(1.0), 1))}})
            else:
                n = int(p["count"])
                r = c.px(p["size"]) / 2
                w = r * 2 * n * 2.2
                x0 = t_last.left() if not centre else t_last.x - w / 2
                for j in range(n):
                    under.append({"type": "circle", "anchor": "centre", "x": _r(x0 + r + j * r * 4.4), "y": y, "r": _r(r), "fill": c.c(p["colour"]),
                                  "origin": [_r(x0 + r + j * r * 4.4), y],
                                  "animate": {"scale": _k((t0 + j * 0.05, 0, "back"), (t0 + j * 0.05 + 0.4, 1))}})
        elif k == "frame":
            ins = W * p["inset"]
            fx, fy, fw, fh = ins, ins * H / W * 1.6, W - 2 * ins, H - 2 * ins * H / W * 1.6
            d = f"M{fx:.1f} {fy:.1f} L{fx + fw:.1f} {fy:.1f} L{fx + fw:.1f} {fy + fh:.1f} L{fx:.1f} {fy + fh:.1f} Z"
            under.append({"type": "path", "d": d, "stroke": c.c(p["colour"]), "stroke_width": c.px(p["thickness"]),
                          "opacity": p["strength"], "animate": {"reveal": _k((0.1, 0, "in_out"), (0.1 + c.t(1.4), 1))}})
        elif k == "brackets":
            s = c.px(p["size"])
            em = max((ln.size for ln in title), default=c.unit * 6)
            pad, pad_y = max(c.unit * 3, em * 0.5, W * 0.04), max(c.unit * 3, em * 0.35)
            x0, y0, x1, y1 = max(c.unit, bx - pad), by - pad_y, min(W - c.unit, bx + bw + pad), by + bh + pad_y
            for (ax, ay, dx, dy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
                under.append({"type": "path", "d": f"M{ax + dx * s:.1f} {ay:.1f} L{ax:.1f} {ay:.1f} L{ax:.1f} {ay + dy * s:.1f}",
                              "stroke": c.c(p["colour"]), "stroke_width": c.px(p["thickness"]),
                              "animate": {"reveal": _k((t0, 0, "expo"), (t0 + c.t(0.6), 1))}})
        elif k == "arrow":
            fr = p["from"]
            if fr in ("left", "right"):
                x0 = W * c.safe * 0.5 if fr == "left" else W * (1 - c.safe * 0.5)
                x1 = bx - c.unit * 3 if fr == "left" else bx + bw + c.unit * 3
                y0 = y1 = cy
            else:
                y0 = H * c.safe * 0.5 if fr == "top" else H * (1 - c.safe * 0.5)
                y1 = by - c.unit * 3 if fr == "top" else by + bh + c.unit * 3
                x0 = x1 = cx
            under.append({"type": "arrow", "x": _r(x0), "y": _r(y0), "x2": _r(x1), "y2": _r(y1), "stroke": c.c(p["colour"]),
                          "stroke_width": c.px(p["thickness"]), "animate": {"reveal": _k((t0, 0, "expo"), (t0 + c.t(0.8), 1))}})
        elif k == "divider":
            x0, x1 = W * c.safe, W * (1 - c.safe)
            for y, tt in ((by - c.unit * 4, 0.1), (by + bh + c.unit * 4, 0.3)):
                under.append({"type": "line", "x": _r(x0), "y": _r(y), "x2": _r(x1), "y2": _r(y), "stroke": c.c(p["colour"]),
                              "stroke_width": c.px(p["thickness"]), "opacity": p["strength"],
                              "animate": {"reveal": _k((tt, 0, "expo"), (tt + c.t(1.1), 1))}})
        elif k == "morph":
            s = H * p["size"]
            under.append({"type": "rect", "x": _r(cx - s / 2), "y": _r(cy - s / 2), "w": _r(s), "h": _r(s), "fill": c.c(p["colour"]),
                          "opacity": p["strength"], "origin": [_r(cx), _r(cy)],
                          "r": f"{s / 2:g}*(0.5 + 0.5*cos(t*0.9))", "rotate": f"{p['spin']:g}*t",
                          "animate": {"scale": _k((0.05, 0, "expo"), (0.05 + c.t(1.0), 1))}})
        elif k == "line_draw":
            s = H * p["size"] / 2
            sh = p["shape"]
            if sh == "circle":
                d = f"M{cx + s:.1f} {cy:.1f} A{s:.1f} {s:.1f} 0 1 1 {cx - s:.1f} {cy:.1f} A{s:.1f} {s:.1f} 0 1 1 {cx + s:.1f} {cy:.1f}"
            else:
                n = {"triangle": 3, "square": 4, "hexagon": 6}[sh]
                pts = [(cx + s * math.cos(-math.pi / 2 + j * 2 * math.pi / n + (math.pi / 4 if n == 4 else 0)),
                        cy + s * math.sin(-math.pi / 2 + j * 2 * math.pi / n + (math.pi / 4 if n == 4 else 0))) for j in range(n)]
                d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + " Z"
            under.append({"type": "path", "d": d, "stroke": c.c(p["colour"]), "stroke_width": c.px(p["thickness"]),
                          "animate": {"reveal": _k((0.05, 0, "in_out"), (0.05 + c.t(1.6), 1))}})
        elif k == "block_wipe" and title:
            dirn = p["direction"]
            pad = c.unit * 3
            tx0 = min(ln.left() for ln in title)
            tx1 = max(ln.left() + ln.w for ln in title)
            x0, y0 = tx0 - pad, title[0].top() - pad
            w, h = tx1 - tx0 + 2 * pad, title[-1].bottom() - title[0].top() + 2 * pad
            el = {"type": "rect", "x": _r(x0), "y": _r(y0), "w": _r(w), "h": _r(h), "fill": c.c(p["colour"]), "opacity": p["strength"]}
            if dirn in ("left", "right"):
                el.update({"clip_x": _r(x0 if dirn == "left" else x0 + w), "clip_y": _r(y0), "clip_h": _r(h), "clip_w": 0,
                           "animate": {"clip_w": _k((t_title - 0.15, 0, "expo"), (t_title + c.t(0.5), _r(w)))}})
                if dirn == "right":
                    el["animate"]["clip_x"] = _k((t_title - 0.15, _r(x0 + w), "expo"), (t_title + c.t(0.5), _r(x0)))
            else:
                el.update({"clip_x": _r(x0), "clip_y": _r(y0 + h if dirn == "up" else y0), "clip_w": _r(w), "clip_h": 0,
                           "animate": {"clip_h": _k((t_title - 0.15, 0, "expo"), (t_title + c.t(0.5), _r(h)))}})
                if dirn == "up":
                    el["animate"]["clip_y"] = _k((t_title - 0.15, _r(y0 + h), "expo"), (t_title + c.t(0.5), _r(y0)))
            under.append(el)
        elif k == "rings":
            for j in range(int(p["count"])):
                tt = 0.2 + j * 0.35
                under.append({"type": "circle", "anchor": "centre", "x": _r(cx), "y": _r(cy), "r": f"{H * 0.08:g} + {H * 0.5:g}*clamp((t - {tt:g})/{c.t(2.4):g}, 0, 1)",
                              "fill": "none", "stroke": c.c(p["colour"]), "stroke_width": max(1.0, c.px(2)),
                              "opacity": f"{p['strength']:g}*clamp(1 - (t - {tt:g})/{c.t(2.4):g}, 0, 1)*clamp((t - {tt:g})*8, 0, 1)"})
        elif k == "particles":
            under.append({"type": "repeat", "count": int(p["count"]), "element": {
                "type": "circle", "anchor": "centre", "x": f"{W:g}*rand(i + {c.seed}) + {c.px(30):g}*noise(t*0.3 + i)",
                "y": f"{H:g}*rand(i + 50 + {c.seed}) - {c.px(14):g}*t", "r": f"{c.px(p['size']) * 0.6:g} + {c.px(p['size']):g}*rand(i + 9)",
                "fill": c.c(p["colour"]), "opacity": f"{p['strength']:g}*(0.3 + 0.7*rand(i + 3))", "blur": c.px(0.8)}})
        elif k == "light_leak":
            sw = c.px(300)
            under.append({"type": "gradient", "x": -sw * 3, "y": _r(by - bh * 0.4), "w": sw, "h": _r(bh * 1.8), "direction": 0,
                          "rotate": p["rotate"], "blend": "add", "opacity": p["strength"],
                          "stops": [[0, c.c(p["colour"]), 0], [0.5, c.c(p["colour"]), 0.6], [1, c.c(p["colour"]), 0]],
                          "animate": {"x": _k((t_title + 0.8, -sw * 3, "in_out"), (t_title + c.t(2.8), W + sw * 4))}})
        elif k == "panels":
            n = int(p["count"])
            dirn = p["direction"]
            for j in range(n):
                tt = 0.05 * j
                key = ("accent", "accent2", "bg2", "text")[j % 4]
                if dirn in ("left", "right"):
                    s0, s1 = (-W * 1.02, W * 1.02) if dirn == "left" else (W * 1.02, -W * 1.02)
                    over.append({"type": "rect", "x": s0, "y": 0, "w": W, "h": H, "fill": c.c(key),
                                 "animate": {"x": _k((tt, s0, "expo"), (tt + c.t(0.55), 0, "in_out"), (tt + c.t(0.75), 0, "expo"),
                                                     (tt + c.t(1.25), s1))}})
                else:
                    s0, s1 = (H * 1.02, -H * 1.02) if dirn == "up" else (-H * 1.02, H * 1.02)
                    over.append({"type": "rect", "x": 0, "y": s0, "w": W, "h": H, "fill": c.c(key),
                                 "animate": {"y": _k((tt, s0, "expo"), (tt + c.t(0.55), 0, "in_out"), (tt + c.t(0.75), 0, "expo"),
                                                     (tt + c.t(1.25), s1))}})
        elif k == "brush" and title:
            from src.gallery.visuals.blocks import _brush
            t_first, t_last = title[0], title[-1]
            x0 = t_first.left() - c.px(30)
            y0 = t_first.top() - c.unit * 2
            h = t_last.bottom() - y0 + c.unit * 2
            w = max(ln.w for ln in title) + c.px(60)
            under.append({"type": "group", "x": _r(x0), "y": _r(y0), "rotate": p["tilt"],
                          "clip_x": _r(x0 - c.px(20)), "clip_y": _r(y0 - h), "clip_h": _r(h * 3), "clip_w": 0,
                          "animate": {"clip_w": _k((t_title - 0.1, 0, "expo"), (t_title + c.t(0.45), _r(w + c.px(60))))},
                          "children": [{"type": "path", "d": _brush(None, 0, 0, w, h, seed=len(t_first.text)), "fill": c.c(p["colour"]),
                                        "opacity": 0.92}]})
        elif k == "halftone":
            corner = p["corner"]
            sz = H * 0.42
            px0 = W - sz if corner.endswith("right") else 0
            py0 = 0 if corner.startswith("top") else H - sz
            sp = c.px(14)
            n = int(sz / sp)
            for jx in range(n):
                for jy in range(n):
                    dd = math.hypot(jx if corner.endswith("left") else n - jx, jy if corner.startswith("bottom") else n - jy) / (n * 1.2)
                    r = sp * 0.45 * max(0.0, 1 - dd)
                    if r > 0.6:
                        under.append({"type": "circle", "anchor": "centre", "x": _r(px0 + jx * sp + sp / 2), "y": _r(py0 + jy * sp + sp / 2), "r": _r(r),
                                      "fill": c.c(p["colour"]), "opacity": p["strength"]})
        elif k == "stripes" and title:
            t_first = title[0]
            y0 = t_first.top() - c.unit * 3
            h = (title[-1].bottom() - y0) + c.unit * 3
            sp = c.px(18)
            n = int(W / sp) + 8
            under.append({"type": "group", "clip": [0, _r(y0), W, _r(h)], "opacity": p["strength"], "children": [
                {"type": "repeat", "count": n, "element": {"type": "line", "x": f"i*{sp:g} - {h:g}", "y": _r(y0 + h),
                                                            "x2": f"i*{sp:g}", "y2": _r(y0), "stroke": c.c(p["colour"]),
                                                            "stroke_width": max(1.0, sp * 0.3)}}],
                "animate": {"opacity": _k((t_title - 0.1, 0), (t_title + c.t(0.5), p["strength"]))}})
        elif k == "orbit":
            R = max(bw, bh) * 0.62
            for j in range(int(p["count"])):
                ph = j * 2 * math.pi / max(1, int(p["count"]))
                under.append({"type": "circle", "anchor": "centre", "x": f"{cx:g} + {R:g}*cos(t*{p['speed']:g}*2 + {ph:g})",
                              "y": f"{cy:g} + {R * 0.45:g}*sin(t*{p['speed']:g}*2 + {ph:g})", "r": c.px(5),
                              "fill": c.c(p["colour"]), "animate": {"opacity": _k((t0, 0), (t0 + 0.5, 1))}})
    return under, over


# ── camera, transitions, finish ───────────────────────────────────────────

def camera(c: Ctx) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(props for the whole picture group, props for the background group: parallax moves it less)."""
    p = c.look["camera"]
    k = p["kind"]
    W, H = c.W, c.H
    centre = {"origin": [_r(W / 2), _r(H / 2)]}
    if k == "push_in":
        return {**centre, "scale": f"1 + {p['amount']:g}*t/max(dur, 0.01)"}, {}
    if k == "pull_out":
        return {**centre, "scale": f"1 + {p['amount']:g}*(1 - t/max(dur, 0.01))"}, {}
    if k == "pan":
        a = c.px(p["amount"])
        sgn = {"left": -1, "right": 1, "up": -1, "down": 1}[p["direction"]]
        axis = "x" if p["direction"] in ("left", "right") else "y"
        return {axis: f"{sgn * a:g}*(t/max(dur, 0.01) - 0.5)"}, {}
    if k == "rotate":
        return {**centre, "rotate": f"{p['amount']:g}*(t/max(dur, 0.01) - 0.5)"}, {}
    if k == "parallax":
        a = c.px(p["amount"])
        return {"x": f"-{a:g}*t/max(dur, 0.01)"}, {"x": f"{a * 0.6:g}*t/max(dur, 0.01)"}
    if k == "shake":
        a = c.px(p["amount"])
        return {"x": f"{a:g}*noise(t*9)", "y": f"{a:g}*noise(t*11 + 5)"}, {}
    if k == "float":
        return {"y": f"{c.px(p['amount']):g}*sin(t*1.3)"}, {}
    return {}, {}


def transition(c: Ctx, which: str, t0: float) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """(cover layers, props on the content group) for the enter (t0 = 0) or exit (t0 = start of the out)."""
    p = c.look[which]
    k, d = p["kind"], c.t(p["duration"])
    W, H = c.W, c.H
    ground = c.c("bg") if not c.transparent else None
    a, b = (t0, t0 + d) if which == "enter" else (t0, t0 + d)
    show_in = which == "enter"
    layers: List[Dict[str, Any]] = []
    props: Dict[str, Any] = {}
    if k == "cut":
        if not show_in:
            props["opacity"] = _k((b - 0.001, 1, "step"), (b, 0))
        return layers, props
    if k == "fade" and not show_in and ground is not None:
        layers.append({"type": "rect", "x": 0, "y": 0, "w": W, "h": H, "fill": ground,
                       "animate": {"opacity": _k((max(0.0, a - 0.002), 0, "step"), (a, 0, "in_out"), (b, 1))}})
        return layers, props
    if k == "fade" or (k in ("iris", "wipe", "blinds", "colour_block", "flash") and ground is None):
        props["opacity"] = _k((a, 0 if show_in else 1, "in_out"), (b, 1 if show_in else 0))
        return layers, props
    if k == "slide":
        dirn = "left" if p["direction"] == "auto" else p["direction"]
        off = {"left": -W * 0.25, "right": W * 0.25, "up": -H * 0.25, "down": H * 0.25}[dirn]
        axis = "x" if dirn in ("left", "right") else "y"
        props[axis] = _k((a, off if show_in else 0, "expo" if show_in else "in"), (b, 0 if show_in else -off))
        props["opacity"] = _k((a, 0 if show_in else 1), (b, 1 if show_in else 0))
        return layers, props
    if k == "scale":
        props["origin"] = [_r(W / 2), _r(H / 2)]
        props["scale"] = _k((a, 0.85 if show_in else 1, "expo" if show_in else "in"), (b, 1 if show_in else 1.1))
        props["opacity"] = _k((a, 0 if show_in else 1), (b, 1 if show_in else 0))
        return layers, props
    if k == "glitch":
        seq = (0, 1, 0, 0.6, 0, 1) if show_in else (1, 0, 1, 0.4, 0, 0)
        props["opacity"] = _k(*[(a + j * d / len(seq), v, "step") for j, v in enumerate(seq)])
        return layers, props
    if k == "flash":
        layers.append({"type": "rect", "x": 0, "y": 0, "w": W, "h": H, "fill": "#ffffff", "blend": "screen",
                       "animate": {"opacity": _k((max(0, a - 0.01), 0), (a + d * 0.2, 0.9 if show_in else 0), (b, 0 if show_in else 1))}})
        if not show_in:
            props["opacity"] = _k((b - 0.01, 1, "step"), (b, 0))
        return layers, props
    if k == "iris":
        R = math.hypot(W, H) / 2 + 4
        big = R * 2
        r0, r1 = (0.0, R) if show_in else (R, 0.0)
        layers.append({"type": "circle", "anchor": "centre", "x": _r(W / 2), "y": _r(H / 2), "r": _r(r0 + big / 2), "fill": "none", "stroke": ground,
                       "stroke_width": _r(big), "animate": {"r": _k((a, _r(r0 + big / 2), "in_out"), (b, _r(r1 + big / 2)))}})
        if show_in:
            layers[-1]["animate"]["opacity"] = _k((b - 0.001, 1, "step"), (b, 0))
        return layers, props
    if k in ("wipe", "colour_block"):
        col = ground if k == "wipe" else c.c(p.get("colour", "accent"))
        dirn = p["direction"]
        if dirn == "auto":
            dirn = "left" if getattr(c, "align", "start") == "end" else "right"
        horiz = dirn in ("left", "right")
        sgn = 1 if dirn in ("left", "up") else -1
        span = W if horiz else H
        axis = "x" if horiz else "y"
        if show_in:
            keys = _k((a, 0, "in_out"), (b, -sgn * span * 1.02))
        else:
            keys = _k((a, sgn * span * 1.02, "in_out"), (b, 0))
        layers.append({"type": "rect", "x": 0, "y": 0, "w": W, "h": H, "fill": col, "animate": {axis: keys}})
        edge_col = c.c("accent") if k == "wipe" else c.c("accent2")
        bar = max(2.0, _r(span * 0.006))
        feather = _r(span * 0.05)
        lead_far = (sgn > 0) == show_in
        bx = span if lead_far else -bar
        fx = span if lead_far else -feather
        stops = [[0, edge_col, 0.55], [1, edge_col, 0]] if lead_far else [[0, edge_col, 0], [1, edge_col, 0.55]]

        def shifted(base):
            return [[kk[0], _r(base + kk[1]), *kk[2:]] for kk in keys]
        size = {"w": bar, "h": H} if horiz else {"w": W, "h": bar}
        fsize = {"w": feather, "h": H} if horiz else {"w": W, "h": feather}
        pos = (lambda v: {"x": v, "y": 0}) if horiz else (lambda v: {"x": 0, "y": v})
        live = _k((max(0.0, a - 0.002), 0, "step"), (a, 1, "step"), (b - 0.002, 1, "step"), (b, 0))
        layers.append({"type": "gradient", **pos(fx), **fsize, "direction": 0 if horiz else 90, "stops": stops,
                       "animate": {axis: shifted(fx), "opacity": live}})
        layers.append({"type": "rect", **pos(bx), **size, "fill": edge_col, "animate": {axis: shifted(bx), "opacity": live}})
        return layers, props
    if k == "blinds":
        n = 8
        sh = H / n
        for j in range(n):
            if show_in:
                hk = _k((a + j * d * 0.05, _r(sh + 1), "in_out"), (b, 0))
            else:
                hk = _k((a + j * d * 0.05, 0, "in_out"), (b, _r(sh + 1)))
            layers.append({"type": "rect", "x": 0, "y": _r(j * sh), "w": W, "h": _r(sh + 1), "fill": ground, "animate": {"h": hk}})
        return layers, props
    return layers, props


def _grain_gain(bg: str) -> float:
    """Grain blends soft-light (keeps the mean), whose swing is ~B(1-B) of the ground: a dark or pale ground gets
    more alpha so the same strength stays visible (std >= 3/255 at 0.1 on #0c1118)."""
    from src.gallery.visuals.theme import hex_rgb
    try:
        b = sum(hex_rgb(bg)) / 765.0
    except Exception:  # noqa: BLE001
        return 1.0
    return max(1.0, min(4.0, 0.25 / max(0.0625, b * (1 - b))))


def finish(c: Ctx) -> List[Dict[str, Any]]:
    W, H = c.W, c.H
    full = {"x": 0, "y": 0, "w": W, "h": H}
    out: List[Dict[str, Any]] = []
    from src.gallery.visuals.effects import LAYER_KINDS
    passes = [dict(p) for p in c.look["finish"] if p["kind"] not in LAYER_KINDS]
    if passes and hasattr(c, "fr"):
        c.fr["finish"] = passes
    if c.transparent:
        return out
    for p in c.look["finish"]:
        k, s = p["kind"], float(p.get("strength", 0.3))
        if k not in LAYER_KINDS:
            continue
        if k == "grain":
            out.append({"type": "noise", **full, "amount": round(min(1.0, s * _grain_gain((getattr(c, "pal", None) or {}).get("bg", ""))), 3),
                        "grain": p["size"], "fps": p["fps"], "seed": c.seed})
        elif k == "vignette":
            out.append({"type": "gradient", **full, "shape": "radial", "stops": [[0, "#000000", 0], [0.55, "#000000", 0], [1, "#000000", s]]})
        elif k == "letterbox":
            bar = _r(H * p["height"])
            out += [{"type": "rect", "x": 0, "y": y0, "w": W, "h": bar, "fill": "#000000"} for y0 in (0, _r(H - bar))]
        elif k == "scanlines":
            gap = max(3.0, c.px(p["spacing"]))
            out.append({"type": "repeat", "count": int(H / gap), "element": {"type": "rect", "x": 0, "y": f"i*{gap:g}", "w": W,
                                                                             "h": max(1.0, _r(gap * 0.35)), "fill": "#000000", "opacity": s}})
        elif k == "scratches":
            for i in range(3):
                out.append({"type": "line", "x": f"{W:g}*rand(floor(t*12) + {i * 11})", "y": 0,
                            "x2": f"{W:g}*rand(floor(t*12) + {i * 11}) + {c.px(6):g}*noise(t*3 + {i})", "y2": H, "stroke": "#ebe5d8",
                            "stroke_width": max(1.0, c.px(1.5)), "opacity": f"max(0, rand(floor(t*12) + {i * 5}) - 0.55)*{2 * s:g}"})
        elif k == "flicker":
            out.append({"type": "rect", **full, "fill": "#000000", "opacity": f"{s:g}*rand(floor(t*12))"})
        elif k == "dust":
            out.append({"type": "repeat", "count": int(p["count"]), "element": {
                "type": "circle", "anchor": "centre", "x": f"{W:g}*rand(i) + {c.px(30):g}*noise(t*0.3 + i)", "y": f"{H:g}*rand(i + 50) - {c.px(12):g}*t",
                "r": f"{c.px(1.2):g} + {c.px(1.6):g}*rand(i + 9)", "fill": "#ffffff", "opacity": f"{s * 0.5:g}*rand(i + 3)",
                "blur": c.px(0.8)}})
        elif k == "light_leak":
            out.append({"type": "gradient", **full, "direction": 20, "blend": "screen",
                        "opacity": f"{s:g}*(0.7 + 0.3*sin(t*0.8))",
                        "stops": [[0, c.c(p["colour"]), 0.9], [0.35, c.c(p["colour"]), 0], [1, c.c(p["colour"]), 0]]})
    return out


# ── name strap plates ─────────────────────────────────────────────────────

def _wipe(x, y, w, h, t0, dur, right=False) -> Dict[str, Any]:
    if right:
        return {"clip_x": _r(x + w), "clip_y": _r(y - 2), "clip_h": _r(h + 4), "clip_w": 0,
                "animate": {"clip_w": _k((t0, 0, "expo"), (t0 + dur, _r(w))), "clip_x": _k((t0, _r(x + w), "expo"), (t0 + dur, _r(x)))}}
    return {"clip_x": _r(x), "clip_y": _r(y - 2), "clip_h": _r(h + 4), "clip_w": 0,
            "animate": {"clip_w": _k((t0, 0, "expo"), (t0 + dur, _r(w)))}}


def strap(c: Ctx, L: Layout) -> List[Dict[str, Any]]:
    st = c.look["strap"]
    k = st["kind"]
    x, y, w, h = L.box
    right = x > c.W / 2
    op = float(st["opacity"])
    rad = c.px(st["radius"])
    name = L.role("title")[0]
    role = (L.role("subtitle") or [None])[0]
    acc = bool(st.get("accent", True))
    t0, dur = 0.0, c.t(0.5)
    out: List[Dict[str, Any]] = []
    plate = {"type": "rect", "x": _r(x), "y": _r(y), "w": _r(w), "h": _r(h), "r": rad, "fill": c.c("plate"), "opacity": op}
    if k in ("solid", "ghost", "pill", "bracket"):
        if k == "pill":
            plate["r"] = _r(h / 2)
        if k == "ghost":
            plate.update({"opacity": op * 0.75, "blur": 0})
        if k == "pill":
            grow = {"w": _k((t0, _r(h), "expo"), (t0 + dur, _r(w)))}
            if right:
                grow["x"] = _k((t0, _r(x + w - h), "expo"), (t0 + dur, _r(x)))
            out.append({**plate, "animate": {**grow, "opacity": _k((t0, 0), (t0 + dur * 0.25, op))}})
        else:
            out.append({**plate, **_wipe(x, y, w, h, t0, dur, right)})
        if acc and k == "solid":
            bx = _r(x if not right else x + w - c.px(6))
            out.append({"type": "rect", "x": bx, "y": _r(y), "w": c.px(6), "h": _r(h), "fill": c.c("accent"),
                        **_wipe(bx, y, c.px(6), h, t0, c.t(0.2))})
        if acc and k == "bracket":
            bx = x - c.px(10) if not right else x + w + c.px(4)
            out.append({"type": "path", "d": f"M{bx + c.px(6):.1f} {y:.1f} L{bx:.1f} {y:.1f} L{bx:.1f} {y + h:.1f} L{bx + c.px(6):.1f} {y + h:.1f}",
                        "stroke": c.c("accent"), "stroke_width": c.px(3), "animate": {"reveal": _k((t0, 0, "expo"), (t0 + dur, 1))}})
    elif k == "split":
        pad = c.px(st["pad_x"])
        nw = name.left() - x + name.w + pad
        ny1 = name.bottom() + c.unit * 0.5
        out.append({"type": "rect", "x": _r(x), "y": _r(y), "w": _r(nw), "h": _r(ny1 - y), "fill": c.c("accent"),
                    **_wipe(x, y, nw, ny1 - y, t0, dur, right)})
        name.colour = "bg" if contrast_ratio(c.c("bg"), c.c("accent")) > contrast_ratio(c.c("text"), c.c("accent")) else "text"
        if role is not None:
            rw = role.left() - x + role.w + pad
            dark = "bg" if _lum(c.c("bg")) < _lum(c.c("text")) else "text"
            out.append({"type": "rect", "x": _r(x), "y": _r(ny1), "w": _r(rw), "h": _r(y + h - ny1), "fill": c.c(dark), "opacity": op,
                        **_wipe(x, ny1, rw, y + h - ny1, t0 + 0.12, dur, right)})
            role.colour = _contrast(c.c("muted"), c.c(dark), 4.5)
    elif k == "scrim":
        out.append({"type": "gradient", "x": _r(x - c.px(60)), "y": _r(y - c.px(10)), "w": _r(w + c.px(320)), "h": _r(h + c.px(20)),
                    "direction": 0, "stops": [[0, c.c("plate"), op], [0.75, c.c("plate"), op * 0.9], [1, c.c("plate"), 0]],
                    "animate": {"opacity": _k((t0, 0), (t0 + c.t(0.8), 1))}})
        if acc and role is not None:
            ly = _r((name.bottom() + role.top()) / 2)
            out.append({"type": "line", "x": _r(name.left()), "y": ly, "x2": _r(name.left() + name.w), "y2": ly, "stroke": c.c("accent"),
                        "stroke_width": max(1.0, c.px(1.5)), "animate": {"reveal": _k((t0 + 0.3, 0, "expo"), (t0 + c.t(1.4), 1))}})
    elif k == "outline":
        out.append({**plate, "stroke": c.c("accent"), "stroke_width": 1, **_wipe(x, y, w, h, t0, dur, right)})
        out.append({"type": "rect", "x": _r(x), "y": _r(y + h - c.px(4)), "w": _r(w), "h": c.px(4), "fill": c.c("accent2"),
                    **_wipe(x, y + h - c.px(4), w, c.px(4), t0 + 0.1, dur)})
    elif k == "paper":
        out.append({**plate, **_wipe(x, y, w, h, t0, dur, right)})
        if acc:
            out.append({"type": "rect", "x": _r(x), "y": _r(y), "w": _r(w), "h": max(2.0, c.px(4)), "fill": c.c("accent"),
                        **_wipe(x, y, w, max(2.0, c.px(4)), t0 + 0.05, dur, right)})
    elif k == "brush":
        from src.gallery.visuals.blocks import _brush
        nb = name.box(c.px(14))
        out.append({"type": "group", "x": _r(nb[0] - c.px(14)), "y": _r(nb[1]), "rotate": -0.8,
                    **_wipe(nb[0] - c.px(40), nb[1] - nb[3], nb[2] + c.px(90), nb[3] * 3, t0, c.t(0.4)),
                    "children": [{"type": "path", "d": _brush(None, 0, 0, nb[2] + c.px(30), nb[3], seed=len(name.text)),
                                  "fill": c.c("accent")}]})
        name.colour = "text" if contrast_ratio(c.c("text"), c.c("accent")) >= 3 else "bg"
        if role is not None:
            rb = role.box(c.px(8))
            out.append({"type": "rect", "x": _r(rb[0]), "y": _r(rb[1]), "w": _r(rb[2]), "h": _r(rb[3]), "fill": c.c("plate"),
                        "opacity": 0.92, **_wipe(rb[0], rb[1], rb[2], rb[3], t0 + 0.15, c.t(0.35))})
    elif k == "tab":
        if role is not None:
            rb = role.box(c.px(8))
            role.colour = "bg" if contrast_ratio(c.c("bg"), c.c("accent")) > contrast_ratio(c.c("text"), c.c("accent")) else "text"
            out.append({"type": "rect", "x": _r(rb[0]), "y": _r(rb[1]), "w": _r(rb[2]), "h": _r(rb[3]), "fill": c.c("accent"),
                        **_wipe(rb[0], rb[1], rb[2], rb[3], t0 + 0.12, dur, right)})
        nb = name.box(c.unit * 1.5)
        out.append({"type": "rect", "x": _r(x), "y": _r(nb[1]), "w": _r(w), "h": _r(nb[3]), "r": rad, "fill": c.c("plate"), "opacity": op,
                    **_wipe(x, nb[1], w, nb[3], t0, dur, right)})
    elif k == "underline":
        for ln in L.lines:
            ln.colour = "text" if ln.role == "title" else "muted"
        out.append({"type": "gradient", "x": _r(x - c.px(30)), "y": _r(y - c.px(20)), "w": _r(w + c.px(160)), "h": _r(h + c.px(40)),
                    "shape": "radial", "stops": [[0, "#000000", 0.75], [0.7, "#000000", 0.45], [1, "#000000", 0]]})
        uy = _r(name.bottom() + c.unit * 0.8)
        out.append({"type": "line", "x": _r(name.left()), "y": uy, "x2": _r(name.left() + max(name.w, role.w if role else 0)), "y2": uy,
                    "stroke": c.c("accent"), "stroke_width": c.px(3), "animate": {"reveal": _k((t0, 0, "expo"), (t0 + dur, 1))}})
    elif k == "stack":
        for i, ln in enumerate(L.lines):
            lb = ln.box(c.px(10))
            off = c.px(18) * i
            out.append({"type": "rect", "x": _r(lb[0] + off), "y": _r(lb[1]), "w": _r(lb[2]), "h": _r(lb[3]),
                        "fill": c.c("plate" if i == 0 else "accent"), "opacity": op,
                        **_wipe(lb[0] + off, lb[1], lb[2], lb[3], t0 + 0.12 * i, dur)})
            ln.x += off
            if i:
                ln.colour = "bg" if contrast_ratio(c.c("bg"), c.c("accent")) > contrast_ratio(c.c("text"), c.c("accent")) else "text"
    if k in ("solid", "ghost", "pill", "bracket", "outline", "paper"):
        seen = op * (0.75 if k == "ghost" else 1.0)
        for ln in (name, role):
            if ln is not None:
                ln.colour = plate_ink(c, c.c(ln.colour), "plate", seen, ln.weight)
    return out
