"""Scene pre-pass for faces, lip sync, physics touches, look-at and IK.

``expand(spec) -> (spec, notes)`` runs inside ``scene.validate`` (after storyboard / cutout compiles) on the raw
scene dict and returns plain elements + animate keys, so everything renders through the normal engine.
No-op (same object) when the spec uses none of these keys.

Element keys (any element; ``face`` is its own type, see ``rig_face``):
    jump      true | "hop|small|jump|big|leap" | {at, to: [x, y] | "<id>" | dx, dy, height, air, hang, land,
              squash, stretch, dust, anticipate} | a list. ``to`` = where the feet (bottom centre) land.
    land      true | {at: s | [s, ...], squash, dust}: squash / stretch (+ dust) where the y track lands.
    bounce    true | {floor, at, times, decay, height, dx, squash, dust}
    settle    true | amount 0-1 | {amount, seconds, props}: spring overshoot into every key (alias overshoot)
    look_at   "<id>" | [x, y] | [[t, x, y], ...] | {target, rest, limit}: turns the element (rotate) toward it
Scene keys:
    ik        [{chain: [joint group ids, root first, end last], target: "<id>" | [x, y] | [[t, x, y], ...], bend}]
    plant     [{chain: [...], contacts: [[t0, t1], ...] | "auto", ground: y}]
Chains are nested joint groups (group x, y = the joint, origin "xy", child joints nested at their offset).
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

from src.gallery.visuals import ik as IK
from src.gallery.visuals import lipsync as LS
from src.gallery.visuals import physics as PH
from src.gallery.visuals import rig_face as RF
from src.gallery.visuals.schema import VisualError

ELEMENT_KEYS = ("jump", "land", "bounce", "settle", "overshoot", "look_at")
SCENE_KEYS = ("ik", "plant")
_SETTLE_PROPS = ("x", "y", "rotate", "scale", "scale_x", "scale_y", "w", "h", "r", "size")

class _Ctx:
    def __init__(self, spec: Dict[str, Any]):
        from src import constants as C
        self.fps = _num(spec.get("fps"), C.VISUAL_SCENE_DEFAULT_FPS) or C.VISUAL_SCENE_DEFAULT_FPS
        self.height = _num(spec.get("height"), C.VISUAL_SCENE_DEFAULT_SIZE[1]) or C.VISUAL_SCENE_DEFAULT_SIZE[1]
        self.width = _num(spec.get("width"), C.VISUAL_SCENE_DEFAULT_SIZE[0]) or C.VISUAL_SCENE_DEFAULT_SIZE[0]
        self.duration = _num(spec.get("duration"), 0.0) or 0.0
        self.gravity = PH.gravity_for(self.height)
        self.errors: List[str] = []
        self.notes: List[str] = []
        self.by_id: Dict[str, Tuple[Dict[str, Any], List[Dict[str, Any]]]] = {}
        self.level = 0
        self.features: Dict[str, int] = {}

    def lvl(self, n: int, feature: str):
        self.level = max(self.level, n)
        self.features[feature] = max(self.features.get(feature, 0), n)


def _num(v: Any, default: Optional[float] = None) -> Optional[float]:
    if isinstance(v, bool):
        return default
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return default


def _snake(k: Any) -> str:
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", str(k or "").strip())
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _kids_key(el: Dict[str, Any]) -> Optional[str]:
    for k in ("children", "elements", "element", "template"):
        if isinstance(el.get(k), list):
            return k
    return None


def _walk(els: List[Any], anc: List[Dict[str, Any]]) -> Iterator[Tuple[Dict[str, Any], List[Dict[str, Any]]]]:
    for el in els:
        if not isinstance(el, dict):
            continue
        yield el, anc
        k = _kids_key(el)
        if k:
            yield from _walk(el[k], anc + [el])


def uses(spec: Any) -> bool:
    """Spec has any D key (cheap scan)."""
    if not isinstance(spec, dict):
        return False
    if any(spec.get(k) not in (None, False, [], {}) for k in SCENE_KEYS):
        return True
    els = spec.get("elements")
    if not isinstance(els, list):
        return False
    for el, _anc in _walk(els, []):
        t = _snake(el.get("type") or el.get("kind"))
        if t == "face" or any(el.get(k) not in (None, False) for k in ELEMENT_KEYS):
            return True
    return False


# ── raw key helpers ───────────────────────────────────────────────────────

def norm_keys(raw: Any) -> List[List[Any]]:
    """Raw animate keys in any accepted form -> [[t, v, ease]] (numbers only; strings / colours dropped)."""
    if isinstance(raw, dict):
        raw = [[k, v] for k, v in raw.items()]
    out = []
    if not isinstance(raw, list):
        return out
    for k in raw:
        if isinstance(k, dict):
            t = k.get("t", k.get("at", k.get("time")))
            v = k.get("v", k.get("value", k.get("to")))
            e = str(k.get("ease") or k.get("easing") or "")
        elif isinstance(k, (list, tuple)) and len(k) in (2, 3):
            t, v = k[0], k[1]
            e = str(k[2]) if len(k) == 3 else ""
        else:
            continue
        tt, vv = _num(t), _num(v)
        if tt is not None and vv is not None:
            out.append([tt, vv, e])
    return sorted(out, key=lambda k: k[0])


def _anim(el: Dict[str, Any]) -> Dict[str, Any]:
    for k in ("animate", "keys", "tracks", "animation"):
        if isinstance(el.get(k), dict):
            if k != "animate":
                el["animate"] = el.pop(k)
            return el["animate"]
    el["animate"] = {}
    return el["animate"]


def _static(el: Dict[str, Any], prop: str, default: float = 0.0) -> float:
    aliases = {"x": ("x", "cx", "x1"), "y": ("y", "cy", "y1"), "rotate": ("rotate", "rotation", "angle"),
               "w": ("w", "width"), "h": ("h", "height"), "r": ("r", "radius")}
    for k in aliases.get(prop, (prop,)):
        v = _num(el.get(k))
        if v is not None:
            return v
    return default


def sample(el: Dict[str, Any], prop: str, t: float, default: float = 0.0) -> float:
    anim = el.get("animate") if isinstance(el.get("animate"), dict) else {}
    keys = norm_keys(anim.get(prop)) if anim.get(prop) is not None else []
    if keys:
        return IK._sample(keys, t)
    return _static(el, prop, default)


def _anchored(el: Dict[str, Any], x: float, y: float, w: float, h: float) -> Tuple[float, float, float, float]:
    """The box of a w x h element whose x, y name its ``anchor`` point (units.py; default top_left)."""
    from src.gallery.visuals import units as U
    try:
        fx, fy = U.anchor_frac(U.anchor(el.get("anchor")))
    except U.UnitError:
        fx, fy = 0.0, 0.0
    x0, y0 = x - fx * w, y - fy * h
    return x0, y0, x0 + w, y0 + h


def _box(el: Dict[str, Any], depth: int = 0) -> Tuple[float, float, float, float]:
    """Rough untransformed box in the element's parent coordinates (rest values)."""
    t = _snake(el.get("type") or el.get("kind"))
    x, y = _static(el, "x"), _static(el, "y")
    if t in ("rect", "rectangle", "box", "image", "img", "sprite", "gradient", "noise"):
        return _anchored(el, x, y, _static(el, "w"), _static(el, "h"))
    if t in ("circle", "ellipse", "dot"):
        r = _static(el, "r")
        return _anchored(el, x, y, 2 * r, 2 * r)
    if t == "icon":
        s = _num(el.get("size"), 24.0) or 24.0
        return _anchored(el, x, y, s, s)
    if t == "face":
        s = _num(el.get("size"), 80.0) or 80.0
        return x - s / 2, y - s / 2, x + s / 2, y + s / 2
    if t in ("line", "arrow"):
        x2, y2 = _num(el.get("x2"), x), _num(el.get("y2"), y)
        return min(x, x2), min(y, y2), max(x, x2), max(y, y2)
    if t == "text":
        size = _num(el.get("size"), 16.0) or 16.0
        w = len(str(el.get("text") or "")) * size * 0.55
        return _anchored(el, x, y, w, size * 1.4)
    if t in ("path", "polyline", "polygon"):
        from src.gallery.visuals import geom
        d = el.get("d")
        if not d and isinstance(el.get("points"), list):
            try:
                d = "M" + " L".join(f"{float(a)} {float(b)}" for a, b in el["points"])
            except (TypeError, ValueError):
                d = None
        try:
            pts = [p for sub, _c in geom.parse(str(d)) for p in sub] if d else []
        except Exception:
            pts = []
        if pts:
            x0, y0, x1, y1 = geom.bounds(pts)
            return x + x0, y + y0, x + x1, y + y1
        return x, y, x, y
    if t in ("group", "g") and depth < 12:
        kids = el.get(_kids_key(el) or "children") or []
        boxes = [_box(c, depth + 1) for c in kids if isinstance(c, dict)]
        if boxes:
            return (x + min(b[0] for b in boxes), y + min(b[1] for b in boxes), x + max(b[2] for b in boxes),
                    y + max(b[3] for b in boxes))
    return x, y, x, y


def _feet_offset(el: Dict[str, Any], t: Optional[float] = None) -> Tuple[float, float, float]:
    """(dx, dy) from the element's x, y to its bottom centre; and its height. ``t``: where its moving children
    are then (a cutout character walked from its rest place before it jumps)."""
    if t is None:
        x0, y0, x1, y1 = _box(el)
        x, y = _static(el, "x"), _static(el, "y")
    else:
        x0, y0, x1, y1 = _box_at(el, t)
        x, y = sample(el, "x", t), sample(el, "y", t)
    return (x0 + x1) / 2 - x, y1 - y, max(1.0, y1 - y0)


def _box_at(el: Dict[str, Any], t: float, depth: int = 0) -> Tuple[float, float, float, float]:
    """``_box`` with every x / y track sampled at t (children's moves included; turns and scales left out: a rough
    box for a feet point)."""
    dx, dy = sample(el, "x", t) - _static(el, "x"), sample(el, "y", t) - _static(el, "y")
    t_ = _snake(el.get("type") or el.get("kind"))
    if t_ in ("group", "g") and depth < 12:
        kids = [c for c in el.get(_kids_key(el) or "children") or [] if isinstance(c, dict)]
        if kids:
            x, y = sample(el, "x", t), sample(el, "y", t)
            boxes = [_box_at(c, t, depth + 1) for c in kids]
            return (x + min(b[0] for b in boxes), y + min(b[1] for b in boxes), x + max(b[2] for b in boxes),
                    y + max(b[3] for b in boxes))
    x0, y0, x1, y1 = _box(el, depth)
    return x0 + dx, y0 + dy, x1 + dx, y1 + dy


def _pivot(el: Dict[str, Any], t: float) -> Tuple[float, float]:
    """Pivot of an element's rotate / scale in its parent's coordinates at t (scene.py's ``origin`` forms: anchor
    name, ``xy``, ``[x, y]``, box fractions, ``{anchor, dx, dy}``; default box centre)."""
    from src.gallery.visuals import scene as S
    x, y = sample(el, "x", t), sample(el, "y", t)
    bx0, by0, bx1, by1 = _box(el)
    sx, sy = x - _static(el, "x"), y - _static(el, "y")
    bx0, bx1, by0, by1 = bx0 + sx, bx1 + sx, by0 + sy, by1 + sy
    raw = el.get("origin", el.get("pivot"))
    dx = dy = 0.0
    if isinstance(raw, dict):
        low = {_snake(k): v for k, v in raw.items()}
        dx, dy = _num(low.get("dx"), 0.0) or 0.0, _num(low.get("dy"), 0.0) or 0.0
        raw = low.get("at", low.get("anchor", "xy"))
    if raw in (None, "", [], {}):
        return (bx0 + bx1) / 2 + dx, (by0 + by1) / 2 + dy
    if isinstance(raw, str):
        name = _snake(raw)
        if name in ("xy", "start"):
            return x + dx, y + dy
        if name == "end":
            return (_num(el.get("x2"), x) or 0.0) + dx, (_num(el.get("y2"), y) or 0.0) + dy
        fx, fy = S.ANCHORS.get(name, (0.5, 0.5))
        return bx0 + (bx1 - bx0) * fx + dx, by0 + (by1 - by0) * fy + dy
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        out = []
        for v, lo, hi in ((raw[0], bx0, bx1), (raw[1], by0, by1)):
            out.append(_num(v, (lo + hi) / 2))
        return out[0] + dx, out[1] + dy
    return (bx0 + bx1) / 2 + dx, (by0 + by1) / 2 + dy


Affine = Tuple[float, float, float, float, float, float]
_IDENT: Affine = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul(F: Affine, G: Affine) -> Affine:
    a, b, c, d, e, f = F
    a2, b2, c2, d2, e2, f2 = G
    return (a * a2 + c * b2, b * a2 + d * b2, a * c2 + c * d2, b * c2 + d * d2,
            a * e2 + c * f2 + e, b * e2 + d * f2 + f)


def _apply(F: Affine, x: float, y: float) -> Tuple[float, float]:
    a, b, c, d, e, f = F
    return a * x + c * y + e, b * x + d * y + f


def _inv(F: Affine) -> Affine:
    a, b, c, d, e, f = F
    det = a * d - b * c
    if abs(det) < 1e-12:
        return _IDENT
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    return (ia, ib, ic, id_, -(ia * e + ic * f), -(ib * e + id_ * f))


def _group_affine(el: Dict[str, Any], t: float) -> Affine:
    """A group's children coordinates -> its parent's (scene.py: child (cx, cy) sits at (x + cx, y + cy), then
    P + R(rotate) S(scale * scale_x, scale * scale_y) (p - P))."""
    x, y = sample(el, "x", t), sample(el, "y", t)
    sc = sample(el, "scale", t, 1.0)
    sx, sy = sc * sample(el, "scale_x", t, 1.0), sc * sample(el, "scale_y", t, 1.0)
    r = math.radians(sample(el, "rotate", t))
    cs, sn = math.cos(r), math.sin(r)
    a, b, c, d = cs * sx, sn * sx, -sn * sy, cs * sy
    px, py = _pivot(el, t)
    qx, qy = x - px, y - py
    return (a, b, c, d, px + a * qx + c * qy, py + b * qx + d * qy)


def _ancestors(anc: List[Dict[str, Any]], t: float) -> Affine:
    """Exact parent coordinates -> scene px through every ancestor group (translate, rotate, scale, scale_x /
    scale_y about each pivot; was a translation-only estimate)."""
    W = _IDENT
    for a in anc:
        W = _mul(W, _group_affine(a, t))
    return W


def world_point(ctx: _Ctx, el_id: str, t: float, spec: Optional[Dict[str, Any]] = None,
                where: str = "centre") -> Optional[Tuple[float, float]]:
    """Scene point of an element (box centre / top centre / joint 'xy') at t."""
    hit = ctx.by_id.get(el_id)
    if hit is None:
        return None
    el, anc = hit
    W = _ancestors(anc, t)
    x, y = sample(el, "x", t), sample(el, "y", t)
    if where == "xy":
        return _apply(W, x, y)
    x0, y0, x1, y1 = _box(el)
    sx, sy = _static(el, "x"), _static(el, "y")
    cx = (x0 + x1) / 2 - sx + x
    cy = ((y0 + y1) / 2 if where == "centre" else y0) - sy + y
    return _apply(W, cx, cy)


# ── owner refs (library items, audio files), resolved before render ───────

def library_get(owner: Optional[str], kind: str, name: str) -> Optional[Dict[str, Any]]:
    """Saved ``expression`` / ``face`` item by name, or None (library kind missing / not found)."""
    try:
        from src.gallery import visual_library as VL
        if kind not in VL.KINDS:
            return None
        item = VL.get(owner, kind, name)
    except Exception:
        return None
    if not item:
        return None
    return item.get("data") if isinstance(item.get("data"), dict) else item


def _audio_file(owner: Optional[str], ref: str):
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery, store as vs
    ref = str(ref or "").strip()
    if ref.startswith("gallery:"):
        ref = ref[len("gallery:"):]
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.filter((GalleryImage.id == ref) | (GalleryImage.vault_path == ref.lstrip("/"))).first()
        if row is not None:
            db.expunge(row)
    if row is not None:
        return vault_gallery.row_file(row)
    try:
        path = vs.confine(vs.owner_root(owner or None), ref.lstrip("/"))
    except vs.VaultError:
        return None
    return path if path.is_file() and not path.is_symlink() else None


def _faces(v: Any) -> Iterator[Dict[str, Any]]:
    if isinstance(v, dict):
        if _snake(v.get("type") or v.get("kind")) == "face":
            yield v
        for x in v.values():
            yield from _faces(x)
    elif isinstance(v, list):
        for x in v:
            yield from _faces(x)


def _cast_faces(v: Any) -> Iterator[Tuple[Dict[str, Any], List[str]]]:
    """Cutout characters with a ``face`` (true, a name or a dict) and the expression names they use (face + their
    beats' ``expression``): a saved expression worked in scenes only."""
    if isinstance(v, dict):
        chars, beats = v.get("characters"), v.get("beats")
        if isinstance(chars, list):
            for c in chars:
                if not isinstance(c, dict) or c.get("face") in (None, False, ""):
                    continue
                f = c["face"]
                names = [f] if isinstance(f, str) else [f["expression"]] if isinstance(f, dict) and isinstance(
                    f.get("expression"), str) else []
                names += [b["expression"] for b in (beats if isinstance(beats, list) else [])
                          if isinstance(b, dict) and b.get("who") == c.get("id") and isinstance(b.get("expression"), str)]
                yield c, names
        for x in v.values():
            yield from _cast_faces(x)
    elif isinstance(v, list):
        for x in v:
            yield from _cast_faces(x)


def _saved_expressions(owner: Optional[str], names: List[str], defined: Dict[str, Any]) -> Dict[str, Any]:
    """``defined`` + the owner's saved expressions among ``names`` (built-ins and already defined ones skipped)."""
    for n in names:
        key = RF._key(n)
        if key in RF.EXPRESSIONS or key in {RF._key(k) for k in defined}:
            continue
        item = library_get(owner, "expression", key)
        if item is not None:
            defined = dict(defined)
            defined[key] = {k: v for k, v in item.items() if k in RF.SLOTS + ("look",)}
    return defined


def resolve_refs(fields: Any, owner: Optional[str]) -> Tuple[Any, List[str]]:
    """Inline what a face names from the owner's files: saved part sets (``parts``), saved expressions (into
    ``define``) and lip-sync audio files (timed now -> ``visemes``). Any request shape (scene, recipe fields);
    same object back when there is nothing to resolve. Errors name the missing item and the choices."""
    if not any(True for _ in _faces(fields)) and not any(True for _ in _cast_faces(fields)):
        return fields, []
    fields = copy.deepcopy(fields)
    notes: List[str] = []
    for c, names in _cast_faces(fields):
        f = c["face"]
        face = dict(f) if isinstance(f, dict) else {"expression": f} if isinstance(f, str) else {}
        defined = _saved_expressions(owner, names, face.get("define") if isinstance(face.get("define"), dict) else {})
        if defined:
            face["define"] = defined
            c["face"] = face
    for face in _faces(fields):
        if isinstance(face.get("parts"), str) and face["parts"].strip():
            item = library_get(owner, "face", face["parts"])
            if item is None:
                raise VisualError(f"face parts {face['parts']!r}: no saved face part set with that name "
                                  "(find_visual action=list kind=face lists them; or give the parts inline)")
            face["parts"] = {k: v for k, v in item.items() if k in ("size",) + RF.SLOTS}
        names = []
        if face.get("expression"):
            names.append(face["expression"])
        if isinstance(face.get("expressions"), list):
            names += [k[1] for k in face["expressions"] if isinstance(k, (list, tuple)) and len(k) >= 2]
        defined = _saved_expressions(owner, names, face.get("define") if isinstance(face.get("define"), dict) else {})
        if defined:
            face["define"] = defined
        srcs = face.get("lipsync")
        if srcs is None:
            continue
        one = not isinstance(srcs, list)
        out = []
        for src in ([srcs] if one else srcs):
            if isinstance(src, dict) and src.get("audio") not in (None, ""):
                path = _audio_file(owner, str(src["audio"]))
                if path is None:
                    raise VisualError(f"face lipsync audio {src['audio']!r}: no such audio file (a Gallery id or "
                                      "a wiki path like Attachments/line.wav)")
                start = _num(src.get("start"), 0.0) or 0.0
                tr = LS.audio_track(path.read_bytes(), text=src.get("text"), filename=path.name, start=start)
                notes.append(f"lip sync for {src['audio']} timed by {tr['how']}")
                out.append({"visemes": [[round(float(t) - start, 3), v] for t, v in tr["visemes"]],
                            "start": start})
            else:
                out.append(src)
        face["lipsync"] = out[0] if one else out
    return fields, notes


# ── level of a call (route memory) ────────────────────────────────────────

def level_of(spec: Any) -> int:
    """Agent-capability level a spec's D features use (1 names, 2 params, 3 keys, 4 build); 0 = none."""
    return max([0] + list(needs(spec).values()))


L1_EXAMPLE = ('{"type": "face", "x": 320, "y": 140, "expression": "happy", "lipsync": {"text": "Hello!"}}; '
              '{"type": "group", "id": "fox", ..., "jump": "big", "land": true}')
NEXT_ADDS = {
    1: "L2 adds a few numbers (jump height / air / hang / squash, blink every, look [dx, dy]); L3 timed keys "
       "(expressions [[t, name]], jump at / to [x, y], visemes, look_at keys, ik / plant); L4 your own expressions "
       "and face part sets, saved (action=save_expression / save_face) for L1 use by name.",
    2: "L3 adds timed keys (expressions [[t, name]], jump at / to, visemes, ik / plant chains).",
    3: "L4 adds your own expressions / face part sets; save them so later calls name them at L1.",
    4: "Save what you built (action=save_expression / save_face) so later calls use it by name at L1.",
}


def needs(spec: Any) -> Dict[str, int]:
    """{feature: level} a spec's cutout touches use (face, jump, land, bounce, settle, look_at, ik, plant)."""
    if isinstance(spec, dict) and isinstance(spec.get("scene"), dict):
        spec = spec["scene"]
    if not uses(spec):
        return {}
    ctx = _Ctx(spec)
    for el, _anc in _walk(spec.get("elements") or [], []):
        t = _snake(el.get("type") or el.get("kind"))
        if t == "face":
            if isinstance(el.get("parts"), dict) or el.get("define"):
                ctx.lvl(4, "face")
            elif el.get("expressions") or el.get("slots") or (isinstance(el.get("lipsync"), dict)
                                                              and el["lipsync"].get("visemes")) \
                    or (isinstance(el.get("look"), list) and el["look"] and isinstance(el["look"][0], list)):
                ctx.lvl(3, "face")
            elif isinstance(el.get("blink"), dict) or el.get("look") is not None or el.get("colours"):
                ctx.lvl(2, "face")
            else:
                ctx.lvl(1, "face")
        for k in ELEMENT_KEYS:
            v = el.get(k)
            if v in (None, False):
                continue
            if v is True or isinstance(v, str):
                ctx.lvl(1, k)
            elif isinstance(v, (int, float)):
                ctx.lvl(2, k)
            elif isinstance(v, dict):
                keys = isinstance(v.get("to"), list) or isinstance(v.get("at"), (list, int, float)) \
                    or isinstance(v.get("target"), list)
                ctx.lvl(3 if keys else 2, k)
            else:
                ctx.lvl(3, k)
    if spec.get("ik"):
        ctx.lvl(3, "ik")
    if spec.get("plant"):
        ctx.lvl(3, "plant")
    return dict(ctx.features)


def level_note(spec: Any) -> str:
    """Result line: the level the touches used and what the next adds; '' without touches."""
    used = needs(spec)
    if not used:
        return ""
    lv = max(used.values())
    return f"Scene touches level L{lv} ({', '.join(f'{k} L{v}' for k, v in sorted(used.items()))}). {NEXT_ADDS[lv]}"


# ── expand ────────────────────────────────────────────────────────────────

def expand(spec: Any) -> Tuple[Any, List[str]]:
    if not uses(spec):
        return spec, []
    spec = copy.deepcopy(spec)
    ctx = _Ctx(spec)
    els = spec.get("elements")
    _fold_keyframes(spec, ctx)
    for el, anc in _walk(els, []):
        if el.get("id"):
            ctx.by_id[str(el["id"])] = (el, anc)
    _expand_list(els, ctx, "elements", [])
    for i, item in enumerate(_list(spec.pop("ik", None))):
        _scene_ik(item, ctx, f"ik[{i}]")
    for i, item in enumerate(_list(spec.pop("plant", None))):
        _scene_plant(item, ctx, f"plant[{i}]")
    if ctx.errors:
        from src.gallery.visuals.library_refs import reference, route_label
        raise VisualError(f"Invalid {route_label(spec)}:\n- " + "\n- ".join(ctx.errors[:12])
                          + reference("physics", describe()))
    return spec, ctx.notes


def _list(v: Any) -> List[Any]:
    if v in (None, False, ""):
        return []
    return v if isinstance(v, list) else [v]


def _fold_keyframes(spec: Dict[str, Any], ctx: _Ctx):
    """Scene keyframes for elements that use D keys move into their animate block (one place to edit)."""
    kfs = spec.get("keyframes")
    if not isinstance(kfs, list) or not kfs:
        return
    targets = {str(el.get("id")): el for el, _a in _walk(spec.get("elements") or [], [])
               if el.get("id") and any(el.get(k) not in (None, False) for k in ELEMENT_KEYS)}
    if not targets:
        return
    keep = []
    for kf in kfs:
        el = targets.get(str(kf.get("id") or kf.get("target") or "")) if isinstance(kf, dict) else None
        if el is None:
            keep.append(kf)
            continue
        t = kf.get("t", kf.get("at", kf.get("time")))
        ease = kf.get("ease") or ""
        anim = _anim(el)
        for prop, v in kf.items():
            if prop in ("t", "at", "time", "id", "target", "ease"):
                continue
            anim.setdefault(prop, [])
            if isinstance(anim[prop], dict):
                anim[prop] = [[k, val] for k, val in anim[prop].items()]
            anim[prop].append([t, v, ease] if ease else [t, v])
    spec["keyframes"] = keep


def _expand_list(els: List[Any], ctx: _Ctx, path: str, anc: List[Dict[str, Any]]):
    i = 0
    while i < len(els):
        el = els[i]
        p = f"{path}[{i}]"
        if not isinstance(el, dict):
            i += 1
            continue
        before: List[Dict[str, Any]] = []
        try:
            if _snake(el.get("type") or el.get("kind")) == "face":
                el = _face(el, ctx, p, anc)
                els[i] = el
            before = _physics(el, ctx, p, anc)
        except (RF.FaceError, IK.IKError, ValueError) as exc:
            ctx.errors.append(str(exc) if str(exc).startswith(p) else f"{p}: {exc}")
        k = _kids_key(el)
        if k:
            _expand_list(el[k], ctx, f"{p}.{k}", anc + [el])
        if before:
            els[i:i] = before
            i += len(before)
        i += 1


# ── faces + lip sync ──────────────────────────────────────────────────────

def _face(el: Dict[str, Any], ctx: _Ctx, path: str, anc: List[Dict[str, Any]]) -> Dict[str, Any]:
    level = 1
    vis: List[List[Any]] = []
    for j, src in enumerate(_list(el.get("lipsync"))):
        sp = f"{path}.lipsync" + (f"[{j}]" if isinstance(el.get("lipsync"), list) else "")
        keys, lv = _lipsync(src, ctx, sp)
        level = max(level, lv)
        vis += keys
    vis.sort(key=lambda k: k[0])
    end = max([float(k[0]) for k in vis], default=0.0)
    if end > ctx.duration:
        ctx.duration = end
    dur = max(ctx.duration, end, 1.0)
    look_at = el.get("look_at")
    face = dict(el)
    face.pop("look_at", None)
    if look_at not in (None, False, ""):
        face["look"] = _gaze_from_target(el, look_at, ctx, path + ".look_at", anc, dur)
    g, notes = RF.build(face, duration=dur, path=path, visemes=vis)
    ctx.notes += notes
    ctx.lvl(level, "face")
    return g


def _lipsync(src: Any, ctx: _Ctx, path: str) -> Tuple[List[List[Any]], int]:
    """One lip-sync source -> (viseme keys in scene time, level)."""
    if isinstance(src, str):
        lines = LS.NARRATION.get()
        if lines is None:
            raise RF.FaceError(
                f"{path}: {src!r} names a narration line, which only exists when this scene is an animation clip "
                "in edit_video (give the audio clip's id there). Here use {\"text\": \"what they say\", \"start\": s} "
                "or {\"audio\": \"<Gallery id or wiki path>\"}")
        hit = lines.get(src)
        if hit is None:
            raise RF.FaceError(f"{path}: no narration clip {src!r}; narration clip ids: "
                               + (", ".join(sorted(lines)) or "none (add an audio clip with narration)"))
        return [list(k) for k in hit["visemes"]], 1
    if not isinstance(src, dict):
        raise RF.FaceError(f"{path}: a narration clip id, {{\"text\": \"...\", \"start\": s}}, {{\"audio\": "
                           "\"<Gallery id / wiki path>\"}} or {\"visemes\": [[t, viseme], ...]}")
    low = {_snake(k): v for k, v in src.items()}
    start = _num(low.get("start", low.get("at")), 0.0) or 0.0
    if low.get("visemes") is not None:
        out = []
        for i, k in enumerate(low["visemes"] if isinstance(low["visemes"], list) else []):
            if not (isinstance(k, (list, tuple)) and len(k) == 2):
                raise RF.FaceError(f"{path}.visemes[{i}]: expected [t, viseme]")
            v = LS.viseme_name(k[1])
            if v is None:
                raise RF.FaceError(f"{path}.visemes[{i}]: unknown viseme {k[1]!r}; one of {', '.join(LS.VISEMES)}"
                                   f" ({LS.VISEME_HELP})")
            out.append([round(start + float(k[0]), 3), v])
        return out, 3
    if low.get("line") is not None or low.get("clip") is not None:
        keys, _lv = _lipsync(str(low.get("line") or low.get("clip")), ctx, path)
        return [[round(float(k[0]) + start, 3), k[1]] for k in keys], 2
    if low.get("audio") not in (None, ""):
        raise RF.FaceError(f"{path}.audio: audio files are timed when the visual renders (draw_custom / animate_puppets) or render_video renders; this call "
                           "path cannot read files (give text or visemes)")
    if low.get("text") not in (None, ""):
        dur = _num(low.get("duration"))
        if low.get("voice") or low.get("speak"):
            tr = LS.narration_track(str(low["text"]), voice=low.get("voice") or None, start=start)
        else:
            tr = LS.track({"text": str(low["text"]), "duration": dur}, start=start)
        return tr["visemes"], 2
    raise RF.FaceError(f"{path}: give text, audio, visemes or a narration line id")


def lipsync_keys(src: Any, path: str = "lipsync") -> List[List[Any]]:
    """One lip-sync source (text / narration line id / visemes) -> viseme keys in scene time: the mouth drawings of
    a cutout character's own mouth part follow them (face_rig.Track)."""
    return _lipsync(src, None, path)[0]


def _target_keys(target: Any, ctx: _Ctx, path: str, dur: float, step: float) -> List[Tuple[float, float, float]]:
    """[(t, x, y)] scene points of a look / IK target."""
    if isinstance(target, str):
        if target not in ctx.by_id:
            raise ValueError(f"{path}: no element with id {target!r}; ids: {', '.join(list(ctx.by_id)[:15])}")
        n = max(1, int(math.ceil(dur / step)))
        out = []
        for i in range(n + 1):
            t = min(dur, i * step)
            p = world_point(ctx, target, t)
            out.append((round(t, 3), p[0], p[1]))
        return out
    if isinstance(target, (list, tuple)) and len(target) == 2 and all(isinstance(v, (int, float)) for v in target):
        return [(0.0, float(target[0]), float(target[1]))]
    if isinstance(target, list) and target and all(isinstance(k, (list, tuple)) and len(k) == 3 for k in target):
        return sorted((float(k[0]), float(k[1]), float(k[2])) for k in target)
    raise ValueError(f"{path}: an element id, [x, y] or [[t, x, y], ...]")


def _gaze_from_target(el: Dict[str, Any], target: Any, ctx: _Ctx, path: str, anc, dur: float):
    step = max(1.0 / ctx.fps, 0.1)
    pts = _target_keys(target, ctx, path, dur, step)
    out = []
    size = _num(el.get("size"), 80.0) or 80.0
    for t, x, y in pts:
        lx, ly = _apply(_inv(_ancestors(anc, t)), x, y)
        vx, vy = lx - sample(el, "x", t), ly - sample(el, "y", t)
        d = math.hypot(vx, vy)
        k = min(1.0, d / (size * 2.0)) / d if d > 1e-6 else 0.0
        key = [t, round(vx * k, 3), round(vy * k, 3)]
        if len(out) >= 2 and out[-1][1:] == key[1:] and out[-2][1:] == key[1:]:
            out[-1] = key
        else:
            out.append(key)
    ctx.lvl(1 if isinstance(target, str) else 3, "look_at")
    if all(k[1:] == out[0][1:] for k in out):
        return [out[0][1], out[0][2]]
    return out


# ── physics ───────────────────────────────────────────────────────────────

def _scale_xy() -> bool:
    from src.gallery.visuals import scene
    return "scale_x" in getattr(scene, "NUMERIC", ())


def _merge(anim: Dict[str, Any], prop: str, keys: List[List[Any]], t0: float, t1: float):
    """Replace keys of ``prop`` inside [t0, t1] by ``keys``."""
    old = norm_keys(anim.get(prop)) if anim.get(prop) is not None else []
    kept = [k for k in old if k[0] < t0 - 1e-6 or k[0] > t1 + 1e-6]
    anim[prop] = sorted(kept + [list(k) for k in keys], key=lambda k: k[0])


def _scale_merge(anim: Dict[str, Any], keys: Dict[str, List[List[Any]]]):
    for prop, ks in keys.items():
        if not ks:
            continue
        _merge(anim, prop, ks, ks[0][0], ks[-1][0])


def _physics(el: Dict[str, Any], ctx: _Ctx, path: str, anc: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Expand an element's physics keys in place; returns elements to draw just before it (dust)."""
    from src import constants as C
    if not any(el.get(k) not in (None, False) for k in ELEMENT_KEYS):
        return []
    before: List[Dict[str, Any]] = []
    fdx, fdy, height = _feet_offset(el)
    eid = str(el.get("id") or path.replace("[", "-").replace("]", "").replace(".", "-"))
    squash_ok = _scale_xy()
    landings: List[Tuple[float, float, float, Dict[str, Any]]] = []
    jumps = _list(el.pop("jump", None))
    cursor = 0.3
    for j, raw in enumerate(jumps):
        jp = f"{path}.jump" + (f"[{j}]" if len(jumps) > 1 else "")
        opt = _jump_opts(raw, jp, height)
        at = opt["at"] if opt["at"] is not None else cursor
        fdx, fdy, _h = _feet_offset(el, at)
        sx, sy = sample(el, "x", at), sample(el, "y", at)
        feet0 = (sx + fdx, sy + fdy)
        feet1 = _jump_target(opt, feet0, ctx, jp, at, anc)
        a = PH.arc(feet0, feet1, at, height=opt["height"], air=opt["air"], hang=opt["hang"], gravity=ctx.gravity,
                   fps=ctx.fps)
        anim = _anim(el)
        t1 = a["t1"]
        _merge(anim, "x", [[k[0], round(k[1] - fdx, 2), k[2]] for k in a["x"]], at, t1)
        _merge(anim, "y", [[k[0], round(k[1] - fdy, 2), k[2]] for k in a["y"]], at, t1)
        later = [k for k in norm_keys(anim.get("x")) + norm_keys(anim.get("y")) if k[0] > t1 + 1e-3]
        if later and j == len(jumps) - 1:
            ctx.notes.append(f"{jp}: keys after the landing ({t1:.2f}s) still apply")
        if opt["squash"] > 0 or opt["stretch"] > 0:
            if squash_ok:
                _scale_merge(anim, PH.squash_keys(at, t1, squash=opt["squash"] if opt["land"] else 0.0,
                                                  stretch=opt["stretch"], anticipate=opt["anticipate"],
                                                  land=opt["land"]))
            else:
                ctx.notes.append(f"{jp}: squash and stretch need scale_x / scale_y (not in this engine yet)")
        if opt["land"] and opt["dust"]:
            landings.append((t1, feet1[0], feet1[1], {"dust": opt["dust"], "squash": 0.0,
                                                      "drop": max(0.0, feet1[1] - a["apex"])}))
        cursor = t1 + 0.46
        ctx.duration = max(ctx.duration, t1 + 0.4)
        ctx.lvl(opt["level"], "jump")
    land = el.pop("land", None)
    if land not in (None, False):
        lo = land if isinstance(land, dict) else {}
        lo = {_snake(k): v for k, v in lo.items()}
        times = lo.get("at")
        if times is None:
            times = PH.landings(norm_keys(_anim(el).get("y")))
            if not times and not jumps:
                ctx.notes.append(f"{path}.land: its y track never comes down to rest; give land.at (seconds)")
        times = [float(x) for x in (times if isinstance(times, list) else [times])]
        sq = _clamp(lo.get("squash"), 0, 0.6, C.CUTOUT_SQUASH)
        dust_opt = lo.get("dust", True)
        for t in times:
            if not jumps or all(abs(t - lt[0]) > 0.05 for lt in landings):
                ldx, ldy, _h = _feet_offset(el, t)
                fx, fy = sample(el, "x", t) + ldx, sample(el, "y", t) + ldy
                if squash_ok:
                    _scale_merge(_anim(el), _land_squash(t, sq))
                landings.append((t, fx, fy, {"dust": dust_opt}))
        ctx.lvl(1 if land is True else 2, "land")
    bounce = el.pop("bounce", None)
    if bounce not in (None, False):
        bo = {_snake(k): v for k, v in (bounce if isinstance(bounce, dict) else {}).items()}
        at = _num(bo.get("at"), 0.0) or 0.0
        fdx, fdy, _h = _feet_offset(el, at)
        sx, sy = sample(el, "x", at), sample(el, "y", at)
        floor = _num(bo.get("floor"))
        floor_feet = (floor if floor is not None else sy + fdy)
        h = _num(bo.get("height"), None if floor is not None else height)
        b = PH.bounce((sx + fdx, sy + fdy), floor_feet, at, times=int(_clamp(bo.get("times"), 0, 12, 3)),
                      decay=_clamp(bo.get("decay"), 0.05, 0.95, C.CUTOUT_BOUNCE_DECAY), gravity=ctx.gravity,
                      fps=ctx.fps, dx=_num(bo.get("dx"), 0.0) or 0.0, height=h)
        anim = _anim(el)
        _merge(anim, "x", [[k[0], round(k[1] - fdx, 2), k[2]] for k in b["x"]], at, b["t1"])
        _merge(anim, "y", [[k[0], round(k[1] - fdy, 2), k[2]] for k in b["y"]], at, b["t1"])
        sq = _clamp(bo.get("squash"), 0, 0.6, C.CUTOUT_SQUASH * 0.7)
        for n, t in enumerate(b["contacts"]):
            if squash_ok and sq > 0:
                last = n == len(b["contacts"]) - 1
                _scale_merge(anim, _land_squash(t, sq * (C.CUTOUT_BOUNCE_DECAY ** n)) if last
                             else _touch_squash(t, b["dwell"], sq * (C.CUTOUT_BOUNCE_DECAY ** n)))
            if bo.get("dust") and n == 0:
                landings.append((t, sample(el, "x", t) + fdx, floor_feet, {"dust": bo.get("dust")}))
        ctx.duration = max(ctx.duration, b["t1"] + 0.3)
        ctx.lvl(1 if bounce is True else 2, "bounce")
    for key in ("settle", "overshoot"):
        st = el.pop(key, None)
        if st in (None, False):
            continue
        so = {_snake(k): v for k, v in (st if isinstance(st, dict) else {}).items()}
        amount = _clamp(so.get("amount", st if isinstance(st, (int, float)) and st is not True else None), 0, 1, 0.15)
        secs = _clamp(so.get("seconds"), 0.05, 3, C.CUTOUT_SETTLE_SECONDS)
        props = so.get("props") or _SETTLE_PROPS
        anim = _anim(el)
        hit = False
        for prop in props:
            if anim.get(prop) is None:
                continue
            ks = norm_keys(anim[prop])
            if len(ks) >= 2:
                anim[prop] = PH.settle(ks, amount=amount, seconds=secs, fps=ctx.fps)
                hit = True
        if not hit:
            ctx.notes.append(f"{path}.{key}: no animated {', '.join(props[:4])} keys to settle")
        ctx.lvl(1 if st is True else 2, "settle")
    look = el.pop("look_at", None)
    if look not in (None, False, ""):
        _look_rotate(el, look, ctx, f"{path}.look_at", anc)
    for n, (t, x, y, opt) in enumerate(landings):
        d = opt.get("dust", True)
        if d in (False, 0, None):
            continue
        dd = {_snake(k): v for k, v in d.items()} if isinstance(d, dict) else {}
        count = (int(dd.get("count") or C.CUTOUT_DUST_PUFFS) if dd else
                 int(d) if isinstance(d, (int, float)) and d is not True else C.CUTOUT_DUST_PUFFS)
        colour = str(dd.get("colour") or dd.get("color") or (d if isinstance(d, str) else C.CUTOUT_DUST_COLOUR))
        drop = opt.get("drop")
        k = math.sqrt(max(0.0, drop) / max(1e-6, C.CUTOUT_DUST_REF_DROP * height)) if drop is not None else 1.0
        size = max(C.CUTOUT_DUST_MIN_PX, min(C.CUTOUT_DUST_MAX_SHARE * height, C.CUTOUT_DUST_SIZE * height * k))
        before += PH.dust(x, y, t, count=count, size=size, seconds=C.CUTOUT_DUST_SECONDS,
                          seed=n, id_prefix=f"{eid}-dust{n}", colour=colour)
        ctx.duration = max(ctx.duration, t + C.CUTOUT_DUST_SECONDS * 1.3)
    if (landings or jumps or bounce not in (None, False)) and squash_ok and el.get("origin") is None:
        el["origin"] = "bottom"
    return before


def _touch_squash(t: float, dwell: float, sq: float) -> Dict[str, List[List[Any]]]:
    """A bounce's touch: round as it reaches the floor, flattest half-way through the dwell, round again as it
    leaves (the squash is drawn only while it is on the floor)."""
    sy = [(max(0.0, t - 1e-3), 1.0, "out"), (t + dwell / 2, 1 - sq, "in_out"), (t + dwell, 1.0, "out")]
    return {"scale_y": [[round(a, 4), round(v, 3), e] for a, v, e in sy],
            "scale_x": [[round(a, 4), round(1 / max(0.2, v), 3), e] for a, v, e in sy]}


def _land_squash(t: float, sq: float) -> Dict[str, List[List[Any]]]:
    sy = [(max(0.0, t - 0.04), 1.0, "out"), (t + 0.06, 1 - sq, "out"), (t + 0.18, 1 + sq * 0.25, "in_out"),
          (t + 0.32, 1.0, "in_out")]
    return {"scale_y": [[round(a, 3), round(v, 3), e] for a, v, e in sy],
            "scale_x": [[round(a, 3), round(1 / max(0.2, v), 3), e] for a, v, e in sy]}


def _clamp(v: Any, lo: float, hi: float, default: float) -> float:
    n = _num(v)
    if n is None:
        return default
    return max(lo, min(hi, n))


def _jump_opts(raw: Any, path: str, height: float) -> Dict[str, Any]:
    from src import constants as C
    level = 1
    if raw is True or raw is None:
        raw = {}
    if isinstance(raw, str):
        name = _snake(raw)
        if name not in C.CUTOUT_JUMP_HEIGHTS:
            raise ValueError(f"{path}: unknown jump {raw!r}; one of {', '.join(C.CUTOUT_JUMP_HEIGHTS)}, true, or "
                             "{\"to\": [x, y], \"height\": px, \"at\": s}")
        raw = {"preset": name}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: true, a name ({', '.join(C.CUTOUT_JUMP_HEIGHTS)}) or {{\"to\": [x, y] | "
                         "\"<id>\" | dx, \"height\", \"at\", \"air\", \"hang\", \"land\", \"squash\", \"dust\"}")
    low = {_snake(k): v for k, v in raw.items()}
    known = {"preset", "size", "at", "start", "to", "dx", "dy", "height", "air", "hang", "land", "squash", "stretch",
             "dust", "anticipate"}
    bad = [k for k in low if k not in known]
    if bad:
        raise ValueError(f"{path}: unknown key {bad[0]!r}; jump keys: {', '.join(sorted(known))}")
    preset = _snake(low.get("preset") or low.get("size") or "jump")
    if preset not in C.CUTOUT_JUMP_HEIGHTS:
        raise ValueError(f"{path}.preset: one of {', '.join(C.CUTOUT_JUMP_HEIGHTS)}")
    if len(low) > (1 if "preset" in low else 0):
        level = 2
    if isinstance(low.get("to"), list) or low.get("at") is not None:
        level = 3
    h = _num(low.get("height"))
    if h is None:
        h = height * C.CUTOUT_JUMP_HEIGHTS[preset]
    land = low.get("land", True)
    return {"at": _num(low.get("at", low.get("start"))), "to": low.get("to"), "dx": _num(low.get("dx")),
            "dy": _num(low.get("dy"), 0.0), "height": max(0.0, h), "air": _num(low.get("air")),
            "hang": _clamp(low.get("hang"), 0, 0.9, 0.15), "land": bool(land),
            "squash": _clamp(low.get("squash"), 0, 0.6, C.CUTOUT_SQUASH),
            "stretch": _clamp(low.get("stretch"), 0, 0.6, C.CUTOUT_STRETCH),
            "dust": low.get("dust", True), "anticipate": bool(low.get("anticipate", True)),
            "level": level, "preset": preset}


def _jump_target(opt: Dict[str, Any], feet0: Tuple[float, float], ctx: _Ctx, path: str, at: float,
                 anc: Optional[List[Dict[str, Any]]] = None) -> Tuple[float, float]:
    to = opt["to"]
    if isinstance(to, str):
        if to not in ctx.by_id:
            raise ValueError(f"{path}.to: no element with id {to!r}; ids: {', '.join(list(ctx.by_id)[:15])}")
        p = world_point(ctx, to, at, where="top")
        return _apply(_inv(_ancestors(anc or [], at)), p[0], p[1])
    if isinstance(to, (list, tuple)):
        if len(to) != 2 or not all(_num(v) is not None for v in to):
            raise ValueError(f"{path}.to: [x, y] (where the feet land), an element id, or use dx")
        return float(to[0]), float(to[1])
    if to is not None:
        raise ValueError(f"{path}.to: [x, y] (where the feet land), an element id, or use dx")
    dx = opt["dx"] if opt["dx"] is not None else 0.0
    return feet0[0] + dx, feet0[1] + (opt["dy"] or 0.0)


def _look_rotate(el: Dict[str, Any], look: Any, ctx: _Ctx, path: str, anc: List[Dict[str, Any]]):
    lo = {_snake(k): v for k, v in look.items()} if isinstance(look, dict) else {"target": look}
    rest = _num(lo.get("rest"), 0.0) or 0.0
    limit = lo.get("limit")
    if limit is not None and not (isinstance(limit, (list, tuple)) and len(limit) == 2):
        raise ValueError(f"{path}.limit: [min, max] degrees")
    dur = max(ctx.duration, 1.0)
    step = max(1.0 / ctx.fps, 1 / 15)
    pts = _target_keys(lo.get("target"), ctx, path, dur, step)
    keys = []
    for t, x, y in pts:
        lx, ly = _apply(_inv(_ancestors(anc, t)), x, y)
        rot = IK.look_at((sample(el, "x", t), sample(el, "y", t)), (lx, ly), rest=rest, limit=limit)
        key = [t, round(rot, 2), "linear"]
        if len(keys) >= 2 and keys[-1][1] == key[1] and keys[-2][1] == key[1]:
            keys[-1] = key
        else:
            keys.append(key)
    anim = _anim(el)
    if all(k[1] == keys[0][1] for k in keys):
        keys = keys[:1]
    if len(keys) == 1:
        el["rotate"] = keys[0][1]
        anim.pop("rotate", None)
    else:
        anim["rotate"] = keys
    if el.get("origin") is None:
        el["origin"] = "xy" if _scale_xy() else [_static(el, "x"), _static(el, "y")]
    ctx.lvl(1 if isinstance(lo.get("target"), str) else 3, "look_at")


# ── scene IK ──────────────────────────────────────────────────────────────

def _chain(item: Dict[str, Any], ctx: _Ctx, path: str):
    chain = item.get("chain")
    if not isinstance(chain, list) or len(chain) < 2:
        raise ValueError(f"{path}.chain: joint group ids root first, end last (at least 2), e.g. "
                         "[\"thigh\", \"shin\", \"foot\"]")
    els = []
    for j, cid in enumerate(chain):
        hit = ctx.by_id.get(str(cid))
        if hit is None:
            raise ValueError(f"{path}.chain[{j}]: no element with id {cid!r}; ids: {', '.join(list(ctx.by_id)[:15])}")
        els.append(hit)
    for j in range(1, len(els)):
        if els[j - 1][0] not in els[j][1]:
            raise ValueError(f"{path}.chain[{j}]: {chain[j]!r} is not inside {chain[j - 1]!r}; a chain is nested "
                             "joint groups, each inside the previous")
    root_el, root_anc = els[0]
    joints = []
    x = y = 0.0
    prev = None
    for j, (el, _anc) in enumerate(els):
        if j == 0:
            x, y = _static(el, "x"), _static(el, "y")
        else:
            between = els[j][1][els[j][1].index(els[j - 1][0]) + 1:]
            x += sum(_static(a, "x") for a in between) + _static(el, "x")
            y += sum(_static(a, "y") for a in between) + _static(el, "y")
        joints.append({"name": str(chain[j]), "parent": prev, "x": x, "y": y})
        prev = str(chain[j])
    skel = IK.Skeleton(joints)
    return [str(c) for c in chain], [e for e, _a in els], root_anc, skel


def _root_keys(root_el: Dict[str, Any], root_anc, ctx: _Ctx, dur: float, step: float):
    rx, ry = _static(root_el, "x"), _static(root_el, "y")
    xs, ys = [], []
    n = max(1, int(math.ceil(dur / step)))
    for i in range(n + 1):
        t = min(dur, i * step)
        wx, wy = _apply(_ancestors(root_anc, t), sample(root_el, "x", t), sample(root_el, "y", t))
        xs.append([round(t, 3), round(wx - rx, 2), "linear"])
        ys.append([round(t, 3), round(wy - ry, 2), "linear"])
    return {"x": xs, "y": ys}


def _scene_ik(item: Any, ctx: _Ctx, path: str):
    if not isinstance(item, dict):
        raise_list(ctx, f"{path}: expected {{\"chain\": [ids], \"target\": \"<id>\" | [x, y] | [[t, x, y]], "
                        "\"bend\": 1 | -1}")
        return
    try:
        names, els, root_anc, skel = _chain(item, ctx, path)
        dur = max(ctx.duration, 1.0)
        step = 1.0 / ctx.fps
        pts = _target_keys(item.get("target"), ctx, path + ".target", dur, step)
        bend = item.get("bend")
        bend = None if bend is None else (1 if _num(bend, 1) >= 0 else -1)
        rootk = _root_keys(els[0], root_anc, ctx, dur, step)
        rot_keys = {n: norm_keys(_anim(e).get("rotate")) or [[0, _static(e, "rotate"), ""]]
                    for n, e in zip(names, els)}
        out = {n: [] for n in names[:-1]}
        n_s = max(1, int(math.ceil(dur / step)))
        for i in range(n_s + 1):
            t = min(dur, i * step)
            tgt = _interp_pts(pts, t)
            rot, root = IK.pose_at(rot_keys, rootk, t)
            solved = skel.solve(names, tgt, rot, root, bend=bend)
            for n in names[:-1]:
                out[n].append([round(t, 3), round(solved[n], 2), "linear"])
        for n, e in zip(names[:-1], els[:-1]):
            _anim(e)["rotate"] = out[n]
            _joint_origin(e)
        ctx.lvl(1 if isinstance(item.get("target"), str) else 3, "ik")
    except (IK.IKError, ValueError) as exc:
        raise_list(ctx, str(exc) if str(exc).startswith(path) else f"{path}: {exc}")


def _scene_plant(item: Any, ctx: _Ctx, path: str):
    if not isinstance(item, dict):
        raise_list(ctx, f"{path}: expected {{\"chain\": [ids], \"contacts\": [[t0, t1], ...] | \"auto\", "
                        "\"ground\": y}")
        return
    try:
        names, els, root_anc, skel = _chain(item, ctx, path)
        dur = max(ctx.duration, 1.0)
        step = 1.0 / ctx.fps
        rootk = _root_keys(els[0], root_anc, ctx, dur, step)
        rot_keys = {n: norm_keys(_anim(e).get("rotate")) or [[0, _static(e, "rotate"), ""]]
                    for n, e in zip(names, els)}
        ground = _num(item.get("ground"))
        contacts = item.get("contacts", "auto")
        if contacts == "auto" or contacts is None:
            if ground is None:
                raise ValueError(f"{path}.ground: contacts \"auto\" needs the ground line y (scene px)")
            contacts = IK.contacts_from(skel, names[-1], rot_keys, rootk, ground=ground, fps=ctx.fps,
                                        duration=dur)
        elif not (isinstance(contacts, list) and all(isinstance(c, (list, tuple)) and len(c) == 2
                                                     for c in contacts)):
            raise ValueError(f"{path}.contacts: [[t0, t1], ...] seconds the foot is down, or \"auto\"")
        keys = IK.plant(skel, names, rot_keys, rootk, contacts, ground=ground, fps=ctx.fps, duration=dur)
        for n, e in zip(names[:-1], els[:-1]):
            _anim(e)["rotate"] = keys[n]
            _joint_origin(e)
        ctx.lvl(2 if item.get("contacts") in (None, "auto") else 3, "plant")
    except (IK.IKError, ValueError) as exc:
        raise_list(ctx, str(exc) if str(exc).startswith(path) else f"{path}: {exc}")


def _joint_origin(e: Dict[str, Any]):
    """A joint group turns about its own x, y."""
    if e.get("origin") is None and e.get("pivot") is None:
        e["origin"] = "xy" if _scale_xy() else [_static(e, "x"), _static(e, "y")]


def raise_list(ctx: _Ctx, msg: str):
    ctx.errors.append(msg)


def _interp_pts(pts: List[Tuple[float, float, float]], t: float) -> Tuple[float, float]:
    if t <= pts[0][0]:
        return pts[0][1], pts[0][2]
    for i in range(1, len(pts)):
        if t <= pts[i][0]:
            t0, x0, y0 = pts[i - 1]
            t1, x1, y1 = pts[i]
            u = (t - t0) / (t1 - t0) if t1 > t0 else 1.0
            return x0 + (x1 - x0) * u, y0 + (y1 - y0) * u
    return pts[-1][1], pts[-1][2]


def describe() -> str:
    from src import constants as C
    presets = "|".join(C.CUTOUT_JUMP_HEIGHTS)
    return "\n".join([
        "Cutout touches (any scene element; layered: L1 names, L2 params, L3 keys):",
        f"  jump: L1 true | {presets}; L2 {{height px, air s, hang 0-0.9, squash 0-0.6, stretch, dust true|false|"
        "count, land, anticipate}; L3 {at s, to [x, y] (where the feet land) | \"<id>\" (lands on top of it) | "
        "dx, dy}; a list = several jumps (each after the last landing). Gravity arc, take-off squash, stretch, "
        "landing squash, dust.",
        "  land: L1 true (squash + dust wherever its y track comes down and stops); L2 {squash, dust}; L3 "
        "{at: s | [s, ...]}.",
        "  bounce: L1 true (hops in place, each half as high); L2 {floor y, times, decay, height, dx, squash, "
        "dust}; L3 {at}.",
        "  settle (or overshoot): L1 true; L2 amount 0-1 | {amount, seconds, props}: springs past each key and "
        "settles.",
        "  look_at: L1 \"<id>\" (turns toward it); L2 {target, rest (deg the part faces at rotate 0), limit "
        "[min, max]}; L3 [x, y] | [[t, x, y], ...]. On a face: pupils follow.",
        "Scene keys: ik [{chain: [joint group ids root -> end], target: \"<id>\" | [x, y] | [[t, x, y]], bend 1|-1}] "
        "(two joints solved exactly, longer chains FABRIK); plant [{chain, contacts: [[t0, t1]] | \"auto\", ground "
        "y}] keeps a foot still while it is down. Chains are nested joint groups (group x, y = the joint, origin "
        "\"xy\").",
    ])
