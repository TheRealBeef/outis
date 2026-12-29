"""Cutout rigs: named parts on joints with pivots, hierarchy, rest pose, z-order.

Rig (``validate_rig(raw) -> (rig, errors)``; named rigs are the asset packs (``assets.pack_rig``), saved ones live
in the vault library)::

    {"name", "kind": quadruped|biped|bird|plant|object, "unit": px (leg = hip height; motion offsets and
     travel are in units), "root": part id (pivot of whole-body turns; default hips / the first part),
     "colours": {slot: "#rrggbb" | theme token}, "line": {"colour", "width"} (outline on every shape),
     "parts": [{"id", "std" (standard joint name), "parent", "joint": [x, y] (pivot, rig coords), "z",
                "lag" (s: follow-through delay of this part's channels), "swing" (0-1.5: share of the motions'
                turns this part takes; 0 holds it as drawn), "length" (bone px; default to the
                first child's joint or the drawing's far end),
                "shapes": [...] | "image": {...} | "sprite": {...},
                "swaps": {name: {"shapes" | "image" | "sprite"}}}],
     "map": {part id: standard name}}

Rig coords: facing right, y down, ground at y = 0, x = 0 under the body. Shapes (fill / stroke take colours,
``$slot`` = a rig colour): ellipse {cx, cy, rx, ry, rotate}, circle {cx, cy, r}, capsule {a: [x, y],
b: [x, y], r, r2} (tapered limb), poly {points, smooth}, line {points, width} (open stroke), path {d}.
``image`` {ref, crop [x, y, w, h] (source px), at [x, y], w, h}; ``sprite`` {ref, cols, rows | frame_w,
frame_h, frame, at, w, h}. Pure: no storage.
"""
from __future__ import annotations

import math
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals import geom
from src.gallery.visuals.words import close as _close, snake as _snake

KINDS = ("quadruped", "biped", "bird", "plant", "object",
         "fish", "snake", "vehicle")
SHAPES = ("ellipse", "circle", "capsule", "poly", "line", "path")
SIDES = ("l", "r")
STD = ("root", "hips", "spine", "chest", "neck", "head", "jaw", "mouth", "nose", "eye_l", "eye_r", "brow_l", "brow_r",
       "ear_l", "ear_r", "tail_1", "tail_2", "tail_3", "tail_4", "tail_5", "tail_6",
       "arm_upper_l", "arm_upper_r", "arm_lower_l", "arm_lower_r", "hand_l", "hand_r",
       "leg_upper_l", "leg_upper_r", "leg_lower_l", "leg_lower_r", "foot_l", "foot_r",
       "wing_l", "wing_r", "wing_tip_l", "wing_tip_r", "stem_1", "stem_2", "stem_3", "stem_4", "stem_5", "stem_6",
       "leaf", "bloom", "hair", "prop",
       "body", "lid", "door", "screen", "handle", "wheel_1", "wheel_2", "wheel_3", "wheel_4", "fin_l", "fin_r",
       "fin_top",
       "pupil_l", "pupil_r", "lid_l", "lid_r", "cheek_l", "cheek_r")
FALLBACK = {"arm_upper_l": ("arm_l",), "arm_upper_r": ("arm_r",), "leg_upper_l": ("leg_l",),
            "leg_upper_r": ("leg_r",), "tail_1": ("tail",), "chest": ("spine", "body"), "spine": ("chest", "body"),
            "hips": ("body", "pelvis"), "neck": ("head",), "stem_1": ("stem", "trunk"), "bloom": ("head",)}
_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_PART_KEYS = {"id", "std", "parent", "joint", "z", "lag", "length", "shapes", "image", "sprite", "swaps", "rest",
              "label", "swing",
              "emit",
              "steady",
              "still",
              "use", "faces", "edge"}
_RIG_KEY_MOVED = {"size": "not a rig key: size goes on the character (characters[i].size tiny|small|medium|large|huge "
                          "or a factor); unit sets the rig's motion scale",
                  "default_clips": "not a rig key: name the motion on each beat (do); gait is the motion it flees "
                                   "with; a character's rest motion is characters[i].rest"}
_RIG_KEYS = {"base", "remove", "name", "kind", "unit", "units", "root", "colours", "colors", "line", "parts", "map", "description", "label",
             "gait", "merge_outline", "render", "version",
             "asset", "states", "views", "variants",
             "limits",
             "_id", "_path", "page_id", "path", "builtin"}


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _pt(v: Any) -> Optional[Tuple[float, float]]:
    if isinstance(v, (list, tuple)) and len(v) == 2:
        a, b = _num(v[0]), _num(v[1])
        if a is not None and b is not None:
            return (a, b)
    return None


# ── shapes -> scene elements ──────────────────────────────────────────────

def _ellipse_pts(cx, cy, rx, ry, rot=0.0, n=40):
    a = math.radians(rot)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return out


def _capsule_pts(a, b, r0, r1, n=10):
    """Tapered capsule outline from a (radius r0) to b (radius r1)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1e-6
    ang = math.atan2(dy, dx)
    out = []
    for i in range(n + 1):
        t = ang + math.pi / 2 - math.pi * i / n
        out.append((b[0] + r1 * math.cos(t), b[1] + r1 * math.sin(t)))
    for i in range(n + 1):
        t = ang - math.pi / 2 - math.pi * i / n
        out.append((a[0] + r0 * math.cos(t), a[1] + r0 * math.sin(t)))
    _ = L
    return out


def _smooth(points, closed=True, steps=6):
    """Catmull-Rom through the points."""
    pts = list(points)
    n = len(pts)
    if n < 3:
        return pts
    out = []
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        p0 = pts[(i - 1) % n] if closed or i > 0 else pts[0]
        p1, p2 = pts[i], pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if closed or i + 2 < n else pts[-1]
        for s in range(steps):
            t = s / steps
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                                    + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3) for k in (0, 1)))
    if not closed:
        out.append(pts[-1])
    return out


def _signed(pts) -> float:
    return sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1] for i in range(len(pts))) / 2.0


def bridged(outer, holes) -> List[Tuple[float, float]]:
    """An outline with holes as ONE closed point list: each hole (wound against the outline) joined by a zero-width
    cut from its nearest outline point, so a plain polygon fill leaves it open."""
    pts = [tuple(p) for p in outer]
    sign = _signed(pts) >= 0
    for h in holes:
        h = [tuple(q) for q in h]
        if (_signed(h) >= 0) == sign:
            h = h[::-1]
        import numpy as np
        a, b = np.asarray(pts, dtype=float), np.asarray(h, dtype=float)
        d = ((a[:, None, :] - b[None, :, :]) ** 2).sum(axis=2)
        i, j = (int(v) for v in np.unravel_index(int(np.argmin(d)), d.shape))
        ring = h[j:] + h[:j]
        pts = pts[:i + 1] + ring + [ring[0], pts[i]] + pts[i + 1:]
    return pts


def shape_loops(sh: Dict[str, Any]) -> List[List[Tuple[float, float]]]:
    """The closed edge loops of a shape (a poly with holes: its outline and each hole on their own, for edge lines
    that must not run along the bridge cut)."""
    if sh.get("shape") == "poly" and sh.get("holes"):
        sm = sh.get("smooth")
        return [(_smooth(q) if sm else q) for q in ([tuple(p) for p in sh["points"]],
                                                     *[[tuple(p) for p in h] for h in sh["holes"]])]
    return [pts for pts, closed in shape_points(sh) if closed]


def shape_points(sh: Dict[str, Any]) -> List[Tuple[List[Tuple[float, float]], bool]]:
    """[(points, closed)] outline of one clean shape, rig coords."""
    k = sh["shape"]
    if k == "ellipse":
        return [(_ellipse_pts(sh["cx"], sh["cy"], sh["rx"], sh["ry"], sh.get("rotate", 0.0)), True)]
    if k == "circle":
        return [(_ellipse_pts(sh["cx"], sh["cy"], sh["r"], sh["r"], 0.0, 36), True)]
    if k == "capsule":
        return [(_capsule_pts(sh["a"], sh["b"], sh["r"], sh.get("r2", sh["r"])), True)]
    if k == "poly":
        pts = [tuple(p) for p in sh["points"]]
        pts = _smooth(pts) if sh.get("smooth") else pts
        if sh.get("holes"):
            pts = bridged(pts, [_smooth([tuple(q) for q in h]) if sh.get("smooth") else [tuple(q) for q in h]
                                for h in sh["holes"]])
        return [(pts, True)]
    if k == "line":
        pts = [tuple(p) for p in sh["points"]]
        return [(_smooth(pts, closed=False) if sh.get("smooth") else pts, False)]
    if k == "path":
        return [([tuple(p) for p in sub], closed) for sub, closed in geom.parse(sh["d"])]
    return []


def drawing_elements(rig: Dict[str, Any], drawing: Dict[str, Any], *, mirror: bool = False,
                     colours: Optional[Dict[str, str]] = None, image_key: Optional[Callable] = None,
                     scale: Optional[float] = None) -> List[Dict[str, Any]]:
    """Scene elements of one part drawing in rig coords (x mirrored when ``mirror``); ``scale`` = scene px per rig
    px (papercraft grain / cut edge soften on small drawings)."""
    from src.gallery.visuals import rig_render as RR
    out: List[Dict[str, Any]] = []
    shapes = drawing.get("shapes") or []
    opts = RR.options(rig)
    if scale and (opts.get("grain") or opts.get("edge")):
        opts = {**opts, "_scale": scale}
    size = RR.asset_size(rig) if shapes and (not RR.is_plain(opts) or opts["outline_weight"] is not None
                                             or opts["mode"] == "pixel") else None
    for i, sh in enumerate(shapes):
        out += RR.shape_elements(rig, sh, i, mirror=mirror, colours=colours, opts=opts, size=size)
    for kind in ("image", "sprite"):
        pic = drawing.get(kind)
        if not pic:
            continue
        ax, ay = pic["at"]
        w, h = pic["w"], pic["h"]
        x = -(ax + w) if mirror else ax
        if kind == "image":
            ref = image_key(pic, mirror) if image_key else pic["ref"]
            out.append({"type": "image", "ref": ref, "x": round(x, 2), "y": round(ay, 2), "w": w, "h": h,
                        "fit": "stretch"})
        else:
            el = {"type": "sprite", "ref": pic["ref"], "x": round(x, 2), "y": round(ay, 2), "w": w, "h": h,
                  "frame": pic.get("frame", 0), "flip_x": bool(mirror)}
            for k in ("cols", "rows", "frame_w", "frame_h"):
                if pic.get(k):
                    el[k] = pic[k]
            out.append(el)
    return out


# ── validation ────────────────────────────────────────────────────────────

class _Chk:
    def __init__(self):
        self.errors: List[str] = []

    def err(self, where: str, msg: str):
        if len(self.errors) < 16:
            self.errors.append(f"{where}: {msg}")


def rrect_d(x: float, y: float, w: float, h: float, r: float) -> str:
    """SVG path of a rounded rectangle (top-left x, y; size w, h; radius r)."""
    if w < 0:
        x, w = x + w, -w
    if h < 0:
        y, h = y + h, -h
    r = max(0.0, min(r, w / 2, h / 2))
    return (f"M{x + r:g},{y:g} H{x + w - r:g} A{r:g},{r:g} 0 0 1 {x + w:g},{y + r:g} V{y + h - r:g} "
            f"A{r:g},{r:g} 0 0 1 {x + w - r:g},{y + h:g} H{x + r:g} A{r:g},{r:g} 0 0 1 {x:g},{y + h - r:g} "
            f"V{y + r:g} A{r:g},{r:g} 0 0 1 {x + r:g},{y:g} Z")


def _clean_shape(c: _Chk, raw: Any, where: str) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        c.err(where, 'a shape like {"shape": "ellipse", "cx": 0, "cy": -40, "rx": 30, "ry": 20, "fill": "$fur"}')
        return None
    low = {_snake(k): v for k, v in raw.items()}
    kind = _snake(low.get("shape") or low.get("type") or "")
    kind = {"oval": "ellipse", "polygon": "poly", "rect": "poly", "limb": "capsule", "bone": "capsule",
            "stroke": "line", "polyline": "line"}.get(kind, kind)
    if kind not in SHAPES:
        c.err(where + ".shape", f"one of {', '.join(SHAPES)}" + _close(kind, SHAPES))
        return None
    out: Dict[str, Any] = {"shape": kind}
    if _snake(low.get("shape") or low.get("type")) == "rect":
        x, y, w, h = (_num(low.get(k)) for k in ("x", "y", "w", "h"))
        if None in (x, y, w, h):
            c.err(where, "rect needs x, y, w, h")
            return None
        low["points"] = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
        rad = _num(low.get("r"))
        if rad and rad > 0 and "path" in SHAPES:
            kind, out["shape"] = "path", "path"
            low["d"] = rrect_d(x, y, w, h, rad)
            low.pop("r", None)
    need = {"ellipse": ("cx", "cy", "rx", "ry"), "circle": ("cx", "cy", "r"), "capsule": ("r",)}.get(kind, ())
    for k in need:
        n = _num(low.get(k))
        if n is None:
            c.err(f"{where}.{k}", f"a number (required for {kind})")
            return None
        out[k] = n
    for k in ("rotate", "r2", "opacity", "stroke_width", "width"):
        if low.get(k) is not None:
            n = _num(low.get(k))
            if n is None:
                c.err(f"{where}.{k}", "a number")
            else:
                out[k] = n
    if kind == "capsule":
        a, b = _pt(low.get("a")), _pt(low.get("b"))
        if a is None or b is None:
            c.err(where, "capsule needs a: [x, y] and b: [x, y] (the two ends)")
            return None
        out["a"], out["b"] = a, b
    if kind in ("poly", "line"):
        pts = low.get("points")
        clean = [_pt(p) for p in pts] if isinstance(pts, list) else []
        if len(clean) < (3 if kind == "poly" else 2) or None in clean:
            c.err(where + ".points", f"[[x, y], ...] with at least {3 if kind == 'poly' else 2} points")
            return None
        out["points"] = clean
        out["smooth"] = bool(low.get("smooth"))
        if kind == "poly" and low.get("holes"):
            holes = low["holes"] if isinstance(low["holes"], list) else []
            got = [[_pt(q) for q in h] for h in holes if isinstance(h, list)]
            if not got or any(len(h) < 3 or None in h for h in got) or len(got) != len(holes):
                c.err(where + ".holes", "[[[x, y], ...], ...]: each hole at least 3 points inside the outline")
            else:
                out["holes"] = got[:8]
    if kind == "path":
        d = str(low.get("d") or "")
        try:
            if not geom.parse(d):
                raise geom.PathError("empty")
        except geom.PathError as exc:
            c.err(where + ".d", f"SVG path data ({exc})")
            return None
        out["d"] = d[:8000]
    for k in ("fill", "stroke"):
        v = low.get(k)
        if v is None:
            continue
        if isinstance(v, str) and (v.startswith("$") or _HEX.match(v) or re.match(r"^[a-z][a-z0-9_]{0,19}$", v)):
            out[k] = v
        else:
            c.err(f"{where}.{k}", "a colour: $slot (rig colour), #rrggbb, a theme token, or none")
    if kind != "line" and "fill" not in out:
        out["fill"] = "text"
    return out


def _clean_picture(c: _Chk, raw: Any, where: str, kind: str) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict) or not str(raw.get("ref") or raw.get("image") or "").strip():
        c.err(where, f'{kind}: {{"ref": "<Gallery id or wiki path>", "at": [x, y], "w": 40, "h": 60'
                     + (', "crop": [x, y, w, h]}' if kind == "image" else ', "cols": 4, "rows": 1, "frame": 0}'))
        return None
    out: Dict[str, Any] = {"ref": str(raw.get("ref") or raw.get("image")).strip()[:400]}
    at = _pt(raw.get("at")) or (0.0, 0.0)
    out["at"] = at
    for k in ("w", "h"):
        n = _num(raw.get(k))
        if n is None or n <= 0:
            c.err(f"{where}.{k}", "a size in rig px (> 0)")
            return None
        out[k] = n
    if kind == "image" and raw.get("crop") is not None:
        cr = raw.get("crop")
        vals = [_num(x) for x in cr] if isinstance(cr, list) and len(cr) == 4 else None
        if not vals or None in vals or vals[2] <= 0 or vals[3] <= 0:
            c.err(where + ".crop", "[x, y, w, h] in source image px")
        else:
            out["crop"] = vals
    if kind == "sprite":
        for k in ("cols", "rows", "frame_w", "frame_h", "frame"):
            if raw.get(k) is not None:
                n = _num(raw.get(k))
                if n is None or n < 0:
                    c.err(f"{where}.{k}", "a whole number")
                else:
                    out[k] = int(n)
        if not any(out.get(k) for k in ("cols", "rows", "frame_w", "frame_h")):
            c.err(where, "sprite: slice with cols + rows or frame_w + frame_h")
    return out


def _clean_drawing(c: _Chk, raw: Dict[str, Any], where: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if raw.get("shapes") is not None:
        sh = raw.get("shapes")
        if isinstance(sh, dict):
            sh = [sh]
        if not isinstance(sh, list):
            c.err(where + ".shapes", "a list of shapes")
        else:
            out["shapes"] = [s for s in (_clean_shape(c, x, f"{where}.shapes[{i}]") for i, x in enumerate(sh)) if s]
    for kind in ("image", "sprite"):
        if raw.get(kind) is not None:
            pic = _clean_picture(c, raw[kind], f"{where}.{kind}", kind)
            if pic:
                out[kind] = pic
    return out


def expand_base(raw: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[str]]:
    """``base``: start from a library asset; colours merge, parts replace by id (or add), other keys win. (rig,
    error)."""
    base = raw.get("base")
    if base in (None, ""):
        return raw, None
    from src.gallery.visuals import assets as AS
    out = AS.load(base, None)
    if out is None:
        return raw, "base: a library asset (e.g. fox or simple/fox)." + AS.unknown_note(base)
    for k, v in raw.items():
        if k == "base":
            continue
        if k in ("colours", "colors") and isinstance(v, dict):
            out["colours"] = {**out.get("colours", {}), **v}
        elif k == "parts" and isinstance(v, list):
            by_id = {p["id"]: i for i, p in enumerate(out["parts"])}
            for p in v:
                pid = _snake(p.get("id")) if isinstance(p, dict) else ""
                if pid in by_id:
                    merged = {**out["parts"][by_id[pid]], **p}
                    out["parts"][by_id[pid]] = merged
                else:
                    out["parts"].append(p)
        elif k == "remove" and isinstance(v, list):
            gone = {_snake(x) for x in v}
            out["parts"] = [p for p in out["parts"] if p["id"] not in gone]
            for key in ("views", "states"):
                sets = out.get(key)
                if isinstance(sets, dict):
                    out[key] = {n: ({pid: x for pid, x in ps.items() if _snake(pid) not in gone}
                                    if isinstance(ps, dict) else ps) for n, ps in sets.items()}
            for opts in (out.get("variants") or {}).values():
                for choice in (opts.values() if isinstance(opts, dict) else ()):
                    if isinstance(choice, dict) and isinstance(choice.get("swaps"), dict):
                        choice["swaps"] = {pid: x for pid, x in choice["swaps"].items() if _snake(pid) not in gone}
        else:
            out[k] = v
    return out, None


def validate_rig(raw: Any) -> Tuple[Dict[str, Any], List[str]]:
    """(clean rig, errors "path: fix")."""
    c = _Chk()
    if isinstance(raw, dict) and raw.get("base") not in (None, ""):
        raw, err = expand_base(raw)
        if err:
            return {}, [err]
    if not isinstance(raw, dict):
        return {}, ['rig: an object like {"name": "Blob", "kind": "object", "parts": [{"id": "body", "joint": '
                    '[0, -40], "shapes": [{"shape": "ellipse", "cx": 0, "cy": -40, "rx": 40, "ry": 40}]}]}']
    low = {_snake(k): v for k, v in raw.items()}
    for k in low:
        if k in _RIG_KEY_MOVED:  # Accepted once but never used: say where it goes
            c.err(k, _RIG_KEY_MOVED[k])
        elif k not in _RIG_KEYS:
            c.err(k, "unknown rig key; use " + ", ".join(sorted(_RIG_KEYS - {"_id", "_path", "page_id", "path",
                                                                             "builtin", "version", "colors"}))
                  + _close(k, _RIG_KEYS))
    kind = _snake(low.get("kind") or "object")
    if kind not in KINDS:
        c.err("kind", f"one of {', '.join(KINDS)}" + _close(kind, KINDS))
        kind = "object"
    rig: Dict[str, Any] = {"name": str(low.get("name") or "").strip()[:60], "kind": kind,
                           "description": str(low.get("description") or "")[:300]}
    cols = low.get("colours", low.get("colors")) or {}
    if not isinstance(cols, dict):
        c.err("colours", '{"slot": "#rrggbb"}, used in shapes as "$slot"')
        cols = {}
    rig["colours"] = {}
    for k, v in cols.items():
        if isinstance(v, str) and (_HEX.match(v) or re.match(r"^[a-z][a-z0-9_]{0,19}$", v)):
            rig["colours"][_snake(k)] = v
        else:
            c.err(f"colours.{k}", "#rrggbb or a theme token")
    line = low.get("line")
    if isinstance(line, dict):
        w = _num(line.get("width"))
        rig["line"] = {"colour": line.get("colour") or line.get("color") or "$line", "width": w if w is not None else 2.0}
    elif line not in (None, "", False):
        c.err("line", '{"colour": "$dark", "width": 3} (outline on every shape) or omit')
    parts_raw = low.get("parts")
    if not isinstance(parts_raw, list) or not parts_raw:
        c.err("parts", "a list of parts, root first: [{id, parent, joint [x, y], shapes: [...]}]")
        parts_raw = []
    parts: List[Dict[str, Any]] = []
    ids = set()
    for i, p in enumerate(parts_raw):
        where = f"parts[{i}]"
        if not isinstance(p, dict):
            c.err(where, "an object {id, parent, joint, shapes}")
            continue
        pl = {_snake(k): v for k, v in p.items()}
        for k in pl:
            if k not in _PART_KEYS:
                c.err(f"{where}.{k}", "unknown part key; use " + ", ".join(sorted(_PART_KEYS)) + _close(k, _PART_KEYS))
        pid = _snake(pl.get("id"))
        if not _ID.match(pid or ""):
            c.err(where + ".id", "lower-case name like leg_upper_l (letters, digits, _)")
            continue
        if pid in ids:
            c.err(where + ".id", f"{pid!r} used twice")
            continue
        ids.add(pid)
        joint = _pt(pl.get("joint"))
        if joint is None:
            c.err(where + ".joint", "[x, y] pivot in rig coords (y up is negative; ground y = 0)")
            joint = (0.0, 0.0)
        part: Dict[str, Any] = {"_i": i, "id": pid, "parent": _snake(pl.get("parent")) or None, "joint": joint,
                                "z": _num(pl.get("z")) if pl.get("z") is not None else float(i),
                                "lag": max(0.0, min(2.0, _num(pl.get("lag")) or 0.0))}
        std = _snake(pl.get("std")) if pl.get("std") else (pid if pid in STD else "")
        if std and std not in STD:
            c.err(where + ".std", f"a standard joint name: {', '.join(STD)}" + _close(std, STD))
            std = ""
        part["std"] = std
        if pl.get("length") is not None:
            part["length"] = _num(pl.get("length"))
        if pl.get("label"):
            part["label"] = str(pl["label"])[:40]
        if pl.get("swing") is not None:
            sw = _num(pl.get("swing"))
            if sw is None or not 0 <= sw <= 1.5:
                c.err(where + ".swing", "0-1.5: share of the motions' turns this part takes (0 = held as drawn)")
            else:
                part["swing"] = sw
        if pl.get("emit") not in (None, False, ""):
            from src.gallery.visuals import prop_motion as PM
            spec, errs = PM.emit_spec(pl["emit"], where + ".emit")
            for e in errs:
                c.err(where + ".emit", e.split(": ", 1)[-1])
            if spec:
                part["emit"] = spec
        if pl.get("steady"):
            part["steady"] = True
        if pl.get("edge") not in (None, False, ""):
            if pl["edge"] in (True, 1, 2):
                part["edge"] = int(pl["edge"])
            else:
                c.err(where + ".edge", "1 = its outline shows where it lies over another part of the body (open at its "
                      "joints), 2 = all round")
        if pl.get("still") not in (None, False, ""):
            word = "place" if pl["still"] is True else _snake(pl["still"])
            if word in C.RIG_STILL:
                part["still"] = word
            else:
                c.err(where + ".still", "; ".join(f'"{k}" ({v})' for k, v in C.RIG_STILL.items())
                      + _close(word, C.RIG_STILL))
        for key, words in (("use", C.RIG_PART_USES), ("faces", C.RIG_SEAT_FACES)):
            if pl.get(key) in (None, ""):
                continue
            word = _snake(pl[key])
            if word in words:
                part[key] = word
            else:
                c.err(f"{where}.{key}", "; ".join(f'"{k}" ({v})' for k, v in words.items()) + _close(word, words))
        rest = _num(pl.get("rest")) if not isinstance(pl.get("rest"), dict) else _num(pl["rest"].get("rotate"))
        part["rest"] = rest or 0.0
        part["drawing"] = _clean_drawing(c, pl, where)
        swaps = pl.get("swaps") or {}
        part["swaps"] = {}
        if not isinstance(swaps, dict):
            c.err(where + ".swaps", '{"closed": {"shapes": [...]}}: other drawings of this part (eyes shut, mouths)')
        else:
            for name, d in swaps.items():
                if isinstance(d, list):
                    d = {"shapes": d}
                if not isinstance(d, dict):
                    c.err(f"{where}.swaps.{name}", "a drawing {shapes | image | sprite}")
                    continue
                part["swaps"][_snake(name)] = _clean_drawing(c, d, f"{where}.swaps.{name}")
        parts.append(part)
    by_id = {p["id"]: p for p in parts}
    for p in parts:
        if p["parent"] and p["parent"] not in by_id:
            c.err(f"parts[{p['_i']}].parent", f"no part {p['parent']!r}; parts: {', '.join(list(by_id)[:20])}"
                  + _close(p["parent"], by_id))
            p["parent"] = None
    for p in parts:
        seen, q = set(), p
        while q and q["parent"]:
            if q["id"] in seen:
                c.err(f"parts.{p['id']}.parent", "parents loop back to this part")
                p["parent"] = None
                break
            seen.add(q["id"])
            q = by_id.get(q["parent"])
    for p in parts:
        p.pop("_i", None)
    rig["parts"] = _order(parts)
    mp = low.get("map") or {}
    rig["map"] = {}
    if isinstance(mp, dict):
        for k, v in mp.items():
            pid, std = _snake(k), _snake(v)
            if pid not in by_id:
                c.err(f"map.{k}", f"no part {pid!r}" + _close(pid, by_id))
            elif std not in STD:
                c.err(f"map.{k}", f"a standard joint name: {', '.join(STD)}" + _close(std, STD))
            else:
                rig["map"][pid] = std
                by_id[pid]["std"] = std
    root = _snake(low.get("root")) or None
    if root and root not in by_id:
        c.err("root", f"no part {root!r}" + _close(root, by_id))
        root = None
    rig["root"] = root or next((p["id"] for p in rig["parts"] if p["std"] == "hips"), None) or (
        rig["parts"][0]["id"] if rig["parts"] else None)
    unit = _num(low.get("unit"))
    rig["unit"] = unit if unit and unit > 0 else _auto_unit(rig)
    if low.get("gait") not in (None, ""):
        if isinstance(low["gait"], str) and _ID.match(_snake(low["gait"])):
            rig["gait"] = _snake(low["gait"])
        else:
            c.err("gait", 'a motion name like "hop" or "run" (used when it flees)')
    mo = low.get("merge_outline")
    if mo not in (None, "", []):
        if isinstance(mo, list) and all(isinstance(x, str) and x in by_id for x in mo):
            rig["merge_outline"] = list(dict.fromkeys(mo))
        else:
            c.err("merge_outline", "part ids whose fills share one outline (no seams where they overlap), "
                  'like ["hips", "chest"]')
    lims = low.get("limits")
    if lims not in (None, {}):
        rig["limits"] = {}
        for k, val in (lims.items() if isinstance(lims, dict) else ()):
            nums = [_num(x) for x in val] if isinstance(val, list) and len(val) == 2 else None
            if val is False:
                rig["limits"][_snake(k)] = False
            elif nums and None not in nums and -180 <= nums[0] <= nums[1] <= 180:
                rig["limits"][_snake(k)] = [nums[0], nums[1]]
            else:
                c.err(f"limits.{k}", "[min, max] bend in degrees (drawing faces right; + = the hand / foot swings "
                      "back), or false for no limit")
        if not isinstance(lims, dict):
            c.err("limits", '{"arm_lower": [-150, 3], "leg_lower": [-3, 150]} (joint or part id: bend range)')
    if low.get("render") not in (None, "", {}):
        from src.gallery.visuals import rig_render as RR
        opts, r_errs = RR.clean(low["render"])
        for e in r_errs:
            c.err(*e.split(": ", 1)) if ": " in e else c.err("render", e)
        if opts:
            rig["render"] = opts
    if any(low.get(k) not in (None, "", {}) for k in ("asset", "states", "views", "variants")):
        from src.gallery.visuals import assets as AS
        AS.validate_into(rig, low, c.err)
        if rig.get("asset") and AS.is_water_craft(rig):
            for p in rig["parts"]:
                if p["std"] == "leaf":  # its water line
                    p.setdefault("still", "level")
    _lengths(rig)
    if kind == "biped" and rig.get("asset") and not c.errors:
        from src.gallery.visuals import assets as AS
        rig["_plan"] = body_plan(rig, AS.plan_of(rig))
    return rig, c.errors


def _order(parts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Parents before children, list order kept otherwise."""
    done, out = set(), []
    pending = list(parts)
    while pending:
        rest = []
        for p in pending:
            if not p["parent"] or p["parent"] in done:
                out.append(p)
                done.add(p["id"])
            else:
                rest.append(p)
        if len(rest) == len(pending):
            out += rest
            break
        pending = rest
    return out


def _auto_unit(rig: Dict[str, Any]) -> float:
    hips = next((p for p in rig["parts"] if p["std"] == "hips"), None)
    if hips is not None and hips["joint"][1] < -1:
        return -hips["joint"][1]
    ys = [pt[1] for p in rig["parts"] for pts, _c in _all_points(p["drawing"]) for pt in pts]
    return max(10.0, -min(ys) / 2) if ys else 40.0


def _all_points(drawing: Dict[str, Any]):
    out = []
    for sh in drawing.get("shapes") or []:
        out += shape_points(sh)
    for kind in ("image", "sprite"):
        pic = drawing.get(kind)
        if pic:
            x, y = pic["at"]
            out.append(([(x, y), (x + pic["w"], y), (x + pic["w"], y + pic["h"]), (x, y + pic["h"])], True))
    return out


def _lengths(rig: Dict[str, Any]) -> None:
    kids: Dict[str, List[Dict[str, Any]]] = {}
    for p in rig["parts"]:
        if p["parent"]:
            kids.setdefault(p["parent"], []).append(p)
    for p in rig["parts"]:
        if p.get("length"):
            continue
        jx, jy = p["joint"]
        if kids.get(p["id"]):
            q = kids[p["id"]][0]["joint"]
            p["length"] = max(1.0, math.hypot(q[0] - jx, q[1] - jy))
        else:
            pts = [pt for pts, _c in _all_points(p["drawing"]) for pt in pts]
            p["length"] = max([math.hypot(x - jx, y - jy) for x, y in pts] or [10.0])


def skeleton(rig: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Rest skeleton: [{name, std, parent, x, y, length}] (rig coords; for IK / contacts)."""
    return [{"name": p["id"], "std": p["std"], "parent": p["parent"], "x": p["joint"][0], "y": p["joint"][1],
             "length": round(p.get("length") or 0.0, 2)} for p in rig["parts"]]


def joint_index(rig: Dict[str, Any]) -> Dict[str, List[str]]:
    """standard name (and part id) -> part ids. Several parts may share a name (grass blades)."""
    out: Dict[str, List[str]] = {}
    for p in rig["parts"]:
        for key in {p["id"], p["std"]} - {""}:
            out.setdefault(key, []).append(p["id"])
    return out


def resolve_joint(index: Dict[str, List[str]], name: str, mapping: Optional[Dict[str, str]] = None) -> List[str]:
    """Part ids a clip joint drives on this rig: mapping, exact / standard name, then FALLBACK."""
    if mapping and name in mapping:
        return index.get(mapping[name], [])
    if name in index:
        return index[name]
    for alt in FALLBACK.get(name, ()):
        if alt in index:
            return index[alt]
    return []


def describe_rig(rig: Dict[str, Any]) -> str:
    joints = [p["std"] or p["id"] for p in rig["parts"]]
    swaps = sorted({f"{p['id']}:{s}" for p in rig["parts"] for s in p["swaps"]})
    return (f"{rig['name'] or 'rig'} ({rig['kind']}, unit {rig['unit']:g} px, {len(rig['parts'])} parts): joints "
            + ", ".join(dict.fromkeys(joints)) + (f"; swaps {', '.join(swaps)}" if swaps else "")
            + (f"; colours {', '.join(rig['colours'])}" if rig.get("colours") else ""))


# ── forward kinematics ────────────────────────────────────────────────────

def _rot(a: float, x: float, y: float) -> Tuple[float, float]:
    r = math.radians(a)
    c, s = math.cos(r), math.sin(r)
    return x * c - y * s, x * s + y * c


def compose(A, B):
    """A after B."""
    sa, aa, ax, ay = A
    sb, ab, bx, by = B
    rx, ry = _rot(aa, bx, by)
    return (sa * sb, aa + ab, sa * rx + ax, sa * ry + ay)


def apply(T, x: float, y: float) -> Tuple[float, float]:
    s, a, tx, ty = T
    rx, ry = _rot(a, x, y)
    return s * rx + tx, s * ry + ty


def about(px: float, py: float, s: float, a: float, dx: float = 0.0, dy: float = 0.0):
    """Turn ``a`` and scale ``s`` about (px, py), then move (dx, dy)."""
    rx, ry = _rot(a, px, py)
    return (s, a, px - s * rx + dx, py - s * ry + dy)


IDENT = (1.0, 0.0, 0.0, 0.0)


# ── joint limits ──  elbows / knees never bend the wrong way (C.RIG_JOINT_LIMITS)

def _limit_key(std: str) -> str:
    return std[:-2] if std[-2:] in ("_l", "_r") else std


def drawn_bend(rig: Dict[str, Any], pid: str, by_id: Optional[Dict[str, Any]] = None) -> Optional[float]:
    """Signed turn (degrees, clockwise +) of a part's bone from its parent's bone in the drawing (rest rotations
    not counted); None when either bone has no length. Bone = joint to the child's joint (hand / foot first),
    else to the drawing's farthest point."""
    by_id = by_id or {p["id"]: p for p in rig["parts"]}
    p = by_id.get(pid)
    up = by_id.get(p["parent"]) if p and p["parent"] else None
    if not up:
        return None
    kids = [q for q in rig["parts"] if q["parent"] == pid]
    kids.sort(key=lambda q: not re.match(r"^(hand|foot)_", q["std"] or q["id"]))
    jx, jy = p["joint"]
    if kids:
        tx, ty = kids[0]["joint"]
    else:
        pts = [q for pts, _c in _all_points(p["drawing"]) for q in pts]
        if not pts:
            return None
        tx, ty = max(pts, key=lambda q: math.hypot(q[0] - jx, q[1] - jy))
    ax, ay = jx - up["joint"][0], jy - up["joint"][1]
    bx, by = tx - jx, ty - jy
    if math.hypot(ax, ay) < 1e-6 or math.hypot(bx, by) < 1e-6:
        return None
    return math.degrees(math.atan2(ax * by - ay * bx, ax * bx + ay * by))


def joint_limits(rig: Dict[str, Any], by_id: Optional[Dict[str, Any]] = None
                 ) -> Dict[str, Tuple[float, float, int]]:
    """Part id -> (min, max rotate, natural side +1 / -1) for the limited joints: C.RIG_JOINT_LIMITS by kind and
    standard name, the rig's own ``limits`` {joint: [min, max] bend | false} over it. The drawn rest bend
    always stays allowed."""
    key = (rig.get("kind"), rig.get("_plan"), repr(rig.get("limits")))
    got = rig.get("_joint_limits")
    if got is not None and got[0] is rig.get("parts") and got[1] == key:
        return got[2]
    out = _joint_limits(rig, by_id)
    rig["_joint_limits"] = (rig.get("parts"), key, out)
    return out


def _joint_limits(rig: Dict[str, Any], by_id: Optional[Dict[str, Any]] = None
                  ) -> Dict[str, Tuple[float, float, int]]:
    table = C.RIG_JOINT_LIMITS.get(rig.get("kind"), {})
    if rig.get("kind") in ("quadruped", "biped", "bird"):
        plan = rig.get("_plan")
        if not isinstance(plan, str):
            from src.gallery.visuals import assets as AS
            plan = AS.plan_of(rig)
        if plan in C.RIG_JOINT_LIMITS_BY_PLAN:
            table = {**table, **C.RIG_JOINT_LIMITS_BY_PLAN[plan]}
    own = rig.get("limits") or {}
    if not table and not own:
        return {}
    by_id = by_id or {p["id"]: p for p in rig["parts"]}
    out: Dict[str, Tuple[float, float, int]] = {}
    for p in rig["parts"]:
        std = p["std"] or ""
        keys = [k for k in (p["id"], std, _limit_key(std), _limit_key(p["id"])) if k]
        mine = next((own[k] for k in keys if k in own), None)
        row = table.get(_limit_key(std)) if std else None
        if mine is False or (mine is None and row is None):
            continue
        drawn = drawn_bend(rig, p["id"], by_id)
        if drawn is None:
            continue
        if mine is not None:
            lo, hi = float(mine[0]), float(mine[1])
            side = 1 if lo + hi >= 0 else -1
        else:
            side, most, over = row
            if not side:
                side = (1 if drawn > 0 else -1) if abs(drawn) >= C.RIG_JOINT_DRAWN_MIN_DEG else 1
            lo, hi = (-over, most) if side > 0 else (-most, over)
        base = drawn + p["rest"]
        lo, hi = min(lo, base), max(hi, base)
        out[p["id"]] = (lo - base, hi - base, side)
    return out


def natural_bend(rig: Dict[str, Any], pid: str) -> int:
    """+1 / -1: the side a limited joint bends to in the rig's drawing (clockwise = +); 0 = not limited."""
    row = joint_limits(rig).get(pid)
    return row[2] if row else 0


def limit_pose(rig: Dict[str, Any], pose: Dict[str, Dict[str, Any]],
               limits: Optional[Dict[str, Tuple[float, float, int]]] = None) -> bool:
    """Clamp the limited joints' rotate in ``pose`` (in place) to the limit on the side they were turned to; True
    when one changed. A solved direction goes through ``near_limits`` first."""
    limits = joint_limits(rig) if limits is None else limits
    changed = False
    for pid, (lo, hi, _s) in limits.items():
        ch = pose.get(pid)
        if not ch or "rotate" not in ch:
            continue
        v = max(lo, min(hi, ch["rotate"]))
        if abs(v - ch["rotate"]) > 1e-9:
            ch["rotate"] = v
            changed = True
    return changed


def near_limits(rig: Dict[str, Any], pid: str, turn: float) -> float:
    """A solved direction (whole turns mean nothing) as the turn nearest the middle of the joint's range, or within
    180 of 0 where it has none."""
    row = joint_limits(rig).get(pid)
    mid = (row[0] + row[1]) / 2 if row else 0.0
    return ((turn - mid + 180.0) % 360.0) - 180.0 + mid


def pose_transforms(rig: Dict[str, Any], pose: Dict[str, Dict[str, float]], unit_px: float = 1.0
                    ) -> Dict[str, Tuple[float, float, float, float]]:
    """Part id -> rig-space transform for ``pose`` {part id: {rotate, x, y, scale}} (x / y in rig units).
    ``root`` key: whole-body {x, y, rotate} about the rig's root joint. A ``still`` part and what hangs on it leave
    the whole-body move out ("level": but for x)."""
    by_id = {p["id"]: p for p in rig["parts"]}
    unit = rig["unit"]
    root = pose.get("__root__") or {}
    base = IDENT
    still = None
    if root:
        rp = by_id.get(rig["root"])
        px, py = rp["joint"] if rp else (0.0, 0.0)
        base = about(px, py, 1.0, root.get("rotate", 0.0), root.get("x", 0.0) * unit, root.get("y", 0.0) * unit)
        spin, pulse = root.get("spin", 0.0), root.get("pulse", 0.0)
        if spin or pulse:
            cx, cy = drawing_centre(rig)
            if spin and any(p.get("steady") for p in rig["parts"]):
                still = compose(base, about(cx, cy, max(0.05, 1.0 + pulse), 0.0, 0.0, 0.0))
            base = compose(base, about(cx, cy, max(0.05, 1.0 + pulse), spin, 0.0, 0.0))
    out: Dict[str, Tuple[float, float, float, float]] = {}
    calm: Dict[str, Tuple[float, float, float, float]] = {}
    lim = joint_limits(rig, by_id)
    fixed: Dict[str, Tuple[float, float, float, float]] = {}
    for p in rig["parts"]:
        ch = pose.get(p["id"]) or {}
        if p["id"] in lim and "rotate" in ch:
            ch = {**ch}
            limit_pose(rig, {p["id"]: ch}, lim)
        jx, jy = p["joint"]
        local = about(jx, jy, ch.get("scale", 1.0), p["rest"] + ch.get("rotate", 0.0),
                      ch.get("x", 0.0) * unit, ch.get("y", 0.0) * unit)
        parent = out.get(p["parent"]) if p["parent"] else base
        out[p["id"]] = compose(parent if parent is not None else base, local)
        if root and p["parent"] in fixed and _over_rail(p):  # what moves over it
            out[p["id"]] = compose(compose(base, _rootless(by_id, p["parent"], pose, unit)), local)
        elif root and (p.get("still") in ("place", "level") or p["parent"] in fixed):
            if p["parent"] in fixed:
                above = fixed[p["parent"]]
            else:
                slide = about(0.0, 0.0, 1.0, 0.0, root.get("x", 0.0) * unit if p["still"] == "level" else 0.0, 0.0)
                above = compose(slide, _rootless(by_id, p["parent"], pose, unit))
            out[p["id"]] = fixed[p["id"]] = compose(above, local)
        if still is not None:
            cp = calm.get(p["parent"]) if p["parent"] else still
            calm[p["id"]] = compose(cp if cp is not None else still, local)
            if p.get("steady"):
                out[p["id"]] = calm[p["id"]]
    _ = unit_px
    return out


def _over_rail(p: Dict[str, Any]) -> bool:
    return p.get("still") == "car" or (p.get("std") == "body" and not p.get("still"))


def _rootless(by_id: Dict[str, Any], pid: Optional[str], pose: Dict[str, Any], unit: float
              ) -> Tuple[float, float, float, float]:
    """The transform of part ``pid`` without the whole-body move."""
    T = IDENT
    while pid and pid in by_id:
        p, ch = by_id[pid], pose.get(pid) or {}
        T = compose(about(*p["joint"], ch.get("scale", 1.0), p["rest"] + ch.get("rotate", 0.0),
                          ch.get("x", 0.0) * unit, ch.get("y", 0.0) * unit), T)
        pid = p["parent"]
    return T


def still_parts(rig: Dict[str, Any]) -> Tuple[frozenset, frozenset]:
    """(parts that keep their place on the stage, parts a clip must not turn): the first are the ``still: place``
    parts and what hangs on them (but the body), the second every still part and what it hangs on."""
    by_id = {p["id"]: p for p in rig.get("parts") or []}
    place, calm = set(), set()
    for p in rig.get("parts") or []:
        if p.get("still") == "place" or (p["parent"] in place and not _over_rail(p)):
            place.add(p["id"])
        if p.get("still") in ("place", "level"):
            q = p["id"]
            while q and q in by_id:
                calm.add(q)
                q = by_id[q]["parent"]
    return frozenset(place), frozenset(calm)


def drawing_centre(rig: Dict[str, Any]) -> Tuple[float, float]:
    """Centre of the rest drawing's bounds (cached on the rig; root spin / pulse)."""
    got = rig.get("_centre")
    if got is None:
        x0, y0, x1, y1 = bounds(rig)
        got = rig["_centre"] = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
    return got


def _halo(p: Dict[str, Any]) -> bool:
    """A part drawn only in see-through shapes (a glow shown at rest) is light, not the thing: it never sizes the
    drawing."""
    shs = (p.get("drawing") or {}).get("shapes") or []
    return bool(shs) and all((sh.get("opacity") is not None and sh["opacity"] < 1) for sh in shs)


def bounds(rig: Dict[str, Any]) -> Tuple[float, float, float, float]:
    pts = [pt for p in rig["parts"] if not _halo(p) for pts, _c in _all_points(p["drawing"]) for pt in pts]
    if not pts:
        return (-10.0, -10.0, 10.0, 0.0)
    return geom.bounds(pts)


# ── what a body rests on ──────────────────────────────────────────────────

def rest_bounds(rig: Dict[str, Any]) -> Tuple[float, float, float, float]:
    """``bounds``, kept on the rig (its parts list)."""
    got = rig.get("_rest_bounds")
    if got is None or got[0] is not rig.get("parts"):
        got = rig["_rest_bounds"] = (rig.get("parts"), bounds(rig))
    return got[1]


def _thin(hull: List[Tuple[float, float]], n: int = 32) -> List[Tuple[float, float]]:
    """The outline's furthest points in ``n`` directions (within 0.5 % of its size of the full one)."""
    if len(hull) <= n:
        return hull
    dirs = [(math.cos(2 * math.pi * k / n), math.sin(2 * math.pi * k / n)) for k in range(n)]
    keep = {max(range(len(hull)), key=lambda i: hull[i][0] * c + hull[i][1] * s) for c, s in dirs}
    return [hull[i] for i in sorted(keep)]


def _hull(pts: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Convex outline (the lowest point of a part at any angle is on it)."""
    ps = sorted(set(pts))
    if len(ps) < 3:
        return ps

    def half(seq):
        out: List[Tuple[float, float]] = []
        for p in seq:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    return half(ps) + half(ps[::-1])


def _off(q: Tuple[float, float], hull: List[Tuple[float, float]]) -> float:
    """How far a point is outside a convex outline (0 = in it)."""
    sides, best = [], math.inf
    for a, b in zip(hull, hull[1:] + hull[:1]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        sides.append(dx * (q[1] - a[1]) - dy * (q[0] - a[0]))
        t = max(0.0, min(1.0, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / (dx * dx + dy * dy or 1.0)))
        best = min(best, math.dist(q, (a[0] + t * dx, a[1] + t * dy)))
    return 0.0 if len(hull) > 2 and (min(sides) >= 0 or max(sides) <= 0) else best


def _part_word(p: Dict[str, Any]) -> str:
    return re.split(r"[_\d]", p.get("std") or p["id"], maxsplit=1)[0]


def _filled(p: Dict[str, Any]) -> List[Tuple[float, float]]:
    """Points of the part's own drawing (see-through shapes apart)."""
    d = p.get("drawing") or {}
    if not d.get("shapes"):
        return [q for pts, _c in _all_points(d) for q in pts]
    return [q for sh in d["shapes"] if sh.get("opacity") is None or sh["opacity"] >= 1
            for pts, _c in shape_points(sh) for q in pts]


def ground_parts(rig: Dict[str, Any]) -> Tuple[Dict[str, List[Tuple[float, float]]], Dict[str, List[Tuple[float, float]]]]:
    """({bearing part: outline}, {soft part: outline}): body, limbs and head carry a body on the ground; tails,
    wings, hems and capes (RIG_SOFT_PARTS) fold or trail, an insect's hind body and wing cases apart; a long
    thing held in a hand turns in the grip the same way; hair and ornaments are neither. Cached on the rig (its
    parts list)."""
    got = rig.get("_ground_parts")
    if got is not None and got[0] is rig.get("parts"):
        return got[1]
    bear: Dict[str, List[Tuple[float, float]]] = {}
    soft: Dict[str, List[Tuple[float, float]]] = {}
    _x0, y0, _x1, y1 = rest_bounds(rig)
    least = C.RIG_SOFT_MIN_REACH * max(1.0, y1 - y0)
    by_id = {p["id"]: p for p in rig["parts"]}
    reach: Dict[str, float] = {}
    for p in rig["parts"]:
        top = p
        while by_id.get(top["parent"]) and _part_word(by_id[top["parent"]]) in C.RIG_SOFT_PARTS:
            top = by_id[top["parent"]]
        far = max((math.dist(q, top["joint"]) for q in _filled(p)), default=0.0)
        for pid in {p["id"], top["id"]}:
            reach[pid] = max(reach.get(pid, 0.0), far)
    from src.gallery.visuals import motions
    plan = motions.plan_of(rig)
    for p in rig["parts"]:
        word, pts = _part_word(p), _filled(p)
        if not pts or p.get("emit"):
            continue
        if (word in C.RIG_BEARING_PARTS or (p.get("std") == "tail_1" and plan in C.RIG_BODY_TAIL_PLANS)
                or (word == "wing" and plan in C.RIG_WING_CASE_PLANS)):
            bear[p["id"]] = _thin(_hull(pts))
        elif word in C.RIG_SOFT_PARTS and (p["parent"] in soft or reach[p["id"]] >= least):
            x0, y0, x1, y1 = geom.bounds(pts)
            if _off(p["joint"], _hull(pts)) > max(x1 - x0, y1 - y0) / 2:
                continue  # drawn away from its joint: a swing would tear it off
            soft[p["id"]] = _thin(_hull(pts))
        elif p.get("std") == "prop" and _part_word(by_id.get(p["parent"]) or p) == "hand" and reach[p["id"]] >= least:
            soft[p["id"]] = _thin(_hull(pts))
    rig["_ground_parts"] = (rig.get("parts"), (bear, soft))
    return bear, soft


def face_parts(rig: Dict[str, Any]) -> Dict[str, List[Tuple[float, float]]]:
    """{part: outline} of the front of the head (RIG_FACE_PARTS) and its jaw and skull. Cached on the rig (its parts list)."""
    got = rig.get("_face_parts")
    if got is None or got[0] is not rig.get("parts"):
        hangs = {p["parent"] for p in rig["parts"]}  # a trunk in more parts, not a nose
        out = {p["id"]: _thin(_hull(_filled(p))) for p in rig["parts"] if _part_word(p) in C.RIG_FACE_PARTS and _filled(p)
               and (p["id"] not in hangs or _part_word(p) in ("head", "jaw"))}
        got = rig["_face_parts"] = (rig.get("parts"), out)
    return got[1]


def as_drawn(rig: Dict[str, Any], pose: Dict[str, Any], outlines: Dict[str, List[Tuple[float, float]]]
             ) -> Dict[str, List[Tuple[float, float]]]:
    """``outlines`` with each part's own squash (scale_x / scale_y about its joint; children do not follow) in
    ``pose``: what ``lowest`` and ``balance`` measure."""
    out = outlines
    for pid, pts in outlines.items():
        ch = pose.get(pid)
        if not ch:
            continue
        sx, sy = float(ch.get("scale_x", 1.0)), float(ch.get("scale_y", 1.0))
        if sx == 1.0 and sy == 1.0:
            continue
        jx, jy = next(p["joint"] for p in rig["parts"] if p["id"] == pid)
        out = {**out, pid: [(jx + (x - jx) * sx, jy + (y - jy) * sy) for x, y in pts]}
    return out


def on_ground(rig: Dict[str, Any]) -> bool:
    """A body that rests on the ground (RIG_GROUND_KINDS, or a swimmer that lies ashore: RIG_GROUND_PLANS)."""
    if rig.get("kind") in C.RIG_GROUND_KINDS:
        return True
    from src.gallery.visuals.motions import plan_of
    return rig.get("kind") == "fish" and plan_of(rig) in C.RIG_GROUND_PLANS


def lowest(T: Dict[str, Any], outlines: Dict[str, List[Tuple[float, float]]]) -> Tuple[float, str]:
    """(y of the lowest point, its part) of the posed outlines (rig px, y down)."""
    best, at = -math.inf, ""
    for pid, pts in outlines.items():
        s, a, _tx, ty = T[pid]
        r = math.radians(a)
        sn, cs = math.sin(r) * s, math.cos(r) * s
        y = max(q[0] * sn + q[1] * cs for q in pts) + ty
        if y > best:
            best, at = y, pid
    return best, at


def ground_size(rig: Dict[str, Any]) -> float:
    """Rig px that ground tolerances are a share of: the height, or half the length of a long low body."""
    x0, y0, x1, y1 = rest_bounds(rig)
    return max(1.0, y1 - y0, (x1 - x0) / 2)


def balance(T: Dict[str, Any], outlines: Dict[str, List[Tuple[float, float]]], band: float) -> Tuple[float, float]:
    """(how far the body's middle is past what touches the ground, rig px (0 = held up); degrees the body turns
    until the next part it falls on touches as well)."""
    pts: List[Tuple[float, float]] = []
    mass = mx = 0.0
    for pid, out in outlines.items():
        w = [apply(T[pid], *q) for q in out]
        area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(w, w[1:] + w[:1]))) / 2
        mass, mx = mass + area, mx + area * sum(x for x, _y in w) / len(w)
        pts += w
    if mass <= 0:
        return 0.0, 0.0
    x, low = mx / mass, max(y for _x, y in pts)
    touch = [u for u, y in pts if y >= low - band]
    past = max(min(touch) - x, x - max(touch), 0.0)
    if not past:
        return 0.0, 0.0
    hull = _thin(_hull(pts))
    for (x1, y1), (x2, y2) in zip(hull, hull[1:] + hull[:1]):
        if x1 > x2:
            x1, y1, x2, y2 = x2, y2, x1, y1
        if x1 <= x <= x2 and x2 > x1 and y1 + (y2 - y1) * (x - x1) / (x2 - x1) >= sum(p[1] for p in hull) / len(hull):
            return past, -math.degrees(math.atan2(y2 - y1, x2 - x1))
    return past, 0.0


def rest_height(rig: Dict[str, Any]) -> float:
    _x0, y0, _x1, y1 = rest_bounds(rig)
    return max(1.0, y1 - y0)


def can_tip(rig: Dict[str, Any]) -> bool:
    """A snake, snail or caterpillar lies along the ground: nothing to tip over."""
    return rig.get("kind") != "snake"


def on_feet(rig: Dict[str, Any], T: Dict[str, Any], outlines: Dict[str, List[Tuple[float, float]]], band: float
            ) -> bool:
    """Its hind feet are among what touches the ground, no hand or front paw is (reared)."""
    low = {pid: lowest(T, {pid: pts})[0] for pid, pts in outlines.items()}
    base = max(low.values(), default=0.0)
    words = {p["id"]: _part_word(p) for p in rig["parts"]}
    down = {words.get(pid) for pid, y in low.items() if y >= base - band}
    return "foot" in down and "hand" not in down


def feet_hold(turn: float) -> float:
    """Share of ground_size a body on its feet leans past them and still holds, the more the further it would
    have to fall (``balance`` turn): a reared animal sits up, it does not topple."""
    return min(C.RIG_FEET_HOLD_MAX, abs(turn) * C.RIG_FEET_HOLD_PER_DEG)


def rest_past(rig: Dict[str, Any]) -> float:
    """``balance`` of the drawing itself (a body drawn resting on parts that are not counted, such as its fins)."""
    got = rig.get("_rest_past")
    if got is None or got[0] is not rig.get("parts"):
        past = balance(pose_transforms(rig, {}), ground_parts(rig)[0], C.MOTION_MATRIX_CONTACT_BAND * ground_size(rig))[0]
        got = rig["_rest_past"] = (rig.get("parts"), past)
    return got[1]


def drawn_legs(rig: Dict[str, Any]) -> int:
    """Legs with a drawn foot or shin that reaches it: 2, 1 (a tail drawn on one leg), 0 (a wisp, a genie)."""
    by = {p["std"]: p for p in rig["parts"] if p.get("std")}

    def drawn(side: str) -> bool:
        return bool(_filled(by[f"foot_{side}"])) if f"foot_{side}" in by else False
    return sum(drawn(s) for s in SIDES)


def body_plan(rig: Dict[str, Any], declared: str) -> str:
    """The plan a biped's drawing shows where its declared one is only the default: "hovering" (no feet drawn),
    "leaning" (trunk nearer level than upright: weight over two legs, tail behind)."""
    plans = C.ASSET_PLANS.get("biped", ())
    if rig.get("kind") != "biped" or not plans or declared not in ("", plans[0]):
        return declared
    by = {p["std"]: p for p in rig["parts"] if p.get("std")}
    if "foot_l" in by and "foot_r" in by and not drawn_legs(rig):
        return "hovering"
    top = by.get("neck") or by.get("head")
    if top and by.get("hips"):
        dx, dy = top["joint"][0] - by["hips"]["joint"][0], by["hips"]["joint"][1] - top["joint"][1]
        if abs(math.degrees(math.atan2(dx, dy))) >= C.RIG_LEANING_DEG:
            return "leaning"
    return declared


def stands(rig: Dict[str, Any]) -> bool:
    """A living body drawn standing: its bearing parts reach the ground line at rest."""
    if rig.get("kind") == "object" and (rig.get("asset") or {}).get("kind") in ("character", "creature"):
        return abs(bounds(rig)[3]) <= 0.05 * max(1.0, bounds(rig)[3] - bounds(rig)[1])
    if rig.get("kind") not in C.RIG_GROUND_KINDS:
        return False
    from src.gallery.visuals.motions import plan_of
    bear, _soft = ground_parts(rig)
    if not bear or plan_of(rig) == "hovering":
        return False
    _x0, y0, _x1, y1 = rest_bounds(rig)
    return lowest(pose_transforms(rig, {}), bear)[0] >= -0.08 * max(1.0, y1 - y0)
