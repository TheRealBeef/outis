"""A frame the user pointed out in the media viewer (``point`` composer chip).

Numbers are the media's own pixels / seconds; nothing here is parsed from free text.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from src.constants import (MEDIA_POINT_BEATS_MAX, MEDIA_POINT_EDGE_NEAR, MEDIA_POINT_ITEMS_MAX,
                           MEDIA_POINT_NOTE_MAX, MEDIA_POINT_PARTS_MAX)

_SRC = re.compile(r"^(gallery|upload):[A-Za-z0-9._-]{1,80}$")
_IMG = re.compile(r"^[A-Za-z0-9._-]{1,120}$")
_NAME_BAD = re.compile(r"[^A-Za-z0-9 _:.,?!'()&+#/-]")


def _name(v: Any, cap: int) -> str:
    return " ".join(_NAME_BAD.sub("", str(v or "")).split())[:cap] if isinstance(v, str) else ""


def _items(raw: Any) -> list:
    out = []
    for it in raw[:MEDIA_POINT_ITEMS_MAX] if isinstance(raw, list) else []:
        if not isinstance(it, list) or len(it) != 3:
            continue
        who, pct = _name(it[0], 60), _num(it[1], 0, 100)
        parts = [p for p in (_name(x, 40) for x in (it[2] if isinstance(it[2], list) else [])[:MEDIA_POINT_PARTS_MAX]) if p]
        if who and pct is not None:
            out.append([who, int(round(pct)), parts])
    return out


def _num(v: Any, lo: float = 0.0, hi: float = 1e6) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if lo <= f <= hi else None


def _ints(v: Any, n: int, hi: float) -> Optional[list[int]]:
    if not isinstance(v, list) or len(v) != n:
        return None
    out = [_num(x, 0, hi) for x in v]
    return None if any(x is None for x in out) else [int(round(x)) for x in out]


def parse(ref_id: str) -> Optional[dict]:
    """Checked point data, or None when the chip is not one."""
    try:
        raw = json.loads(ref_id)
    except (TypeError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    size = _ints(raw.get("size"), 2, 100000)
    if not size or not all(size):
        return None
    w, h = size
    src = str(raw.get("src") or "")
    out: dict = {"src": src if _SRC.match(src) else "", "name": " ".join(str(raw.get("name") or "").split())[:120],
                 "size": size}
    t = _num(raw.get("t"), 0, 86400)
    if t is not None:
        out["t"] = round(t, 2)
    f = raw.get("f")
    if isinstance(f, int) and not isinstance(f, bool) and 0 < f < 10**7:
        out["f"] = f
    fps = _num(raw.get("fps"), 0.01, 1000)
    if fps is not None:
        out["fps"] = round(fps, 2)
    box = _ints(raw.get("box"), 4, max(w, h))
    if box:
        out["box"] = box
    arrow = _ints(raw.get("arrow"), 4, max(w, h))
    if arrow:
        out["arrow"] = arrow
    note = " ".join(str(raw.get("note") or "").split())[:MEDIA_POINT_NOTE_MAX]
    if note:
        out["note"] = note
    img = str(raw.get("img") or "")
    if _IMG.match(img):
        out["img"] = img
    items = _items(raw.get("items"))
    if items:
        out["items"] = items
    det = raw.get("det")
    if isinstance(det, list) and len(det) == 6 and _IMG.match(str(det[0] or "")):
        rect, k = _ints(det[1:5], 4, max(w, h)), _num(det[5], 1, 16)
        if rect and k is not None:
            out["det"] = {"img": str(det[0]), "rect": rect, "k": round(k, 2)}
    if raw.get("det_left"):
        out["det_left"] = True
    return out


def where(p: dict) -> str:
    """Plain position of the box (or the arrow tip) in the frame, from its numbers: thirds and near edges."""
    w, h = p["size"]
    if "box" in p:
        x, y, bw, bh = p["box"]
    elif "arrow" in p:
        x, y, bw, bh = p["arrow"][2], p["arrow"][3], 0, 0
    else:
        return ""
    cx, cy = (x + bw / 2) / w, (y + bh / 2) / h
    col = "left" if cx < 1 / 3 else "right" if cx > 2 / 3 else "centre"
    row = "upper" if cy < 1 / 3 else "lower" if cy > 2 / 3 else "middle"
    spot = "centre" if (col, row) == ("centre", "middle") else f"{row} {col} third"
    near = MEDIA_POINT_EDGE_NEAR
    edges = [side for side, gap in (("top", y / h), ("bottom", (h - y - bh) / h), ("left", x / w),
                                     ("right", (w - x - bw) / w)) if gap <= near]
    if len(edges) == 4:
        return "the whole frame"
    return spot + (f", near the {' and '.join(edges)} edge{'s' if len(edges) > 1 else ''}" if edges else "")


def _under(p: dict) -> str:
    what = "the box" if "box" in p else "the arrow tip"
    rows = []
    for i, (who, pct, parts) in enumerate(p["items"]):
        share = f"{pct}% of {what}" if i == 0 else f"{pct}%"
        rows.append(f"{who} ({', '.join(parts)}; {share})" if parts else f"{who} ({share})")
    return f"Under {what}: " + ", ".join(rows)


def _playing(owner: Any, p: dict) -> str:
    if "t" not in p or not p["src"].startswith("gallery:"):
        return ""
    from src.gallery.point_at import playing_at, report_of
    rep = report_of(owner, p["src"].split(":", 1)[1])
    if not rep:
        return ""
    beats, key = playing_at(rep, p["t"], MEDIA_POINT_BEATS_MAX)
    bits = [f"beat {b.get('i')} {b.get('who')} {b.get('do')} {b['t0']:.2f}-{b['t1']:.2f} s" for b in beats]
    if key:
        bits.append(f"camera key {key[0]} {key[1].get('what') or '-'}")
    return "Playing then: " + "; ".join(bits) if bits else ""


def _images(p: dict) -> str:
    marks = " and ".join(m for m in ("box", "arrow") if m in p)
    rows = [f"{p['img']} = the whole frame {p['size'][0]}x{p['size'][1]}" + (f" with the {marks} marked" if marks else "")]
    det = p.get("det")
    if det:
        x, y, dw, dh = det["rect"]
        area = "the box area" if "box" in p else "the area round the arrow tip"
        pad = " (padding included)" if "box" in p else ""
        rows.append(f"{det['img']} = {area} x {x}-{x + dw}, y {y}-{y + dh}{pad}, shown at {det['k']:g}x")
    elif p.get("det_left"):
        rows.append("no close-up (the message was at its picture limit)")
    return "Images: " + "; ".join(rows)


def text(ref_id: str, owner: Any = None) -> Optional[str]:
    """The one line the model reads for a ``point`` chip (None = not a point). ``owner``: reads what the
    owner's Gallery animation was playing at that time (render report)."""
    p = parse(ref_id)
    if p is None:
        return None
    w, h = p["size"]
    item = f'"{p["name"]}"' if p["name"] else "media"
    if p["src"]:
        item += f" ({p['src']})"
    if "t" in p:
        head = f"Frame pointed out by the user: {item} at {p['t']:.2f} s"
        if "f" in p:
            head += f" (frame {p['f']}" + (f", {p['fps']:g} fps)" if "fps" in p else ")")
    else:
        head = f"Image pointed out by the user: {item}"
    bits = []
    if "box" in p:
        x, y, bw, bh = p["box"]
        bits.append(f"box x {x} y {y} w {bw} h {bh} of {w}x{h}")
    if "arrow" in p:
        x1, y1, x2, y2 = p["arrow"]
        bits.append(f"arrow from {x1},{y1} to {x2},{y2} of {w}x{h}")
    if not bits:
        bits.append(f"size {w}x{h}")
    spot = where(p)
    line = f"{head}, {', '.join(bits)}" + (f" ({spot})" if spot else "") + f": {p.get('note') or '(no note)'}"
    if p.get("items"):
        line += ". " + _under(p)
    try:
        playing = _playing(owner, p)
    except Exception:
        playing = ""
    if playing:
        line += ". " + playing
    if p.get("img"):
        line += ". " + _images(p)
    if p["src"].startswith("gallery:"):
        at = f" at=[{p['t']:g}]" if "t" in p else ""
        line += f'. Look again: inspect_media path="{p["src"]}"{at}; change it: the tool that made it with replace="{p["src"]}"'
    return line + "."
