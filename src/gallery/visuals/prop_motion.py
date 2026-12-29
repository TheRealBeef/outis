"""Ground shadow option, emitter parts (falling rain / snow, rising steam / smoke), glow drawings and an item's
default sheet motion. Pure: no storage (the app setting is read through ``src.settings.read``).

Ground shadow (``shadow``): true (no change) | false (none) | "ellipse" | "long" | "none" |
{on, kind, opacity, size, softness}. Layers, later wins per key: the Visuals setting ``visual_shadow`` (unless
"style"), the style sheet's ``render.ground_shadow`` (when the setting is "style"), the scene's ``shadow``, the
item's own (asset ``shadow``, its items-table row, else ``ASSET_SHADOW_RULES`` by subgroup / kind / tags), the
character's ``shadow``. ``on: true`` turns a "none" into an ellipse.

Emitter part (rig part ``emit``): "rain" | "snow" | "steam" (aliases smoke, drops ...) or {preset, dir down | up,
copies, period, distance (x the part's drawn height), drift, grow, fade}. ``expand(rig)`` adds the copies (each a
phase later); ``emit_pose(rig, pose, t)`` moves them every frame (fall or rise, wrap round, fade in and out).
"""
from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals.words import close as _close, snake as _snake

_SHADOW_KEYS = ("on", "kind", "opacity", "size", "softness")


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


# ── ground shadow ─────────────────────────────────────────────────────────

def shadow_spec(raw: Any, where: str = "shadow") -> Tuple[Dict[str, Any], List[str]]:
    """(partial spec {on, kind, opacity, size, softness}, errors) of one ``shadow`` value."""
    if raw is None or raw is True or raw == "":
        return {}, []
    if raw is False:
        return {"kind": "none"}, []
    if isinstance(raw, str):
        k = _snake(raw)
        if k in ("auto", "default", "style", "true", "yes", "on"):
            return ({"on": True} if k in ("true", "yes", "on") else {}), []
        if k in ("off", "false", "no"):
            return {"kind": "none"}, []
        if k in C.ASSET_SHADOW_KINDS:
            return {"kind": k}, []
        return {}, [f"{where}: true, false, {', '.join(C.ASSET_SHADOW_KINDS)} or {{kind, opacity, size, softness}}"
                    + _close(k, C.ASSET_SHADOW_KINDS)]
    if not isinstance(raw, dict):
        return {}, [f"{where}: true, false, a kind ({', '.join(C.ASSET_SHADOW_KINDS)}) or "
                    "{on, kind, opacity, size, softness}"]
    low = {_snake(k): v for k, v in raw.items()}
    out: Dict[str, Any] = {}
    errs = [f"{where}.{k}: unknown key; use {', '.join(_SHADOW_KEYS)}" + _close(k, _SHADOW_KEYS)
            for k in low if k not in _SHADOW_KEYS]
    if "on" in low:
        if isinstance(low["on"], bool):
            out["on"] = low["on"]
            if not low["on"]:
                out["kind"] = "none"
        else:
            errs.append(f"{where}.on: true or false")
    if low.get("kind") not in (None, ""):
        k = _snake(low["kind"])
        if k in C.ASSET_SHADOW_KINDS:
            out["kind"] = k if out.get("on") is not False else "none"
        else:
            errs.append(f"{where}.kind: one of {', '.join(C.ASSET_SHADOW_KINDS)}" + _close(k, C.ASSET_SHADOW_KINDS))
    for k, lo, hi in (("opacity", 0.0, 1.0), ("size", *C.ASSET_SHADOW_SIZE_RANGE), ("softness", 0.0, 1.0)):
        if low.get(k) is None:
            continue
        n = _num(low[k])
        if n is None or not lo <= n <= hi:
            errs.append(f"{where}.{k}: a number {lo:g}-{hi:g}")
        else:
            out[k] = n
    return out, errs


def _rule_hit(rule: Dict[str, Any], meta: Dict[str, Any], rig: Dict[str, Any]) -> bool:
    if rule.get("subgroup") and _snake(meta.get("subgroup") or "") != _snake(rule["subgroup"]):
        return False
    if rule.get("kinds") and _snake(meta.get("kind") or "") not in rule["kinds"]:
        return False
    if rule.get("tags"):
        tags = {_snake(t) for t in meta.get("tags") or ()}
        if not tags & {_snake(t) for t in rule["tags"]}:
            return False
    if rule.get("emit") and not emitters(rig):
        return False
    if rule.get("glow") and not (glow_state(rig) or glows_at_rest(rig)):
        return False
    if rule.get("group") and _snake(meta.get("group") or "") != _snake(rule["group"]):
        return False
    if rule.get("subgroups") and _snake(meta.get("subgroup") or "") not in {_snake(x) for x in rule["subgroups"]}:
        return False
    if rule.get("templates"):
        from src.gallery.visuals import assets as AS
        if AS.template_of(rig) not in rule["templates"]:
            return False
    if rule.get("ids") and _snake(meta.get("id") or "") not in rule["ids"]:
        return False
    if rule.get("plans"):
        from src.gallery.visuals import assets as AS
        if AS.plan_of(rig) not in rule["plans"]:
            return False
    if rule.get("legs") is not None:
        from src.gallery.visuals import rigs as R
        if rig.get("kind") != "biped" or R.drawn_legs(rig) != rule["legs"]:
            return False
    if rule.get("floats"):
        from src.gallery.visuals import rigs as R
        if R.stands(rig):
            return False
    if rule.get("layers"):
        from src.gallery.visuals import assets as AS
        if AS.layer_of(rig) not in rule["layers"]:
            return False
    return True


def item_shadow(rig: Dict[str, Any]) -> Dict[str, Any]:
    """The item's own shadow default: asset ``shadow``, its items-table row, else the first matching
    ``ASSET_SHADOW_RULES`` row (sky & weather props and water craft: none)."""
    meta = (rig or {}).get("asset") or {}
    if not meta:
        return {}
    for raw in (meta.get("shadow"), _row(meta).get("shadow")):
        if raw is not None:
            return shadow_spec(raw)[0]
    for rule in C.ASSET_SHADOW_RULES:
        if _rule_hit(rule, meta, rig):
            return shadow_spec(rule["shadow"])[0]
    return {}


def _row(meta: Dict[str, Any]) -> Dict[str, Any]:
    if not meta.get("id"):
        return {}
    from src.gallery.visuals import assets as AS
    return AS.item_row(meta["id"])


def app_shadow() -> Dict[str, Any]:
    """The Visuals setting ``visual_shadow`` (style = no change)."""
    try:
        from src.settings.read import setting_choice
        got = setting_choice("visual_shadow", C.ASSET_SHADOW_SETTING_CHOICES)
    except Exception:
        got = None
    got = got or C.ASSET_SHADOW_SETTING_DEFAULT
    return {} if got == "style" else {"kind": got}


def resolve_shadow(rig: Dict[str, Any], scene: Any = None, char: Any = None) -> Dict[str, Any]:
    """{kind, opacity, size, softness} for one character: app setting < style sheet < scene < item < character."""
    from src.gallery.visuals import rig_render as RR
    style_kind = RR.options(rig).get("ground_shadow") or "ellipse"
    app = app_shadow()
    out: Dict[str, Any] = {"kind": style_kind if not app else app["kind"]}
    if app and (rig.get("render") or {}).get("ground_shadow"):  # the rig's own render wins over the app
        out["kind"] = rig["render"]["ground_shadow"]
    for layer in (shadow_spec(scene)[0], item_shadow(rig), shadow_spec(char)[0]):
        on = layer.get("on")
        out.update({k: v for k, v in layer.items() if k != "on"})
        if on and out.get("kind") == "none" and "kind" not in layer:
            out["kind"] = style_kind if style_kind != "none" else "ellipse"
    out.setdefault("opacity", None)
    out["size"] = out.get("size") or 1.0
    out["softness"] = out.get("softness") or 0.0
    return out


def apply_shadow(rig: Dict[str, Any], spec: Dict[str, Any]) -> Dict[str, Any]:
    """A copy of ``rig`` whose render options carry the resolved kind (and the long shadow's opacity)."""
    ren = dict(rig.get("render") or {})
    ren["ground_shadow"] = spec["kind"]
    if spec["kind"] == "long" and spec.get("opacity") is not None:
        ren["long_shadow"] = spec["opacity"]
    return {**rig, "render": ren}


def ellipse_shapes(rx: float, spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Scene paths of the ellipse shadow (half-width ``rx`` already sized): one hard ellipse, or feathered rings
    when ``softness`` > 0 (same total darkness at the centre)."""
    alpha = spec.get("opacity")
    alpha = C.ASSET_SHADOW_OPACITY if alpha is None else alpha
    soft = spec.get("softness") or 0.0

    def ring(r: float, a: float) -> Dict[str, Any]:
        return {"type": "path", "points": [[round(r * math.cos(t), 2), round(r * 0.16 * math.sin(t), 2)]
                                           for t in (i * math.tau / 28 for i in range(28))],
                "closed": True, "fill": "#000000", "opacity": round(a, 4)}
    if soft <= 0:
        return [ring(rx, alpha)]
    n = C.ASSET_SHADOW_SOFT_RINGS
    each = 1.0 - (1.0 - alpha) ** (1.0 / n)
    return [ring(rx * (1.0 + 0.45 * soft * (n - 1 - i) / max(1, n - 1)), each) for i in range(n)]


# ── emitters ──────────────────────────────────────────────────────────────

def emit_spec(raw: Any, where: str = "emit") -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """(full emitter spec or None, errors) of a part's ``emit``."""
    if raw in (None, False, ""):
        return None, []
    names = tuple(C.PROP_EMIT_PRESETS)
    if isinstance(raw, str):
        raw = {"preset": raw}
    if not isinstance(raw, dict):
        return None, [f"{where}: {', '.join(names)} or {{preset, dir, copies, period, distance, drift, grow, fade}}"]
    low = {_snake(k): v for k, v in raw.items()}
    pre = _snake(low.get("preset") or low.get("kind") or ("steam" if _snake(low.get("dir")) == "up" else "rain"))
    pre = C.PROP_EMIT_ALIASES.get(pre, pre)
    if pre not in C.PROP_EMIT_PRESETS:
        return None, [f"{where}.preset: one of {', '.join(names)}" + _close(pre, names)]
    out = dict(C.PROP_EMIT_PRESETS[pre], preset=pre)
    errs: List[str] = []
    keys = {"preset", "kind", "dir", "copies", "period", "distance", "drift", "grow", "fade"}
    errs += [f"{where}.{k}: unknown key; use {', '.join(sorted(keys))}" + _close(k, sorted(keys))
             for k in low if k not in keys]
    if low.get("dir") not in (None, ""):
        d = _snake(low["dir"])
        if d in ("down", "up"):
            out["dir"] = d
        else:
            errs.append(f"{where}.dir: down or up")
    lims = {"copies": (1, C.PROP_EMIT_MAX_COPIES), "period": C.PROP_EMIT_PERIOD_RANGE,
            "distance": C.PROP_EMIT_DISTANCE_RANGE, "drift": (0.0, 1.0), "grow": (0.0, 2.0), "fade": (0.0, 0.5)}
    for k, (lo, hi) in lims.items():
        if low.get(k) is None:
            continue
        n = _num(low[k])
        if n is None or not lo <= n <= hi:
            errs.append(f"{where}.{k}: a number {lo:g}-{hi:g}")
        else:
            out[k] = int(round(n)) if k == "copies" else n
    return (None if errs else out), errs


def emitters(rig: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Parts with an emitter (the originals, not the copies)."""
    return [p for p in (rig or {}).get("parts") or [] if p.get("emit") and not p.get("_emit")]


def emit_name(rig: Dict[str, Any]) -> str:
    """The first emitter's preset (rain / snow / steam), "" when none."""
    em = emitters(rig)
    return em[0]["emit"]["preset"] if em and isinstance(em[0].get("emit"), dict) else ""


def _drawn(p: Dict[str, Any]) -> Dict[str, Any]:
    """The part's drawing, or its first swap drawing that has shapes."""
    from src.gallery.visuals.rigs import _all_points
    for d in [p.get("drawing") or {}] + list((p.get("swaps") or {}).values()):
        if any(pts for pts, _c in _all_points(d)):
            return d
    return p.get("drawing") or {}


def _height(p: Dict[str, Any]) -> float:
    from src.gallery.visuals.rigs import _all_points
    ys = [y for pts, _c in _all_points(_drawn(p)) for _x, y in pts]
    return (max(ys) - min(ys)) if ys else 20.0


def expand(rig: Dict[str, Any]) -> Dict[str, Any]:
    """A copy of ``rig`` where every emitter part comes ``copies`` times, phases spread evenly (half a step in:
    a still shows them all, none at the wrap)."""
    em = emitters(rig)
    if not em:
        return rig
    out = {**rig, "parts": []}
    for p in rig["parts"]:
        spec = p.get("emit") if p in em else None
        if not spec:
            out["parts"].append(p)
            continue
        n = max(1, int(spec["copies"]))
        dist = spec["distance"] * _height(p)
        for k in range(n):
            q = copy.copy(p) if k == 0 else {**copy.deepcopy(p), "id": f"{p['id']}_e{k}", "std": None}
            q["_emit"] = {**spec, "phase": (k + 0.5) / n, "px": dist, "width": _width(p), "base": p["id"]}
            out["parts"].append(q)
    return out


def _width(p: Dict[str, Any]) -> float:
    from src.gallery.visuals.rigs import _all_points
    xs = [x for pts, _c in _all_points(_drawn(p)) for x, _y in pts]
    return (max(xs) - min(xs)) if xs else 20.0


def emit_swaps(rig: Dict[str, Any], pose: Dict[str, Dict[str, Any]],
               target: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
    """``target`` = the pose being blended into."""
    from src.gallery.visuals.rigs import _all_points
    for p in rig["parts"]:
        e = p.get("_emit")
        if not e:
            continue
        base = e.get("base") or p["id"]
        sw = ((target or {}).get(base) or {}).get("swap")
        d = p.get("drawing") if sw == "plain" else (p.get("swaps") or {}).get(sw) if sw else None
        if d is not None and not any(pts for pts, _c in _all_points(d)):
            pose.setdefault(base, {})["swap"] = sw
        sw = (pose.get(base) or {}).get("swap")
        if sw is not None and p["id"] != base:
            pose.setdefault(p["id"], {})["swap"] = sw


def emit_pose(rig: Dict[str, Any], pose: Dict[str, Dict[str, Any]], t: float) -> None:
    """Moves the emitter copies in ``pose`` (in place) for time ``t``: fall / rise by the wrapped phase, sideways
    drift, growth, and a fade (``_fade`` 0-1, the part's opacity) at both ends of the cycle."""
    unit = rig.get("unit") or 1.0
    for p in rig["parts"]:
        e = p.get("_emit")
        if not e:
            continue
        q = (t / max(0.05, e["period"]) + e["phase"]) % 1.0
        sign = 1.0 if e["dir"] == "down" else -1.0
        dst = pose.setdefault(p["id"], {})
        dst["y"] = dst.get("y", 0.0) + sign * q * e["px"] / unit
        if e.get("drift"):
            dst["x"] = dst.get("x", 0.0) + e["drift"] * e["width"] * math.sin(math.tau * (q * 1.5 + e["phase"])) / unit
        if e.get("grow"):
            dst["scale"] = dst.get("scale", 1.0) * (1.0 + e["grow"] * q)
        f = e.get("fade") or 0.0
        dst["_fade"] = 1.0 if f <= 0 else max(0.0, min(1.0, q / f, (1.0 - q) / f))


# ── glow + default motion ─────────────────────────────────────────────────

def glow_shapes(cx: float, cy: float, r: float, colour: str, rays: int = 8, ray_width: float = 0.0
                ) -> List[Dict[str, Any]]:
    """Rig shapes of a light's glow: soft halo discs and ``rays`` short rays round (cx, cy), all stroke none
    (the outline skips them). A builder puts them in a state-only drawing (outis_anim ``Rig.glow``)."""
    out = [{"shape": "circle", "cx": cx, "cy": cy, "r": round(r * k, 2), "fill": colour, "opacity": a,
            "stroke": "none"} for k, a in C.PROP_GLOW_DISCS]
    r0, r1, a = C.PROP_GLOW_RAYS
    w = ray_width or max(1.5, r * 0.07)
    for i in range(max(0, int(rays))):
        t = math.tau * i / max(1, rays) - math.pi / 2
        out.append({"shape": "capsule", "a": [round(cx + r * r0 * math.cos(t), 2), round(cy + r * r0 * math.sin(t), 2)],
                    "b": [round(cx + r * r1 * math.cos(t), 2), round(cy + r * r1 * math.sin(t), 2)],
                    "r": round(w, 2), "r2": round(w * 0.6, 2), "fill": colour, "opacity": a, "stroke": "none"})
    return out


def _glow_id(pid: Any) -> bool:
    return isinstance(pid, str) and (pid == "glow" or pid.startswith("glow_"))


def glow_state(rig: Dict[str, Any]) -> str:
    """The state that shows a glow part (glow, glow_2 ...: its "on" swap), "" when none."""
    states = (rig or {}).get("states") or {}
    for name, props in states.items():
        for pid, g in (props.items() if isinstance(props, dict) else ()):
            if not _glow_id(pid):
                continue
            sw = g.get("swap") if isinstance(g, dict) else g
            if isinstance(sw, str) and sw not in ("", "plain", "off"):
                return name
    return ""


def glows_at_rest(rig: Dict[str, Any]) -> bool:
    """A glow part drawn in its main drawing (shown at rest: an always-burning fire)."""
    for p in (rig or {}).get("parts") or []:
        if _glow_id(p.get("id")) and ((p.get("drawing") or {}).get("shapes") or p.get("shapes")):
            return True
    return False


def default_motion(rig: Dict[str, Any]) -> Tuple[str, str]:
    """(motion, state) the check sheet plays for an item with no template motion: asset / items-row ``motion``,
    else the first ``ASSET_MOTION_RULES`` hit; ("", "") when none."""
    meta = (rig or {}).get("asset") or {}
    state = glow_state(rig)
    own = meta.get("motion") or _row(meta).get("motion")
    if own and _snake(own) in C.ASSET_MOTION_NONE:
        return "", ""
    if own:
        return _snake(own), (state or clip_state(rig, _snake(own)))
    for rule in C.ASSET_MOTION_RULES:
        if _rule_hit(rule, meta, rig):
            m = rule["motion"]
            if m == "none":
                return "", ""
            if m == "emit":
                return emit_name(rig), clip_state(rig, emit_name(rig))
            return m, (state if rule.get("glow") and not glows_at_rest(rig) else "")
    return "", ""


def motion_off(rig: Dict[str, Any]) -> bool:
    meta = (rig or {}).get("asset") or {}
    own = (meta.get("motion") or _row(meta).get("motion")) if meta else None
    return bool(own) and _snake(own) in C.ASSET_MOTION_NONE


def clip_state(rig: Dict[str, Any], name: str) -> str:
    """"" when the clip moves a part drawn at rest, or none at all."""
    from src.gallery.visuals import motions as M
    from src.gallery.visuals import rigs as R
    clip = M.builtin(name)
    states = (rig or {}).get("states") or {}
    if not clip or not states:
        return ""
    for sname in C.ASSET_CLIP_STATES.get(name, ()):
        if sname in states:
            return sname
    idx = R.joint_index(rig)
    joints = (set(clip.get("channels") or {}) | set((clip.get("by_kind") or {}).get(rig.get("kind") or "", {}))
              ) - {"root"}
    pids = {pid for j in joints for pid in idx.get(j, ())}
    if name in C.PROP_EMIT_PRESETS:
        pids |= {p["id"] for p in emitters(rig)}
    if not pids:
        return ""
    by_id = {p["id"]: p for p in rig["parts"]}
    if any(((by_id[pid].get("drawing") or {}).get("shapes") or by_id[pid].get("shapes")) for pid in pids):
        return ""
    for sname, props in states.items():
        for pid, g in (props.items() if isinstance(props, dict) else ()):
            sw = g.get("swap") if isinstance(g, dict) else g
            if pid in pids and isinstance(sw, str) and sw not in ("", "plain", "off"):
                return sname
    return ""


def _moves_like(rig: Dict[str, Any], meta: Dict[str, Any], name: str) -> bool:
    """What the thing is allows the clip: a place never moves, a big thing is not rattled, only a craft or what is
    known to fly or float hovers, only wheels on the ground (or on a rail that stays still) drive, and scenery drawn
    with a vehicle keeps to its place."""
    from src.gallery.visuals import rigs as R
    if name not in C.ASSET_PROP_CLIPS + ("drive",):
        return True
    on_rail = bool(R.still_parts(rig)[0])
    if name == "drive":
        wheels = [p for p in rig.get("parts") or [] if str(p.get("std") or p["id"]).startswith("wheel_")]
        low = max((y for p in wheels for pts, _c in R._all_points(p["drawing"]) for _x, y in pts), default=None)
        x0, y0, x1, y1 = R.bounds(rig)
        return bool(wheels) and (on_rail or low >= y1 - C.ASSET_WHEEL_GROUND * (y1 - y0))
    if on_rail:
        return False
    size = meta.get("size_cm") if isinstance(meta.get("size_cm"), dict) else {"h": meta.get("size_cm")}
    if name in C.ASSET_LIGHT_CLIPS and meta.get("kind") in ("object", "fitting", "furniture") \
            and _snake(meta.get("subgroup") or "") not in C.ASSET_LIGHT_SUBGROUPS and not meta.get("wear") \
            and max(size.get("h") or 0, size.get("w") or 0) > C.ASSET_LIGHT_MAX_CM[0] \
            and min(size.get("h") or 0, size.get("w") or 0) > C.ASSET_LIGHT_MAX_CM[1]:
        return False
    if name == "shake":
        return meta.get("kind") != "place" and (size.get("h") or 0) <= C.ASSET_SHAKE_MAX_CM[0] \
            and (size.get("w") or 0) <= C.ASSET_SHAKE_MAX_CM[1]
    if name in ("drift", "float"):
        return meta.get("kind") != "place" and not (_snake(meta.get("subgroup") or "").startswith("transport")
                                                    and meta.get("kind") in ("object", "prop"))
    return True


def refused_clips(rig: Dict[str, Any]) -> Tuple[str, ...]:
    """The clips the item itself rules out: asset / items-row ``no_motion``."""
    meta = (rig or {}).get("asset") or {}
    got = meta.get("no_motion") or _row(meta).get("no_motion") or ()
    return tuple(_snake(x) for x in ([got] if isinstance(got, str) else got))


def clip_suits(rig: Dict[str, Any], name: str) -> bool:
    """A root prop clip (``ASSET_PROP_CLIP_RULES``: drift, float, spin, pulse ...) suits this item by its group /
    subgroup (a bed does not spin or float; food bobs and pulses); any clip an ``ASSET_CLIP_SKIP_RULES``
    rule leaves out does not. True for other clips and items no rule names."""
    meta = (rig or {}).get("asset") or {}
    if not meta:
        return True
    if name in refused_clips(rig):
        return False
    own = meta.get("motion") or _row(meta).get("motion")
    if own and _snake(own) == name:
        return True
    if not _moves_like(rig, meta, name):
        return False
    if any(name in rule["skip"] and _rule_hit(rule, meta, rig) for rule in C.ASSET_CLIP_SKIP_RULES):
        return False
    own_emit = {(emit_spec(p["emit"])[0] or {}).get("preset") for p in emitters(rig)} - {None}
    if name in C.PROP_EMIT_PRESETS and own_emit:
        return name in own_emit
    if name in C.ASSET_TAGGED_CLIPS:
        from src.gallery.visuals import motions as M
        if M.kind_use(name, rig):
            return True
        tags = {_snake(t) for t in meta.get("tags") or ()} | {_snake(meta.get("id") or "")}
        return bool(tags & {_snake(t) for t in C.ASSET_TAGGED_CLIPS[name]})
    if name not in C.ASSET_PROP_CLIPS:
        return True
    if name == "fall":
        return bool({_snake(t) for t in meta.get("tags") or ()} & set(C.ASSET_FALL_TAGS))
    for rule in C.ASSET_PROP_CLIP_RULES:
        if _rule_hit(rule, meta, rig):
            return name in rule["clips"]
    if name == "sail":
        from src.gallery.visuals import assets as AS
        return AS.is_water_craft(rig)
    return True
