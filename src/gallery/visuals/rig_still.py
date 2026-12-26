"""A still picture of posed rigs (recipe ``cutout`` with ``still``).

``still: true`` freezes the cutout at the end of its beats (a held ``do: "pose"`` shows as posed); ``still: <s>``
at that time. Every animate track is read at that moment and dropped, faces lose blinks / expression changes, so
the scene renders one frame (PNG / WebP still, vector when the content is vector)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


def wants(low: Dict[str, Any]) -> bool:
    v = low.get("still")
    return v is not None and v is not False and v != ""


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _last_key(els: List[Dict[str, Any]]) -> float:
    t = 0.0
    for e in els:
        for keys in (e.get("animate") or {}).values():
            if isinstance(keys, list) and keys and isinstance(keys[-1], (list, tuple)):
                t = max(t, _num(keys[-1][0]) or 0.0)
        t = max(t, _last_key(e.get("children") or []))
    return t


def _at(keys: List[Any], t: float) -> Any:
    from src.gallery.visuals.scene import ease
    pts = [k for k in keys if isinstance(k, (list, tuple)) and len(k) >= 2]
    if not pts:
        return None
    if t <= pts[0][0]:
        return pts[0][1]
    for (t0, v0, *r0), (t1, v1, *_r1) in zip(pts, pts[1:]):
        if t0 <= t <= t1:
            if not isinstance(v0, (int, float)) or not isinstance(v1, (int, float)) or t1 <= t0:
                return v1 if t >= t1 else v0
            u = ease((r0[0] if r0 else "linear") or "linear", (t - t0) / (t1 - t0))
            return v0 + (v1 - v0) * u
    return pts[-1][1]


def _live_at(src: str, t: float) -> Any:
    """A maths-of-t prop (drifting clouds) read at t; other strings stay as they are."""
    from src.gallery.visuals.expr import ExprError, compile_expr
    try:
        ex = compile_expr(src, ("t",))
        return round(ex.eval({"t": t}), 3)
    except (ExprError, ValueError, TypeError, SyntaxError):
        return src


def _freeze(e: Dict[str, Any], t: float) -> Dict[str, Any]:
    out = dict(e)
    for prop in ("x", "y", "rotate", "scale", "scale_x", "scale_y", "opacity"):
        if isinstance(out.get(prop), str):
            out[prop] = _live_at(out[prop], t)
    for prop, keys in (out.pop("animate", None) or {}).items():
        if isinstance(keys, list):
            val = _at(keys, t)
            if val is not None:
                out[prop] = round(val, 3) if isinstance(val, float) else val
    if out.get("type") == "face":
        out["blink"] = False
        exprs = out.pop("expressions", None)
        if isinstance(exprs, list):
            cur = None
            for row in exprs:
                if isinstance(row, (list, tuple)) and len(row) >= 2 and (_num(row[0]) or 0.0) <= t:
                    cur = row[1]
            if cur is not None:
                out["expression"] = cur
        for k in ("say", "line", "lipsync", "visemes", "look_at"):
            out.pop(k, None)
    if isinstance(out.get("children"), list):
        out["children"] = [_freeze(c, t) for c in out["children"] if isinstance(c, dict)]
    return out


def _freeze_camera(staged: Any, t: float) -> None:
    """Numeric camera keys (the auto pan) read at the still's moment; shake dropped (a still does not move)."""
    cam = staged.get("camera") if isinstance(staged, dict) else None
    if not isinstance(cam, dict):
        return
    cam.pop("shake", None)
    keys = cam.get("keys")
    if not isinstance(keys, list) or not keys or not all(isinstance(k, dict) for k in keys):
        return
    if any(k.get(f) not in (None, "") for k in keys for f in ("framing", "shot", "subject", "follow", "cut")):
        return
    one: Dict[str, Any] = {"t": 0.0}
    from src.constants import CAMERA_KEY_LENGTH_SECONDS
    for prop in ("x", "y", "zoom", "rotate"):
        pts: List[List[float]] = []
        for k in keys:
            if not isinstance(k.get(prop), (int, float)):
                continue
            t0 = _num(k.get("t")) or 0.0
            ln = _num(k.get("length"))
            ln = CAMERA_KEY_LENGTH_SECONDS if ln is None else ln
            if t0 <= 1e-9 and k.get("length") is None:
                ln = 0.0
            if pts and t0 > pts[-1][0]:
                pts.append([t0, pts[-1][1]])
            pts.append([t0 + ln, k[prop]])
        val = _at(pts, t) if pts else None
        if val is not None:
            one[prop] = round(val, 3)
    cam["keys"] = [one]


def freeze(v_recipe, fr: Dict[str, Any], els: List[Dict[str, Any]], duration: float
           ) -> Tuple[List[Dict[str, Any]], float]:
    """The cutout's elements at one moment (no tracks)."""
    raw = v_recipe.low.get("still")
    t = _num(raw)
    end = _last_key(els) or duration
    if t is None:
        main = _num(getattr(v_recipe, "main_end", None))
        t = max(0.0, main - 0.02) if main else end
    t = max(0.0, min(t, end))
    out = [_freeze(e, t) for e in els]
    _freeze_camera(getattr(v_recipe, "staged", None), t)
    cast = getattr(v_recipe, "cast_phrase", "")
    v_recipe.summary = f"cutout still of {cast}" if cast else \
        (v_recipe.summary or "cutout").replace("cutout animation", "cutout still")
    if not fr.get("alt") and v_recipe.summary:
        fr["alt"] = f"Still: {v_recipe.summary}."
    v_recipe.notes.append(f"still at {t:g} s (still: <seconds> picks another moment).")
    return out, duration
