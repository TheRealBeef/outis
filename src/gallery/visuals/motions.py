"""Motion clips for cutout rigs: keyframed / expression joint channels, cycles and one-shots, parameters,
follow-through, retargeting onto any rig, spring secondary motion.

Clip (``validate_clip(raw) -> (clip, errors)``; built-ins ``BUILTINS``; saved ones in the vault library)::

joint = a standard joint name (rigs.STD), "root" (whole body: x, y in units, y down; rotate about the rig's
root) or a part id. prop = rotate (degrees, + = clockwise), x, y (rig units, parent frame; "NNpx" = rig px),
scale, scale_x / scale_y (squash & stretch of that part's own drawing about its joint, along its own axes;
children keep theirs), swap (part drawing name; Expressions: maths of p, t (s into the clip), dur (length),
and the params; key values may be expressions of the params.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals.expr import ExprError, compile_expr
from src.gallery.visuals.rigs import KINDS as RIG_KINDS, STD, resolve_joint

PROPS = ("rotate", "x", "y", "scale", "scale_x", "scale_y", "swap", "z",
         "spin", "pulse",
         "ahead", "up", "to", "reach", "aim", "edge")
TARGET_PROPS = ("ahead", "up", "to", "reach")
LAYS_DEG = 45.0  # root turned this far in a clip: the trunk is laid down
ROOT_PROPS = ("x", "y", "rotate", "spin", "pulse")
SCALE_PROPS = ("scale", "scale_x", "scale_y")
STEP_PROPS = ("swap", "z", "to")
_AIMED = re.compile(r"^(wing|tail|ear)(_|$)")
CLIP_KINDS = ("cycle", "once")
EASES = ("linear", "in", "out", "in_out", "step", "back", "bounce", "expo")
from src.constants import CUTOUT_MOTION_PARAMS as COMMON_PARAMS  # noqa: E402
from src.gallery.visuals.words import close as _close, snake as _snake  # noqa: E402
_CLIP_KEYS = {"name", "kind", "length", "travel", "advance", "additive", "for", "blend", "description", "params",
              "channels", "by_kind", "follow", "contacts", "label", "version", "builtin", "_id", "_path", "page_id",
              "path", "hold",
              "air",
              "by_plan", "for_joints",
              "for_plans", "not_plans"}


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _ease(name: str, u: float) -> float:
    from src.gallery.visuals.scene import ease
    return ease(name or "in_out", u)


# ── channels ──────────────────────────────────────────────────────────────

class Channel:
    """One prop track of a joint: keys over phase (cyclic for cycles) or an expression."""
    __slots__ = ("keys", "expr", "step", "cyclic", "src")

    def __init__(self, keys=None, expr=None, step=False, cyclic=False, src=None):
        self.keys, self.expr, self.step, self.cyclic, self.src = keys, expr, step, cyclic, src

    def value(self, p: float, env: Dict[str, float]):
        if self.expr is not None:
            return self.expr.eval({**env, "p": p})
        keys = self.keys
        vals = [(u, (v.eval(env) if hasattr(v, "eval") else v), e) for u, v, e in keys]
        if self.cyclic:
            p = p - math.floor(p)
        if self.step:
            out = vals[-1][1] if self.cyclic else vals[0][1]
            for u, v, _e in vals:
                if u <= p + 1e-9:
                    out = v
            return out
        if len(vals) == 1:
            return vals[0][1]
        if self.cyclic:
            if p < vals[0][0]:
                (u0, v0, e0), (u1, v1, _e) = (vals[-1][0] - 1, vals[-1][1], vals[-1][2]), vals[0]
            elif p >= vals[-1][0]:
                (u0, v0, e0), (u1, v1, _e) = vals[-1], (vals[0][0] + 1, vals[0][1], vals[0][2])
            else:
                i = max(k for k in range(len(vals)) if vals[k][0] <= p)
                (u0, v0, e0), (u1, v1, _e) = vals[i], vals[i + 1]
        else:
            if p <= vals[0][0]:
                return vals[0][1]
            if p >= vals[-1][0]:
                return vals[-1][1]
            i = max(k for k in range(len(vals)) if vals[k][0] <= p)
            (u0, v0, e0), (u1, v1, _e) = vals[i], vals[i + 1]
        w = _ease(e0, (p - u0) / (u1 - u0) if u1 > u0 else 1.0)
        return v0 + (v1 - v0) * w


class _Chk:
    def __init__(self):
        self.errors: List[str] = []
        self.notes: List[str] = []

    def err(self, where: str, msg: str):
        if len(self.errors) < 16:
            self.errors.append(f"{where}: {msg}")


def _names(params: Dict[str, Any]) -> Tuple[str, ...]:
    return ("p", "t", "dur", *COMMON_PARAMS, *params)


_PX_TOKEN = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*px\b")


def _px_rig(raw: Any, prop: str) -> Any:
    """X / y "NNpx" (rig px) -> an expression of ``px`` (one rig px in rig units, bound per rig in ``retarget``):
    "-40px" -> "-(40*px)"; other values as given."""
    if prop not in ("x", "y") or not isinstance(raw, str) or "px" not in raw:
        return raw
    return _PX_TOKEN.sub(r"(\1*px)", raw)


def _channel(c: _Chk, raw: Any, where: str, prop: str, cyclic: bool, params: Dict[str, Any]) -> Optional[Channel]:
    step = prop in STEP_PROPS
    names = _names(params) + (("px",) if prop in ("x", "y") else ())
    raw = _px_rig(raw, prop)
    if isinstance(raw, list):
        raw = [[k[0], _px_rig(k[1], prop), *k[2:]] if isinstance(k, (list, tuple)) and len(k) >= 2 else k
               for k in raw]
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return Channel(keys=[(0.0, float(raw), "linear")], step=step, cyclic=cyclic, src=raw)
    if isinstance(raw, str) and not step:
        try:
            return Channel(expr=compile_expr(raw, names), cyclic=cyclic, src=raw)
        except ExprError as exc:
            c.err(where, f"expression {raw!r}: {exc}; names: {', '.join(names)}")
            return None
    if isinstance(raw, str) and step:
        return Channel(keys=[(0.0, _snake(raw) if prop in ("swap", "to") else raw, "step")], step=True, cyclic=cyclic,
                       src=raw)
    if not isinstance(raw, list) or not raw:
        c.err(where, '[[u, value], ...] (u = phase 0-1) or an expression string of p, e.g. "20*sin(tau*p)"')
        return None
    keys = []
    for i, k in enumerate(raw):
        if not isinstance(k, (list, tuple)) or len(k) not in (2, 3):
            c.err(f"{where}[{i}]", "[u, value] or [u, value, ease]")
            return None
        u = _num(k[0])
        if u is None or not 0 <= u <= 1:
            c.err(f"{where}[{i}][0]", "u: phase 0-1")
            return None
        e = _snake(k[2]) if len(k) == 3 else ("step" if step else "in_out")
        if e not in EASES:
            c.err(f"{where}[{i}][2]", f"ease: one of {', '.join(EASES)}" + _close(e, EASES))
            e = "in_out"
        v = k[1]
        if step:
            v = (_snake(v) if v not in (None, "") else "") if prop in ("swap", "to") else _num(v)
            if v is None:
                c.err(f"{where}[{i}][1]", "a number")
                return None
        elif isinstance(v, str):
            try:
                v = compile_expr(v, tuple(n for n in names if n not in ("p", "t")))
            except ExprError as exc:
                c.err(f"{where}[{i}][1]", f"{v!r}: {exc}")
                return None
        else:
            v = _num(v)
            if v is None:
                c.err(f"{where}[{i}][1]", "a number or an expression of the params")
                return None
        keys.append((u, v, e))
    keys.sort(key=lambda k: k[0])
    return Channel(keys=keys, step=step, cyclic=cyclic, src=raw)


def _aim_channel(c: _Chk, raw: Any, where: str, cyclic: bool) -> Optional[Channel]:
    """Keys of clock directions; "rest" (None in the keys) = as drawn."""
    keys = sorted((k for k in raw if isinstance(k, (list, tuple)) and len(k) > 1), key=lambda k: _num(k[0]) or 0.0) \
        if isinstance(raw, list) else [[0, raw]]
    if any(isinstance(k[1], str) and k[1] != "rest" for k in keys):
        c.err(where, '[[u, degrees | "rest"], ...]: where it points (0 up, 90 ahead, 180 down, 270 behind)')
        return None
    ch = _channel(c, [[k[0], 0.0 if k[1] == "rest" else k[1], *k[2:]] for k in keys], where, "aim", cyclic, {})
    if ch is not None:
        ch.keys, ch.src = [(u, None if k[1] == "rest" else v, e) for k, (u, v, e) in zip(keys, ch.keys)], raw
    return ch


def _drawn_tip(rig: Dict[str, Any], part: Dict[str, Any], T: Dict[str, Any], word: str
               ) -> Optional[Tuple[float, float]]:
    """The farthest drawn point of a part and what hangs off it under the same word (a whole wing), at rest."""
    from src.gallery.visuals.rigs import _all_points, apply
    ids = {part["id"]}
    for q in rig["parts"]:  # parents first
        if q["parent"] in ids and q["id"].split("_")[0] == word:
            ids.add(q["id"])
    at = apply(T[part["id"]], *part["joint"])
    return max((apply(T[q["id"]], *z) for q in rig["parts"] if q["id"] in ids
                for pts, _c in _all_points(q["drawing"]) for z in pts), key=lambda z: math.dist(z, at), default=None)


class _Aimed:
    """An ``aim`` channel as the rotate of one part: the turn from its drawn direction to the one asked as seen, less
    the body's own turn (root) at that key and its aimed parent's. ``rest`` = the drawn direction: to the next joint of
    the same word, or, where a wing is drawn far off that joint, to its farthest point."""

    def __init__(self, ch: Channel, rig: Dict[str, Any], part: Dict[str, Any], above: Optional["_Aimed"],
                 lean: Any = None, own_tip: bool = False):
        from src.constants import VERB_WING_OFF_DEG
        from src.gallery.visuals.rigs import apply, pose_transforms
        T, word = pose_transforms(rig, {}), part["id"].split("_")[0]
        x0, y0 = apply(T[part["id"]], *part["joint"])

        def clock(q):
            return math.degrees(math.atan2(q[0] - x0, y0 - q[1]))
        kid = next((q for q in rig["parts"] if q["parent"] == part["id"] and q["id"].split("_")[0] == word), None)
        far = _drawn_tip(rig, part, T, word) or (x0, y0)
        rest = clock(apply(T[kid["id"]], *kid["joint"]) if kid is not None else far)
        if kid is not None and word == "wing" and not own_tip \
                and abs((clock(far) - rest + 180.0) % 360.0 - 180.0) > VERB_WING_OFF_DEG:
            rest = clock(far)
        side = -1.0 if rig.get("_view") == "front" and part["id"].endswith("_l") else 1.0
        keys, was = [], 0.0
        for u, v, e in ch.keys:
            if v is None:
                was = 0.0
            else:
                was += (v * side - (lean(u) if lean else 0.0) - rest - was + 180.0) % 360.0 - 180.0
            keys.append((u, was, e))
        self.rest, self.turn, self.above, self.step = rest, Channel(keys=keys, cyclic=ch.cyclic), above, False

    def value(self, p: float, env: Dict[str, float]):
        return self.turn.value(p, env) - (self.above.turn.value(p, env) if self.above else 0.0)


def _joint_ok(name: str) -> bool:
    return name == "root" or name in STD or bool(re.match(r"^[a-z][a-z0-9_]{0,39}$", name))


def _channels(c: _Chk, raw: Any, where: str, cyclic: bool, params) -> Dict[str, Dict[str, Channel]]:
    out: Dict[str, Dict[str, Channel]] = {}
    if raw in (None, {}):
        return out
    if not isinstance(raw, dict):
        c.err(where, '{joint: {prop: keys or expression}}, e.g. {"tail_1": {"rotate": "20*sin(tau*p)"}}')
        return out
    for joint, props in raw.items():
        j = _snake(joint)
        if not _joint_ok(j):
            c.err(f"{where}.{joint}", "a joint name: root, a standard joint (" + ", ".join(STD[:12]) + ", ...) or a "
                  "part id")
            continue
        if not isinstance(props, dict):
            c.err(f"{where}.{joint}", "{prop: ...} with prop one of " + ", ".join(PROPS))
            continue
        for prop, ch in props.items():
            pr = _snake(prop)
            pr = {"rotation": "rotate", "angle": "rotate", "frame": "swap", "drawing": "swap", "order": "z"}.get(pr, pr)
            if pr not in PROPS:
                c.err(f"{where}.{joint}.{prop}", f"one of {', '.join(PROPS)}" + _close(pr, PROPS))
                continue
            if j != "root" and pr in ("spin", "pulse"):
                c.err(f"{where}.{joint}.{prop}", f"{pr} is a root prop (whole drawing about its centre); "
                      "a part turns with rotate / grows with scale")
                continue
            if pr in TARGET_PROPS and not re.match(r"^(hand|foot)_[lr]$", j):
                c.err(f"{where}.{joint}.{prop}", f"{pr} places a hand / foot (hand_l, hand_r, foot_l, foot_r): the "
                      "limb above it bends to put it there (to: one of its own parts, else its shoulder / hip; "
                      "ahead / up: shares of the body's height from there; reach: 0 = its keyed turns .. 1 = there)")
                continue
            if pr == "aim":
                if not _AIMED.match(j):
                    c.err(f"{where}.{joint}.{prop}", "aim points a wing, tail or ear; other joints turn with rotate")
                    continue
                chan = _aim_channel(c, ch, f"{where}.{joint}.{prop}", cyclic)
                if chan is not None:
                    out.setdefault(j, {})[pr] = chan
                continue
            if j == "root" and pr not in ROOT_PROPS:
                c.err(f"{where}.root.{prop}", "root takes x, y (rig units, y down; \"NNpx\" = rig px), rotate (about the root joint), "
                      "spin (degrees about the drawing's centre) and pulse (scale - 1 about the centre)")
                continue
            chan = _channel(c, ch, f"{where}.{joint}.{prop}", pr, cyclic, params)
            if chan is not None:
                out.setdefault(j, {})[pr] = chan
    return out


def validate_clip(raw: Any) -> Tuple[Dict[str, Any], List[str]]:
    """(clean clip, errors "path: fix"). Notes (e.g. a cycle that does not loop seamlessly) in clip["notes"]."""
    c = _Chk()
    if not isinstance(raw, dict):
        return {}, ['motion: an object like {"name": "Bob", "kind": "cycle", "length": 1, "channels": {"head": '
                    '{"rotate": "8*sin(tau*p)"}}}']
    low = {_snake(k): v for k, v in raw.items()}
    for k in low:
        if k not in _CLIP_KEYS:
            c.err(k, "unknown motion key; use " + ", ".join(sorted(_CLIP_KEYS - {"_id", "_path", "page_id", "path",
                                                                                 "builtin", "version"}))
                  + _close(k, _CLIP_KEYS))
    kind = _snake(low.get("kind") or "cycle")
    kind = {"loop": "cycle", "cyclic": "cycle", "one_shot": "once", "oneshot": "once", "action": "once"}.get(kind, kind)
    if kind not in CLIP_KINDS:
        c.err("kind", f"one of {', '.join(CLIP_KINDS)}")
        kind = "cycle"
    length = _num(low.get("length"))
    if length is None or not 0.05 <= length <= 60:
        if low.get("length") is not None:
            c.err("length", "seconds, 0.05-60")
        length = 1.0
    clip: Dict[str, Any] = {"name": str(low.get("name") or "").strip()[:60], "kind": kind, "length": length,
                            "description": str(low.get("description") or "")[:300],
                            "additive": bool(low.get("additive")), "notes": []}
    travel = _num(low.get("travel"))
    clip["travel"] = travel if travel is not None and travel >= 0 else 0.0
    blend = _num(low.get("blend"))
    clip["blend"] = blend if blend is not None and 0 <= blend <= 3 else None
    if low.get("hold"):
        clip["hold"] = True
    if low.get("air") is not None:
        clip["air"] = _air(c, low["air"], "air")
    fr = low.get("for") or []
    fr = [fr] if isinstance(fr, str) else fr
    clip["for"] = []
    for f in fr if isinstance(fr, list) else []:
        f = _snake(f)
        if f not in RIG_KINDS:
            c.err("for", f"rig kinds: {', '.join(RIG_KINDS)}" + _close(f, RIG_KINDS))
        else:
            clip["for"].append(f)
    fj = low.get("for_joints") or []
    clip["for_joints"] = [_snake(j) for j in ([fj] if isinstance(fj, str) else fj if isinstance(fj, list) else [])]
    fp = low.get("for_plans") or []
    clip["for_plans"], bad = plan_refs([fp] if isinstance(fp, str) else fp)
    for b in bad:
        c.err("for_plans", f"{b}: body plans: {', '.join(_plans())}, or one kind's: quadruped/hopping")
    np_ = low.get("not_plans") or []
    clip["not_plans"], bad = leave_refs([np_] if isinstance(np_, str) else np_)
    for b in bad:
        c.err("not_plans", f"{b}: body plans: {', '.join(_plans())}, or one kind's: quadruped/hopping, or a library "
                           "item: ghost, rounded/ghost")
    params: Dict[str, Dict[str, float]] = {}
    for name, spec in (low.get("params") or {}).items():
        n = _snake(name)
        if n in ("p", "t", "dur") or not re.match(r"^[a-z][a-z0-9_]{0,23}$", n):
            c.err(f"params.{name}", "a short lower-case name (not p, t or dur)")
            continue
        if isinstance(spec, (int, float)):
            spec = {"default": spec}
        if not isinstance(spec, dict):
            c.err(f"params.{name}", '{"default": 1, "min": 0, "max": 3}')
            continue
        d = _num(spec.get("default"))
        lo, hi = _num(spec.get("min")), _num(spec.get("max"))
        params[n] = {"default": d if d is not None else 1.0, "min": lo if lo is not None else -1e6,
                     "max": hi if hi is not None else 1e6}
    clip["params"] = params
    cyc = kind == "cycle"
    clip["channels"] = _channels(c, low.get("channels"), "channels", cyc, params)
    clip["by_kind"] = {}
    for rk, chans in (low.get("by_kind") or {}).items():
        k = _snake(rk)
        if k not in RIG_KINDS:
            c.err(f"by_kind.{rk}", f"rig kinds: {', '.join(RIG_KINDS)}" + _close(k, RIG_KINDS))
            continue
        clip["by_kind"][k] = _channels(c, chans, f"by_kind.{rk}", cyc, params)
    clip["by_plan"] = _by_plan(c, low.get("by_plan"), cyc, params)
    clip["follow"] = []
    for i, f in enumerate(low.get("follow") or []):
        chain = [_snake(j) for j in (f.get("chain") or [])] if isinstance(f, dict) else []
        if len(chain) < 2:
            c.err(f"follow[{i}]", '{"chain": ["tail_1", "tail_2", "tail_3"], "delay": 0.08, "gain": 1.2}')
            continue
        delay, gain = _num(f.get("delay")), _num(f.get("gain"))
        clip["follow"].append({"chain": chain, "delay": delay if delay is not None else 0.08,
                               "gain": gain if gain is not None else 1.0})
    clip["contacts"] = {}
    for j, spans in (low.get("contacts") or {}).items():
        ok = isinstance(spans, list) and all(isinstance(s, (list, tuple)) and len(s) == 2 and
                                             all(_num(x) is not None for x in s) for s in spans)
        if not ok:
            c.err(f"contacts.{j}", "[[u0, u1], ...] phase spans the joint is on the ground")
            continue
        clip["contacts"][_snake(j)] = [[float(a), float(b)] for a, b in spans]
    adv = low.get("advance")
    clip["advance"] = None
    if adv is not None:
        ch = _channel(c, adv, "advance", "x", False, params)
        clip["advance"] = ch
    if not clip["channels"] and not clip["by_kind"]:
        c.err("channels", 'at least one joint channel, e.g. {"head": {"rotate": [[0, 0], [0.5, 10], [1, 0]]}}')
    if cyc and not c.errors:
        clip["notes"] = seam_notes(clip)
    return clip, c.errors


def _air(c: _Chk, raw: Any, where: str) -> List[List[float]]:
    """Phase spans the whole body is off the ground on purpose: true (all of it), false (never) or spans."""
    if isinstance(raw, bool):
        return [[0.0, 1.0]] if raw else []
    if isinstance(raw, (list, tuple)) and all(isinstance(s, (list, tuple)) and len(s) == 2
                                              and all(_num(x) is not None for x in s) for s in raw):
        return [[float(a), float(b)] for a, b in raw]
    c.err(where, "true, false or [[u0, u1], ...] phase spans the body is off the ground on purpose (left out: "
                 "where the root is keyed above rest, y < 0)")
    return []


def _plans() -> Tuple[str, ...]:
    from src.constants import ASSET_PLANS
    return tuple(dict.fromkeys(p for ps in ASSET_PLANS.values() for p in ps))


def _by_plan(c: _Chk, raw: Any, cyc: bool, params: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Clean ``by_plan`` {plan: {use, length, travel, contacts, air, advance, params, channels}}."""
    out: Dict[str, Dict[str, Any]] = {}
    if raw in (None, {}):
        return out
    if not isinstance(raw, dict):
        c.err("by_plan", '{"hoofed": {"length": 1.3, "channels": {"neck": {"rotate": "3*sin(tau*2*p)"}}}}')
        return out
    plans = _plans()
    keys = ("use", "length", "travel", "contacts", "air", "advance", "params", "channels")
    for pk, spec in raw.items():
        where, (ref, _bad) = f"by_plan.{pk}", plan_refs(pk)
        if not ref:
            c.err(where, f"a body plan: {', '.join(plans)}, or one kind's: quadruped/hopping"
                  + _close(_snake(pk), plans))
            continue
        plan = ref[0]
        if not isinstance(spec, dict):
            c.err(where, '{"use", "length", "travel", "contacts", "params", "channels"}')
            continue
        e: Dict[str, Any] = {}
        for k, v in spec.items():
            kk = _snake(k)
            if kk not in keys:
                c.err(f"{where}.{k}", f"one of {', '.join(keys)}" + _close(kk, keys))
            elif kk == "use":
                e["use"] = _snake(v)
            elif kk in ("length", "travel"):
                n = _num(v)
                if n is None or n < 0 or (kk == "length" and not 0.05 <= n <= 60):
                    c.err(f"{where}.{k}", "seconds, 0.05-60" if kk == "length" else "rig units >= 0")
                else:
                    e[kk] = n
            elif kk == "contacts":
                ok = isinstance(v, dict) and all(isinstance(sp, list) and all(
                    isinstance(x, (list, tuple)) and len(x) == 2 and all(_num(y) is not None for y in x) for x in sp)
                    for sp in v.values())
                if not ok:
                    c.err(f"{where}.contacts", "{joint: [[u0, u1], ...]}")
                else:
                    e["contacts"] = {_snake(j): [[float(a), float(b)] for a, b in sp] for j, sp in v.items()}
            elif kk == "air":
                e["air"] = _air(c, v, f"{where}.air")
            elif kk == "advance":
                ch = _channel(c, v, f"{where}.advance", "x", False, params)
                if ch is not None:
                    e["advance"] = ch
            elif kk == "params":
                if not isinstance(v, dict) or any(_num(x) is None for x in v.values()):
                    c.err(f"{where}.params", "{name: default number}")
                else:
                    e["params"] = {_snake(n): _num(x) for n, x in v.items()}
            else:
                e["channels"] = _channels(c, v, f"{where}.channels", cyc, params)
        out[plan] = e
    return out


def plan_of(rig: Dict[str, Any]) -> str:
    """The rig's body plan (assets.plan_of; "" without one)."""
    got = rig.get("_plan")
    if isinstance(got, str):
        return got
    from src.gallery.visuals import assets as AS
    return AS.plan_of(rig)


def _plan_ref(rig: Dict[str, Any], refs: Any) -> str:
    """The rig's body plan as ``refs`` name it: "quadruped/hopping" before "hopping"; "" when neither is there."""
    plan = plan_of(rig)
    return next((r for r in (f"{rig.get('kind')}/{plan}", plan) if plan and r in refs), "")


def kind_use(name: Any, rig: Optional[Dict[str, Any]]) -> str:
    return KIND_USE.get(_snake(name or ""), {}).get((rig or {}).get("kind") or "", "")


def for_rig(clip: Optional[Dict[str, Any]], rig: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """``clip`` as played on ``rig``: its body plan's ``by_plan`` entry applied (another clip it ``use``s, length,
    travel, contacts, param defaults, channels). The same clip when the plan has no entry; cached on the
    clip per plan; the name stays (L1 ``walk`` on a cow = the hoofed walk)."""
    if clip and rig and clip.get("builtin") and kind_use(clip.get("name"), rig):
        used = builtin(kind_use(clip.get("name"), rig))
        if used is not None:
            return for_rig(used, rig)
    if not clip or not rig or not clip.get("by_plan") or clip.get("plan"):
        return clip
    plan = _plan_ref(rig, clip["by_plan"])
    if not plan and plan_of(rig) == "leaning":
        plan = next((r for r in ("biped/upright", "upright") if r in clip["by_plan"]), "")
    e = clip["by_plan"].get(plan)
    if not e:
        return clip
    cache = clip.setdefault("_plan_cache", {})
    if plan in cache:
        return cache[plan]
    base = clip
    if e.get("use") and e["use"] != clip.get("name"):
        used = builtin(e["use"])
        if used is not None:
            base = used
    out = {k: v for k, v in base.items() if k != "_plan_cache"}
    out.update(name=clip["name"], plan=plan, by_plan={}, builtin=clip.get("builtin", False),
               description=(clip.get("description") or "") + f" ({plan} plan)")
    for k in ("for", "for_plans", "not_plans", "additive", "blend", "hold", "air"):
        if k in clip:
            out[k] = clip[k]
    for k in ("length", "travel", "contacts", "air", "advance"):
        if k in e:
            out[k] = e[k]
    if e.get("params"):
        pr = dict(base.get("params") or {})
        for n, d in e["params"].items():
            lo, hi = (COMMON_PARAMS[n][1:] if n in COMMON_PARAMS else (-1e6, 1e6))
            pr[n] = {"default": d, "min": lo, "max": hi}
        out["params"] = pr
    out["plan_channels"] = e.get("channels") or {}
    cache[plan] = out
    return out


def pose_kind(clip: Dict[str, Any], rig: Dict[str, Any]) -> str:
    """The ``by_kind`` row ``rig`` plays: its own kind, but a "leaning" biped (level trunk) takes the bird's (else
    the quadruped's) row of a clip whose biped row lays an upright trunk down by turning the whole body."""
    kind, rows = rig["kind"], clip.get("by_kind") or {}
    if kind != "biped" or plan_of(rig) != "leaning" or kind not in rows:
        return kind
    turned = clip.get("_lays")
    if turned is None:
        ch = (rows[kind].get("root") or {}).get("rotate")
        env = {**param_env(clip, {}), "px": 0.01, "t": 0.0, "dur": clip["length"]}
        turned = clip["_lays"] = ch is not None and max(
            abs(float(ch.value(i / 20, env))) for i in range(21)) >= LAYS_DEG
    return next((k for k in ("bird", "quadruped") if k in rows), kind) if turned else kind


def seam_notes(clip: Dict[str, Any], tol: float = 0.5) -> List[str]:
    """Cycles: channels whose value at the end differs from the start (the loop would jump)."""
    env = {**param_env(clip, {}), "px": 0.01, "t": 0.0, "dur": clip.get("length") or 1.0}  # t runs on over the loop
    out = []
    for joint, props in clip["channels"].items():
        for prop, ch in props.items():
            if ch.step or ch.expr is None:
                continue
            try:
                a, b = ch.value(0.0, env), ch.value(1.0, env)
            except ExprError:
                continue
            if prop in ("rotate", "spin") and min(abs(a - b) % 360, 360 - abs(a - b) % 360) <= tol:
                continue
            if abs(a - b) > tol:
                out.append(f"{joint}.{prop} jumps from {b:.1f} to {a:.1f} where the cycle loops (use whole turns "
                           "of p: sin(tau*p), sin(tau*2*p))")
    return out


def param_env(clip: Dict[str, Any], given: Dict[str, Any]) -> Dict[str, float]:
    env = {k: d for k, (d, _lo, _hi) in COMMON_PARAMS.items()}
    for k, spec in clip.get("params", {}).items():
        env[k] = spec["default"]
    for k, v in (given or {}).items():
        n = _num(v)
        if n is not None and k in env:
            lo, hi = (COMMON_PARAMS[k][1:] if k in COMMON_PARAMS
                      else (clip["params"][k]["min"], clip["params"][k]["max"]))
            env[k] = max(lo, min(hi, n))
    return env


def param_names(clip: Dict[str, Any]) -> List[str]:
    return list(dict.fromkeys(list(COMMON_PARAMS) + list(clip.get("params") or {})))


# ── retargeting ───────────────────────────────────────────────────────────

_OPTIONAL = re.compile(r"^(tail_\d|ear_[lr]|eye_[lr]|brow_[lr]|hair|jaw|mouth|nose|leaf|bloom|neck|spine|chest|"
                       r"stem_[2-6]|wing_tip_[lr]|glow(_[2-9])?|wheel_[3-4])$")


def _in_template(rig: Dict[str, Any], joint: str) -> bool:
    """A joint the rig's kind template has at all (required, optional, one of, standard)."""
    from src.constants import ASSET_STANDARD_JOINTS
    from src.gallery.visuals import assets as AS
    tpl_name = AS.template_of(rig)
    tpl = AS.TEMPLATES.get(tpl_name)
    if not tpl:
        return True
    have = (set(tpl["required"]) | set(tpl.get("optional", ())) | {j for g in tpl.get("one_of", ()) for j in g}
            | set(ASSET_STANDARD_JOINTS.get(tpl_name, ())))
    from src.constants import ASSET_PLAN_LACKS
    return joint in have and joint not in ASSET_PLAN_LACKS.get(plan_of(rig), ())


_TORSO = re.compile(r"^(hips|spine|chest|belly|torso|body)$")


class _Scaled:
    """A rotate channel times a gain plus degrees (a style's pose gain)."""

    def __init__(self, ch, gain: float, add: float):
        self.ch, self.gain, self.add = ch, gain, add
        self.keys, self.expr, self.step, self.cyclic, self.src = ch.keys, ch.expr, ch.step, ch.cyclic, ch.src

    def value(self, p: float, env: Dict[str, float]):
        return self.ch.value(p, env) * self.gain + self.add


def _wheel_turns(rig: Dict[str, Any], index: Dict[str, List[str]]) -> Dict[str, int]:
    """Radius = half the wheel drawing's height."""
    from src.gallery.visuals.rigs import _all_points
    by_id = {p["id"]: p for p in rig.get("parts") or []}
    rad: Dict[str, float] = {}
    for j in ("wheel_1", "wheel_2", "wheel_3", "wheel_4"):
        if any("crank" in pid for pid in index.get(j, ())):
            continue
        ys = [y for pid in index.get(j, ()) for pts, _c in _all_points((by_id.get(pid) or {}).get("drawing") or {})
              for _x, y in pts]
        if ys and max(ys) > min(ys):
            rad[j] = (max(ys) - min(ys)) / 2.0
    if len(rad) < 2:
        return {}
    big = max(rad.values())
    return {j: max(1, int(round(big / r))) for j, r in rad.items()}


GESTURE_CLIPS = ("wave", "talk", "talk_hands")


def _held_side(rig: Dict[str, Any]) -> str:
    """"r" / "l" when only that hand holds a prop part (a child of hand_r / hand_l whose id is prop or prop_*),
    else ""."""
    held = {p.get("parent") for p in rig.get("parts") or []
            if re.match(r"^prop(_|$)", str(p.get("id") or "")) and p.get("parent") in ("hand_r", "hand_l")}
    return held.pop()[-1] if len(held) == 1 else ""


def _mirror_joint(j: str) -> str:
    return j[:-2] + "_l" if j.endswith("_r") else j[:-2] + "_r" if j.endswith("_l") else j


class Bound:
    """A clip bound to one rig: [(part ids, prop, channel, phase delay, gain)], root channels, notes."""

    def __init__(self, clip, bindings, root, notes):
        self.clip, self.bindings, self.root, self.notes = clip, bindings, root, notes
        self.keep: List[Tuple[str, Tuple[str, ...], float]] = []
        self.tail: Tuple[Tuple[Tuple[str, Optional[str]], ...], float] = ((), 0.0)


def retarget(clip: Dict[str, Any], rig: Dict[str, Any], mapping: Optional[Dict[str, str]] = None) -> Bound:
    """Bind ``clip`` to ``rig`` by standard joint names (or ``mapping`` clip joint -> rig part / name); missing
    joints are skipped with a note. Offsets and travel are in rig units, so limb length scales them."""
    from src.gallery.visuals.rigs import joint_index
    index = joint_index(rig)
    clip = for_rig(clip, rig)
    chans: Dict[str, Dict[str, Channel]] = {j: dict(p) for j, p in clip["channels"].items()}
    for rows in ((clip.get("by_kind") or {}).get(pose_kind(clip, rig), {}), clip.get("plan_channels") or {}):
        for j, props in rows.items():  # the plan's own channels win
            if "rotate" in props:
                chans.get(j, {}).pop("aim", None)
            chans.setdefault(j, {}).update(props)
    held, mirrored = _held_side(rig), False
    if clip.get("name") in GESTURE_CLIPS and held:
        if held == "r":
            chans = {_mirror_joint(j): props for j, props in chans.items()}
            mirrored = True
        chans = {j: props for j, props in chans.items()
                 if not re.match(rf"^(arm_upper|arm_lower|hand|elbow|wrist|shoulder)_{held}$", j)}
    style = (rig.get("asset") or {}).get("style")
    if style and clip.get("name"):
        from src.gallery.visuals.asset_styles import pose_gain
        gains = pose_gain(style, rig, clip["name"])
        if mirrored:  # the free (far) arm: its own _l rows win, else the near arm's rows follow it
            gains = {**{_mirror_joint(j): v for j, v in gains.items() if j.endswith("_r")},
                     **{j: v for j, v in gains.items() if j.endswith("_l")}}
        for j, (g, a) in gains.items():
            if "rotate" in chans.get(j, {}):
                chans[j] = {**chans[j], "rotate": _Scaled(chans[j]["rotate"], g, a)}
    if clip.get("name") == "drive":
        for j, n in _wheel_turns(rig, index).items():
            if n != 1 and "rotate" in chans.get(j, {}):
                chans[j] = {**chans[j], "rotate": _Scaled(chans[j]["rotate"], float(n), 0.0)}
    if mirrored and rig.get("_view") == "front":
        chans = {j: ({**props, "rotate": _Scaled(props["rotate"], -1.0, 0.0)} if j.endswith("_l") and "rotate" in props
                     else props) for j, props in chans.items()}
    if rig.get("_view") == "front" and rig.get("kind") == "bird":
        chans = {j: ({**props, "rotate": _Scaled(props["rotate"], -1.0, 0.0)}
                     if re.match(r"^wing(_tip)?_l$", j) and "rotate" in props else props) for j, props in chans.items()}
    root = chans.pop("root", {})
    delays: Dict[str, Tuple[float, float, str]] = {}
    for f in clip.get("follow") or []:
        head = f["chain"][0]
        for k, j in enumerate(f["chain"][1:], start=1):
            delays[j] = (f["delay"] * k, f["gain"] ** k, head)
    bindings = []
    aims: Dict[str, Channel] = {}
    missing = []
    seen_parts = set()
    for joint, props in chans.items():
        parts = resolve_joint(index, joint, mapping)
        if not parts:
            missing.append(joint)
            continue
        for prop, ch in props.items():
            if prop != "aim" and not (prop == "rotate" and "aim" in props):
                bindings.append((tuple(parts), prop, ch, 0.0, 1.0))
        if "aim" in props:
            aims.update({pid: props["aim"] for pid in parts})
        seen_parts.update(parts)
    done: Dict[str, _Aimed] = {}
    lean = None
    if aims and "rotate" in root:
        env = {**param_env(clip, {}), "px": 1.0 / float(rig.get("unit") or 1.0), "t": 0.0, "dur": clip["length"]}
        lean = lambda u: float(root["rotate"].value(u, env) or 0.0)  # noqa: E731
    for p in rig["parts"] if aims else ():  # parents first
        if p["id"] in aims:
            done[p["id"]] = _Aimed(aims[p["id"]], rig, p, done.get(p["parent"]), lean,
                                   any(q["parent"] == p["id"] and q["id"] in aims for q in rig["parts"]))
            bindings.append(((p["id"],), "rotate", done[p["id"]], 0.0, 1.0))
    for j, (delay, gain, head) in delays.items():
        parts = resolve_joint(index, j, mapping)
        if not parts or j in chans:
            continue
        for prop, ch in chans.get(head, {}).items():
            if prop in ("rotate",):
                bindings.append((tuple(parts), prop, ch, delay, gain))
    notes = []
    if not bindings and not root and missing:
        notes.append(f"{clip.get('name') or 'motion'} on {rig.get('name') or 'rig'}: none of its joints ("
                     + ", ".join(sorted(missing)[:8]) + ") are on this rig, so it does not move; map one to a part "
                     f"(map {{\"{sorted(missing)[0]}\": \"<part id>\"}}) or pick another motion")
        missing = []
    missing = [j for j in missing if not _OPTIONAL.match(j)]
    if rig.get("asset"):
        missing = [j for j in missing if _in_template(rig, j)]
    if bindings or root:
        missing = [j for j in missing if j != "prop"]
    if missing:
        notes.append(f"{clip.get('name') or 'motion'} on {rig.get('name') or 'rig'}: no "
                     + ", ".join(sorted(missing)[:16]) + (" (skipped)" if len(missing) <= 16 else " ... (skipped)"))
    out = Bound(clip, _moor(rig, clip, bindings), root, notes)
    out.px = 1.0 / float(rig.get("unit") or 1.0)
    out.tail = tail_chain(rig, mapping)
    if held and clip.get("name") != "idle" and not clip.get("additive"):
        out.keep = _keep_level(rig, clip)
    return out


def _off_segment(q: Tuple[float, float], a: Tuple[float, float], b: Tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / n)) if n else 0.0
    return math.hypot(q[0] - a[0] - t * dx, q[1] - a[1] - t * dy)


def _moor(rig: Dict[str, Any], clip: Dict[str, Any], bindings: List[Tuple]) -> List[Tuple]:
    """A clip that moves a whole arm / leg (x, y of its upper part) keeps its joint on the body's drawing: a move that
    leaves a narrower body is scaled down to where the limb still overlaps it."""
    moved: Dict[str, Dict[str, Channel]] = {}
    for parts, prop, ch, _d, _g in bindings:
        if prop in ("x", "y"):
            for pid in parts:
                if re.match(r"^(arm|leg)_upper(_|$)", pid):
                    moved.setdefault(pid, {})[prop] = ch
    if not moved:
        return bindings
    from src.gallery.visuals.motion_matrix import _hulls, _inside
    from src.gallery.visuals.rigs import apply, pose_transforms
    hulls, by_id, T = _hulls(rig), {p["id"]: p for p in rig["parts"]}, pose_transforms(rig, {})

    def off(q, polys):
        return 0.0 if any(_inside(*q, pp) for pp in polys) else min(
            (_off_segment(q, pp[i - 1], pp[i]) for pp in polys for i in range(len(pp))), default=0.0)
    unit = float(rig.get("unit") or 1.0)
    env = {**param_env(clip, {}), "px": 1.0 / unit, "dur": clip["length"]}
    share: Dict[str, float] = {}
    for pid, chans in moved.items():
        body, up = [], by_id[pid]["parent"]
        while up:
            body += [[apply(T[up], *q) for q in pp] for pp in hulls.get(up, ())]
            up = by_id[up]["parent"]
        body += [[apply(T[p["id"]], *q) for q in pp] for p in rig["parts"] if _TORSO.match(p["id"])
                 for pp in hulls.get(p["id"], ())]
        at, own = by_id[pid]["joint"], hulls.get(pid) or []
        if not body or not own:
            continue
        x, y = apply(T[pid], *at)
        slack = max([0.0] + [min(_off_segment(at, pp[i - 1], pp[i]) for i in range(len(pp))) for pp in own
                             if _inside(*at, pp)]) / 2 + off((x, y), body)
        ts = [i / 24 for i in range(25)]
        dx, dy = ([float(chans[k].value(u, {**env, "t": u * clip["length"]})) * unit if k in chans else 0.0
                   for u in ts] for k in ("x", "y"))
        far = max(zip(dx, dy), key=lambda d: math.hypot(*d))
        k = 1.0
        while k > 0 and off((x + far[0] * k, y + far[1] * k), body) > slack:
            k = round(k - 0.05, 2)
        if k < 1.0:
            share[pid] = max(0.0, k)
    if not share:
        return bindings
    out = []
    for parts, prop, ch, d, g in bindings:
        cut = [pid for pid in parts if pid in share] if prop in ("x", "y") else []
        rest = tuple(pid for pid in parts if pid not in cut)
        out += ([(rest, prop, ch, d, g)] if rest else []) + [((pid,), prop, _Scaled(ch, share[pid], 0.0), d, g)
                                                             for pid in cut]
    return out


def tail_chain(rig: Dict[str, Any], mapping: Optional[Dict[str, str]] = None
               ) -> Tuple[Tuple[Tuple[str, Optional[str]], ...], float]:
    """Several chains may share std names (octopus arms)."""
    from src.constants import RIG_TAIL_BEND_MAX
    cap = RIG_TAIL_BEND_MAX.get(rig.get("kind") or "")
    if not cap:
        return (), 0.0
    index = joint_index_of(rig)
    tails = list(dict.fromkeys(p for k in range(1, 7) for p in resolve_joint(index, f"tail_{k}", mapping)))
    par = {p["id"]: p.get("parent") for p in rig["parts"]}
    chain = []
    for pid in tails:
        up = par.get(pid)
        while up and up not in tails:
            up = par.get(up)
        chain.append((pid, up))
    return tuple(chain), float(cap)


def cap_tail(tail: Tuple[Tuple[Tuple[str, Optional[str]], ...], float], pose: Dict[str, Dict[str, Any]]) -> None:
    """Clamp the summed bend down each tail chain to the cap, in place (each joint keeps its share)."""
    chain, cap = tail
    bend: Dict[str, float] = {}
    for pid, up in chain:
        above = bend.get(up, 0.0) if up else 0.0
        d = pose.get(pid)
        want = above + (d.get("rotate", 0.0) if d else 0.0)
        if abs(want) > cap and d is not None:
            d["rotate"] = math.copysign(cap, want) - above
            want = math.copysign(cap, want)
        bend[pid] = want


def joint_index_of(rig: Dict[str, Any]) -> Dict[str, List[str]]:
    from src.gallery.visuals.rigs import joint_index
    return joint_index(rig)


def _keep_level(rig: Dict[str, Any], clip: Dict[str, Any]) -> List[Tuple[str, Tuple[str, ...], float]]:
    """A prop held in a hand keeps the angle it has in idle while the arm swings (a cane stays upright in walk, a
    pan level in jump): [(prop part, its ancestors, their idle rotate sum)]."""
    by_id = {p["id"]: p for p in rig.get("parts") or []}
    idle = builtin("idle")
    ref_pose = sample(retarget(idle, rig), 0.0, 0.0, param_env(idle, {}))[0] if idle else {}
    out = []
    for p in rig.get("parts") or []:
        if not (re.match(r"^prop(_|$)", p["id"]) and p.get("parent") in ("hand_r", "hand_l")):
            continue
        anc, q = [], p.get("parent")
        while q and q in by_id:
            anc.append(q)
            q = by_id[q].get("parent")
        out.append((p["id"], tuple(anc), sum((ref_pose.get(a) or {}).get("rotate", 0.0) for a in anc)))
    return out


def sample(bound: Bound, p: float, t: float, env: Dict[str, float], lags: Optional[Dict[str, float]] = None
           ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, float]]:
    """(pose {part id: {prop: value}}, root {x, y, rotate}) at phase ``p`` (t = s into the clip).
    ``lags`` = per-part phase delays (rig part lag)."""
    env = {**env, "t": t, "dur": bound.clip["length"], "px": getattr(bound, "px", 1.0)}
    pose: Dict[str, Dict[str, Any]] = {}
    for parts, prop, ch, delay, gain in bound.bindings:
        for pid in parts:
            q = p - delay * env.get("overlap", 1.0) - (lags or {}).get(pid, 0.0)
            if bound.clip["kind"] == "once":
                q = max(0.0, min(1.0, q))
            try:
                v = ch.value(q, env)
            except ExprError:
                continue
            if prop in SCALE_PROPS and gain != 1.0:
                v = 1.0 + (v - 1.0) * gain
            elif prop not in STEP_PROPS and prop not in TARGET_PROPS and gain != 1.0:
                v = v * gain
            pose.setdefault(pid, {})[prop] = v
    for pid, anc, ref in bound.keep:
        turn = sum((pose.get(a) or {}).get("rotate", 0.0) for a in anc)
        if abs(turn - ref) > 1e-6:
            pose.setdefault(pid, {})["rotate"] = (pose.get(pid) or {}).get("rotate", 0.0) + ref - turn
    cap_tail(bound.tail, pose)
    root = {}
    for prop, ch in bound.root.items():
        try:
            root[prop] = ch.value(p if bound.clip["kind"] == "cycle" else max(0.0, min(1.0, p)), env)
        except ExprError:
            pass
    return pose, root


def advance(clip: Dict[str, Any], u: float, env: Dict[str, float]) -> float:
    """One-shot: share of the travel done at u (default: smooth over the whole clip)."""
    ch = clip.get("advance")
    if ch is None:
        return _ease("in_out", u)
    try:
        return float(ch.value(max(0.0, min(1.0, u)), env))
    except ExprError:
        return u


def stride_travel(bound: "Bound", rig: Dict[str, Any], env: Dict[str, float]) -> Optional[float]:
    """Rig px a travelling cycle must move per cycle so the ends it plants (contacts) do not slide on this rig:
    each planted end's sweep back along the body over its contact span / the span's share of the cycle,
    averaged over the ends. None when the clip has no contacts, its own ``advance`` profile, or no end
    sweeps back (the clip's nominal travel stands)."""
    from src.gallery.visuals.rigs import apply, joint_index, pose_transforms
    clip = bound.clip
    if clip["kind"] != "cycle" or not clip.get("contacts") or clip.get("advance") is not None:
        return None
    index = joint_index(rig)
    by_id = {p["id"]: p for p in rig["parts"]}
    got: List[float] = []
    for joint, spans in clip["contacts"].items():
        ends = resolve_joint(index, joint)
        if rig.get("kind") == "biped" and joint.startswith("hand_"):
            continue  # a person's hands never plant (cutout._plant)
        merged = sorted((float(x), float(y)) for x, y in spans)
        first = next((sp for sp in merged if sp[0] <= 1e-6), None)
        last = next((sp for sp in merged if sp[1] >= 1.0 - 1e-6), None)
        if first and last and first != last:
            merged = [sp for sp in merged if sp not in (first, last)] + [(last[0], 1.0 + first[1])]
        for end in ends:
            for a, b in merged:
                if b - a < 0.08:
                    continue
                m = 0.02
                xs = []
                for u in (a + m, b - m):
                    pose, root = sample(bound, u % 1.0, u * clip["length"], env)
                    T = pose_transforms(rig, {**pose, "__root__": {k: v for k, v in root.items()
                                                                     if k in ("y", "rotate")}})
                    xs.append(apply(T[end], *by_id[end]["joint"])[0])
                sweep = xs[0] - xs[1]
                if sweep > 0:
                    got.append(sweep / (b - a - 2 * m))
    if not got:
        return None
    got.sort()
    return got[len(got) // 2]


def contacts(clip: Dict[str, Any]) -> Dict[str, List[List[float]]]:
    return copy.deepcopy(clip.get("contacts") or {})


# ── secondary motion ──────────────────────────────────────────────────────

def spring_chain(angles: List[float], positions: List[Tuple[float, float]], dirs: List[Tuple[float, float]],
                 length: float, dt: float, *, stiffness: float = 90.0, damping: float = 0.35, gain: float = 1.0,
                 limit: float = 35.0) -> List[float]:
    """Deflection (degrees) per sample for one joint of a chain: a damped spring driven by the joint's own
    acceleration across its bone (it lags behind moves and overshoots stops). ``positions`` = world joint
    position per sample, ``dirs`` = unit bone direction per sample, ``length`` = bone length (same px)."""
    n = len(positions)
    out = [0.0] * n
    if n < 3 or length <= 0:
        return out
    w = math.sqrt(stiffness)
    d, v = 0.0, 0.0
    for i in range(n):
        if 0 < i < n - 1:
            ax = (positions[i + 1][0] - 2 * positions[i][0] + positions[i - 1][0]) / (dt * dt)
            ay = (positions[i + 1][1] - 2 * positions[i][1] + positions[i - 1][1]) / (dt * dt)
        else:
            ax = ay = 0.0
        bx, by = dirs[i]
        drive = -(bx * ay - by * ax) / length * gain
        cap = 4.0 * stiffness * math.radians(limit)
        drive = max(-cap, min(cap, drive))
        acc = -stiffness * d - 2 * damping * w * v + drive
        v += acc * dt
        d += v * dt
        lim = math.radians(limit)
        if d > lim:
            d, v = lim, min(v, 0.0)
        elif d < -lim:
            d, v = -lim, max(v, 0.0)
        out[i] = math.degrees(d)
    _ = angles
    return out


# ── built-in library ──────────────────────────────────────────────────────

def _legs(thigh: str, knee: str, foot: str = "", arm: str = "", elbow: str = "", hand: str = "", rs: float = 0.5,
          front_off: float = 0.5, front_r: Optional[float] = None) -> Dict[str, Dict[str, str]]:
    """Channels for both sides from phase-templated strings ({ph} = the side's phase expression)."""
    out: Dict[str, Dict[str, str]] = {}
    for side, off in (("l", 0.0), ("r", rs)):
        ph = f"(p+{off:g})" if off else "p"
        out[f"leg_upper_{side}"] = {"rotate": thigh.format(ph=ph)}
        out[f"leg_lower_{side}"] = {"rotate": knee.format(ph=ph)}
        if foot:
            out[f"foot_{side}"] = {"rotate": foot.format(ph=ph)}
        if arm:
            aoff = off + front_off if side == "l" or front_r is None else front_r
            aph = f"(p+{aoff:g})"
            out[f"arm_upper_{side}"] = {"rotate": arm.format(ph=aph)}
            if elbow:
                out[f"arm_lower_{side}"] = {"rotate": elbow.format(ph=aph)}
            if hand:
                out[f"hand_{side}"] = {"rotate": hand.format(ph=aph)}
    return out


_TAIL = {"chain": ["tail_1", "tail_2", "tail_3", "tail_4"], "delay": 0.09, "gain": 1.15}
_STEMS = {"chain": ["stem_1", "stem_2", "stem_3", "stem_4", "stem_5", "stem_6"], "delay": 0.07, "gain": 1.2}
_FLAP_WINDOWS = ((0.07, 0.5, 13), (0.78, 0.9, 15))


def _flap_swaps() -> List[List[Any]]:
    keys: List[List[Any]] = [[0, ""]]
    for i, (a, b, f) in enumerate(_FLAP_WINDOWS):
        keys.append([a, "open"])
        k = math.floor(a * 2 * f) + 1
        while k / (2 * f) < b - 1e-9:
            keys.append([round(k / (2 * f), 5), "open" if k % 2 == 0 else "down"])
            k += 1
        keys.append([b, "open" if i + 1 < len(_FLAP_WINDOWS) else ""])
    return keys


_AIR = "clamp((p - 0.12)/0.06, 0, 1)*clamp((0.86 - p)/0.06, 0, 1)"
_FLAP_CYCLE = [[0, "open"]]


def _flap_rotate(amp: float, gain: float) -> str:
    return " + ".join(f"{amp * gain:g}*sin(tau*{f}*p)*clamp((p - {a:g})/0.03, 0, 1)*clamp(({b:g} - p)/0.03, 0, 1)"
                      for a, b, f in _FLAP_WINDOWS)


def _builtin_raw() -> Dict[str, Dict[str, Any]]:
    """The engine's clips, then the clip verbs of the verb table ."""
    from src.gallery.visuals import verbs as VB
    raw = _engine_raw()
    for k, x in VB.clip_raws().items():
        raw.setdefault(k, x)
    return raw


def engine_names() -> Tuple[str, ...]:
    """The engine's own clip names (no verb-table clips)."""
    return tuple(_engine_raw())


def _engine_raw() -> Dict[str, Dict[str, Any]]:
    walk = _legs("-22*stride*sin(tau*{ph})", "30*stride*max(0, cos(tau*{ph}))^1.5",
                 "-12*stride*max(0, cos(tau*{ph}))",
                 "-20*stride*sin(tau*{ph})", "34*stride*max(0, cos(tau*{ph}))^1.5",
                 "-14*stride*max(0, cos(tau*{ph}))")
    walk.update({"chest": {"rotate": "1.5*sin(tau*2*p) + lean"}, "neck": {"rotate": "-1.2*sin(tau*2*p + 0.6)"},
                 "head": {"rotate": "-1.5*sin(tau*2*p + 1.2)"}, "tail_1": {"rotate": "6*amp*sin(tau*p)"},
                 "ear_r": {"rotate": "2*sin(tau*2*p + 1)"}, "ear_l": {"rotate": "2*sin(tau*2*p + 1.4)"},
                 "root": {"y": "-0.035*bounce*cos(tau*2*p)"}})
    run = _legs("-36*stride*sin(tau*{ph})", "62*stride*max(0, cos(tau*{ph}))^1.3",
                "-20*stride*max(0, cos(tau*{ph}))",
                "-34*stride*sin(tau*{ph})", "70*stride*max(0, cos(tau*{ph}))^1.3",
                "-22*stride*max(0, cos(tau*{ph}))")
    run.update({"chest": {"rotate": "2.5*sin(tau*2*p) + 3 + lean"}, "neck": {"rotate": "-3*sin(tau*2*p + 0.5)"},
                "head": {"rotate": "-2*sin(tau*2*p + 1)"}, "tail_1": {"rotate": "-6 + 7*amp*sin(tau*p)"},
                "ear_r": {"rotate": "-8 + 3*sin(tau*2*p + 1)"}, "ear_l": {"rotate": "-8 + 3*sin(tau*2*p + 1.5)"},
                "root": {"y": "-0.08*bounce*(0.5 - 0.5*cos(tau*2*p))", "rotate": "2*sin(tau*2*p)"}})
    gallop = _legs("-42*stride*sin(tau*{ph})", "58*stride*max(0, cos(tau*{ph}))^1.2",
                   "-18*stride*max(0, cos(tau*{ph}))",
                   "-46*stride*sin(tau*{ph})", "66*stride*max(0, cos(tau*{ph}))^1.2",
                   "-22*stride*max(0, cos(tau*{ph}))", rs=0.08, front_off=0.5, front_r=0.58)
    gallop.update({"chest": {"rotate": "9*stride*sin(tau*(p + 0.25)) + lean"},
                   "neck": {"rotate": "-7*sin(tau*(p + 0.3))"}, "head": {"rotate": "5*sin(tau*(p + 0.5))"},
                   "tail_1": {"rotate": "-10 + 9*amp*sin(tau*(p + 0.2))"},
                   "ear_r": {"rotate": "-14 + 4*sin(tau*p)"}, "ear_l": {"rotate": "-14 + 4*sin(tau*(p + 0.1))"},
                   "root": {"y": "-0.15*bounce*max(0, sin(tau*(p + 0.15)))",
                            "rotate": "-5*stride*sin(tau*(p + 0.05))"}})
    hop_hind = [[0, 10], [0.1, 48], [0.3, -28], [0.55, -24], [0.72, 12], [1, 10]]
    hop = {
        "root": {"y": "-0.95*bounce*max(0, sin(pi*clamp((p - 0.06)/0.56, 0, 1)))",
                 "rotate": [[0, 0], [0.1, -14], [0.35, 0], [0.58, 12], [0.75, 2], [1, 0]]},
        "leg_upper_l": {"rotate": hop_hind}, "leg_upper_r": {"rotate": [[u + (0.02 if 0 < u < 1 else 0), v]
                                                                        for u, v in hop_hind]},
        "leg_lower_l": {"rotate": [[0, 0], [0.1, -24], [0.3, 34], [0.6, 24], [0.8, 0], [1, 0]]},
        "leg_lower_r": {"rotate": [[0, 0], [0.12, -24], [0.32, 34], [0.62, 24], [0.82, 0], [1, 0]]},
        "foot_l": {"rotate": [[0, 0], [0.1, 34], [0.35, -12], [0.7, 0], [1, 0]]},
        "foot_r": {"rotate": [[0, 0], [0.12, 34], [0.37, -12], [0.72, 0], [1, 0]]},
        "arm_upper_l": {"rotate": [[0, 10], [0.15, 34], [0.42, -42], [0.6, -28], [0.76, 14], [1, 10]]},
        "arm_upper_r": {"rotate": [[0, 10], [0.17, 34], [0.45, -46], [0.62, -26], [0.78, 14], [1, 10]]},
        "arm_lower_l": {"rotate": [[0, 0], [0.2, 38], [0.45, 0], [1, 0]]},
        "arm_lower_r": {"rotate": [[0, 0], [0.22, 38], [0.47, 0], [1, 0]]},
        "chest": {"rotate": [[0, 0], [0.12, -4], [0.5, 4], [0.7, 0], [1, 0]]},
        "head": {"rotate": [[0, 0], [0.15, 6], [0.55, -6], [0.75, 2], [1, 0]]},
        "ear_l": {"rotate": [[0, 0], [0.14, -20], [0.42, 12], [0.66, -6], [1, 0]]},
        "ear_r": {"rotate": [[0, 0], [0.12, -18], [0.4, 14], [0.64, -5], [1, 0]]},
        "tail_1": {"rotate": [[0, 0], [0.2, -15], [0.6, 10], [1, 0]]},
        "hips": {"scale_x": [[0, 1.05], [0.1, 1.07], [0.3, 1.08], [0.5, 1.0], [0.66, 1.06], [0.8, 1.04], [1, 1.05]],
                 "scale_y": [[0, 0.95], [0.1, 0.92], [0.3, 0.95], [0.5, 1.0], [0.66, 0.93], [0.8, 0.96], [1, 0.95]]}}
    crouch_legs = {"leg_upper_l": {"rotate": [[0, 0], [1, -28, "out"]]},
                   "leg_upper_r": {"rotate": [[0, 0], [1, -30, "out"]]},
                   "leg_lower_l": {"rotate": [[0, 0], [1, 52, "out"]]}, "leg_lower_r": {"rotate": [[0, 0], [1, 54, "out"]]},
                   "foot_l": {"rotate": [[0, 0], [1, -24, "out"]]}, "foot_r": {"rotate": [[0, 0], [1, -24, "out"]]},
                   "arm_upper_l": {"rotate": [[0, 0], [1, -26, "out"]]}, "arm_upper_r": {"rotate": [[0, 0], [1, -24, "out"]]},
                   "arm_lower_l": {"rotate": [[0, 0], [1, 48, "out"]]}, "arm_lower_r": {"rotate": [[0, 0], [1, 46, "out"]]},
                   "hand_l": {"rotate": [[0, 0], [1, -22, "out"]]}, "hand_r": {"rotate": [[0, 0], [1, -22, "out"]]}}
    pounce = {
        "root": {"y": [[0, 0], [0.3, 0.24, "out"], [0.42, 0.26], [0.47, 0.08, "out"], [0.64, -1.0, "in_out"],
                       [0.84, 0.04, "in"], [0.9, 0.22, "out"], [1, 0.12, "in_out"]],
                 "rotate": [[0, 0], [0.4, 4], [0.48, -9], [0.68, 3], [0.84, 10], [0.92, 7], [1, 3, "in_out"]]},
        "chest": {"rotate": [[0, 0], [0.35, 6], [0.55, -3], [0.84, 5], [1, 4]]},
        "neck": {"rotate": [[0, 0], [0.35, 12], [0.6, -8], [0.86, 10], [1, 14]]},
        "head": {"rotate": [[0, 0], [0.35, -6], [0.6, 4], [1, 8]]},
        "ear_l": {"rotate": [[0, 0], [0.35, -16], [0.6, -22], [0.9, -6], [1, -8]]},
        "ear_r": {"rotate": [[0, 0], [0.35, -14], [0.6, -20], [0.9, -4], [1, -6]]},
        "tail_1": {"rotate": [[0, 0], [0.3, -16], [0.36, -8], [0.4, -16], [0.52, 12], [0.72, -8], [1, -4]]},
        "hips": {"scale_x": [[0, 1], [0.3, 1.05], [0.45, 1.05], [0.55, 1.07], [0.75, 1.02], [0.88, 1.07],
                             [0.94, 0.98, "out"], [1, 1, "in_out"]],
                 "scale_y": [[0, 1], [0.3, 0.93], [0.45, 0.92], [0.55, 0.95], [0.75, 0.99], [0.88, 0.91],
                             [0.94, 1.02, "out"], [1, 1, "in_out"]]}}
    for side, d in (("l", 0.0), ("r", 0.02)):
        pounce[f"leg_upper_{side}"] = {"rotate": [[0, 0], [0.35, -30], [0.42 + d, -30], [0.5 + d, 56], [0.66, 24],
                                                  [0.86, -12], [1, -4, "in_out"]]}
        pounce[f"leg_lower_{side}"] = {"rotate": [[0, 0], [0.35, 56], [0.42 + d, 56], [0.5 + d, -6], [0.7, 14],
                                                  [0.86, 34], [1, 22, "in_out"]]}
        pounce[f"foot_{side}"] = {"rotate": [[0, 0], [0.35, -26], [0.5 + d, 30], [0.75, 0], [1, -8]]}
        pounce[f"arm_upper_{side}"] = {"rotate": [[0, 0], [0.35, -18], [0.46 + d, 14], [0.6 + d, -62], [0.8, -58],
                                                  [0.88, -30], [1, -16 - 6 * (side == "r"), "in_out"]]}
        pounce[f"arm_lower_{side}"] = {"rotate": [[0, 0], [0.35, 44], [0.5 + d, 30], [0.62, -12], [0.86, 0],
                                                  [1, 12]]}
    # Weighted jump: ~0.4-0.5 body height (0.85 hip heights), ease-out rise, short hang, ease-in fall; arms
    # swing back on the crouch, up on take-off, overlap down past rest on landing
    jump = {"root": {"y": [[0, 0], [0.2, 0.2, "out"], [0.32, 0.22], [0.4, 0, "out"], [0.6, -0.85],
                           [0.68, -0.82, "in"], [0.84, 0, "in"], [0.9, 0.14, "out"], [1, 0]]},
            "hips": {"scale_x": [[0, 1], [0.3, 1.08], [0.42, 0.95], [0.6, 0.97], [0.84, 1], [0.9, 1.09], [1, 1]],
                     "scale_y": [[0, 1], [0.3, 0.9], [0.42, 1.07], [0.6, 1.04], [0.84, 1], [0.9, 0.88], [1, 1]]},
            "leg_upper_l": {"rotate": [[0, 0], [0.3, -30], [0.42, 14], [0.6, -48], [0.84, -6], [0.9, -32], [1, 0]]},
            "leg_upper_r": {"rotate": [[0, 0], [0.3, -32], [0.44, 16], [0.6, -50], [0.84, -6], [0.9, -34], [1, 0]]},
            "leg_lower_l": {"rotate": [[0, 0], [0.3, 58], [0.42, 0], [0.6, 84], [0.84, 6], [0.9, 62], [1, 0]]},
            "leg_lower_r": {"rotate": [[0, 0], [0.3, 60], [0.44, 0], [0.6, 86], [0.84, 6], [0.9, 64], [1, 0]]},
            "arm_upper_l": {"rotate": [[0, 0], [0.3, 20], [0.45, -40], [0.65, -20], [0.9, 10], [1, 0]]},
            "arm_upper_r": {"rotate": [[0, 0], [0.3, 22], [0.47, -44], [0.67, -22], [0.9, 10], [1, 0]]},
            "arm_lower_l": {"rotate": [[0, 0], [0.3, 30], [0.5, -10], [0.9, 20], [1, 0]]},
            "arm_lower_r": {"rotate": [[0, 0], [0.3, 30], [0.5, -10], [0.9, 20], [1, 0]]},
            "chest": {"rotate": [[0, 0], [0.3, 5], [0.5, -3], [0.9, 4], [1, 0]]},
            "ear_l": {"rotate": [[0, 0], [0.42, -16], [0.7, 12], [1, 0]]},
            "ear_r": {"rotate": [[0, 0], [0.42, -14], [0.7, 12], [1, 0]]},
            "tail_1": {"rotate": [[0, 0], [0.42, -12], [0.7, 14], [1, 0]]}}
    jump_arms = {k: v for k, v in (
        ("arm_upper_l", {"rotate": [[0, 0], [0.3, 40, "in_out"], [0.46, -92, "out"], [0.64, -84], [0.82, -40],
                                    [0.9, 22, "out"], [1, 0]]}),
        ("arm_upper_r", {"rotate": [[0, 0], [0.31, 44, "in_out"], [0.48, -108, "out"], [0.66, -98], [0.84, -48],
                                    [0.92, 26, "out"], [1, 0]]}),
        ("arm_lower_l", {"rotate": [[0, 0], [0.3, -24], [0.42, -12], [0.52, -10], [0.84, -8], [0.92, -26], [1, 0]]}),
        ("arm_lower_r", {"rotate": [[0, 0], [0.31, -26], [0.44, -14], [0.54, -12], [0.86, -8], [0.94, -28], [1, 0]]}),
        ("leg_upper_l", {"rotate": [[0, 0], [0.3, -30], [0.42, 14], [0.6, -30], [0.84, -6], [0.9, -30], [1, 0]]}),
        ("leg_upper_r", {"rotate": [[0, 0], [0.3, -32], [0.44, 16], [0.6, -62], [0.84, -8], [0.9, -36], [1, 0]]}),
        ("leg_lower_l", {"rotate": [[0, 0], [0.3, 58], [0.42, 0], [0.6, 64], [0.84, 6], [0.9, 60], [1, 0]]}),
        ("leg_lower_r", {"rotate": [[0, 0], [0.3, 60], [0.44, 0], [0.6, 96], [0.84, 8], [0.9, 66], [1, 0]]}))}
    heavy_jump = {"root": {"y": [[0, 0], [0.2, 0.1, "out"], [0.32, 0.11], [0.4, 0, "out"], [0.6, -0.42],
                                 [0.68, -0.4, "in"], [0.84, 0, "in"], [0.9, 0.06, "out"], [1, 0]]},
                  "hips": {"scale_x": [[0, 1], [0.3, 1.04], [0.42, 0.98], [0.84, 1], [0.9, 1.04], [1, 1]],
                           "scale_y": [[0, 1], [0.3, 0.95], [0.42, 1.03], [0.84, 1], [0.9, 0.95], [1, 1]]},
                  "chest": {"rotate": [[0, 0], [0.3, 3], [0.5, -2], [0.9, 2], [1, 0]]},
                  "ear_l": jump["ear_l"], "ear_r": jump["ear_r"], "tail_1": jump["tail_1"]}
    TH, KN, FT, AU, AL, HA = 18, 36, 18, 16, 34, 16
    for side, d in (("l", 0.0), ("r", 0.02)):
        heavy_jump[f"leg_upper_{side}"] = {"rotate": [[0, 0], [0.3 + d, -TH], [0.42 + d, 6], [0.6, -20],
                                                      [0.84, -2], [0.9, -TH], [1, 0]]}
        heavy_jump[f"leg_lower_{side}"] = {"rotate": [[0, 0], [0.3 + d, KN], [0.42 + d, 0], [0.6, 36], [0.84, 2],
                                                      [0.9, KN], [1, 0]]}
        heavy_jump[f"foot_{side}"] = {"rotate": [[0, 0], [0.3 + d, -FT], [0.42 + d, 0], [0.84, 0], [0.9, -FT],
                                                 [1, 0]]}
        heavy_jump[f"arm_upper_{side}"] = {"rotate": [[0, 0], [0.3 + d, -AU], [0.45 + d, -14], [0.65, -8],
                                                      [0.84, 0], [0.9, -AU], [1, 0]]}
        heavy_jump[f"arm_lower_{side}"] = {"rotate": [[0, 0], [0.3 + d, AL], [0.5, 10], [0.84, 0], [0.9, AL],
                                                      [1, 0]]}
        heavy_jump[f"hand_{side}"] = {"rotate": [[0, 0], [0.3 + d, -HA], [0.5, 0], [0.84, 0], [0.9, -HA],
                                                 [1, 0]]}
    lateral = {"foot_l": [[0.25, 0.75]], "foot_r": [[0.75, 1.0], [0.0, 0.25]], "hand_l": [[0.5, 1.0]],
               "hand_r": [[0.0, 0.5]]}
    hoof_walk = _legs("-18*stride*sin(tau*{ph})", "26*stride*max(0, cos(tau*{ph}))^1.5",
                      "-10*stride*max(0, cos(tau*{ph}))",
                      "-17*stride*sin(tau*{ph})", "44*stride*max(0, cos(tau*{ph}))^1.6",
                      "-16*stride*max(0, cos(tau*{ph}))", front_off=0.75, front_r=0.25)
    hoof_walk.update({"neck": {"rotate": "2.6*sin(tau*2*p + 0.5)"}, "head": {"rotate": "-1.6*sin(tau*2*p + 1.1)"},
                      "chest": {"rotate": "0.8*sin(tau*2*p) + lean"},
                      "root": {"y": "-0.025*bounce*cos(tau*2*p)"}})
    heavy_walk = _legs("-13*stride*sin(tau*{ph})", "14*stride*max(0, cos(tau*{ph}))^1.5",
                       "-6*stride*max(0, cos(tau*{ph}))",
                       "-12*stride*sin(tau*{ph})", "18*stride*max(0, cos(tau*{ph}))^1.5",
                       "-8*stride*max(0, cos(tau*{ph}))", front_off=0.75, front_r=0.25)
    heavy_walk.update({"neck": {"rotate": "1.2*sin(tau*2*p + 0.6)"}, "head": {"rotate": "1.4*sin(tau*2*p + 1.4)"},
                       "chest": {"rotate": "0.6*sin(tau*2*p) + lean"},
                       "root": {"y": "-0.015*bounce*cos(tau*2*p)", "rotate": "0.7*sin(tau*2*p)"}})
    heavy_run = _legs("-19*stride*sin(tau*{ph})", "22*stride*max(0, cos(tau*{ph}))^1.4",
                      "-9*stride*max(0, cos(tau*{ph}))",
                      "-18*stride*sin(tau*{ph})", "28*stride*max(0, cos(tau*{ph}))^1.4",
                      "-11*stride*max(0, cos(tau*{ph}))", front_off=0.75, front_r=0.25)
    heavy_run.update({"neck": {"rotate": "2*sin(tau*2*p + 0.5)"}, "head": {"rotate": "1.6*sin(tau*2*p + 1.2)"},
                      "chest": {"rotate": "1.2*sin(tau*2*p) + 2 + lean"},
                      "root": {"y": "-0.03*bounce*cos(tau*2*p)", "rotate": "1.1*sin(tau*2*p)"}})
    pace_walk = _legs("-20*stride*sin(tau*{ph})", "28*stride*max(0, cos(tau*{ph}))^1.5",
                      "-10*stride*max(0, cos(tau*{ph}))",
                      "-18*stride*sin(tau*{ph})", "36*stride*max(0, cos(tau*{ph}))^1.5",
                      "-14*stride*max(0, cos(tau*{ph}))", front_off=0.0, front_r=0.5)
    pace_walk.update({"neck": {"rotate": "4.5*sin(tau*2*p + 0.5)"}, "head": {"rotate": "-3*sin(tau*2*p + 1.2)"},
                      "root": {"y": "-0.02*bounce*cos(tau*2*p)", "rotate": "0.8*sin(tau*p)"}})
    pace = {"foot_l": [[0.25, 0.75]], "foot_r": [[0.75, 1.0], [0.0, 0.25]], "hand_l": [[0.25, 0.75]],
            "hand_r": [[0.75, 1.0], [0.0, 0.25]]}
    waddle = {"leg_upper_l": {"rotate": "-16*stride*sin(tau*p)"},
              "leg_upper_r": {"rotate": "-16*stride*sin(tau*(p+0.5))"},
              "leg_lower_l": {"rotate": "10*stride*max(0, cos(tau*p))^1.5"},
              "leg_lower_r": {"rotate": "10*stride*max(0, cos(tau*(p+0.5)))^1.5"},
              "foot_l": {"rotate": "-12*stride*max(0, cos(tau*p))"},
              "foot_r": {"rotate": "-12*stride*max(0, cos(tau*(p+0.5)))"},
              "wing_l": {"rotate": "14 + 6*amp*sin(tau*2*p + 0.4)"}, "wing_r": {"rotate": "16 + 6*amp*sin(tau*2*p)"},
              "head": {"rotate": "-4*sin(tau*p + 0.8)"}, "tail_1": {"rotate": "9*amp*sin(tau*p)"},
              "root": {"y": "-0.07*bounce*cos(tau*2*p)", "rotate": "8*amp*sin(tau*p)"}}
    def crawl(a_thigh: float, a_knee: float) -> Dict[str, Dict[str, str]]:
        out: Dict[str, Dict[str, str]] = {}
        for side, off in (("l", 0.5), ("r", 0.0)):
            for leg, d in (("leg_mid", 0.0), ("leg_mid2", 0.5)):
                ph = f"(p+{(off + d) % 1:g})"
                out[f"{leg}_{side}"] = {"rotate": f"-{a_thigh:g}*stride*sin(tau*{ph})"}
                out[f"{leg}_lower_{side}"] = {"rotate": f"{a_knee:g}*stride*max(0, cos(tau*{ph}))^1.5"}
        out.update(_legs(f"-{a_thigh * 0.7:g}*stride*sin(tau*{{ph}})", f"{a_knee * 0.3:g}*stride*max(0, cos(tau*{{ph}}))^1.5",
                         "0", f"-{a_thigh * 0.7:g}*stride*sin(tau*{{ph}})",
                         f"{a_knee * 0.3:g}*stride*max(0, cos(tau*{{ph}}))^1.5", "0"))
        return out
    def glide(tilt: float) -> Dict[str, Dict[str, str]]:
        """No feet: leans into the way, bobs, arms and wisp trail."""
        out = {f"{j}_{s}": {"rotate": "0"} for j in ("leg_upper", "leg_lower", "foot") for s in "lr"}
        for s, off in (("l", 0.4), ("r", 0.0)):
            out[f"arm_upper_{s}"] = {"rotate": f"{8 * tilt:g} + 5*amp*sin(tau*p + {off:g})"}
            out[f"arm_lower_{s}"] = {"rotate": f"-14 + 4*amp*sin(tau*p + {off + 0.6:g})"}
        out.update(hips={"rotate": "0"}, spine={"rotate": f"{2 * tilt:g} + lean"}, chest={"rotate": "0"},
                   head={"rotate": f"{-4 * tilt:g} + 2*sin(tau*p + 0.8)"},
                   tail_1={"rotate": f"{4 * tilt:g} + 6*amp*sin(tau*p - 0.6)"},
                   root={"y": "-0.05*bounce*(0.5 + 0.5*sin(tau*p))", "rotate": f"{5 * tilt:g}", "x": "0"})
        return out
    galumph = {"hips": {"rotate": "-3*stride*sin(tau*p)"},
               "tail_1": {"rotate": "-4*stride*sin(tau*p)"},
               "tail_2": {"rotate": "-3*stride*sin(tau*(p - 0.1))"},
               "tail_3": {"rotate": "-3*stride*sin(tau*(p - 0.2))"},
               "fin_r": {"rotate": "-12*stride*(1 - cos(tau*p))"},
               "fin_l": {"rotate": "-10*stride*(1 - cos(tau*p + 0.4))"},
               "head": {"rotate": "2.5*sin(tau*p + 0.5)"},
               "root": {"y": "-0.015*bounce*(0.5 + 0.5*sin(tau*p))"}}
    insect_flap = {"wing_r": {"rotate": "-20 + 52*amp*sin(tau*2*p)", "swap": [[0, "open"], [0.25, "down"], [0.5, "open"],
                                                                            [0.75, "down"]]},
                   "wing_l": {"rotate": "-18 + 46*amp*sin(tau*2*p + 0.2)",
                              "swap": [[0, "open"], [0.25, "down"], [0.5, "open"], [0.75, "down"]]},
                   "wing_tip_r": {"rotate": "-14 + 40*amp*sin(tau*2*p - 0.3)"},
                   "wing_tip_l": {"rotate": "-12 + 36*amp*sin(tau*2*p - 0.1)"},
                   "root": {"y": "-0.35*bounce*(0.5 + 0.5*sin(tau*2*p - 1.2))"}}
    insect_beat = {f"wing{t}_{s}": {"rotate": f"{a}*sin(tau*27*p)*clamp((p - 0.06)/0.04, 0, 1)*clamp((0.9 - p)/0.04, 0, 1)"}
                   for t, s, a in (("", "r", 50), ("", "l", 44), ("_tip", "r", 38), ("_tip", "l", 34))}
    return {
        "walk": {"kind": "cycle", "length": 1.0, "travel": 1.5, "for": ["quadruped", "biped", "bird"],
                 "for_plans": ["flipper"],
                 "by_plan": {"flipper": {"length": 1.1, "travel": 0.6, "channels": galumph, "contacts": {}},
                             "hoofed": {"length": 1.25, "travel": 1.4, "channels": hoof_walk, "contacts": lateral},
                             "crawling": {"channels": crawl(16, 18)},
                             "heavy": {"length": 1.5, "travel": 1.1, "channels": heavy_walk, "contacts": lateral},
                             "long_neck": {"length": 1.5, "travel": 1.8, "channels": pace_walk, "contacts": pace},
                             "hopping": {"use": "hop", "length": 0.95, "travel": 2.4, "params": {"bounce": 0.45}},
                             "perching": {"channels": {"head": {"rotate": "3*sin(tau*2*p + 0.6)"}}},
                             "hovering": {"length": 2.0, "travel": 2.0, "contacts": {}, "channels": glide(1.0)},
                             "waddling": {"length": 0.8, "travel": 0.8, "channels": waddle}},
                 "description": "steady walk; diagonal legs together (biped: arms swing against the legs)",
                 "channels": walk, "follow": [_TAIL],
                 "by_kind": {"biped": {"arm_upper_l": {"rotate": "-24*stride*sin(tau*(p+0.5))"},
                                       "arm_upper_r": {"rotate": "-24*stride*sin(tau*p)"},
                                       "arm_lower_l": {"rotate": "-6 - 22*stride*max(0, sin(tau*(p+0.44)))"},
                                       "arm_lower_r": {"rotate": "-6 - 22*stride*max(0, sin(tau*(p-0.06)))"},
                                       "spine": {"rotate": "1 + lean"}}},
                 "contacts": {"foot_l": [[0.25, 0.75]], "foot_r": [[0.75, 1.0], [0.0, 0.25]],
                              "hand_l": [[0.75, 1.0], [0.0, 0.25]], "hand_r": [[0.25, 0.75]]}},
        "run": {"kind": "cycle", "length": 0.62, "travel": 2.8, "for": ["quadruped", "biped"],
                "by_plan": {"hoofed": {"length": 0.7, "travel": 2.6,
                                       "channels": {"neck": {"rotate": "2.4*sin(tau*2*p + 0.4)"}}},
                            "heavy": {"length": 0.95, "travel": 1.8, "channels": heavy_run, "contacts": lateral},
                            "long_neck": {"use": "gallop", "length": 0.8, "travel": 3.6,
                                          "channels": {"neck": {"rotate": "6*sin(tau*(p + 0.3))"}}},
                            "hopping": {"use": "hop", "length": 0.6, "travel": 5.6},
                            "hovering": {"length": 1.2, "travel": 3.2, "contacts": {}, "channels": glide(2.2)},
                            "crawling": {"channels": crawl(24, 26)}},
                "description": "fast trot / run with a flight phase", "channels": run, "follow": [_TAIL],
                "by_kind": {"biped": {"arm_lower_l": {"rotate": "-70"}, "arm_lower_r": {"rotate": "-70"},
                                      "spine": {"rotate": "6 + lean"}}},
                "contacts": {"foot_l": [[0.3, 0.7]], "foot_r": [[0.8, 1.0], [0.0, 0.2]]}},
        "gallop": {"kind": "cycle", "length": 0.5, "travel": 3.4, "for": ["quadruped"],
                   "by_plan": {"hoofed": {"channels": {"neck": {"rotate": "-9*sin(tau*(p + 0.3))"}}},
                               "heavy": {"use": "run", "length": 0.8, "travel": 2.2, "channels": heavy_run,
                                         "contacts": lateral},
                               "hopping": {"use": "hop", "length": 0.5, "travel": 6.6, "params": {"bounce": 1.2}}},
                   "description": "full-speed gallop: hind pair then front pair, spine flexes, ears back",
                   "channels": gallop, "follow": [_TAIL],
                   "contacts": {"foot_l": [[0.3, 0.6]], "foot_r": [[0.38, 0.68]], "hand_l": [[0.8, 1.0], [0.0, 0.1]],
                                "hand_r": [[0.88, 1.0], [0.0, 0.18]]}},
        "hop": {"kind": "cycle", "length": 0.75, "travel": 3.4, "for": ["quadruped", "biped", "bird"],
                "description": "bunny hop: hind legs push together, front paws reach, ears trail",
                "by_plan": {"hopping": {"travel": 5.2}},
                "advance": [[0, 0], [0.08, 0.03], [0.62, 0.97, "in_out"], [1, 1]],
                "channels": hop, "follow": [_TAIL],
                # A bird hops on both feet together (legs never cross)
                "by_kind": {"bird": {
                    "leg_upper_l": {"rotate": [[0, 0], [0.1, 14], [0.32, -22], [0.6, -12], [0.8, 0], [1, 0]]},
                    "leg_upper_r": {"rotate": [[0, 0], [0.1, 14], [0.32, -22], [0.6, -12], [0.8, 0], [1, 0]]},
                    "foot_l": {"rotate": [[0, 0], [0.1, -10], [0.35, 20], [0.7, 0], [1, 0]]},
                    "foot_r": {"rotate": [[0, 0], [0.1, -10], [0.35, 20], [0.7, 0], [1, 0]]},
                    "root": {"y": "-0.95*bounce*max(0, sin(pi*clamp((p - 0.06)/0.56, 0, 1)))",
                             "rotate": [[0, 0], [0.1, -6], [0.35, 0], [0.58, 5], [0.75, 1], [1, 0]]}},
                    # A person's elbows flex forward, knees never past straight
                    "biped": {"arm_lower_l": {"rotate": [[0, 0], [0.2, -38], [0.45, 0], [1, 0]]},
                              "arm_lower_r": {"rotate": [[0, 0], [0.22, -38], [0.47, 0], [1, 0]]},
                              "leg_lower_l": {"rotate": [[0, 0], [0.1, 0], [0.3, 34], [0.6, 24], [0.8, 0], [1, 0]]},
                              "leg_upper_r": {"rotate": [[0, 10], [0.1, 48], [0.3, -46], [0.55, -40], [0.72, 12],
                                                         [1, 10]]},
                              "leg_lower_r": {"rotate": [[0, 0], [0.12, 0], [0.32, 54], [0.62, 30], [0.82, 0],
                                                         [1, 0]]}}},
                "contacts": {"foot_l": [[0.62, 1.0], [0.0, 0.08]], "foot_r": [[0.64, 1.0], [0.0, 0.1]],
                             "hand_l": [[0.6, 0.9]], "hand_r": [[0.62, 0.92]]}},
        "idle": {"kind": "cycle", "length": 3.2, "travel": 0.0,
                 "description": "standing: slow breathing, small head and tail drift",
                 "channels": {"chest": {"scale": "1 + 0.012*amp*sin(tau*p)"},
                              "spine": {"scale": "1 + 0.01*amp*sin(tau*p)"},
                              "neck": {"rotate": "1.5*amp*sin(tau*p + 0.8)"},
                              "head": {"rotate": "-1.2*amp*sin(tau*p + 1.6)"},
                              "tail_1": {"rotate": "4*amp*sin(tau*p)"},
                              "ear_l": {"rotate": "1.5*amp*sin(tau*p + 2)"}, "ear_r": {"rotate": "1.5*amp*sin(tau*p + 2.4)"},
                              "arm_upper_l": {"rotate": "1.5*amp*sin(tau*p + 0.4)"},
                              "arm_upper_r": {"rotate": "-1.5*amp*sin(tau*p + 0.9)"},
                              "root": {"y": "-0.006*amp*sin(tau*p)"}},
                 "by_kind": {"biped": {"arm_upper_r": {"rotate": "-7 - 1.5*amp*sin(tau*p + 0.9)"},
                                       "arm_upper_l": {"rotate": "8 + 1.5*amp*sin(tau*p + 0.4)"},
                                       "arm_lower_r": {"rotate": "-12"}, "arm_lower_l": {"rotate": "-8"},
                                       "leg_upper_l": {"rotate": "4"}, "leg_upper_r": {"rotate": "-4"}}},
                 "follow": [_TAIL]},
        "look_around": {"kind": "once", "length": 3.0, "description": "turns the head one way, then the other",
                        "channels": {"neck": {"rotate": [[0, 0], [0.15, -10], [0.35, -10], [0.5, 8], [0.7, 8],
                                                         [0.85, 0], [1, 0]]},
                                     "head": {"rotate": [[0, 0], [0.15, -9], [0.35, -12], [0.5, 10], [0.7, 12],
                                                         [0.88, 0], [1, 0]]},
                                     "ear_r": {"rotate": [[0, 0], [0.2, -6], [0.55, 6], [1, 0]]},
                                     "ear_l": {"rotate": [[0, 0], [0.22, -6], [0.57, 6], [1, 0]]}}},
        "crouch": {"kind": "once", "length": 0.6, "description": "sinks low and holds (the start of a pounce)",
                   "channels": {**crouch_legs, "root": {"y": [[0, 0], [1, 0.22, "out"]], "rotate": [[0, 0], [1, 3]]},
                                "chest": {"rotate": [[0, 0], [1, 6]]}, "neck": {"rotate": [[0, 0], [1, 10]]},
                                "tail_1": {"rotate": [[0, 0], [1, -12]]}, "ear_l": {"rotate": [[0, 0], [1, -10]]},
                                "ear_r": {"rotate": [[0, 0], [1, -10]]}},
                   "by_kind": {"bird": {"root": {"y": [[0, 0], [1, 0.05, "out"]], "rotate": [[0, 0], [1, 0]]},
                                        "leg_upper_l": {"rotate": [[0, 0], [1, -8, "out"]]},
                                        "leg_upper_r": {"rotate": [[0, 0], [1, -8, "out"]]},
                                        "foot_l": {"rotate": [[0, 0], [1, 8, "out"]]},
                                        "foot_r": {"rotate": [[0, 0], [1, 8, "out"]]},
                                        "tail_1": {"rotate": [[0, 0], [1, -6]]}},
                                "biped": {"arm_lower_l": {"rotate": [[0, 0], [1, -44, "out"]]},
                                          "arm_lower_r": {"rotate": [[0, 0], [1, -42, "out"]]}}}},
        "crouch_pounce": {"kind": "once", "length": 1.5, "travel": 2.4, "for": ["quadruped"], "hold": True,
                          "description": "crouches, wiggles, leaps forward in an arc, lands front paws first and pins "
                                         "(the landing pose holds until the next beat)",
                          "advance": [[0, 0], [0.44, 0, "in_out"], [0.86, 1]], "channels": pounce,
                          "follow": [_TAIL]},
        "jump": {"kind": "once", "length": 1.0, "travel": 0.0, "description": "crouch, spring straight up, land",
                 "channels": jump, "follow": [_TAIL], "by_kind": {"biped": jump_arms},
                 # Many legs: a level chest, or its leg pairs lever the planted ones away
                 "by_plan": {"heavy": {"length": 1.1, "channels": heavy_jump},
                             "crawling": {"channels": {"chest": {"rotate": [[0, 0], [1, 0]]}}}},
                 "contacts": {"foot_l": [[0.0, 0.42], [0.84, 1.0]], "foot_r": [[0.0, 0.44], [0.84, 1.0]]}},
        "wave": {"kind": "cycle", "length": 1.0, "blend": 0.35, "description": "raises the near front limb and waves",
                 "channels": {"arm_upper_r": {"rotate": "-58 + 4*amp*sin(tau*p)"},
                              # The carpus flexes (paw hangs), was bent forward past straight
                              "arm_lower_r": {"rotate": "28 + 18*amp*sin(tau*p)"}},
                 "by_kind": {"biped": {"arm_upper_r": {"rotate": "-128 + 4*amp*sin(tau*p)"},
                                       "arm_lower_r": {"rotate": "-42 + 20*amp*sin(tau*p)"},
                                       "head": {"rotate": "-3"}}}},
        "talk": {"kind": "cycle", "length": 5.0, "blend": 0.6,
                 "description": "talking: varied hand gestures (raise, open out, drop to the side, the other "
                                "hand joins), small head nods",
                 "channels": {"neck": {"rotate": "1.5*amp*sin(tau*4*p)"}, "head": {"rotate": "2*amp*sin(tau*4*p + 0.6)"},
                              "chest": {"scale": "1 + 0.01*amp*sin(tau*2*p)"}},
                 "by_kind": {"biped": {**_talk_arms(),
                                       "leg_upper_l": {"rotate": "4"}, "leg_upper_r": {"rotate": "-4"},
                                       "spine": {"scale": "1 + 0.01*amp*sin(tau*2*p)"}}}},
        "talk_hands": {"kind": "cycle", "length": 5.0, "additive": True,
                       "description": "talking hand gestures as a layer on another motion", "channels": {},
                       "by_kind": {"biped": _talk_arms(rest=(-7, -12, 8, -8), gain=0.8)}},
        "graze": {"kind": "once", "length": 1.6, "hold": True, "for": ["quadruped"],
                  "by_plan": {pl: {"channels": {"neck": {"rotate": [[0, 0], [0.3, 26, "in_out"], [1, 26]]}}}
                              for pl in ("paw", "hopping")},
                  "description": "lowers the head to the grass and nibbles; the pose holds until the next beat",
                  "channels": {"chest": {"rotate": [[0, 0], [0.3, 18, "in_out"], [1, 18]]},
                               "arm_upper_l": {"rotate": [[0, 0], [0.3, -18, "in_out"], [1, -18]]},
                               "arm_upper_r": {"rotate": [[0, 0], [0.3, -18, "in_out"], [1, -18]]},
                               "neck": {"rotate": [[0, 0], [0.3, 52, "in_out"], [1, 52]]},
                               "head": {"rotate": [[0, 0], [0.3, 12, "in_out"], [0.45, 18], [0.55, 10], [0.65, 18],
                                                   [0.75, 10], [0.85, 16], [1, 14]]},
                               "ear_l": {"rotate": [[0, 0], [0.3, -30], [1, -28]]},
                               "ear_r": {"rotate": [[0, 0], [0.3, -28], [1, -26]]},
                               "tail_1": {"rotate": [[0, 0], [0.3, 6], [1, 4]]}}},
        "nod": {"kind": "once", "length": 0.9, "description": "two nods",
                "channels": {"neck": {"rotate": [[0, 0], [0.25, 8], [0.5, -2], [0.75, 7], [1, 0]]},
                             "head": {"rotate": [[0, 0], [0.25, 10], [0.5, -3], [0.75, 9], [1, 0]]}}},
        **{name: {"kind": "once", "length": length, "hold": True,
                  "for": ["biped", "quadruped", "bird", "fish", "snake"],
                  "description": text,
                  "channels": {"chest": {"rotate": [[0, 0], [0.5, 2], [1, 2]]},
                               "head": {"rotate": [[0, 0], [1, 0]]}},
                  "contacts": {"foot_l": [[0, 1]], "foot_r": [[0, 1]], "hand_l": [[0, 1]], "hand_r": [[0, 1]]}}
           for name, length, text in (
               ("reach", 1.0, "reaches a hand to a target (to {id, part} | [x, y]): bends, crouches, looks; then "
                              "still | pat | stroke"),
               ("point", 0.8, "points the arm straight at a target (to {id, part} | [x, y]), no contact"),
               ("give", 1.2, "hands a held prop (what) to another's hand (to)"))},
        "tail_wag": {"kind": "cycle", "length": 0.45, "additive": True, "description": "quick tail wag (layer)",
                     "channels": {"tail_1": {"rotate": "-22*amp*sin(tau*p)"}},
                     "follow": [{"chain": ["tail_1", "tail_2", "tail_3", "tail_4"], "delay": 0.12, "gain": 1.15}]},
        "sway": {"kind": "cycle", "length": 3.0, "description": "bends in the wind from the base (plants, trees, "
                 "hair); lean = wind push", "params": {},
                 "channels": {"stem_1": {"rotate": "lean*0.4 + amp*(3.5*sin(tau*p) + 1.4*sin(tau*2*p + 1.3))"},
                              "bloom": {"rotate": "amp*3*sin(tau*(p - 0.2))"}, "leaf": {"rotate": "amp*4*sin(tau*(p - 0.1))"},
                              "hair": {"rotate": "amp*4*sin(tau*p)"},
                              "prop": {"rotate": "amp*5*sin(tau*2*p - 0.6)", "scale_x": "1 + 0.06*amp*sin(tau*2*p)"}},
                 "by_kind": {"object": {"root": {"rotate": "amp*1.6*sin(tau*p)"}}},
                 "follow": [_STEMS]},
        "drift": {"kind": "cycle", "length": 8.0, "air": True, "for": ["object", "vehicle", "plant", "bird"],
                  "description": "drifts slowly to and fro and rises a little (clouds, balloons, leaves)",
                  "channels": {"root": {"x": "0.35*amp*sin(tau*p)", "y": "-0.04*amp*sin(tau*2*p)",
                                        "rotate": "0.8*amp*sin(tau*p + 1)"}}},
        "float": {"kind": "cycle", "length": 3.0, "air": True, "for": ["object", "vehicle", "bird", "fish"],
                  "description": "floats: bobs up and down with a slight tilt (balloons, bubbles, anything hovering)",
                  "channels": {"root": {"y": "-0.08*amp*(0.5 - 0.5*cos(tau*p))", "rotate": "1.4*amp*sin(tau*p + 0.8)"},
                               # A hanging prop part (a balloon's string) swings behind
                               "prop": {"rotate": "amp*11*sin(tau*p - 0.9)"}}},
        "fall": {"kind": "once", "length": 3.6, "hold": True, "for": ["object"],
                 "description": "flutters down from above, rocking to and fro, and settles on the ground (leaves, "
                                "feathers, petals)",
                 "channels": {"root": {"y": [[0, -7.0], [0.85, -0.3, "in_out"], [0.94, 0.0, "out"], [1, 0.0]],
                                       "x": "0.9*amp*sin(tau*2.2*p)*(1 - p)",
                                       "rotate": "34*amp*sin(tau*2.2*p + 0.6)*(1 - p)^1.3"}}},
        "spin": {"kind": "cycle", "length": 12.0, "for": ["object", "vehicle"],
                 "description": "turns round its centre, one turn per cycle (a sun, a wheel, a coin on edge; speed "
                                "sets the pace)",
                 "channels": {"root": {"spin": "360*p"}}},
        "pulse": {"kind": "cycle", "length": 2.0, "for": ["object", "vehicle", "plant"],
                  "description": "grows and shrinks a little about its centre (a sun, a heart, a beating light)",
                  "channels": {"root": {"pulse": "0.05*amp*sin(tau*p)"}}},
        "shake": {"kind": "cycle", "length": 0.6, "for": ["object", "vehicle"],
                  "description": "shakes / rings: rattles quickly about its base, a beat of buzz then a rest (phones, "
                                 "alarm clocks, bells, a nervous prop)",
                  "channels": {"root": {"rotate": "amp*5*sin(tau*6*p)*(0.5 - 0.5*cos(tau*p))",
                                        "y": "-0.012*amp*abs(sin(tau*6*p))*(0.5 - 0.5*cos(tau*p))"},
                               "prop": {"rotate": "amp*8*sin(tau*6*p + 0.8)*(0.5 - 0.5*cos(tau*p))"}}},
        "ripple": {"kind": "cycle", "length": 1.2,
                   "description": "small pieces bob up one after another and settle (typing dots, zzz letters, "
                                  "music notes: parts piece_1 ... piece_4)",
                   "channels": {f"piece_{k}": {"y": f"-0.14*amp*max(0, sin(tau*(p - {(k - 1) / 4:g})))",
                                               "scale": f"1 + 0.08*amp*max(0, sin(tau*(p - {(k - 1) / 4:g})))"}
                                for k in range(1, 5)}},
        "drum": {"kind": "cycle", "length": 0.8, "for": ["object"],
                 "description": "drumming: two sticks (parts piece_1 / piece_2, pivots at their butts) lift and "
                                "strike the head in turn; the drum jolts at each hit",
                 "channels": {"piece_1": {"rotate": "-16*amp*max(0, sin(tau*p))^0.7"},
                              "piece_2": {"rotate": "16*amp*max(0, sin(tau*(p - 0.5)))^0.7"},
                              "root": {"y": "0.006*amp*max(0, -sin(tau*2*p - 1.4))"}}},
        "roll": {"kind": "cycle", "length": 1.4, "travel": 6.283, "for": ["object", "vehicle"],
                 "description": "rolls along the ground: one full turn per circumference (balls; steady shade / "
                                "gloss parts keep the light still); give a to / path, in place it turns on the spot",
                 "channels": {"root": {"spin": "360*p"}}},
        "bounce": {"kind": "cycle", "length": 0.9, "for": ["object"],
                   "description": "bounces on the spot: falls to the floor and springs back up on a gravity arc "
                                  "(balls; scene bounce / squash keys add a squash)",
                   "channels": {"root": {"y": "-2.2*amp*(1 - (2*p - 1)^2)"}}},
        "hand_wave": {"kind": "cycle", "length": 0.9, "for": ["object"],
                      "description": "a hand glyph waves hello / goodbye: the hand (prop part, pivot at the wrist) "
                                     "rocks to and fro, the glyph bobs a little",
                      "channels": {"prop": {"rotate": "amp*18*sin(tau*p)"},
                                   "root": {"rotate": "amp*3*sin(tau*p - 0.5)",
                                            "y": "-0.03*amp*(0.5 - 0.5*cos(tau*2*p))"}}},
        "strum": {"kind": "cycle", "length": 0.9, "for": ["object"],
                  "description": "strumming: the strings part shimmers, the instrument rocks with each down / up "
                                 "stroke (guitar, ukulele, harp)",
                  "channels": {"strings": {"scale": "1 + 0.035*amp*abs(sin(tau*6*p))", "rotate":
                                           "amp*1.2*sin(tau*12*p)"},
                               "root": {"rotate": "amp*2.2*sin(tau*2*p)"}}},
        "flicker": {"kind": "cycle", "length": 1.6, "for": ["object", "vehicle"],
                    "description": "a light flickers: its glow part wavers, the whole drawing pulses a touch (lamps, "
                                   "bulbs, candles; show it in the light's on state)",
                    "channels": {"glow": {"scale": "1 + 0.07*amp*sin(tau*3*p) + 0.04*amp*sin(tau*7*p + 1)"},
                                 "glow_2": {"scale": "1 + 0.07*amp*sin(tau*3*p + 2) + 0.04*amp*sin(tau*7*p + 3)"},
                                 "glow_3": {"scale": "1 + 0.07*amp*sin(tau*3*p + 4) + 0.04*amp*sin(tau*7*p + 5)"},
                                 "glow_4": {"scale": "1 + 0.07*amp*sin(tau*3*p + 1) + 0.04*amp*sin(tau*7*p + 2)"},
                                 "prop": {"scale_y": "1 + 0.07*amp*sin(tau*4*p) + 0.03*amp*sin(tau*9*p + 1)",
                                          "rotate": "amp*3*sin(tau*3*p + 0.7)"},
                                 "root": {"pulse": "0.012*amp*sin(tau*5*p + 0.4)"}}},
        "beacon": {"kind": "cycle", "length": 0.7, "for": ["object", "vehicle"],
                   "description": "beacons flash in turn: glow and glow_2 (glow_3 with glow, glow_4 with glow_2) "
                                  "swell and fade out of step (police, ambulance, fire engine; in the on state)",
                   "channels": {**{g: {"scale": "0.3 + 0.85*max(0, sin(tau*p))^0.6"} for g in ("glow", "glow_3")},
                                **{g: {"scale": "0.3 + 0.85*max(0, -sin(tau*p))^0.6"}
                                   for g in ("glow_2", "glow_4")}}},
        "rotor": {"kind": "cycle", "length": 0.5, "for": ["object", "vehicle"],
                  "description": "rotor blades whirl: the main rotor (part rotor, pivot on the mast) swings round "
                                 "seen edge-on, the tail rotor (part tail_rotor) turns face-on (helicopters)",
                  "channels": {"rotor": {"scale_x": "cos(tau*2*p)"}, "tail_rotor": {"rotate": "720*p"}}},
        "tick": {"kind": "cycle", "length": 6.0, "for": ["object"],
                 "description": "a clock ticks: the minute / second hands (hand_minute, hand_second; hand_min, "
                                "hand_sec, minute, second) step a twelfth of a turn each half second, the hour "
                                "hand stays",
                 "channels": {h: {"rotate": "30*floor(12*p) + 30*clamp((12*p - floor(12*p))/0.1, 0, 1)"}
                              for h in ("hand_minute", "hand_min", "minute", "hand_second", "hand_sec",
                                        "second")}},
        "whirl": {"kind": "cycle", "length": 1.4, "for": ["object"],
                  "description": "a twister whirls: its bands (piece_1 ... piece_4) sway round the funnel one after "
                                 "another, the funnel leans to and fro (tornado, whirlwind, dust devil)",
                  "channels": {**{f"piece_{k}": {"x": f"{0.05 + 0.03 * k:g}*amp*sin(tau*(p - {(k - 1) / 5:g}))",
                                                 "scale_x": f"1 + 0.1*amp*cos(tau*(p - {(k - 1) / 5:g}))"}
                                  for k in range(1, 5)},
                               "root": {"rotate": "2*amp*sin(tau*p)", "x": "0.04*amp*sin(tau*p - 0.6)"}}},
        "drop": {"kind": "once", "length": 1.1, "hold": True, "for": ["object"],
                 "description": "falls straight down from above and lands (a raindrop, a droplet, a dropped "
                                "thing): no rocking; a splash state after it shows the landing",
                 "channels": {"root": {"y": [[0, -6.0], [0.92, 0.0, "in"], [1, 0.0]]}}},
        "rain": {"kind": "cycle", "length": 0.9, "for": ["object", "vehicle"],
                 "description": "rain falls from the emitter part (emit rain), looping",
                 "channels": {"root": {"y": "0"}}},
        "snow": {"kind": "cycle", "length": 3.2, "for": ["object", "vehicle"],
                 "description": "snow drifts down from the emitter part (emit snow), looping",
                 "channels": {"root": {"y": "0"}}},
        "steam": {"kind": "cycle", "length": 2.6, "for": ["object", "vehicle"],
                  "description": "steam / smoke rises and widens from the emitter part (emit steam), looping",
                  "channels": {"root": {"y": "0"}}},
        "drive": {"kind": "cycle", "length": 0.8, "travel": 2.4, "for": ["vehicle"],
                  "description": "drives along: wheels turn, the body rides small bumps",
                  "channels": {"wheel_1": {"rotate": "360*p"}, "wheel_2": {"rotate": "360*p"},
                               "wheel_3": {"rotate": "360*p"}, "wheel_4": {"rotate": "360*p"},
                               "body": {"rotate": "0.6*amp*sin(tau*2*p)"},
                               "root": {"y": "-0.01*bounce*(0.5 - 0.5*cos(tau*2*p))"}}},
        "slither": {"kind": "cycle", "length": 1.3, "travel": 1.6, "for": ["snake"],
                    "description": "slithers forward: a wave runs down the body to the tail tip, head held steady",
                    "channels": {"hips": {"rotate": "3*amp*sin(tau*p)"},
                                 **{f"tail_{k}": {"rotate": f"{5 + 1.5 * k:g}*amp*sin(tau*(p - {0.16 * k:g}))"}
                                    for k in range(1, 7)},
                                 "neck": {"rotate": "-4*amp*sin(tau*(p + 0.12))"},
                                 "head": {"rotate": "2*amp*sin(tau*(p + 0.12))"},
                                 "root": {"y": "-0.012*amp*sin(tau*2*p)"}}},
        "swim": {"kind": "cycle", "length": 1.0, "travel": 1.8, "for": ["fish"],
                 "description": "swims forward: the tail sweeps, the wave runs to the fin, fins paddle, body bobs",
                 "by_plan": {"flipper": {"length": 1.2, "travel": 1.6, "air": True, "channels": {
                     "head": {"rotate": "6 - 2*amp*sin(tau*p + 1.2)"},
                     "fin_r": {"rotate": "8 + 6*amp*sin(tau*p)"}, "fin_l": {"rotate": "8 + 5*amp*sin(tau*p + 0.5)"}}}},
                 "channels": {"hips": {"rotate": "2*amp*sin(tau*p + 1.2)"},
                              **{f"tail_{k}": {"rotate": f"{10 + 4 * k}*amp*sin(tau*(p - {0.14 * k:g}))"}
                                 for k in range(1, 4)},
                              "fin_r": {"rotate": "14*amp*sin(tau*2*p)"}, "fin_l": {"rotate": "12*amp*sin(tau*2*p + 0.5)"},
                              "fin_top": {"rotate": "3*amp*sin(tau*p - 0.6)"},
                              "head": {"rotate": "-1.5*amp*sin(tau*p + 1.2)"},
                              "root": {"y": "-0.03*amp*sin(tau*p)"}}},
        "sail": {"kind": "cycle", "length": 3.0, "travel": 2.0, "for": ["vehicle", "object"],
                 "description": "afloat: bobs and rocks on the swell, sail sways, the wave line rolls by",
                 "channels": {"root": {"y": "-0.035*amp*(0.5 + 0.5*sin(tau*p))", "rotate": "2.6*amp*sin(tau*p + 0.9)"},
                              "prop": {"rotate": "amp*2.6*sin(tau*p - 0.2)", "scale_x": "1 + 0.05*amp*sin(tau*p - 0.6)"},
                              "leaf": {"rotate": "-2.6*amp*sin(tau*p + 0.9)", "y": "0.035*amp*(0.5 + 0.5*sin(tau*p))",
                                       "x": "0.09*amp*sin(tau*p)"}}},
        "flap": {"kind": "cycle", "length": 0.4, "travel": 0.0, "for": ["bird"], "for_joints": ["wing_l", "wing_r"],
                 "description": "flaps both wings (in place; hop or a path moves it)",
                 "by_plan": {"insect": {"length": 0.3, "channels": insect_flap}},
                 "channels": {"wing_r": {"rotate": "34*amp*(0.5 + 0.5*sin(tau*p))", "swap": _FLAP_CYCLE},
                              "wing_l": {"rotate": "30*amp*(0.5 + 0.5*sin(tau*p + 0.3))", "swap": _FLAP_CYCLE},
                              "wing_tip_r": {"rotate": "12*amp*sin(tau*p - 0.8)", "swap": _FLAP_CYCLE},
                              "wing_tip_l": {"rotate": "10*amp*sin(tau*p - 0.5)", "swap": _FLAP_CYCLE},
                              "tail_1": {"rotate": "4*amp*sin(tau*p + 1)"},
                              "root": {"y": "-0.06*bounce*(0.5 + 0.5*sin(tau*p - 1.2))"}}},
        "fly": {"kind": "once", "length": 3.2, "travel": 14.0, "for": ["bird"], "for_joints": ["wing_l", "wing_r"],
                "blend": 0.12,
                "description": "takes off, flaps up, glides on held wings, flares and lands (one flight)",
                "by_plan": {"insect": {"channels": insect_beat}},
                "advance": [[0, 0], [0.08, 0], [0.5, 0.45], [0.78, 0.82], [0.94, 1], [1, 1]],
                "channels": {
                    "root": {"y": [[0, 0], [0.06, 0.12, "out"], [0.12, -0.8, "out"], [0.45, -6.0, "in_out"],
                                   [0.62, -6.4], [0.78, -4.6, "in"], [0.92, -0.4, "out"], [0.96, 0.08, "out"], [1, 0]],
                             "rotate": [[0, 0], [0.06, 6], [0.14, -16, "out"], [0.45, -8], [0.55, 0], [0.78, 3],
                                        [0.88, -14, "out"], [0.96, -4], [1, 0]]},
                    "wing_r": {"rotate": _flap_rotate(16, 1.0), "swap": _flap_swaps()},
                    "wing_l": {"rotate": _flap_rotate(16, 0.9), "swap": _flap_swaps()},
                    "wing_tip_r": {"rotate": "10*sin(tau*13*p - 0.8)*clamp((p - 0.07)/0.03, 0, 1)*clamp((0.97 - p)/0.03, 0, 1)",
                                   "swap": _flap_swaps()},
                    "wing_tip_l": {"rotate": "8*sin(tau*13*p - 0.5)*clamp((p - 0.07)/0.03, 0, 1)*clamp((0.97 - p)/0.03, 0, 1)",
                                   "swap": _flap_swaps()},
                    "tail_1": {"rotate": [[0, 0], [0.12, -10], [0.5, -4], [0.6, 6], [0.8, 4], [0.9, -18], [1, 0]]},
                    "leg_upper_l": {"rotate": "60*clamp((p - 0.12)/0.06, 0, 1)*clamp((0.86 - p)/0.06, 0, 1)"},
                    "leg_upper_r": {"rotate": "60*clamp((p - 0.12)/0.06, 0, 1)*clamp((0.86 - p)/0.06, 0, 1)"},
                    "leg_lower_l": {"rotate": "-100*clamp((p - 0.12)/0.06, 0, 1)*clamp((0.86 - p)/0.06, 0, 1)"},
                    "leg_lower_r": {"rotate": "-100*clamp((p - 0.12)/0.06, 0, 1)*clamp((0.86 - p)/0.06, 0, 1)"},
                    "head": {"rotate": [[0, 0], [0.14, 8], [0.45, 4], [0.6, 0], [0.88, 8], [1, 0]]}},
                "by_kind": {"quadruped": {
                    **{f"leg_upper_{s}": {"rotate": f"{a}*{_AIR}"} for s, a in (("l", 34), ("r", 30))},
                    **{f"leg_lower_{s}": {"rotate": f"{a}*{_AIR}"} for s, a in (("l", 24), ("r", 22))},
                    **{f"arm_upper_{s}": {"rotate": f"{a}*{_AIR}"} for s, a in (("l", -34), ("r", -30))},
                    **{f"arm_lower_{s}": {"rotate": f"{a}*{_AIR}"} for s, a in (("l", 70), ("r", 66))},
                    "neck": {"rotate": [[0, 0], [0.14, -8], [0.45, -4], [0.88, 6], [1, 0]]}}}},
        "blink": {"kind": "once", "length": 0.18, "additive": True, "description": "eyes shut and open (layer)",
                  "channels": {"eye_r": {"swap": [[0, "closed"], [0.9, ""]]}, "eye_l": {"swap": [[0, "closed"],
                                                                                              [0.9, ""]]}}},
        # A held crouch before a pounce is never a frozen frame
        "stalk": {"kind": "cycle", "length": 0.9, "additive": True, "for": ["quadruped"],
                  "description": "crouched weight shifts, tail flicks and a rear-leg wiggle (layer, before a pounce)",
                  "channels": {"tail_1": {"rotate": "10*amp*sin(tau*p)"},
                               "root": {"x": "0.04*amp*sin(tau*p)", "rotate": "1.2*amp*sin(tau*p + 1)"},
                               "leg_upper_l": {"rotate": "3*amp*sin(tau*2*p)"},
                               "leg_upper_r": {"rotate": "-3*amp*sin(tau*2*p)"},
                               "head": {"rotate": "1.5*amp*sin(tau*p + 2)"},
                               "ear_r": {"rotate": "4*amp*sin(tau*p + 2.5)"}},
                  "follow": [_TAIL]},
        "hold_breathe": {"kind": "cycle", "length": 2.6, "additive": True,
                         "description": "breathing and a slow tail sway over a held pose (layer)",
                         "channels": {"chest": {"rotate": "1.4*amp*sin(tau*p)"},
                                      "spine": {"rotate": "1.2*amp*sin(tau*p)"},
                                      "neck": {"rotate": "-1.1*amp*sin(tau*p + 0.5)"},
                                      "head": {"rotate": "1.4*amp*sin(tau*p + 1.1)"},
                                      "tail_1": {"rotate": "6*amp*sin(tau*p - 0.4)"},
                                      "root": {"y": "-0.008*amp*sin(tau*p)"}},
                         "follow": [_TAIL]},
        "tremble": {"kind": "cycle", "length": 0.18, "additive": True,
                    "description": "small fast shiver (scared; layer)",
                    "channels": {"root": {"x": "0.012*amp*sin(tau*p)", "rotate": "0.8*amp*sin(tau*p + 1)"},
                                 "ear_l": {"rotate": "3*amp*sin(tau*p)"}, "ear_r": {"rotate": "-3*amp*sin(tau*p + 0.7)"},
                                 "head": {"rotate": "1.2*amp*sin(tau*p + 2)"},
                                 "stem_2": {"rotate": "2.5*amp*sin(tau*p + 0.6)"},
                                 "stem_3": {"rotate": "-3.5*amp*sin(tau*p + 1.3)"}}},
        "ear_flick": {"kind": "once", "length": 0.4, "additive": True, "description": "one ear twitches (layer)",
                      "channels": {"ear_r": {"rotate": [[0, 0], [0.2, -28], [0.45, 10], [0.7, -4], [1, 0]]}}},
        "cower": {"kind": "once", "length": 0.5, "blend": 0.12, "hold": True,
                  "description": "crouches low, ears flat back, head tucked; holds (cornered, scared)",
                  "channels": {"root": {"y": [[0, 0], [0.5, 0.18, "out"], [1, 0.16]],
                                        "rotate": [[0, 0], [0.5, -4, "out"], [1, -3]]},
                               "hips": {"scale_x": [[0, 1], [0.5, 1.08, "out"], [1, 1.06]],
                                        "scale_y": [[0, 1], [0.5, 0.86, "out"], [1, 0.89]]},
                               "ear_l": {"rotate": [[0, 0], [0.4, -80, "out"], [1, -74]]},
                               "ear_r": {"rotate": [[0, 0], [0.4, -84, "out"], [1, -78]]},
                               "neck": {"rotate": [[0, 0], [0.5, 16, "out"], [1, 14]]},
                               "head": {"rotate": [[0, 0], [0.5, 14, "out"], [1, 12]]},
                               "tail_1": {"rotate": [[0, 0], [0.5, 10], [1, 8]]}}},
        "flinch": {"kind": "once", "length": 1.0, "blend": 0.06, "hold": True,
                   "description": "is hit or caught: a startled hop up and back, ears flat, then down low and "
                                  "ducked (reaction)",
                   "channels": {"root": {"y": [[0, 0], [0.14, -0.36, "out"], [0.32, 0.16, "in"], [0.48, 0.1],
                                               [1, 0.12]],
                                         "x": [[0, 0], [0.32, -0.55, "out"], [0.5, -0.5], [1, -0.5]],
                                         "rotate": [[0, 0], [0.14, -12, "out"], [0.34, 4], [1, 2]]},
                                "hips": {"scale_x": [[0, 1], [0.12, 0.92, "out"], [0.34, 1.18, "out"], [0.5, 0.97],
                                                     [1, 1.04]],
                                         "scale_y": [[0, 1], [0.12, 1.08, "out"], [0.34, 0.76, "out"], [0.5, 1.04],
                                                     [1, 0.95]]},
                                "ear_l": {"rotate": [[0, 0], [0.08, -82, "out"], [1, -70]]},
                                "ear_r": {"rotate": [[0, 0], [0.08, -86, "out"], [1, -74]]},
                                "neck": {"rotate": [[0, 0], [0.14, -10, "out"], [0.34, 18], [1, 14]]},
                                "head": {"rotate": [[0, 0], [0.14, -12, "out"], [0.34, 22], [1, 16]]},
                                "tail_1": {"rotate": [[0, 0], [0.14, -25, "out"], [0.44, 8], [1, 6]]}},
                   "follow": [_TAIL]},
    }


ALIASES = {"breathe": "idle", "stand": "idle", "rest": "idle", "pause": "idle", "wait": "idle", "trot": "run",
           "sprint": "gallop", "bound": "hop", "pounce": "crouch_pounce", "leap": "jump", "look": "look_around",
           "wag": "tail_wag", "flick": "ear_flick", "sway_in_wind": "sway", "caught": "flinch",
           "hit": "flinch", "cringe": "cower", "cornered": "cower",
           "flutter": "flap", "take_off": "fly", "flight": "fly", "soar": "fly",
           "sailing": "sail", "afloat": "sail", "slithering": "slither", "swimming": "swim",
           "flutter_down": "fall", "falling": "fall",
           "dropping": "drop", "drip": "drop", "rotors": "rotor", "rotor_spin": "rotor", "spin_rotor": "rotor",
           "ticking": "tick", "clock_tick": "tick", "whirling": "whirl", "twister": "whirl", "swirl": "whirl",
           "flash": "beacon", "flashing": "beacon", "siren": "beacon", "blues_and_twos": "beacon",
           "hover": "float", "bob": "float", "ring": "shake", "ringing": "shake", "rattle": "shake",
           "buzz": "shake", "vibrate": "shake", "jiggle": "shake", "bobbing": "float", "rotate": "spin", "turn_round": "spin",
           "throb": "pulse", "glimmer": "flicker", "twinkle": "flicker", "raining": "rain",
           "falling_rain": "rain", "snowing": "snow", "falling_snow": "snow", "smoke": "steam", "smoking": "steam",
           "rising_steam": "steam", "rising_smoke": "steam", "steaming": "steam", "drifting": "drift",
           "typing": "ripple", "typing_dots": "ripple", "bounce_in_turn": "ripple", "hop_in_turn": "ripple",
           "rippling": "ripple", "snoring": "ripple",
           "drumming": "drum", "drum_roll": "drum", "beat_drum": "drum", "strumming": "strum",
           "play_guitar": "strum",
           "rolling": "roll", "roll_along": "roll", "bouncing": "bounce", "bounce_ball": "bounce", "dribble": "bounce",
           "wave_hand": "hand_wave", "waving_hand": "hand_wave", "hand_waving": "hand_wave"}
KIND_USE = {"roll": {"vehicle": "drive"}}
_CACHE: Dict[str, Dict[str, Any]] = {}


_TALK_KEYS = [(0.0, -20, -100, 8, -8), (0.1, -24, -94, 8, -8), (0.18, -36, -18, 8, -10), (0.26, -26, -62, 8, -10),
              (0.34, -5, -12, 8, -8), (0.44, -22, -88, -16, -58), (0.54, -40, -14, -30, -16), (0.64, -24, -66, -8, -20),
              (0.72, -6, -16, 8, -8), (0.82, -30, -46, 8, -8), (0.91, -14, -80, 8, -8), (1.0, -20, -100, 8, -8)]


def _talk_arms(rest=(0, 0, 0, 0), gain=1.0) -> Dict[str, Any]:
    """The talk clip's arm keys (absolute, or offsets from ``rest`` x ``gain`` for the talk_hands layer)."""
    out: Dict[str, Any] = {}
    for i, joint in enumerate(("arm_upper_r", "arm_lower_r", "arm_upper_l", "arm_lower_l")):
        out[joint] = {"rotate": [[k[0], round((k[i + 1] - rest[i]) * gain, 1), "in_out"] for k in _TALK_KEYS]}
    return out


def builtin(name: Any) -> Optional[Dict[str, Any]]:
    key = _snake(name)
    key = ALIASES.get(key, key)
    raw = _builtin_raw().get(key) if key not in _CACHE else None
    if key not in _CACHE:
        if raw is None:
            return None
        clip, errors = validate_clip({"name": key, **raw})
        if errors:
            raise ValueError(f"built-in motion {key}: {errors[:3]}")
        clip["builtin"] = True
        _CACHE[key] = clip
    return _CACHE[key]


def names() -> Tuple[str, ...]:
    return tuple(_builtin_raw())


def forget(name: str) -> None:
    """Drop a cached built-in (a clip verb just saved or tried)."""
    _CACHE.pop(_snake(name), None)


def plan_refs(raw: Any) -> Tuple[List[str], List[str]]:
    """(clean, unknown) body plans (``for_plans``, ``not_plans``, ``by_plan``): "hoofed", or one rig kind's
    "quadruped/hopping"."""
    from src.constants import ASSET_PLANS
    out, bad = [], []
    for x in raw if isinstance(raw, list) else [raw]:
        kind, _, plan = str(x).rpartition("/")
        kind, plan = _snake(kind), _snake(plan)
        if plan in (ASSET_PLANS.get(kind, ()) if kind else _plans()):
            out.append(f"{kind}/{plan}" if kind else plan)
        else:
            bad.append(str(x))
    return out, bad


def leave_refs(raw: Any) -> Tuple[List[str], List[str]]:
    """(clean, unknown) what ``not_plans`` leaves out: body plans (``plan_refs``) or one library item, "ghost" in every
    style or "rounded/ghost"."""
    out, bad = [], []
    for x in raw if isinstance(raw, list) else [raw]:
        plan, no = plan_refs([x])
        if no:
            from src.gallery.visuals import assets as AS
            style, _, name = str(x).rpartition("/")
            style, name = _snake(style), _snake(name)
            if any(r["id"] == name and style in ("", r["style"]) for r in AS.rows()):
                plan, no = [f"{style}/{name}" if style else name], []
        out += plan
        bad += no
    return out, bad


def item_refs(refs: Any) -> List[str]:
    """The library items among ``not_plans``."""
    return [r for r in refs or () if plan_refs([r])[1]]


def _item_ref(rig: Dict[str, Any], refs: Any) -> str:
    meta = rig.get("asset") or {}
    name, style = _snake(meta.get("id") or ""), _snake(meta.get("style") or "")
    return next((r for r in (f"{style}/{name}", name) if name and r in refs), "")


def left_out(clip: Optional[Dict[str, Any]], rig: Optional[Dict[str, Any]]) -> str:
    """The rig's body plan or item when the clip (or a verb's body) leaves it out (``not_plans``), else ""."""
    names = (clip or {}).get("not_plans") or ()
    if not names or not rig:
        return ""
    return plan_of(rig) if _plan_ref(rig, names) else _item_ref(rig, names).rpartition("/")[2]


def suits(clip: Optional[Dict[str, Any]], rig: Optional[Dict[str, Any]]) -> bool:
    if left_out(clip, rig):
        return False
    if not clip or not rig or not clip.get("for") or rig.get("kind") in clip["for"]:
        return True
    if clip.get("for_plans") and _plan_ref(rig, clip["for_plans"]):
        return True
    need = clip.get("for_joints") or []
    if not need:
        return False
    have = {k for p in rig.get("parts") or [] for k in (p.get("id"), p.get("std")) if k}
    return all(j in have for j in need)


def describe_clip(clip: Dict[str, Any]) -> str:
    joints = sorted(set(clip["channels"]) | {j for d in clip.get("by_kind", {}).values() for j in d})
    bits = [clip["kind"], f"{clip['length']:g} s"]
    if clip.get("travel"):
        bits.append(f"travel {clip['travel']:g} units")
    if clip.get("additive"):
        bits.append("layer")
    if clip.get("for"):
        bits.append("for " + "/".join(clip["for"]) + (" or rigs with " + " + ".join(clip["for_joints"])
                                                      if clip.get("for_joints") else ""))
    if clip.get("for_plans"):
        bits.append("also " + "/".join(clip["for_plans"]))
    if clip.get("not_plans"):
        bits.append("not " + ", ".join(clip["not_plans"]))
    own = list(clip.get("params") or {})
    if clip.get("by_plan"):
        bits.append("own gait for " + "/".join(clip["by_plan"]))
    return (f"{clip['name']} ({', '.join(bits)}): {clip.get('description') or ''}"
            + f" Joints: {', '.join(joints[:14])}{' ...' if len(joints) > 14 else ''}."
            + (f" Own params: {', '.join(own)}." if own else ""))


def raw_of(clip: Dict[str, Any]) -> Dict[str, Any]:
    """JSON-able form of a clean clip (for saving / show)."""
    def ch(c: Channel):
        return c.src
    out = {k: v for k, v in clip.items() if k in ("name", "kind", "length", "travel", "additive", "for", "for_plans",
                                                    "not_plans", "blend", "description", "params", "contacts") and v not in (None, [], {})}
    if clip.get("air") is not None:
        out["air"] = clip["air"]
    out["channels"] = {j: {p: ch(c) for p, c in props.items()} for j, props in clip["channels"].items()}
    if clip.get("by_kind"):
        out["by_kind"] = {k: {j: {p: ch(c) for p, c in props.items()} for j, props in v.items()}
                          for k, v in clip["by_kind"].items()}
    if clip.get("by_plan"):
        out["by_plan"] = {}
        for pl, e in clip["by_plan"].items():
            r = {k: v for k, v in e.items() if k in ("use", "length", "travel", "contacts", "air", "params")}
            if e.get("advance") is not None:
                r["advance"] = e["advance"].src
            if e.get("channels"):
                r["channels"] = {j: {p: ch(c) for p, c in props.items()} for j, props in e["channels"].items()}
            out["by_plan"][pl] = r
    if clip.get("follow"):
        out["follow"] = clip["follow"]
    if clip.get("advance") is not None:
        out["advance"] = clip["advance"].src
    return out
