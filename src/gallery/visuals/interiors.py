"""Rooms for the cutout recipe: a room shell in the stage's own perspective, named slots, pack items snapped
into them; sets are data (``INTERIOR_SETS_DIR``/<set>.json) to mix and match.

One perspective model (cutout ``depth_factor``): something standing on ground line y is drawn at
1 + perspective x (full - 1) of its ground-line size, which is a pinhole camera with eye level ``yh`` (the effective
horizon) and the cast's scale ``px_m`` (px a metre at the ground line, from the cast's real sizes). The room is a box
in that camera: back wall ``depth`` metres behind the ground line, side walls ``width`` apart, ceiling ``height`` up;
the floor reaches the frame bottom (in front of the ground line too).

Slots (``INTERIOR_SLOTS``): wall_left / wall_centre / wall_right (back wall), side_left / side_right with _back /
_front beside each, ceiling,
floor_<back | middle | front>_<left | centre | right>. Where an item may go is its items-table row ``room``
({place floor | wall | ceiling, mount_cm, through}; no row = floor). Placed items are scenery statics in the one
ground-line order with the cast (cutout ``_ground_els``): their order key is the floor line under them, so the cast
walks in front of / behind furniture by where it stands. Nothing the call placed is ever moved: a fault is an error
(the set itself) or a note (the cast against the room), with the numbers and the fix.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import math
import os
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals.words import close as _close, snake as _snake

_HEX = "0123456789abcdef"
_SINK: contextvars.ContextVar = contextvars.ContextVar("room_plans", default=None)


@contextlib.contextmanager
def collecting():
    """Room plans made by cutout renders inside the block (builder tools: where the walls and slots are)."""
    got: List[Any] = []
    tok = _SINK.set(got)
    try:
        yield got
    finally:
        _SINK.reset(tok)


# ── data: sets, items rows, the call's room ───────────────────────────────

def set_ids() -> List[str]:
    try:
        return sorted(f[:-5] for f in os.listdir(C.INTERIOR_SETS_DIR) if f.endswith(".json"))
    except OSError:
        return []


def load_set(set_id: Any) -> Optional[Dict[str, Any]]:
    """A set file as stored (unvalidated), None when there is none."""
    sid = _snake(set_id)
    path = os.path.join(C.INTERIOR_SETS_DIR, f"{sid}.json")
    if not sid or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return {"_broken": path}
    return got if isinstance(got, dict) else {"_broken": path}


def room_row(item: Any) -> Dict[str, Any]:
    """The item's room use from its items-table row: {place, mount_cm, through, clear_cm}; no row = a floor item."""
    from src.gallery.visuals import assets as AS
    row = AS.item_row(_snake(item)).get("room")
    out = {"place": "floor", "mount_cm": None, "through": False, "clear_cm": 0}
    if isinstance(row, dict):
        out.update({k: row[k] for k in C.INTERIOR_ROW_KEYS if k in row})
    return out


def row_errors(item: Any) -> List[str]:
    """Problems with an items-table ``room`` row (asset_tool room-check; the engine refuses the item too)."""
    from src.gallery.visuals import assets as AS
    row = AS.item_row(_snake(item)).get("room")
    if row is None:
        return []
    where = f"items.json {item}.room"
    if not isinstance(row, dict):
        return [f"{where}: {{\"place\": \"wall\", \"mount_cm\": 90}} (place {' | '.join(C.INTERIOR_PLACES)})"]
    errs = [f"{where}.{k}: unknown key; keys: {', '.join(C.INTERIOR_ROW_KEYS)}" for k in row
            if k not in C.INTERIOR_ROW_KEYS]
    if row.get("place") not in C.INTERIOR_PLACES:
        errs.append(f"{where}.place: one of {', '.join(C.INTERIOR_PLACES)}" + _close(_snake(row.get("place")),
                                                                                   tuple(C.INTERIOR_PLACES)))
    m = row.get("mount_cm")
    if m is not None and (isinstance(m, bool) or not isinstance(m, (int, float)) or m < 0):
        errs.append(f"{where}.mount_cm: cm >= 0 (wall: its bottom above the floor; ceiling: its top below it)")
    c = row.get("clear_cm", 0)
    if isinstance(c, bool) or not isinstance(c, (int, float)) or c < 0:
        errs.append(f"{where}.clear_cm: cm >= 0 (free floor its working face needs in front: a counter, a cooker)")
    if not isinstance(row.get("through", False), bool):
        errs.append(f"{where}.through: true (people walk through it: a door, an arch) or false")
    return errs


def building_sets(item: Any) -> List[str]:
    """The interior sets a building item links to (items-table row ``interiors``)."""
    from src.gallery.visuals import assets as AS
    got = AS.item_row(_snake(item)).get("interiors")
    return [_snake(x) for x in got] if isinstance(got, list) else []


def buildings() -> Dict[str, List[str]]:
    """{building item: [its interior sets]} over the items table."""
    from src.gallery.visuals import assets as AS
    return {k: [_snake(x) for x in r["interiors"]] for k, r in AS.item_rows().items()
            if isinstance(r.get("interiors"), list) and r["interiors"]}


def link_errors() -> List[str]:
    """A building row naming a set that does not exist."""
    have = set(set_ids())
    return [f"items.json {b}.interiors: no set {s!r} ({C.INTERIOR_SETS_DIR}); sets: {', '.join(sorted(have)) or 'none'}"
            for b, ss in buildings().items() for s in ss if s not in have]


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _colour(errs: List[str], where: str, raw: Any, default: str) -> str:
    if raw in (None, ""):
        return default
    s = str(raw).strip().lower()
    if s in C.ASSET_COLOUR_WORDS or (len(s) == 7 and s[0] == "#" and all(c in _HEX for c in s[1:])):
        return s
    errs.append(f"{where}: a colour word ({', '.join(C.ASSET_COLOUR_WORDS)}) or #rrggbb"
                + _close(_snake(s), tuple(C.ASSET_COLOUR_WORDS)))
    return default


def _surface(errs: List[str], where: str, raw: Any, base: Dict[str, Any], kind: str) -> Dict[str, Any]:
    """walls / floor / ceiling: {material, colour} (or a material word alone) over ``base``."""
    mats = {"walls": C.INTERIOR_WALL_MATERIALS, "floor": C.INTERIOR_FLOOR_MATERIALS, "ceiling": ()}[kind]
    out = dict(base)
    if raw in (None, ""):
        return out
    if isinstance(raw, str):
        raw = {"material": raw} if mats else {"colour": raw}
    if not isinstance(raw, dict):
        errs.append(f"{where}: {{\"material\": \"{mats[0] if mats else ''}\", \"colour\": \"white\"}}" if mats
                    else f"{where}: {{\"colour\": \"white\"}}")
        return out
    low = {_snake(k): x for k, x in raw.items()}
    keys = ("material", "colour") if mats else ("colour",)
    for k in low:
        if k not in keys:
            errs.append(f"{where}.{k}: unknown key; keys: {', '.join(keys)}" + _close(k, keys))
    if mats and low.get("material") not in (None, ""):
        m = _snake(low["material"])
        if m in mats:
            out["material"] = m
        else:
            errs.append(f"{where}.material: one of {', '.join(mats)}" + _close(m, mats))
    out["colour"] = _colour(errs, f"{where}.colour", low.get("colour"), out["colour"])
    return out


def _size(errs: List[str], where: str, raw: Any, base: Dict[str, float]) -> Dict[str, float]:
    out = dict(base)
    if raw in (None, ""):
        return out
    if isinstance(raw, str):
        got = C.INTERIOR_SIZE_PRESETS.get(_snake(raw))
        if got is None:
            errs.append(f"{where}: a room kind ({', '.join(C.INTERIOR_SIZE_PRESETS)}) or {{width, height, depth}} "
                        "in metres" + _close(_snake(raw), tuple(C.INTERIOR_SIZE_PRESETS)))
            return out
        return dict(zip(("width", "height", "depth"), got))
    if not isinstance(raw, dict):
        errs.append(f"{where}: a room kind ({', '.join(C.INTERIOR_SIZE_PRESETS)}) or {{width, height, depth}} in "
                    "metres (depth: back wall behind the cast's ground line)")
        return out
    if "kind" in {_snake(k) for k in raw}:
        out = _size(errs, where, raw.get("kind"), out)
        raw = {k: x for k, x in raw.items() if _snake(k) != "kind"}
    for k, x in raw.items():
        key = _snake(k)
        if key not in C.INTERIOR_SIZE_DEFAULT:
            errs.append(f"{where}.{key}: unknown key; keys: kind, width, height, depth (metres)"
                        + _close(key, tuple(C.INTERIOR_SIZE_DEFAULT)))
            continue
        n = _num(x)
        lo, hi = C.INTERIOR_SIZE_RANGE[key]
        if n is None or not lo <= n <= hi:
            errs.append(f"{where}.{key}: metres {lo:g}-{hi:g}")
            continue
        out[key] = n
    return out


def _slot_entry(errs: List[str], where: str, raw: Any) -> Optional[Dict[str, Any]]:
    """A slot's content: an item id or {item, state, variant, facing, size_cm, mount_cm, shift_cm}; None = empty."""
    if raw in (None, "", False):
        return None
    if isinstance(raw, str):
        raw = {"item": raw}
    if not isinstance(raw, dict):
        errs.append(f"{where}: an item id or {{\"item\": \"chair\", \"state\": ..., \"size_cm\": 90}}; null = empty")
        return None
    low = {_snake(k): x for k, x in raw.items()}
    for k in low:
        if k not in C.INTERIOR_SLOT_KEYS:
            errs.append(f"{where}.{k}: unknown key; keys: {', '.join(C.INTERIOR_SLOT_KEYS)}" + _close(k, C.INTERIOR_SLOT_KEYS))
    item = _snake(low.get("item"))
    if not item:
        errs.append(f"{where}.item: the pack item that goes here (e.g. \"chair\")")
        return None
    out: Dict[str, Any] = {"item": item}
    for k in ("state", "variant"):
        if low.get(k) not in (None, "", {}):
            out[k] = low[k]
    if low.get("facing") not in (None, ""):
        f = _snake(low["facing"])
        if f not in ("left", "right"):
            errs.append(f"{where}.facing: left or right (default: as drawn; side walls face into the room)")
        else:
            out["facing"] = -1 if f == "left" else 1
    for k, lo in (("size_cm", 1.0), ("mount_cm", 0.0)):
        if low.get(k) not in (None, ""):
            n = _num(low[k])
            if n is None or n < lo or n > 3000:
                errs.append(f"{where}.{k}: cm {lo:g}-3000" + (" (its real height; default the item's own)"
                                                              if k == "size_cm" else " (see the slot's place)"))
            else:
                out[k] = n
    sh = low.get("shift_cm")
    if sh not in (None, ""):
        ok = isinstance(sh, (list, tuple)) and len(sh) == 2 and all(_num(x) is not None for x in sh)
        if not ok or any(abs(_num(x)) > 3000 for x in sh):
            errs.append(f"{where}.shift_cm: [right, nearer] in cm (back wall: [right, 0]; side walls: [0, nearer])")
        else:
            out["shift_cm"] = [float(sh[0]), float(sh[1])]
    return out


def _slots(errs: List[str], where: str, raw: Any, base: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    if raw in (None, ""):
        return out
    if not isinstance(raw, dict):
        errs.append(f"{where}: {{slot: item | {{item, ...}} | null}}; slots: {', '.join(C.INTERIOR_SLOTS)}")
        return out
    for k, x in raw.items():
        slot = _snake(k)
        if slot not in C.INTERIOR_SLOTS:
            errs.append(f"{where}.{slot}: unknown slot; slots: {', '.join(C.INTERIOR_SLOTS)}" + _close(slot, C.INTERIOR_SLOTS))
            continue
        got = _slot_entry(errs, f"{where}.{slot}", x)
        if got is None:
            out.pop(slot, None)
        else:
            out[slot] = got
    return out


def _empty() -> Dict[str, Any]:
    d = C.INTERIOR_MATERIAL_DEFAULT
    return {"id": "", "name": "room", "about": "", "size": dict(C.INTERIOR_SIZE_DEFAULT),
            "walls": {"material": d["walls"][0], "colour": d["walls"][1]},
            "floor": {"material": d["floor"][0], "colour": d["floor"][1]},
            "ceiling": {"colour": d["ceiling"][1]}, "slots": {}}


def clean_set(raw: Any, where: str = "set") -> Tuple[Dict[str, Any], List[str]]:
    """A set file -> (room, errors). Every key checked; the set's own id must match its file."""
    errs: List[str] = []
    if not isinstance(raw, dict) or raw.get("_broken"):
        return _empty(), [f"{where}: unreadable set file" + (f" {raw['_broken']}" if isinstance(raw, dict) else "")]
    low = {_snake(k): x for k, x in raw.items()}
    for k in low:
        if k not in C.INTERIOR_SET_KEYS:
            errs.append(f"{where}.{k}: unknown key; keys: {', '.join(C.INTERIOR_SET_KEYS)}" + _close(k, C.INTERIOR_SET_KEYS))
    room = _empty()
    room["id"] = _snake(low.get("id"))
    if not room["id"]:
        errs.append(f"{where}.id: the set id (its file name: kitchen = kitchen.json)")
    room["name"] = str(low.get("name") or room["id"]).strip()[:60]
    room["about"] = str(low.get("about") or "").strip()[:300]
    room["size"] = _size(errs, f"{where}.size", low.get("size"), room["size"])
    for k in ("walls", "floor", "ceiling"):
        room[k] = _surface(errs, f"{where}.{k}", low.get(k), room[k], k)
    room["slots"] = _slots(errs, f"{where}.slots", low.get("slots"), {})
    return room, errs


def clean_call(raw: Any, where: str = "scenery.room") -> Tuple[Dict[str, Any], List[str]]:
    """scenery.room: a set id, or {set, size, walls, floor, ceiling, slots}: the set (if any) with the call's parts
    over it (a slot null = emptied); no set = a room from parts (unset parts: the defaults)."""
    errs: List[str] = []
    if isinstance(raw, str):
        raw = {"set": raw}
    if not isinstance(raw, dict):
        return _empty(), [f"{where}: a set id ({', '.join(set_ids()) or 'none yet'}) or {{set, size, walls, floor, "
                          "ceiling, slots}} (about=rooms)"]
    low = {_snake(k): x for k, x in raw.items()}
    for k in low:
        if k not in C.INTERIOR_PART_KEYS:
            errs.append(f"{where}.{k}: unknown key; keys: {', '.join(C.INTERIOR_PART_KEYS)}" + _close(k, C.INTERIOR_PART_KEYS))
    room = _empty()
    sid = _snake(low.get("set"))
    if sid:
        got = load_set(sid)
        if got is None:
            hint = ""
            if sid in buildings():
                hint = f"; {sid} is a building: its rooms are {', '.join(building_sets(sid))}"
            errs.append(f"{where}.set: no set {sid!r}; sets: {', '.join(set_ids()) or 'none'}"
                        + (_close(sid, set_ids()) if not hint else hint))
        else:
            room, e2 = clean_set(got, f"room set {sid}")
            errs += e2
    room["size"] = _size(errs, f"{where}.size", low.get("size"), room["size"])
    for k in ("walls", "floor", "ceiling"):
        room[k] = _surface(errs, f"{where}.{k}", low.get(k), room[k], k)
    room["slots"] = _slots(errs, f"{where}.slots", low.get("slots"), room["slots"])
    if not sid:
        room["name"] = "room"
    return room, errs


# ── geometry ──────────────────────────────────────────────────────────────

class Box:
    """The room in the stage's camera. pt(x, h, d): screen point of x metres right of the room centre, h up from
    the floor, d behind the ground line (negative = nearer than it)."""

    def __init__(self, W: float, H: float, ground: float, perspective: float, px_m: float, size: Dict[str, float],
                 cx: Optional[float] = None):
        p = max(1e-3, perspective)
        yh0 = H * C.CUTOUT_HORIZON
        self.H, self.g, self.px_m = H, ground, px_m
        self.yh = ground - (ground - yh0) / p  # eye level (where the floor would vanish)
        f = H / (2 * math.tan(math.radians(C.CUTOUT_CAMERA_VFOV) / 2)) / p
        self.z0 = f / px_m
        self.eye = (ground - self.yh) / px_m
        self.cx = W / 2 if cx is None else cx
        self.size = size
        self.Wm, self.Hm, self.D = size["width"], size["height"], size["depth"]
        self.near = -0.85 * self.z0

    def s(self, d: float) -> float:
        return self.z0 / max(1e-6, self.z0 + d)

    def pt(self, x: float, h: float, d: float) -> Tuple[float, float]:
        s = self.s(d)
        return self.cx + x * self.px_m * s, self.yh + s * (self.eye - h) * self.px_m

    def depth_at(self, y: float) -> float:
        """Metres behind the ground line of a floor point at screen y (inf at or above eye level)."""
        s = (y - self.yh) / max(1e-6, self.g - self.yh)
        return self.z0 / s - self.z0 if s > 1e-6 else float("inf")

    def x_at(self, x: float, y: float) -> float:
        s = (y - self.yh) / max(1e-6, self.g - self.yh)
        return (x - self.cx) / max(1e-6, self.px_m * s)

    def front(self) -> float:
        """Depth of the floor at the frame bottom (the nearest floor seen)."""
        return self.depth_at(self.H)


def px_per_metre(lines: Dict[str, Any], stage: Any) -> Tuple[float, str]:
    """(px a metre at the ground line, how): the cast's real scale; else the frame's fallback."""
    if lines.get("px_cm"):
        return 100.0 * lines["px_cm"], "the cast's real sizes"
    from src.gallery.visuals import assets as AS
    scales = []
    for c in (lines.get("chars") or {}).values():
        cm = AS.real_height_cm(c.rig)
        if cm and c.rig.get("kind") not in ("object", "plant"):
            _x0, y0, _x1, y1 = AS.fit_box(c.rig)
            scales.append((y1 - y0) * c.k / getattr(c, "depth_k", 1.0) / cm)
    if scales:
        return 100.0 * max(scales), "the cast's drawn size"
    return C.INTERIOR_FALLBACK_PX_M * stage.H, "no cast with a real size: a fixed scale"


# ── the shell (walls, floor, ceiling in their materials) ──────────────────

def _rgb(c: str) -> Tuple[float, float, float]:
    c = C.ASSET_COLOUR_WORDS.get(c, c)
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v * 255))):02x}" for v in rgb)


def _mix(c: str, to: str, k: float) -> str:
    a, b = _rgb(c), _rgb(to)
    return _hex(tuple(x + (y - x) * k for x, y in zip(a, b)))


def style_room(style: str) -> Dict[str, Any]:
    """The style sheet's ``room`` block (shell look), with defaults."""
    from src.gallery.visuals import asset_styles as ST
    got = ((ST.load(style) or {}).get("room") or {})
    base = {"edge": 0.004, "edge_ink": 0.5, "tint": 0.35, "pattern": 0.28, "shade": 0.14, "bands": 0, "soft": False,
            "contact": 0.0}
    base.update({k: v for k, v in got.items() if k in base})
    return base


class _Plane:
    """A wall / floor / ceiling: (u, v) metres on the plane -> screen. kind: back (u = x, v = h), left / right
    (u = d, v = h), floor (u = x, v = d), ceiling (u = x, v = d)."""

    def __init__(self, box: Box, kind: str):
        self.b, self.kind = box, kind

    def at(self, u: float, v: float) -> Tuple[float, float]:
        b = self.b
        if self.kind == "back":
            return b.pt(u, v, b.D)
        if self.kind in ("left", "right"):
            return b.pt(-b.Wm / 2 if self.kind == "left" else b.Wm / 2, v, u)
        if self.kind == "floor":
            return b.pt(u, 0.0, v)
        return b.pt(u, b.Hm, v)

    def poly(self, pts: List[Tuple[float, float]]) -> str:
        q = [self.at(u, v) for u, v in pts]
        return "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in q) + " Z"

    def seg(self, a: Tuple[float, float], b: Tuple[float, float]) -> str:
        (x0, y0), (x1, y1) = self.at(*a), self.at(*b)
        return f"M {x0:.1f} {y0:.1f} L {x1:.1f} {y1:.1f}"


def _range(lo: float, hi: float, step: float, start: float = 0.0) -> List[float]:
    k0 = math.ceil((lo - start) / step)
    out, k = [], k0
    while start + k * step < hi - 1e-6 and len(out) < 400:
        out.append(start + k * step)
        k += 1
    return out


def _pattern(pl: _Plane, material: str, u0: float, u1: float, v0: float, v1: float) -> List[str]:
    P = C.INTERIOR_PATTERN_CM
    segs: List[str] = []
    along_depth = pl.kind in ("left", "right")
    if material == "wallpaper":
        st = P["wallpaper"] / 100.0
        for u in _range(u0, u1, st, (u0 + u1) / 2 if not along_depth else 0.0):
            segs.append(pl.seg((u, v0), (u, v1)))
    elif material in ("tiles", "floor_tiles"):
        st = P[material] / 100.0
        for u in _range(u0, u1, st, 0.0 if not along_depth else pl.b.D):
            segs.append(pl.seg((u, v0), (u, v1)))
        for v in _range(v0, v1, st, 0.0 if pl.kind != "floor" else pl.b.D):
            segs.append(pl.seg((u0, v), (u1, v)))
    elif material == "brick":
        bw, bh = (x / 100.0 for x in P["brick"])
        for i, v in enumerate(_range(v0, v1, bh, 0.0)):
            segs.append(pl.seg((u0, v), (u1, v)))
            off = (bw / 2) * (i % 2)
            top = min(v1, v + bh)
            for u in _range(u0, u1, bw, off + (0.0 if not along_depth else pl.b.D)):
                segs.append(pl.seg((u, v), (u, top)))
    elif material in ("wood", "boards"):
        st = P[material] / 100.0
        for u in _range(u0, u1, st, 0.0 if not along_depth else pl.b.D):
            segs.append(pl.seg((u, v0), (u, v1)))
        if material == "boards":
            jl = 1.2
            for j, u in enumerate(_range(u0, u1, st, 0.0)):
                for v in _range(v0, v1, jl, pl.b.D - (j % 3) * jl / 3):
                    segs.append(pl.seg((u, v), (u + st, v)))
    elif material == "stone":
        st = P["stone"] / 100.0
        for i, v in enumerate(_range(v0, v1, st, pl.b.D)):
            segs.append(pl.seg((u0, v), (u1, v)))
            u = u0 - st * (0.3 + 0.4 * ((i * 7919) % 13) / 13.0)
            k = 0
            while u < u1 and k < 200:
                if u > u0:
                    segs.append(pl.seg((u, v), (u, min(v1, v + st))))
                u += st * (0.7 + 0.6 * (((i + 3) * (k + 5) * 104729) % 17) / 17.0)
                k += 1
    elif material == "carpet":
        b = P["carpet"] / 100.0
        segs.append(pl.seg((u0 + b, v1 - b), (u1 - b, v1 - b)))
        segs.append(pl.seg((u0 + b, v1 - b), (u0 + b, v0)))
        segs.append(pl.seg((u1 - b, v1 - b), (u1 - b, v0)))
    return segs


def shell(box: Box, room: Dict[str, Any], style: str, stage: Any) -> List[Dict[str, Any]]:
    """The room shell as scene elements (one group ``room_shell``): ceiling, side walls, back wall, floor in their
    materials and the style's look (style sheet ``room``), skirting, room edges."""
    R = style_room(style)
    u = stage.H / 720.0
    walls, floor, ceil = room["walls"], room["floor"], room["ceiling"]
    wall_c = _mix(walls["colour"], "#ffffff", R["tint"])
    floor_c = _mix(floor["colour"], "#ffffff", R["tint"] * 0.6)
    ceil_c = _mix(ceil["colour"], "#ffffff", R["tint"])
    ink = _mix(wall_c, "#000000", R["edge_ink"])
    near, D, Wm, Hm = box.near, box.D, box.Wm, box.Hm
    vis = max(near, box.front() - 0.5)
    els: List[Dict[str, Any]] = []

    def fill(pl: _Plane, pts, colour: str, **kw):
        els.append({"type": "path", "d": pl.poly(pts), "fill": colour, "stroke": "none", **kw})

    def lines(segs: List[str], colour: str, width: float, opacity: float):
        if segs:
            els.append({"type": "path", "d": " ".join(segs), "fill": "none", "stroke": colour,
                        "stroke_width": round(width, 2), "opacity": round(opacity, 3), "stroke_linecap": "round"})

    back = _Plane(box, "back")
    left, right = _Plane(box, "left"), _Plane(box, "right")
    fl, ce = _Plane(box, "floor"), _Plane(box, "ceiling")
    sk = C.INTERIOR_SKIRTING_CM / 100.0
    cut = box.eye >= Hm - 0.05
    if not cut:
        fill(ce, [(-Wm / 2, D), (Wm / 2, D), (Wm / 2, near), (-Wm / 2, near)],
             _mix(ceil_c, "#000000", R["shade"] * 0.5))
    for pl, k in ((left, 1.0), (right, 0.6)):
        c = _mix(wall_c, "#000000", R["shade"] * k)
        fill(pl, [(D, 0), (D, Hm), (near, Hm), (near, 0)], c)
        edge = vis  # The wall runs on past the floor's front edge, to where it leaves the frame
        while edge - 0.1 > near and 0 < pl.at(edge, 0)[0] < stage.W:
            edge -= 0.1
        lines(_pattern(pl, walls["material"], edge, D, sk, Hm), _mix(c, "#000000", 0.35), 1.6 * u, R["pattern"])
        fill(pl, [(D, 0), (D, sk), (near, sk), (near, 0)], _mix(c, "#000000", 0.18))
    fill(back, [(-Wm / 2, 0), (Wm / 2, 0), (Wm / 2, Hm), (-Wm / 2, Hm)], wall_c)
    lines(_pattern(back, walls["material"], -Wm / 2, Wm / 2, sk, Hm), _mix(wall_c, "#000000", 0.35), 1.6 * u,
          R["pattern"])
    fill(back, [(-Wm / 2, 0), (Wm / 2, 0), (Wm / 2, sk), (-Wm / 2, sk)], _mix(wall_c, "#000000", 0.18))
    fill(fl, [(-Wm / 2, D), (Wm / 2, D), (Wm / 2, near), (-Wm / 2, near)], floor_c)
    fmat = "floor_tiles" if floor["material"] == "tiles" else floor["material"]
    lines(_pattern(fl, fmat, -Wm / 2, Wm / 2, vis, D), _mix(floor_c, "#000000", 0.4), 1.6 * u, R["pattern"])
    if floor["material"] == "carpet":
        b = C.INTERIOR_PATTERN_CM["carpet"] / 100.0
        for pts in ([(-Wm / 2, D), (Wm / 2, D), (Wm / 2, D - b), (-Wm / 2, D - b)],
                    [(-Wm / 2, D - b), (-Wm / 2 + b, D - b), (-Wm / 2 + b, near), (-Wm / 2, near)],
                    [(Wm / 2 - b, D - b), (Wm / 2, D - b), (Wm / 2, near), (Wm / 2 - b, near)]):
            fill(fl, pts, _mix(floor_c, "#000000", 0.12))
    if R["contact"]:
        cb = 0.22
        for pts in ([(-Wm / 2, D), (Wm / 2, D), (Wm / 2 - cb, D - cb), (-Wm / 2 + cb, D - cb)],
                    [(-Wm / 2, D), (-Wm / 2 + cb, D - cb), (-Wm / 2 + cb, near), (-Wm / 2, near)],
                    [(Wm / 2 - cb, D - cb), (Wm / 2, D), (Wm / 2, near), (Wm / 2 - cb, near)]):
            fill(fl, pts, "#000000", opacity=round(R["contact"], 3))
    n = int(R["bands"])
    if n > 0:
        for i in range(n):
            a, b_ = i / n, (i + 1) / n
            op = round(0.012 * (i + 1) * 6 / n, 3)
            fill(back, [(-Wm / 2 + a * Wm, 0), (-Wm / 2 + b_ * Wm, 0), (-Wm / 2 + b_ * Wm, Hm),
                        (-Wm / 2 + a * Wm, Hm)], "#000000", opacity=op)
            fill(fl, [(-Wm / 2, D - a * (D - vis)), (Wm / 2, D - a * (D - vis)), (Wm / 2, D - b_ * (D - vis)),
                      (-Wm / 2, D - b_ * (D - vis))], "#000000", opacity=round(op * 0.8, 3))
    ew = max(0.6, R["edge"] * stage.H)
    edges = [back.seg((-Wm / 2, 0), (Wm / 2, 0)), back.seg((-Wm / 2, Hm), (Wm / 2, Hm)),
             back.seg((-Wm / 2, 0), (-Wm / 2, Hm)), back.seg((Wm / 2, 0), (Wm / 2, Hm)),
             left.seg((D, 0), (near, 0)), left.seg((D, Hm), (near, Hm)),
             right.seg((D, 0), (near, 0)), right.seg((D, Hm), (near, Hm))]
    els.append({"type": "path", "d": " ".join(edges), "fill": "none", "stroke": ink, "stroke_width": round(ew, 2),
                "stroke_linecap": "round", "stroke_linejoin": "round", "opacity": 0.9 if R["soft"] else 1.0})
    return [{"type": "group", "id": "room_shell", "children": els}]


# ── placing slot items ────────────────────────────────────────────────────

def _ref_z0() -> float:
    """Camera distance (m) of the reference frame: slots sit where that frame sees them, the same in every call."""
    return 1.0 / (2 * math.tan(math.radians(C.CUTOUT_CAMERA_VFOV) / 2)) / C.INTERIOR_FALLBACK_PX_M


def seen_width(d: float) -> float:
    """Metres of room width the reference frame sees at depth ``d``."""
    return C.INTERIOR_FRAME_ASPECT / C.INTERIOR_FALLBACK_PX_M * max(0.05, 1.0 + d / _ref_z0())


def _col_x(slot: str, Wm: float, d: float) -> float:
    for i, c in enumerate(C.INTERIOR_COLUMNS):
        if slot.endswith("_" + c):
            return (i - 1) * min(Wm, seen_width(d)) * C.INTERIOR_COLUMN_SHARE
    return 0.0


def _side_d(slot: str, size: Dict[str, float]) -> float:
    """Depth of a side-wall slot: the wall seen in the reference frame in thirds; the plain slot at least at the
    middle row."""
    D = size["depth"]
    lo = min(D, _ref_z0() * (size["width"] * C.INTERIOR_FALLBACK_PX_M / C.INTERIOR_FRAME_ASPECT - 1.0))
    lo = max(lo, -C.INTERIOR_FRONT_ROW_M - 0.5)
    if slot.endswith("_back"):
        return D - (D - lo) / 6
    if slot.endswith("_front"):
        return lo + (D - lo) / 6
    return max(D * C.INTERIOR_MIDDLE_ROW, (D + lo) / 2)


def _ceiling_d(size: Dict[str, float]) -> float:
    """Depth of the ceiling slot: the middle of the floor, further back in a high room so its hook is in sight."""
    ref = C.INTERIOR_FALLBACK_PX_M
    yh = C.CUTOUT_HORIZON
    up = size["height"] - (C.INTERIOR_GROUND - yh) / ref
    d = _ref_z0() * (up * ref / yh - 1.0)
    D = size["depth"]
    return min(max(D * C.INTERIOR_MIDDLE_ROW, d), max(D * C.INTERIOR_MIDDLE_ROW, D * C.INTERIOR_CEILING_FAR))


def _dims(rig: Dict[str, Any], entry: Dict[str, Any]) -> Tuple[Optional[float], float, float]:
    """(height, width, footprint depth) in cm: size_cm h (slot size_cm wins), width / depth from size_cm or the
    drawing's shape."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as RG
    sz = (rig.get("asset") or {}).get("size_cm") or {}
    x0, y0, x1, y1 = RG.bounds(rig)
    aspect = max(1.0, x1 - x0) / max(1.0, y1 - y0)
    h0 = AS.real_height_cm(rig)
    h = entry.get("size_cm") or h0
    if h is None:
        return None, 0.0, 0.0
    k = h / h0 if h0 else 1.0
    w = (sz.get("w") * k) if sz.get("w") else h * aspect
    d = (sz.get("d") * k) if sz.get("d") else w * C.INTERIOR_ITEM_DEPTH_SHARE
    return float(h), float(w), float(d)


class Placed:
    """One slot item as placed: room coords (metres), its screen base, scale and checks."""

    def __init__(self, slot: str, entry: Dict[str, Any], rig: Dict[str, Any], place: str, through: bool):
        self.slot, self.entry, self.rig, self.place, self.through = slot, entry, rig, place, through
        self.item = entry["item"]
        self.h = self.w = self.dep = 0.0
        self.x = self.d = self.mount = 0.0
        self.base = (0.0, 0.0)
        self.order_y = 0.0
        self.k_px = 0.0
        self.scale_x = 1.0
        self.shear = 0.0
        self.facing = 1
        self.box_px = (0.0, 0.0, 0.0, 0.0)
        self.clear = 0.0

    @property
    def label(self) -> str:
        return f"{self.slot} ({self.item})"


def _place(box: Box, p: Placed) -> List[str]:
    """Room position, screen base and scale of a slot item. Errors about the item and its slot."""
    errs: List[str] = []
    slot, e = p.slot, p.entry
    want = C.INTERIOR_SLOT_PLACE[slot]
    where = f"slots.{slot}"
    if p.place != want:
        fits = [s for s, pl in C.INTERIOR_SLOT_PLACE.items() if pl == p.place]
        errs.append(f"{where}: {p.item} {C.INTERIOR_PLACES[p.place]} (items.json {p.item}.room.place {p.place}); "
                    f"{slot} takes {want} items. Put it in {', '.join(fits[:4])}{' ...' if len(fits) > 4 else ''}")
        return errs
    h, w, dep = _dims(p.rig, e)
    if h is None:
        return [f"{where}: {p.item} has no real size (asset size_cm); give size_cm (its height in cm)"]
    p.h, p.w, p.dep = h / 100.0, w / 100.0, dep / 100.0
    row_m = room_row(p.item).get("mount_cm")
    mount = e.get("mount_cm", row_m if isinstance(row_m, (int, float)) else C.INTERIOR_MOUNT_CM[want]) / 100.0
    dx, dz = [x / 100.0 for x in e.get("shift_cm", (0.0, 0.0))]
    Wm, D = box.Wm, box.D
    if slot in C.INTERIOR_WALL_SLOTS and dz:
        errs.append(f"{where}.shift_cm: a back-wall item stays on the wall: [right, 0] (mount_cm sets its height)")
    if slot in C.INTERIOR_SIDE_SLOTS and dx:
        errs.append(f"{where}.shift_cm: a side-wall item moves along its wall: [0, nearer]")
    p.mount = mount
    p.facing = e.get("facing", 1)
    if want == "floor":
        row = slot.split("_")[1]
        at = (D - p.dep / 2 if row == "back" else D * C.INTERIOR_MIDDLE_ROW if row == "middle"
              else -C.INTERIOR_FRONT_ROW_M)
        p.x, p.d = _col_x(slot, Wm, at) + dx, at - dz
        p.base = box.pt(p.x, 0.0, p.d)
        p.order_y = p.base[1]
        p.k_px = p.h * box.px_m * box.s(p.d)
    elif slot in C.INTERIOR_WALL_SLOTS:
        p.x, p.d = _col_x(slot, Wm, D) + dx, D
        p.base = box.pt(p.x, mount, D)
        p.order_y = box.pt(p.x, 0.0, D)[1]
        p.k_px = p.h * box.px_m * box.s(D)
    elif slot in C.INTERIOR_SIDE_SLOTS:
        side = _side(slot)
        p.x, p.d = side * Wm / 2, _side_d(slot, box.size) - dz
        a = box.pt(p.x, mount, p.d + p.w / 2)
        b = box.pt(p.x, mount, p.d - p.w / 2)
        p.base = ((a[0] + b[0]) / 2, box.pt(p.x, mount, p.d)[1])
        p.order_y = box.pt(p.x, 0.0, p.d)[1]
        p.k_px = p.h * box.px_m * box.s(p.d)
        drawn_w = p.w * box.px_m * box.s(p.d)
        if b[0] < a[0]:
            a, b = b, a
        p.scale_x = max(0.05, (b[0] - a[0]) / max(1e-6, drawn_w))
        p.shear = (b[1] - a[1]) / max(1e-6, drawn_w)
        if "facing" not in e:
            p.facing = -side
    else:  # ceiling: its top hangs mount below the ceiling, in the middle of the room
        p.x, p.d = dx, _ceiling_d(box.size) - dz
        p.base = box.pt(p.x, box.Hm - mount - p.h, p.d)
        p.order_y = box.pt(p.x, 0.0, p.d)[1]
        p.k_px = p.h * box.px_m * box.s(p.d)
    return errs


def _side(slot: str) -> int:
    return -1 if slot.startswith("side_left") else 1


def _wall_map(box: Box, p: Placed, rig: Dict[str, Any]):
    """Rig point -> screen point of an item lying on its side wall (seen by the room's camera)."""
    from src.gallery.visuals import rigs as RG
    _x0, y0, _x1, y1 = RG.bounds(rig)
    m, side = p.h / max(1e-6, y1 - y0), _side(p.slot)

    def at(x: float, y: float) -> Tuple[float, float]:
        return box.pt(p.x, p.mount - y * m, max(box.near, p.d - side * p.facing * x * m))
    return at


def _drawn_box(box: Box, p: Placed) -> Tuple[float, float, float, float]:
    from src.gallery.visuals import rigs as RG
    x0, y0, x1, y1 = RG.bounds(p.rig)
    if p.slot in C.INTERIOR_SIDE_SLOTS:
        at = _wall_map(box, p, p.rig)
        q = [at(x, y) for x in (x0, x1) for y in (y0, y1)]
        return min(a for a, _b in q), min(b for _a, b in q), max(a for a, _b in q), max(b for _a, b in q)
    k = p.k_px / max(1e-6, y1 - y0)
    kx = k * p.scale_x
    bx, by = p.base
    lo, hi = (x0, x1) if p.facing > 0 else (-x1, -x0)
    return bx + lo * kx, by + y0 * k, bx + hi * kx, by + y1 * k


def _checks(box: Box, placed: List[Placed]) -> List[str]:
    """Every slot item on its plane, inside the room, not over a neighbour (beyond INTERIOR_OVERLAP_CM)."""
    errs: List[str] = []
    tol = C.INTERIOR_OVERLAP_CM / 100.0
    Wm, Hm, D = box.Wm, box.Hm, box.D
    for p in placed:
        p.box_px = _drawn_box(box, p)
        x0, y0, x1, y1 = p.box_px
        hpx = max(1e-6, y1 - y0)
        off = y1 - p.base[1]
        if p.slot in C.INTERIOR_SIDE_SLOTS:
            from src.gallery.visuals import rigs as RG
            _a, r0, _b, r1 = RG.bounds(p.rig)
            hpx, off = r1 - r0, r1
        if p.place != "ceiling" and abs(off) > C.INTERIOR_PLANE_TOLERANCE * hpx:
            what = "floats" if off < 0 else "sinks"
            on = "the floor" if p.place == "floor" else f"its mount ({p.mount * 100:.0f} cm up the wall)"
            errs.append(f"slots.{p.slot}: {p.item} {what} {abs(off) / hpx * 100:.0f}% of its height "
                        f"{'above' if off < 0 else 'below'} {on} (its drawing does not reach its ground point: fix "
                        "the pack's ground, asset_tool sheet)")
        if p.place == "ceiling":
            top = box.pt(p.x, Hm - p.mount, p.d)[1]
            if abs(y0 - top) > C.INTERIOR_PLANE_TOLERANCE * hpx:
                errs.append(f"slots.{p.slot}: {p.item}'s top is {abs(y0 - top):.0f} px off the ceiling line")
        top_m = p.mount + p.h if p.place != "ceiling" else Hm - p.mount
        if top_m > Hm + 1e-6 or (p.place == "ceiling" and Hm - p.mount - p.h < 0):
            errs.append(f"slots.{p.slot}: {p.item} ({p.h * 100:.0f} cm"
                        + (f" from {p.mount * 100:.0f} cm up" if p.place == "wall" and p.mount else "")
                        + f") does not fit under the {Hm * 100:.0f} cm ceiling; a smaller size_cm or mount_cm, or "
                          "a higher room size.height")
        if p.place == "floor" or p.slot in C.INTERIOR_WALL_SLOTS or p.slot == "ceiling":
            if abs(p.x) + p.w / 2 > Wm / 2 + tol:
                errs.append(f"slots.{p.slot}: {p.item} ({p.w * 100:.0f} cm wide) reaches "
                            f"{(abs(p.x) + p.w / 2 - Wm / 2) * 100:.0f} cm past the "
                            f"{'left' if p.x < 0 else 'right'} wall; shift_cm, a smaller size_cm or a wider room")
        if p.place == "floor" and p.d + p.dep / 2 > D + tol:
            errs.append(f"slots.{p.slot}: {p.item} reaches {(p.d + p.dep / 2 - D) * 100:.0f} cm into the back wall; "
                        "shift_cm [0, nearer] or a deeper room")
        if p.slot in C.INTERIOR_SIDE_SLOTS and (p.d + p.w / 2 > D + tol):
            errs.append(f"slots.{p.slot}: {p.item} ({p.w * 100:.0f} cm) runs past the back corner; shift_cm "
                        "[0, nearer] or a deeper room")
    floor = [p for p in placed if p.place == "floor"]
    for i, a in enumerate(floor):
        for b in floor[i + 1:]:
            ox = min(a.x + a.w / 2, b.x + b.w / 2) - max(a.x - a.w / 2, b.x - b.w / 2)
            oz = min(a.d + a.dep / 2, b.d + b.dep / 2) - max(a.d - a.dep / 2, b.d - b.dep / 2)
            if ox > tol and oz > tol:
                errs.append(f"slots.{a.slot} and {b.slot}: {a.item} and {b.item} overlap {ox * 100:.0f} x "
                            f"{oz * 100:.0f} cm on the floor; shift_cm, a smaller size_cm, or empty one slot")
    for a in floor:  # a working face (counter, cooker) needs its clear floor in front, and must show
        if a.clear <= 0:
            continue
        for b in floor:
            if b is a or b.d >= a.d:
                continue
            ox = min(a.x + a.w / 2, b.x + b.w / 2) - max(a.x - a.w / 2, b.x - b.w / 2)
            gap = (a.d - a.dep / 2) - (b.d + b.dep / 2)
            if ox > tol and gap < a.clear - tol:
                errs.append(f"slots.{b.slot} and {a.slot}: {b.item} stands {max(0.0, gap) * 100:.0f} cm in front of "
                            f"{a.item}, whose working face needs {a.clear * 100:.0f} cm clear (items.json "
                            f"{a.item}.room.clear_cm); move {b.item} to another row or column, shift_cm, or empty a slot")
                continue
            ax0, ay0, ax1, ay1 = a.box_px
            bx0, by0, bx1, by1 = b.box_px
            cover = max(0.0, min(ax1, bx1) - max(ax0, bx0)) * max(0.0, min(ay1, by1) - max(ay0, by0))
            area = max(1e-6, (ax1 - ax0) * (ay1 - ay0))
            if cover / area > C.INTERIOR_HIDE_SHARE:
                errs.append(f"slots.{b.slot} and {a.slot}: {b.item} hides {cover / area * 100:.0f}% of {a.item} "
                            f"(more than {C.INTERIOR_HIDE_SHARE * 100:.0f}%); another column for one of them, "
                            "shift_cm, or a smaller size_cm")
    sides = [p for p in placed if p.slot in C.INTERIOR_SIDE_SLOTS]
    for i, a in enumerate(sides):
        for b in sides[i + 1:]:
            ox = min(a.d + a.w / 2, b.d + b.w / 2) - max(a.d - a.w / 2, b.d - b.w / 2)
            oz = min(a.mount + a.h, b.mount + b.h) - max(a.mount, b.mount)
            if _side(a.slot) == _side(b.slot) and ox > tol and oz > tol:
                errs.append(f"slots.{a.slot} and {b.slot}: {a.item} and {b.item} overlap {ox * 100:.0f} x "
                            f"{oz * 100:.0f} cm on the side wall; shift_cm [0, nearer], mount_cm, a smaller size_cm, or "
                            "empty one slot")
    walls = [p for p in placed if p.slot in C.INTERIOR_WALL_SLOTS]
    against = [p for p in floor if p.slot.startswith("floor_back_")]
    for i, a in enumerate(walls):
        for b in walls[i + 1:] + against:
            ox = min(a.x + a.w / 2, b.x + b.w / 2) - max(a.x - a.w / 2, b.x - b.w / 2)
            bot, top = (b.mount, b.mount + b.h) if b.place == "wall" else (0.0, b.h)
            oz = min(a.mount + a.h, top) - max(a.mount, bot)
            if ox > tol and oz > tol:
                errs.append(f"slots.{a.slot} and {b.slot}: {a.item} ({a.mount * 100:.0f}-"
                            f"{(a.mount + a.h) * 100:.0f} cm up) and {b.item} ({bot * 100:.0f}-{top * 100:.0f} cm) "
                            f"overlap {ox * 100:.0f} x {oz * 100:.0f} cm on the back wall; mount_cm, shift_cm, a "
                            "smaller size_cm, or empty one slot")
    return errs


def _drawn_mask(box: Box, p: Placed, W: int, H: int, k: float):
    """What an item covers, as a mask of a frame W x H (px / ``k``) with one frame of room on every side."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import rigs as RG
    x0, y0, x1, y1 = RG.bounds(p.rig)
    m = p.k_px / max(1e-6, y1 - y0)
    wall = _wall_map(box, p, p.rig) if p.slot in C.INTERIOR_SIDE_SLOTS else None
    im = Image.new("1", (3 * W, 3 * H))
    draw, T = ImageDraw.Draw(im), RG.pose_transforms(p.rig, {})
    for q in p.rig["parts"]:
        for sh in (q.get("drawing") or {}).get("shapes") or []:
            if (sh.get("opacity") or 1) < 1:
                continue
            for pts, closed in RG.shape_points(sh):
                if not closed or len(pts) < 3:
                    continue
                pts = [RG.apply(T[q["id"]], x, y) for x, y in pts]
                pts = [wall(x, y) for x, y in pts] if wall else [(p.base[0] + p.facing * x * m, p.base[1] + y * m)
                                                                 for x, y in pts]
                draw.polygon([(W + x / k, H + y / k) for x, y in pts], fill=1)
    return im


def sight_issues(box: Box, placed: List[Placed], W: float, H: float) -> List[str]:
    """What a W x H frame shows of the slot items (asset_tool room-check): items cut by the frame, items mostly behind
    nearer ones, a ceiling item in front of a wall item. Measured on the drawings, not their boxes."""
    import numpy as np
    k = 4.0
    w, h = int(W / k), int(H / k)
    masks = [(p, np.asarray(_drawn_mask(box, p, w, h, k))) for p in sorted(placed, key=lambda q: q.order_y)]
    out: List[str] = []
    for i, (p, m) in enumerate(masks):
        full = int(m.sum())
        if not full:
            continue
        seen = m[h:2 * h, w:2 * w]
        gone = 1 - int(seen.sum()) / full
        top = 0.0 if p.place == "wall" else int(m[:h, w:2 * w].sum()) / full
        if gone - top > C.INTERIOR_OUT_SHARE or top > C.INTERIOR_TOP_OUT_SHARE:
            out.append(f"slots.{p.slot}: {gone * 100:.0f}% of {p.item} is outside the 16:9 frame; shift_cm (side walls "
                       "and floor: further back, nearer the middle), another slot, or a smaller size_cm")
            continue
        over = [(q, n[h:2 * h, w:2 * w] & seen) for q, n in masks[i + 1:]]
        over = [(q, int(n.sum()) / max(1, int(seen.sum())), n) for q, n in over if n.any()]
        if not over:
            continue
        hid = int(np.logical_or.reduce([n for _q, _s, n in over]).sum()) / max(1, int(seen.sum()))
        lamp = next(((q, s) for q, s, _n in over if q.slot == "ceiling" and p.place == "wall"
                     and s > C.INTERIOR_CEILING_HIDE_SHARE), None)
        if hid > C.INTERIOR_HIDDEN_SHARE:
            who = ", ".join(f"{q.item} ({q.slot})" for q, s, _n in sorted(over, key=lambda x: -x[1])[:2])
            out.append(f"slots.{p.slot}: {hid * 100:.0f}% of {p.item} is hidden behind {who}; shift_cm, another slot, or "
                       "empty it")
        elif lamp:
            out.append(f"slots.ceiling: {lamp[0].item} hangs in front of {lamp[1] * 100:.0f}% of {p.item} ({p.slot}); "
                       "shift_cm or a smaller mount_cm for one of them")
    return out


def through_notes(placed: List[Placed], tallest_cm: float, who: str) -> List[str]:
    """A walk-through item (door) lower than the tallest of the cast (+ INTERIOR_HEADROOM_CM)."""
    out = []
    for p in placed:
        if p.through and p.h * 100 < tallest_cm + C.INTERIOR_HEADROOM_CM:
            out.append(f"slots.{p.slot}: {p.item} is {p.h * 100:.0f} cm high, lower than {who} "
                       f"({tallest_cm:.0f} cm) + {C.INTERIOR_HEADROOM_CM:g} cm headroom; a bigger size_cm")
    return out


def _cast_notes(box: Box, placed: List[Placed], lines: Dict[str, Any]) -> List[str]:
    """Where the cast stands against the room (behind the back wall, outside the side walls, inside furniture):
    notes, never moved."""
    out: List[str] = []
    seen = set()
    chars = lines.get("chars") or {}
    step = C.CUTOUT_GROUND_SAMPLE_SECONDS
    per: Dict[str, int] = {}
    for cid, x, y, _half in lines.get("track") or ():
        ch = chars.get(cid)
        if ch is None or ch.rig.get("kind") in ("object", "plant") or getattr(ch, "attach_events", None):
            continue
        per[cid] = per.get(cid, -1) + 1
        t = per[cid] * step
        d, xm = box.depth_at(y), box.x_at(x, y)
        hits = []
        if d > box.D + 0.05:
            hits.append(("back", f"{cid} stands {(d - box.D) * 100:.0f} cm behind the back wall at {t:.1f}s "
                                 f"(its ground line {y:.0f} px is above the wall's foot, "
                                 f"{box.pt(0, 0, box.D)[1]:.0f} px); a lower y / ground"))
        elif abs(xm) > box.Wm / 2 + 0.05:
            hits.append(("side", f"{cid} stands {(abs(xm) - box.Wm / 2) * 100:.0f} cm outside the "
                                 f"{'left' if xm < 0 else 'right'} wall at {t:.1f}s; another x"))
        for p in placed:
            if p.place != "floor":
                continue
            if abs(xm - p.x) < p.w / 2 - 0.05 and abs(d - p.d) < p.dep / 2 - 0.05:
                hits.append((p.slot, f"{cid} stands inside {p.label} at {t:.1f}s (its footprint "
                                     f"{p.w * 100:.0f} x {p.dep * 100:.0f} cm); stand in front of / behind it, or "
                                     "another x"))
        for key, text in hits:
            if (cid, key) not in seen and len(out) < C.INTERIOR_CAST_NOTES_MAX:
                seen.add((cid, key))
                out.append(f"room: {text}")
    return out


def walkable(box: Box, placed: List[Placed]) -> Tuple[float, float, float]:
    """(floor length seen, floor area seen, area free of floor items) in metres / m²."""
    d0 = max(box.front(), -box.z0 * 0.85)
    length = max(0.0, box.D - d0)
    area = box.Wm * length
    used = 0.0
    for p in placed:
        if p.place != "floor":
            continue
        a = max(0.0, min(p.x + p.w / 2, box.Wm / 2) - max(p.x - p.w / 2, -box.Wm / 2))
        b = max(0.0, min(p.d + p.dep / 2, box.D) - max(p.d - p.dep / 2, d0))
        used += a * b
    return length, area, max(0.0, area - used)


# ── the cutout's entry points ─────────────────────────────────────────────

def wants(low: Dict[str, Any]) -> bool:
    sc = low.get("scenery")
    return isinstance(sc, dict) and any(_snake(k) == "room" and v not in (None, "") for k, v in sc.items())


def perspective_of(v: Any, low: Dict[str, Any], given: float) -> float:
    """A room's perspective: the call's (at least INTERIOR_PERSPECTIVE_MIN, else an error), default
    INTERIOR_PERSPECTIVE_DEFAULT."""
    if low.get("perspective") in (None, ""):
        return C.INTERIOR_PERSPECTIVE_DEFAULT
    if given < C.INTERIOR_PERSPECTIVE_MIN:
        v.err("perspective", f"{given:g}: a room needs perspective {C.INTERIOR_PERSPECTIVE_MIN:g}-1 (its floor and walls "
                             f"recede, and the cast shrinks with them further back); leave it out for "
                             f"{C.INTERIOR_PERSPECTIVE_DEFAULT:g}")
    return given


class RoomPlan:
    def __init__(self, room: Dict[str, Any], box: Box, placed: List[Placed], style: str, how: str):
        self.room, self.box, self.placed, self.style, self.how = room, box, placed, style, how


def plan(v: Any, raw: Any, stage: Any, lib: Any, lines: Dict[str, Any], style: Optional[str],
         where: str = "scenery.room") -> Optional[RoomPlan]:
    """Read the call's room, place its slot items, check them; errors / notes on ``v`` (cutout _V)."""
    room, errs = clean_call(raw, where)
    for e in errs:
        v.err("", e)
    if errs:
        return None
    return plan_room(v, room, stage, lib, lines, style, where)


def plan_room(v: Any, room: Dict[str, Any], stage: Any, lib: Any, lines: Dict[str, Any], style: Optional[str],
              where: str = "scenery.room") -> Optional[RoomPlan]:
    """Place a cleaned room's slot items and check them (plan; asset_tool room-check without a cast)."""
    from src.gallery.visuals import assets as AS
    st = AS._style(style or "") or AS.default_on(getattr(lib, "off", None))
    px_m, how = px_per_metre(lines, stage)
    box = Box(stage.W, stage.H, stage.ground, stage.perspective, px_m, room["size"])
    placed: List[Placed] = []
    bad: List[str] = []
    for slot in C.INTERIOR_SLOTS:
        e = room["slots"].get(slot)
        if not e:
            continue
        rig, rerrs = lib.rig(e["item"], style)
        if rig is None:
            bad.append(f"slots.{slot}.item: " + (rerrs[0] if rerrs else f"unknown item {e['item']!r}"))
            continue
        bad += [f"slots.{slot}: {x}" for x in row_errors(e["item"])]
        if any(e.get(k) not in (None, "", {}) for k in ("state", "variant")):
            rig, a_errs, _notes = AS.prepare(rig, e, f"slots.{slot}")
            bad += a_errs[:3]
        rr = room_row(e["item"])
        p = Placed(slot, e, rig, rr["place"] if rr["place"] in C.INTERIOR_PLACES else "floor", bool(rr["through"]))
        p.clear = float(rr.get("clear_cm") or 0) / 100.0 if isinstance(rr.get("clear_cm"), (int, float)) else 0.0
        got = _place(box, p)
        bad += got
        if not got:
            placed.append(p)
    bad += _checks(box, placed)
    for e in bad:
        v.err(where, e)
    if bad:
        return None
    return RoomPlan(room, box, placed, st, how)


def scenery(v: Any, low: Dict[str, Any], stage: Any, lib: Any, lines: Dict[str, Any], style: Optional[str]
            ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """cutout ``_scenery`` for a room: (shell elements, slot items as scenery plants, background)."""
    for k in low:
        if k not in ("room", "layer"):
            v.err(f"scenery.{k}", "a room is its own backdrop: with room only layer is taken (outdoor keys: "
                                  "no room)")
    rp = plan(v, low.get("room"), stage, lib, lines, style)
    if rp is None:
        return [], [], "bg"
    stage.room = rp
    if _SINK.get() is not None:
        _SINK.get().append(rp)
    els = shell(rp.box, rp.room, rp.style, stage)
    if rp.box.eye < rp.box.Hm - 0.05:  # a ceiling item's mount drawn on the ceiling plane: where it hangs from
        ce, R = _Plane(rp.box, "ceiling"), style_room(rp.style)
        ink = _mix(_mix(rp.room["ceiling"]["colour"], "#ffffff", R["tint"]), "#000000", R["edge_ink"])
        for p in rp.placed:
            if p.place == "ceiling":
                rx = max(0.06, p.w * (0.25 if p.w < 0.8 else 0.38))  # a long lamp hangs from a long plate
                ry = min(rx, 0.1)
                ring = [(p.x + rx * math.cos(a * math.pi / 8), p.d + ry * math.sin(a * math.pi / 8)) for a in range(16)]
                els.append({"type": "path", "d": ce.poly(ring), "fill": _mix(rp.room["ceiling"]["colour"], "#000000",
                                                                            R["shade"]),
                            "stroke": ink, "stroke_width": round(max(0.6, R["edge"] * stage.H * 0.6), 2)})
    plants = []
    for p in rp.placed:
        plants.append({"rig": p.item, "x": round(p.base[0], 2), "y": round(p.base[1], 2), "layer": "back",
                       "piece": "room", "room": {"slot": p.slot, "k_px": p.k_px, "order_y": p.order_y,
                                                 "scale_x": p.scale_x, "shear": p.shear, "facing": p.facing,
                                                 "wall": (rp.box, p) if p.slot in C.INTERIOR_SIDE_SLOTS else None,
                                                 "entry": p.entry,
                                                 "floor": p.place == "floor"}})
    for n in _cast_notes(rp.box, rp.placed, lines):
        v.notes.append(n)
    acting = [c for c in (lines.get("chars") or {}).values() if c.rig.get("kind") not in ("object", "plant")]
    from src.gallery.visuals import assets as AS
    cms = [(AS.real_height_cm(c.rig) or 0.0, c.id) for c in acting]
    tall = max(cms) if cms else (0.0, "")
    if tall[0]:
        v.notes.extend(through_notes(rp.placed, tall[0], tall[1]))
    if rp.box.eye >= rp.box.Hm - 0.05:
        v.notes.append(f"room: eye level {rp.box.eye:.2f} m is at or above the {rp.box.Hm:g} m ceiling (a small "
                       "cast seen from far): drawn as a cutaway with no ceiling; a bigger cast or a higher room "
                       "size.height shows it")
    length, area, free = walkable(rp.box, rp.placed)
    r = rp.room
    v.notes.append(f"room {r['name']} ({rp.style}): {rp.box.Wm:g} x {length:.1f} m of floor seen ({area:.1f} m²), "
                   f"{free:.1f} m² free to walk; back wall at y {rp.box.pt(0, 0, rp.box.D)[1]:.0f} px "
                   f"({rp.box.D:g} m behind the ground line {stage.ground:.0f} px), eye level "
                   f"{rp.box.eye:.2f} m; walls {r['walls']['material']} {r['walls']['colour']}, floor "
                   f"{r['floor']['material']} {r['floor']['colour']}; scale from {rp.how}; slots: "
                   + (", ".join(p.label for p in rp.placed) or "none"))
    return els, plants, "bg"


def on_wall(els: List[Dict[str, Any]], x: float, y: float, aff: Tuple[float, float]) -> List[Dict[str, Any]]:
    """A front-on drawing laid on a side wall about its base (x, y): x' = a u, y' = b u + v (u, v from the base;
    a = width along the wall per drawn px, b = the wall line's slope). As nested groups (rotate, scale, rotate:
    the 2x2 SVD) since scene groups have no skew."""
    a, b = aff
    E, F, G, H = (a + 1.0) / 2, (a - 1.0) / 2, b / 2, b / 2
    Q, R = math.hypot(E, H), math.hypot(F, G)
    a1, a2 = math.atan2(G, F), math.atan2(H, E)
    th, ph = (a2 - a1) / 2, (a2 + a1) / 2
    o = [round(x, 2), round(y, 2)]
    inner = {"type": "group", "origin": o, "rotate": round(math.degrees(th), 4), "children": els}
    mid = {"type": "group", "origin": o, "scale_x": round(Q + R, 5), "scale_y": round(Q - R, 5), "children": [inner]}
    return [{"type": "group", "origin": o, "rotate": round(math.degrees(ph), 4), "children": [mid]}]


def project_wall(rig: Dict[str, Any], box: Box, p: Placed, k: float) -> Optional[Dict[str, Any]]:
    """The rig redrawn as its side wall shows it (every outline point through the room's camera), standing still at
    ``p.base`` with scale ``k``; None for a picture drawing (it can only be sheared: ``on_wall``)."""
    from src.gallery.visuals import rigs as RG
    if any((q.get("drawing") or {}).get(kind) for q in rig["parts"] for kind in ("image", "sprite")):
        return None
    at, T = _wall_map(box, p, rig), RG.pose_transforms(rig, {})

    def put(tf, x: float, y: float) -> List[float]:
        sx, sy = at(*RG.apply(tf, x, y))
        return [round((sx - p.base[0]) / k, 3), round((sy - p.base[1]) / k, 3)]
    out = {**rig, "parts": [], "_drawn_box": list(RG.bounds(rig))}
    for q in rig["parts"]:
        tf, shapes = T[q["id"]], []
        for sh in (q.get("drawing") or {}).get("shapes") or []:
            keep = {n: v for n, v in sh.items() if n in ("fill", "stroke", "stroke_width", "width", "opacity")}
            loops = [([put(tf, x, y) for x, y in pts], closed) for pts, closed in RG.shape_points(sh)]
            if sh["shape"] == "path":
                d = " ".join("M " + " L ".join(f"{x} {y}" for x, y in pts) + (" Z" if closed else "")
                             for pts, closed in loops)
                shapes.append({**keep, "shape": "path", "d": d})
            else:
                shapes += [{**keep, "shape": "poly" if closed else "line", "points": [tuple(z) for z in pts],
                            "smooth": False} for pts, closed in loops]
        out["parts"].append({**{n: v for n, v in q.items() if n not in ("swaps", "baked")}, "rest": 0.0,
                             "joint": put(tf, *q["joint"]), "drawing": {"shapes": shapes}, "swaps": {}})
    return out


def item_char(pl: Dict[str, Any], rig: Dict[str, Any], i: int, stage: Any, v: Any):
    """A placed slot item as a scenery static (cutout Char): its state / variant, real-size scale, no sway; floor
    items cast the style's ground shadow; ``ground_y`` = the floor line under it (the ground-line order key)."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import prop_motion as PM
    from src.gallery.visuals import rigs as RG
    from src.gallery.visuals.cutout import Char
    room = pl["room"]
    e = room["entry"]
    if any(e.get(k) not in (None, "", {}) for k in ("state", "variant")):
        rig, errs, _n = AS.prepare(rig, e, f"scenery.room.slots.{room['slot']}")
        for x in errs[:2]:
            v.err("", x)
    sh = PM.resolve_shadow(rig, None, None) if room["floor"] else None
    if sh is not None:
        rig = PM.apply_shadow(rig, sh)
    _x0, y0, _x1, y1 = RG.bounds(rig)
    k = room["k_px"] / max(1e-6, y1 - y0)
    flat = project_wall(rig, *room["wall"], k) if room.get("wall") else None
    pc = Char(f"room_{room['slot']}", flat or rig, k=k, x=pl["x"], y=pl["y"], facing=1 if flat else room["facing"],
              shadow=bool(room["floor"]), blink=False, rest="sway", vary=False,
              params={"amp": 0.0, "lean": 0.0}, piece="room")
    if sh is not None:
        pc.shadow_spec = sh
    pc.ground_y = room["order_y"]
    if flat:
        return pc
    pc.scale_x = room["scale_x"]
    if room["scale_x"] != 1.0 or room.get("shear"):
        pc.wall_affine = (room["scale_x"], room.get("shear", 0.0))
    return pc


# ── reference text ────────────────────────────────────────────────────────

def describe() -> str:
    """about=rooms: the room contract (dense), the sets and the buildings that link to them."""
    sets = []
    for sid in set_ids():
        r, _e = clean_set(load_set(sid), sid)
        sets.append(f"{sid} ({r['about'] or r['name']})" if r.get("about") else sid)
    bl = "; ".join(f"{b}: {', '.join(ss)}" for b, ss in sorted(buildings().items())) or "none yet"
    lo = C.INTERIOR_SIZE_RANGE
    return "\n".join([
        "Rooms (cutout scenery.room; storyboard panel scenery the same): an interior set as the backdrop.",
        "- scenery {\"room\": \"<set>\"} or {\"room\": {set, size <kind> | {kind, width, height, depth} (metres; "
        "depth = back wall behind the cast's ground line, about 1.5 m more floor shows in front of it; kinds with "
        "real sizes: " + ", ".join(C.INTERIOR_SIZE_PRESETS) + "; default " + ", ".join(
            f"{k} {v:g}" for k, v in C.INTERIOR_SIZE_DEFAULT.items()) + "), walls {material " + "|".join(C.INTERIOR_WALL_MATERIALS) + ", colour}, floor {material "
        + "|".join(C.INTERIOR_FLOOR_MATERIALS) + ", colour}, ceiling {colour}, slots {slot: item | {item, state, variant, "
        "facing, size_cm, mount_cm, shift_cm [right, nearer]} | null}}}: the set with your parts over it (a slot "
        "null = emptied; no set = a room from parts). Colours: " + "|".join(C.ASSET_COLOUR_WORDS) + " or #rrggbb. "
        "With room, other scenery keys are errors (layer is taken). Sizes " + ", ".join(
            f"{k} {a:g}-{b:g}" for k, (a, b) in lo.items()) + " m.",
        "- Slots: back wall " + ", ".join(C.INTERIOR_WALL_SLOTS) + "; side walls " + ", ".join(C.INTERIOR_SIDE_SLOTS)
        + "; ceiling; floor " + ", ".join(C.INTERIOR_FLOOR_SLOTS) + " (back = against the back wall, middle = halfway "
        "to the ground line, front = " + f"{C.INTERIOR_FRONT_ROW_M:g} m nearer than it: in front of the cast). An item's "
        "place (items row room.place): " + "; ".join(f"{k} {v}" for k, v in C.INTERIOR_PLACES.items())
        + "; no row = floor. Every item at its real size (size_cm overrides its height), in the scene's art style. "
        "Side-wall items lie on their wall in perspective, up to three along each; the ceiling item hangs in the middle "
        "of the room (shift_cm puts it over a table).",
        "- Depth: one ground-line order: the cast walks in front of / behind furniture by where it stands (lower on "
        "screen = nearer); wall and ceiling items sort by the floor under them. Perspective defaults to "
        f"{C.INTERIOR_PERSPECTIVE_DEFAULT:g} in a room (at least {C.INTERIOR_PERSPECTIVE_MIN:g}); ground default "
        f"{C.INTERIOR_GROUND * 100:g}% of the height; the room's scale = the cast's real sizes.",
        "- Checks (nothing is moved): an item in the wrong place, floating / sunk off its plane, past a wall or the "
        f"ceiling, over a slot neighbour by more than {C.INTERIOR_OVERLAP_CM:g} cm, in a working face's clear floor "
        "(items row room.clear_cm: counter, cooker, fridge) or hiding more than "
        f"{C.INTERIOR_HIDE_SHARE * 100:g}% of it = an error naming both and the fix; "
        "notes: someone behind the back wall, outside a side wall or inside furniture (when), a door lower than the "
        "tallest of the cast, and the room line (floor seen, m² free to walk, eye level, slots).",
        "- Sets: " + (", ".join(sets) or "none yet") + ". Buildings with interiors (cut from outside to inside: one "
        "clip per shot, edit_video joins them): " + bl + ".",
        "- Example: {\"recipe\": \"cutout\", \"scenery\": {\"room\": {\"set\": \"kitchen\", \"walls\": {\"colour\": "
        "\"yellow\"}, \"slots\": {\"floor_front_left\": null}}}, \"characters\": [{\"id\": \"ann\", \"rig\": "
        "\"person\", \"at\": \"left\"}], \"beats\": [{\"who\": \"ann\", \"do\": \"walk\", \"to\": \"right\"}]}.",
    ])
