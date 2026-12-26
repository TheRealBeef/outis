"""Storyboard ``states`` -> plain scene elements with tracks.

``{"states": [{"t": 0, "elements": [...]}, {"t": 2, "elements": [...]}], "elements": [...always shown]}``.
Elements with the same ``id`` in consecutive states tween (numbers and colours) over ``transition`` seconds
before the next state's time; an id that appears fades in, one that goes fades out; a changed type, text, icon,
path or children cross-fades (old out, new in). Elements without an id belong to their state only.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals.schema import VisualError

_TWEEN = ("x", "y", "x2", "y2", "w", "h", "r", "size", "opacity", "scale", "rotate", "reveal", "stroke_width",
          "frame", "value", "fill", "stroke", "colour")
_SKIP = ("id", "animate", "_path", "ease")
_ALIASES = {"color": "colour", "width": "w", "height": "h", "radius": "r", "cx": "x", "cy": "y", "x1": "x",
            "y1": "y", "rotation": "rotate", "angle": "rotate", "alpha": "opacity", "font_size": "size",
            "line_width": "stroke_width", "linewidth": "stroke_width", "kind": "type", "keys": "animate",
            "tracks": "animate", "animation": "animate", "easing": "ease", "label": "text", "content": "text"}


def _snake(k: Any) -> str:
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", str(k or "").strip())
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _norm(el: Dict[str, Any]) -> Dict[str, Any]:
    out = {}
    for k, v in el.items():
        key = _snake(k)
        out[_ALIASES.get(key, key)] = v
    if str(out.get("type", "")).lower() == "text" and "w" in out:
        out["width"] = out.pop("w")
    return out


def _discrete(el: Dict[str, Any]) -> str:
    return json.dumps({k: v for k, v in el.items() if k not in _TWEEN and k not in _SKIP}, sort_keys=True,
                      default=str)


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def is_storyboard(fields: Dict[str, Any]) -> bool:
    return isinstance(fields, dict) and any(_snake(k) == "states" for k in fields)


_STATE_KEYS = ("t", "at", "time", "transition", "ease", "elements")


def compile_states(fields: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Scene fields (``states`` replaced by ``elements`` + ``duration``), notes. VisualError with paths."""
    from src.constants import VISUAL_STORYBOARD_STEP, VISUAL_STORYBOARD_TRANSITION
    low = {_snake(k): v for k, v in fields.items()}
    states = low.get("states")
    errors: List[str] = []
    if not isinstance(states, list) or not states:
        raise VisualError('states: expected a list like [{"t": 0, "elements": [...]}, {"t": 2, "elements": '
                          '[...]}] (same id in two states = it moves / changes between them)')

    def fnum(path, v, default, lo=0.0):
        if v is None or v == "":
            return default
        n = _num(v)
        if n is None or n < lo:
            errors.append(f"{path}: expected a number >= {lo:g} (seconds), got {v!r}")
            return default
        return n

    step = fnum("step", low.get("step"), VISUAL_STORYBOARD_STEP, 0.05)
    base_tr = fnum("transition", low.get("transition"), None)
    base_ease = str(low.get("ease") or "in_out")
    times: List[float] = []
    trs: List[float] = []
    eases: List[str] = []
    for k, st in enumerate(states):
        p = f"states[{k}]"
        if not isinstance(st, dict):
            errors.append(f'{p}: a state is an object like {{"t": 1.5, "elements": [...]}}')
            st = {}
            states[k] = st
        sl = {_snake(a): b for a, b in st.items()}
        for a in sl:  # An unknown state key is an error, never dropped
            if a not in _STATE_KEYS:
                from src.gallery.visuals.words import close
                errors.append(f"{p}.{a}: unknown state key; use {', '.join(_STATE_KEYS)}" + close(a, _STATE_KEYS, 0.72))
        t = fnum(p + ".t", sl.get("t", sl.get("at", sl.get("time"))), None)
        if t is None:
            t = (times[-1] + step) if times else 0.0
        if times and t <= times[-1]:
            errors.append(f"{p}.t: {t:g}s is not after states[{k - 1}] ({times[-1]:g}s); times must increase")
            t = times[-1] + step
        gap = t - times[-1] if times else 0.0
        tr = fnum(p + ".transition", sl.get("transition"), base_tr)
        tr = min(VISUAL_STORYBOARD_TRANSITION if tr is None else tr, gap) if times else 0.0
        times.append(t)
        trs.append(tr)
        eases.append(str(sl.get("ease") or base_ease))
        els = sl.get("elements")
        if not isinstance(els, list):
            errors.append(f"{p}.elements: required, a list of elements (give the ones that change an id)")
    if errors:
        raise VisualError("Invalid storyboard:\n- " + "\n- ".join(errors[:12]))

    seen: Dict[str, List[Tuple[int, Dict[str, Any], str]]] = {}
    order: List[str] = []
    for k, st in enumerate(states):
        els = {_snake(a): b for a, b in st.items()}.get("elements") or []
        last_here: Optional[str] = None
        ids_here = set()
        for j, raw in enumerate(els):
            p = f"states[{k}].elements[{j}]"
            if not isinstance(raw, dict):
                errors.append(f"{p}: an element is an object with a type")
                continue
            el = _norm(raw)
            eid = str(el.get("id") or "")
            if not eid:
                eid = f"_s{k}e{j}"
            elif eid in ids_here:
                errors.append(f"{p}.id: {eid!r} twice in this state; ids are unique per state")
                continue
            ids_here.add(eid)
            if eid not in seen:
                seen[eid] = []
                at = order.index(last_here) + 1 if last_here in order else len(order)
                order.insert(at, eid)
            seen[eid].append((k, el, p))
            last_here = eid
    if errors:
        raise VisualError("Invalid storyboard:\n- " + "\n- ".join(errors[:12]))

    last = len(states) - 1
    hold = fnum("hold", low.get("hold"), step)
    duration = _num(low.get("duration")) if low.get("duration") not in (None, "") else times[-1] + hold
    out_els: List[Dict[str, Any]] = []
    for eid in order:
        apps = seen[eid]
        segs: List[List[Tuple[int, Dict[str, Any], str]]] = []
        for app in apps:
            if segs and segs[-1][-1][0] == app[0] - 1 and _discrete(segs[-1][-1][1]) == _discrete(app[1]):
                segs[-1].append(app)
            else:
                segs.append([app])
        for si, seg in enumerate(segs):
            out_els.append(_segment(eid, si, seg, times, trs, eases, last))
    scene = {k: v for k, v in fields.items() if _snake(k) not in ("states", "step", "transition", "hold", "ease")}
    base = [e for e in (scene.pop("elements", None) or [])] if isinstance(scene.get("elements"), list) else []
    scene["elements"] = base + out_els
    scene["duration"] = duration
    return scene, [f"storyboard: {len(states)} states, {len(order)} ids, {duration:g}s"]


def _segment(eid: str, si: int, seg, times, trs, eases, last: int) -> Dict[str, Any]:
    k0, first, path = seg[0]
    el = copy.deepcopy(first)
    el["_path"] = path
    if eid.startswith("_s"):
        el.pop("id", None)
    else:
        el["id"] = eid if si == 0 else f"{eid}~{si + 1}"
    tracks: Dict[str, List[list]] = {}
    own = el.pop("animate", None)
    if isinstance(own, dict):
        for prop, keys in own.items():
            shifted = _shift_keys(keys, times[k0])
            if shifted is not None:
                tracks[_ALIASES.get(_snake(prop), _snake(prop))] = shifted
    props = [p for p in _TWEEN if any(p in e for _k, e, _p in seg)]
    for prop in props:
        vals = []
        cur = first.get(prop, _default(first.get("type"), prop))
        for k, e, _p in seg:
            cur = e.get(prop, cur)
            vals.append((k, cur))
        if all(v == vals[0][1] for _k, v in vals) or vals[0][1] is None:
            if vals[0][1] is None:
                start = next((v for _k, v in vals if v is not None), None)
                if start is not None:
                    el[prop] = start
            continue
        keys = [[times[vals[0][0]], vals[0][1]]]
        for (_ka, va), (kb, vb) in zip(vals, vals[1:]):
            if va == vb:
                continue
            keys.append([times[kb] - trs[kb], va, eases[kb]])
            keys.append([times[kb], vb])
        tracks.setdefault(prop, [])
        tracks[prop] = sorted(tracks[prop] + keys, key=lambda q: _num(q[0]) or 0.0)
        el[prop] = vals[0][1]
    op = _num(el.get("opacity"))
    op = 1.0 if op is None else op
    fade: List[list] = []
    k_end = seg[-1][0]
    if k0 > 0:
        fade += [[times[k0] - trs[k0], 0.0, eases[k0]], [times[k0], op]]
    if k_end < last:
        nxt = k_end + 1
        end_op = _num(seg[-1][1].get("opacity"))
        end_op = op if end_op is None else end_op
        fade += [[times[nxt] - trs[nxt], end_op, eases[nxt]], [times[nxt], 0.0]]
    if fade:
        if "opacity" in tracks:
            body = [q for q in tracks["opacity"] if (k0 == 0 or _num(q[0]) >= times[k0])
                    and (k_end == last or _num(q[0]) <= times[k_end + 1] - trs[k_end + 1])]
            tracks["opacity"] = sorted(fade + body, key=lambda q: _num(q[0]) or 0.0)
        else:
            tracks["opacity"] = sorted(fade, key=lambda q: _num(q[0]) or 0.0)
    if tracks:
        el["animate"] = tracks
    return el


def _default(etype: Any, prop: str) -> Any:
    """Scene default for ``prop`` (None when required / unset), so a prop first given later tweens from it."""
    from src.gallery.visuals.scene import _COMMON, _TYPE_ALIASES, REQ, SHAPES
    kind = _snake(etype)
    spec = {**_COMMON, **SHAPES.get(_TYPE_ALIASES.get(kind, kind), {})}
    val = spec.get(prop)
    return None if val is REQ else val


def _shift_keys(keys: Any, dt: float) -> Optional[List[list]]:
    if isinstance(keys, dict):
        keys = [[a, b] for a, b in keys.items()]
    if not isinstance(keys, list):
        return None
    out = []
    for key in keys:
        if isinstance(key, (list, tuple)) and len(key) in (2, 3) and _num(key[0]) is not None:
            out.append([_num(key[0]) + dt, *key[1:]])
        elif isinstance(key, dict):
            low = {_snake(a): b for a, b in key.items()}
            t = _num(low.get("t", low.get("at", low.get("time"))))
            if t is not None:
                out.append({**{k: v for k, v in key.items() if _snake(k) not in ("t", "at", "time")}, "t": t + dt})
        else:
            out.append(key)
    return out
