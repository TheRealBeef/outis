"""``annotate`` recipe: a picture with hotspots and callout cards, compiled to a scene.

Hotspots [{x, y (on the picture: px, "NN%" or position words), label, text, fields, code, colour, card}] get a dot on the picture and a
card beside it joined by a leader. Modes (any mix): sequence (cards appear one by one), arrow (the leader draws
in as an arrow, card -> point), expand (cards grow to show their fields and code), highlight (the point pulses
when its card arrives). Layout auto: cards in columns left / right of the picture, ordered by the point's height,
pushed apart so they never overlap (space reserved for the grown card); given: each hotspot's card {x, y}
(on the canvas, same units). Called from ``recipes.to_scene`` (``build(v, fr)``).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

from src.gallery.visuals import text as T
from src.gallery.visuals.words import snake as _snake

MODES = ("sequence", "arrow", "expand", "highlight")
DEFAULT_SIZE = (1280, 720)
_PAD = 12.0
_GAP = 14.0
_LEAD = 56.0
_DOT = 7.0
_MARGIN = 24.0
_LABEL = 15.0
_TEXT = 12.5
_ROW = 12.5
_CODE_2D = 92.0
_CODE_LINEAR_H = 70.0


def doc() -> Tuple[str, str]:
    return ("a picture with numbered points and callout cards: image* (Gallery image id or wiki path), hotspots* "
            "(1-12: {x, y (on the picture: px of the picture, \"NN%\" or position words), label*, text (one or two lines), fields ([{label, value}] or "
            "{label: value}; shown when expanded), code (text to encode, or {format, data}; drawn in the card), "
            "colour, card {x, y} (on the canvas, same units) with layout given}), mode (list or one of sequence, arrow, expand, highlight; "
            "default sequence + arrow + highlight, plus expand when cards have fields or a code), layout auto "
            "(columns beside the picture, never overlapping) | given, code_format (qr default; datamatrix, aztec, "
            "pdf417, code128, ean13, ...), step (s between cards, 1.2), expand_time (s per card growth, 0.6), hold "
            "(s at the end, 2); default size 1920x1080",
            '{"recipe": "annotate", "image": "Attachments/bike.png", "mode": ["sequence", "arrow", "expand"], '
            '"code_format": "datamatrix", "hotspots": [{"x": "30%", "y": "70%", "label": "Rear wheel", "text": '
            '"700c alloy", "fields": {"Price": "EUR 120"}, "code": "ERP-WHL-0042"}]}')


def _modes(v, raw: Any, has_detail: bool) -> List[str]:
    if raw in (None, "", []):
        return ["sequence", "arrow", "highlight"] + (["expand"] if has_detail else [])
    items = raw if isinstance(raw, list) else [raw]
    out = []
    for i, m in enumerate(items):
        key = _snake(m)
        if key == "all":
            return list(MODES)
        if key not in MODES:
            v.err(f"mode[{i}]" if isinstance(raw, list) else "mode", f"{m!r}: one of {', '.join(MODES)} (a list "
                  "mixes them)")
            continue
        if key not in out:
            out.append(key)
    return out


def _fields(v, path: str, raw: Any) -> List[Tuple[str, str]]:
    from src import constants as c
    if raw in (None, "", [], {}):
        return []
    rows: List[Tuple[str, str]] = []
    if isinstance(raw, dict):
        rows = [(str(k), str(val)) for k, val in raw.items()]
    elif isinstance(raw, list):
        for i, r in enumerate(raw):
            if isinstance(r, dict):
                low = {_snake(k): x for k, x in r.items()}
                lab, val = low.get("label", low.get("name", "")), low.get("value", low.get("text", ""))
                rows.append((str(lab or ""), str(val if val is not None else "")))
            elif isinstance(r, (list, tuple)) and len(r) == 2:
                rows.append((str(r[0]), str(r[1])))
            elif isinstance(r, (str, int, float)):
                rows.append(("", str(r)))
            else:
                v.err(f"{path}[{i}]", "{label, value}, [label, value] or a short line")
    else:
        v.err(path, "[{label, value}] or {label: value}")
    if len(rows) > c.VISUAL_ANNOTATE_MAX_FIELDS:
        v.err(path, f"{len(rows)} rows, at most {c.VISUAL_ANNOTATE_MAX_FIELDS} per card")
    return [(T.clean(a, 40), T.clean(b, 60)) for a, b in rows]


def _code(v, path: str, raw: Any, default_fmt: str):
    """codes.Symbol or None."""
    from src.gallery.visuals import codes
    from src.gallery.visuals.schema import VisualError
    if raw in (None, "", {}):
        return None
    fmt, data = default_fmt, raw
    if isinstance(raw, dict):
        low = {_snake(k): x for k, x in raw.items()}
        fmt = codes.format_name(low.get("format") or default_fmt)
        data = low.get("data", low.get("text", low.get("value")))
        if not fmt:
            v.err(f"{path}.format", f"{low.get('format')!r}: one of {', '.join(codes.NAMES)}")
            return None
    if data in (None, ""):
        v.err(path, "text to encode (or {format, data})")
        return None
    try:
        return codes.symbol(str(data), fmt)
    except VisualError as exc:
        v.err(path, str(exc))
        return None


class _Card:
    def __init__(self, i: int, hx: float, hy: float, label: str, text: str, rows, sym, colour: str, card_xy):
        self.i, self.hx, self.hy = i, hx, hy
        self.label, self.text, self.rows, self.sym, self.colour = label, text, rows, sym, colour
        self.card_xy = card_xy
        self.side = "left" if hx < 0.5 else "right"
        self.x = self.y = 0.0
        self.h0 = self.h1 = 0.0
        self.label_lines: List[str] = []
        self.text_lines: List[str] = []
        self.code_h = self.code_w = 0.0

    @property
    def detail(self) -> bool:
        return bool(self.rows or self.sym)


def _measure(card: _Card, cw: float, family: str, code_scale: float = 1.0):
    inner = cw - 2 * _PAD
    card.label_lines = T.wrap(card.label, inner, _LABEL, 600, family, max_lines=2)
    card.text_lines = T.wrap(card.text, inner, _TEXT, 400, family, max_lines=2) if card.text else []
    h = _PAD + T.block_height(len(card.label_lines), _LABEL, 1.3)
    if card.text_lines:
        h += 2 + T.block_height(len(card.text_lines), _TEXT, 1.35)
    card.h0 = h + _PAD
    extra = 0.0
    if card.rows:
        extra += 8 + T.block_height(len(card.rows), _ROW, 1.5)
    if card.sym is not None:
        if card.sym.linear:
            w = inner
            hgt = min(_CODE_LINEAR_H * code_scale, w * card.sym.height / card.sym.width)
        else:
            side = min(_CODE_2D * code_scale, inner)
            k = side / max(card.sym.width, card.sym.height)
            w, hgt = card.sym.width * k, card.sym.height * k
        card.code_w, card.code_h = w, hgt
        extra += 10 + hgt
    card.h1 = card.h0 + (extra + 4 if extra else 0.0)


def _stack(cards: List[_Card], top: float, bottom: float, reserve: str) -> bool:
    """Tops near each point's height, no overlaps, inside [top, bottom]; False when they cannot fit."""
    hs = [getattr(c_, reserve) for c_ in cards]
    if sum(hs) + _GAP * max(0, len(cards) - 1) > bottom - top + 0.5:
        return False
    for c_, h in zip(cards, hs):
        c_.y = c_.want - h / 2
    prev = top - _GAP
    for c_, h in zip(cards, hs):
        c_.y = max(c_.y, prev + _GAP)
        prev = c_.y + h
    nxt = bottom + _GAP
    for c_, h in zip(reversed(cards), reversed(hs)):
        c_.y = min(c_.y, nxt - _GAP - h)
        nxt = c_.y
    prev = top - _GAP
    for c_, h in zip(cards, hs):
        c_.y = max(c_.y, prev + _GAP)
        prev = c_.y + h
    return True


def _on_picture(v, where: str, rx: Any, ry: Any, size, what: str = "picture"):
    """A point in the shared units (px of the picture / frame, "NN%", position words) -> (share x, share y); (None,
    None) after an error naming the units."""
    from src.gallery.visuals import units as U
    if rx in (None, "") or ry in (None, ""):
        v.err(where, f"x and y on the {what}: px, \"NN%\" or position words (0, 0 = top-left); "
                     + U.POSITION_HELP)
        return None, None
    try:
        x = U.position(rx, "x", size, where=where + ".x") / size[0]
        y = U.position(ry, "y", size, where=where + ".y") / size[1]
    except U.UnitError as exc:
        v.err("", str(exc))
        return None, None
    for k, raw in (("x", rx), ("y", ry)):
        note = U.fraction_note(f"{where}.{k}", raw)
        if note and note not in v.notes:
            v.notes.append(note)
    return x, y


def build(v, fr):
    from src import constants as c
    from src.gallery.visuals import codes, recipes as R
    W, H = fr["width"], fr["height"]
    family = fr["font"] if fr["font"] in T.CSS_FAMILY else "worksans"
    els: List[Dict[str, Any]] = []
    top = R._title(fr, els)
    ref = v.get("image", "picture", "src", "ref", "image_id")
    raw_spots = v.get("hotspots", "points", "callouts", "parts", "items")
    code_fmt = codes.format_name(v.get("code_format") or "qr")
    if not code_fmt:
        v.err("code_format", f"one of {', '.join(codes.NAMES)}")
        code_fmt = "qr"
    layout = _snake(v.get("layout") or "auto")
    if layout not in ("auto", "given"):
        v.err("layout", "auto (columns beside the picture) or given (each hotspot's card {x, y})")
        layout = "auto"
    step = v.num("step", v.get("step"), 0.2, 10, c.VISUAL_ANNOTATE_STEP) or c.VISUAL_ANNOTATE_STEP
    grow = v.num("expand_time", v.get("expand_time", "grow"), 0.1, 5, c.VISUAL_ANNOTATE_EXPAND) \
        or c.VISUAL_ANNOTATE_EXPAND
    hold = v.num("hold", v.get("hold"), 0, 20, c.VISUAL_ANNOTATE_HOLD)
    hold = c.VISUAL_ANNOTATE_HOLD if hold is None else hold
    if not isinstance(ref, str) or not ref.strip():
        v.err("image", "a Gallery image id or wiki image path (e.g. Attachments/bike.png)")
    if not isinstance(raw_spots, list) or not raw_spots:
        v.err("hotspots", 'a list like [{"x": "30%", "y": "60%", "label": "Wheel"}]')
        raw_spots = []
    if len(raw_spots) > c.VISUAL_ANNOTATE_MAX_HOTSPOTS:
        v.err("hotspots", f"{len(raw_spots)} hotspots, at most {c.VISUAL_ANNOTATE_MAX_HOTSPOTS}")
        raw_spots = []
    palette = ("s1", "s2", "s3", "s4", "s5", "s7", "s6", "s8")
    pic0 = v.images.get(ref) if isinstance(ref, str) else None
    pic_size = (float(pic0.width), float(pic0.height)) if pic0 is not None and pic0.height else (1600.0, 1200.0)
    cards: List[_Card] = []
    for i, h in enumerate(raw_spots):
        p = f"hotspots[{i}]"
        if not isinstance(h, dict):
            v.err(p, "{x, y, label, ...}")
            continue
        low = {_snake(k): x for k, x in h.items()}
        hx, hy = _on_picture(v, p, low.get("x"), low.get("y"), pic_size)
        if hx is None or hy is None:
            continue
        label = v.text(low.get("label") or low.get("title") or low.get("name"), 60)
        if not label:
            v.err(p + ".label", "required (the part's name)")
        text = v.text(low.get("text") or low.get("detail") or low.get("description"), 140)
        rows = _fields(v, p + ".fields", low.get("fields", low.get("details", low.get("rows"))))
        sym = _code(v, p + ".code", low.get("code"), code_fmt)
        colour = str(low.get("colour") or low.get("color") or palette[i % len(palette)])
        card_xy = None
        if layout == "given":
            cxy = low.get("card")
            real = (W * getattr(v, "design_k", 1.0), H * getattr(v, "design_k", 1.0))
            got = _on_picture(v, p + ".card", (cxy or {}).get("x") if isinstance(cxy, dict) else None,
                              (cxy or {}).get("y") if isinstance(cxy, dict) else None, real, what="frame")
            if got[0] is not None and got[1] is not None:
                card_xy = got
        cards.append(_Card(i, hx, hy, label, text, rows, sym, colour, card_xy))
    modes = _modes(v, v.get("mode", "modes"), any(cd.detail for cd in cards))
    if v.errors or not cards:
        return els, 1.0
    seq, arrow, expand, highlight = (m in modes for m in MODES)
    expand = expand and any(cd.detail for cd in cards)

    # ── geometry ──────────────────────────────────────────────────────────────
    cw = max(190.0, min(300.0, W * 0.22))
    reserve = "h1"
    col_top = top + 4
    side_w = cw + _LEAD
    area_x0, area_x1 = _MARGIN + side_w, W - _MARGIN - side_w
    if area_x1 - area_x0 < 160:
        v.err("width", f"{W:g} px leaves no room for the picture beside two card columns; width >= "
                       f"{int(2 * (_MARGIN + side_w) + 160)}")
        return els, 1.0

    def total(lst):
        return sum(getattr(cd, reserve) for cd in lst) + _GAP * max(0, len(lst) - 1)
    sides: Dict[str, List[_Card]] = {}

    def balance(avail):
        """Cards to columns by side; the most central card moves off a full column."""
        for cd in cards:
            cd.side = "left" if cd.hx < 0.5 else "right"
        sides.clear()
        sides.update(left=[cd for cd in cards if cd.side == "left"], right=[cd for cd in cards if cd.side == "right"])
        for _ in range(len(cards)):
            full = [s_ for s_ in sides if total(sides[s_]) > avail]
            if not full:
                break
            s_, o = full[0], "right" if full[0] == "left" else "left"
            mover = min(sides[s_], key=lambda cd: abs(cd.hx - 0.5))
            if total(sides[o]) + getattr(mover, reserve) + _GAP > avail:
                break
            sides[s_].remove(mover)
            sides[o].append(mover)
            mover.side = o
        return max(total(sides["left"]), total(sides["right"]))

    code_scale = 1.0
    for cd in cards:
        _measure(cd, cw, family, code_scale)
    if layout != "given":
        need = balance(H - _MARGIN - col_top)
        if need > H - _MARGIN - col_top and getattr(v, "auto_height", False):
            H = int(min(c.VISUAL_SCENE_MAX_SIDE, c.VISUAL_SCENE_MAX_PIXELS // W, math.ceil(col_top + need + _MARGIN)))
            fr["height"] = H
        while need > H - _MARGIN - col_top and code_scale > 0.55 and any(cd.sym is not None for cd in cards):
            code_scale *= 0.85
            for cd in cards:
                _measure(cd, cw, family, code_scale)
            need = balance(H - _MARGIN - col_top)
    col_bottom = H - _MARGIN
    pic = v.images.get(ref)
    aspect = (pic.width / pic.height) if pic is not None and pic.height else 4 / 3
    aw, ah = area_x1 - area_x0, col_bottom - col_top
    iw, ih = (aw, aw / aspect) if aw / aspect <= ah else (ah * aspect, ah)
    ix, iy = area_x0 + (aw - iw) / 2, col_top + (ah - ih) / 2
    for cd in cards:
        cd.px, cd.py = ix + cd.hx * iw, iy + cd.hy * ih
        cd.want = cd.py
    if layout == "given":
        for cd in cards:
            cd.x, cd.y = cd.card_xy[0] * W, cd.card_xy[1] * H
            cd.side = "left" if cd.x + cw / 2 < cd.px else "right"
        boxes = [(cd.x, cd.y, cd.x + cw, cd.y + cd.h1) for cd in cards]
        if any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
               for k, a in enumerate(boxes) for b in boxes[k + 1:]):
            v.notes.append("Some given cards overlap; layout auto never overlaps.")
    else:
        for s_, lst in sides.items():
            lst.sort(key=lambda cd: cd.py)
            if not _stack(lst, col_top, col_bottom, reserve):
                v.err("hotspots", f"the {s_} cards do not fit in {H:g} px: fewer fields / hotspots, a shorter code, "
                                  "or a taller canvas (height)")
                return els, 1.0
            for cd in lst:
                cd.x = _MARGIN if s_ == "left" else W - _MARGIN - cw
        if code_scale < 1:
            v.notes.append(f"Codes in the cards drawn at {code_scale:.0%} to fit {H:g} px; a taller canvas keeps "
                           "them full size.")

    # ── timing ────────────────────────────────────────────────────────────────
    order = sorted(cards, key=lambda cd: (cd.side != "left", cd.y)) if seq else cards
    intro = 0.5
    t_in = {cd.i: intro + (k * step if seq else 0.0) for k, cd in enumerate(order)}
    appear_end = max(t_in.values()) + 0.7
    t_grow: Dict[int, float] = {}
    if expand:
        start = appear_end + 0.5
        for k, cd in enumerate([cd for cd in order if cd.detail]):
            t_grow[cd.i] = start + (k * (grow + 0.35) if seq else 0.0)
        end = max(t_grow.values()) + grow + 0.3
    else:
        end = appear_end + (1.0 if highlight else 0.3)
    duration = end + hold

    # ── elements ──────────────────────────────────────────────────────────────
    els.append({"type": "image", "ref": ref, "x": R._r(ix), "y": R._r(iy), "w": R._r(iw), "h": R._r(ih),
                "fit": "contain", "r": 8})
    for cd in cards:
        t0 = t_in[cd.i]
        h_now = cd.h0 if expand and cd.detail else cd.h1
        right = cd.side == "left"
        ax = cd.x + (cw if right else 0.0)
        ay = cd.y + min(cd.h0, 40.0) / 2
        dx, dy = cd.px - ax, cd.py - ay
        dist = math.hypot(dx, dy) or 1.0
        ex, ey = cd.px - dx / dist * (_DOT + 3), cd.py - dy / dist * (_DOT + 3)
        if arrow:
            els.append({"type": "arrow", "x": R._r(ax), "y": R._r(ay), "x2": R._r(ex), "y2": R._r(ey),
                        "stroke": cd.colour, "stroke_width": 2, "head": 9, "reveal": 0,
                        "animate": {"reveal": R._k([(t0 + 0.15, 0), (t0 + 0.65, 1)])}})
        else:
            els.append({"type": "line", "x": R._r(ax), "y": R._r(ay), "x2": R._r(ex), "y2": R._r(ey),
                        "stroke": cd.colour, "stroke_width": 1.5, "opacity": 0,
                        "animate": {"opacity": R._k([(t0, 0), (t0 + 0.35, 1)])}})
        if highlight:
            ring = {"type": "circle", "anchor": "centre", "x": R._r(cd.px), "y": R._r(cd.py), "r": _DOT, "fill": "none",
                    "stroke": cd.colour, "stroke_width": 3, "opacity": 0}
            keys_r, keys_o = [], []
            for pulse in range(2):
                a = t0 + 0.45 + pulse * 0.55
                keys_r += [(a, _DOT), (a + 0.5, _DOT * 3.2)]
                keys_o += [(a, 0.95), (a + 0.5, 0)]
            ring["animate"] = {"r": R._k(keys_r, "out"), "opacity": R._k(keys_o, "linear")}
            els.append(ring)
        els.append({"type": "circle", "anchor": "centre", "x": R._r(cd.px), "y": R._r(cd.py), "r": _DOT, "fill": cd.colour,
                    "stroke": "bg", "stroke_width": 2.5})
        kids: List[Dict[str, Any]] = []
        grows = expand and cd.detail
        bg = {"type": "rect", "x": 0, "y": 0, "w": R._r(cw), "h": R._r(h_now), "r": 8, "fill": "surface",
              "stroke": "border", "stroke_width": 1}
        bar = {"type": "rect", "x": 0, "y": 0, "w": 4, "h": R._r(h_now), "r": 2, "fill": cd.colour}
        if grows:
            tg = t_grow[cd.i]
            bg["animate"] = {"h": R._k([(tg, cd.h0), (tg + grow, cd.h1)])}
            bar["animate"] = {"h": R._k([(tg, cd.h0), (tg + grow, cd.h1)])}
        kids += [bg, bar]
        y = _PAD
        lh = T.line_height(_LABEL, 1.3)
        for line in cd.label_lines:
            kids.append({"type": "text", "anchor": "baseline_left", "x": _PAD, "y": R._r(y + T.ascent(_LABEL)), "text": line, "size": _LABEL,
                         "weight": 600, "colour": "text"})
            y += lh
        if cd.text_lines:
            y += 2
            lt = T.line_height(_TEXT, 1.35)
            for line in cd.text_lines:
                kids.append({"type": "text", "anchor": "baseline_left", "x": _PAD, "y": R._r(y + T.ascent(_TEXT)), "text": line, "size": _TEXT,
                             "colour": "text2"})
                y += lt
        detail: List[Dict[str, Any]] = []
        y = cd.h0 - 2
        if cd.detail:
            detail.append({"type": "line", "x": _PAD, "y": R._r(y), "x2": R._r(cw - _PAD), "y2": R._r(y),
                           "stroke": "border", "stroke_width": 1})
            y += 8
        lr = T.line_height(_ROW, 1.5)
        for lab, val in cd.rows:
            base = R._r(y + T.ascent(_ROW) + 2)
            if lab:
                detail.append({"type": "text", "anchor": "baseline_left", "x": _PAD, "y": base, "text": lab, "size": _ROW, "colour": "text2"})
            detail.append({"type": "text", "x": R._r(cw - _PAD) if lab else _PAD, "y": base, "text": val,
                           "size": _ROW, "weight": 600, "colour": "text", "anchor": "baseline_right" if lab else "baseline_left"})
            y += lr
        if cd.sym is not None:
            y += 10
            cx = _PAD if cd.sym.linear else (cw - cd.code_w) / 2
            code_els, _w, _h = codes.scene_elements(cd.sym, cx, y, cd.code_w, max_height=cd.code_h)
            detail.append({"type": "group", "children": code_els})
            y += cd.code_h
        if detail:
            grp = {"type": "group", "children": detail}
            if grows:
                tg = t_grow[cd.i]
                grp["opacity"] = 0
                grp["animate"] = {"opacity": R._k([(tg + grow * 0.5, 0), (tg + grow, 1)])}
            kids.append(grp)
        slide = -16.0 if cd.side == "left" else 16.0
        card = {"type": "group", "id": f"card-{cd.i + 1}", "x": R._r(cd.x + slide), "y": R._r(cd.y), "opacity": 0,
                "children": kids,
                "animate": {"opacity": R._k([(t0, 0), (t0 + 0.35, 1)]),
                            "x": R._k([(t0, R._r(cd.x + slide)), (t0 + 0.35, R._r(cd.x))], "out")}}
        els.append(card)
    names = ", ".join(cd.label for cd in sorted(cards, key=lambda cd: cd.i))
    v.summary = (f"Picture with {len(cards)} labelled part{'s' if len(cards) != 1 else ''} ({names})"
                 + ("; cards appear one by one" if seq else "") + ("; arrows point to each part" if arrow else "")
                 + ("; cards grow to show details" if expand else ""))
    return els, duration
