"""The cross-rig motion matrix: every built-in clip that suits a rig, played on it through the real cutout
engine, measured (retarget notes, joint limits, planted feet, joint gaps, time), and contact strips of those
clips for builders and reviews (``scripts/dev/assets/asset_tool.py motions --item X``).

``applicable(rig)`` = the built-in clips that suit a rig (its kind in the clip's ``for``, or no ``for`` and the clip
moves at least one of its parts; root-only clips only where ``for`` names the kind; emitter clips only on a rig with
an emitter part, and only its own presets) + its named states. ``measure(raw, name)`` plays one on the rig and returns the findings;
``findings(m)`` turns them into lines ("" = clear); readability in the rig's view comes from ``pose_read``; aim clips
(reach / point / give) play at a target placed per body plan (``aim_setup``) and add contact accuracy. No storage.
"""
from __future__ import annotations

import contextlib
import copy
import math
import re
import threading
import time
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from src import constants as C

_EMITTER_CLIPS = ("rain", "snow", "steam")
_MISSING = re.compile(r"^\S+ on .+: no (.+?) \(skipped\)$|^\S+ on .+: no (.+?) \.\.\. \(skipped\)$")
_CAPTURE = threading.Lock()


_GLOW_CLIPS = ("flicker", "beacon")
_ROOTISH = {"root", "prop"}


def _root_only(clip: Dict[str, Any]) -> bool:
    return set(clip["channels"]) <= _ROOTISH and not any(set(c) - {"root"} for c in clip["by_kind"].values())


def applicable(rig: Dict[str, Any]) -> List[str]:
    """Built-in clip names that suit ``rig`` (validated), then ``state:<name>`` for each of its named states. A clip
    suits it when its ``for`` names the rig's kind (root-only prop clips: drift, spin ...), or it has no ``for`` and
    moves a joint the rig has by that very name (not a fallback: idle's chest is not a mug's body); emitter clips
    need an emitter part of that preset (a teapot steams, never rains); root prop clips follow the item's group / subgroup (``prop_motion.clip_suits``)."""
    from src.gallery.visuals import motions as M
    from src.gallery.visuals import prop_motion as PM
    from src.gallery.visuals import rigs as R
    kind = rig.get("kind") or ""
    index = R.joint_index(rig)
    emits = any(p.get("emit") for p in rig["parts"])
    glows = any(p["id"] == "glow" or p["id"].startswith("glow_") for p in rig["parts"])
    out: List[str] = []
    for name in M.names():
        clip = M.for_rig(M.builtin(name), rig)
        if not M.suits(clip, rig):
            continue
        if name in C.CUTOUT_AIM_CLIPS:
            if rig.get("kind") in clip.get("for", ()) and _aim_body(rig):
                out.append(name)
            continue
        if name in _EMITTER_CLIPS and not emits:
            continue
        if name in _GLOW_CLIPS and not glows:
            continue
        if not PM.clip_suits(rig, name):
            continue
        if M.kind_use(name, rig):
            continue
        joints = (set(clip["channels"]) | set((clip.get("by_kind") or {}).get(M.pose_kind(clip, rig), {}))
                  | set(clip.get("plan_channels") or {})) - {"root"}
        direct = [j for j in joints if j in index]
        if direct or (clip.get("for") and (_root_only(clip) or M.retarget(clip, rig).bindings)):
            out.append(name)
    own = PM.default_motion(rig)[0]
    if own in M.names() and own not in out:
        out.append(own)
    from src.gallery.visuals import assets as AS
    out += [f"state:{s}" for s in (rig.get("states") or {}) if not AS._per_view_name(s, rig.get("states") or {})]
    return out


@contextlib.contextmanager
def _captured() -> Iterator[Dict[str, Any]]:
    """cutout._frames wrapped so the first character's frames are kept (one capture at a time)."""
    from src.gallery.visuals import cutout as CU
    got: Dict[str, Any] = {}
    with _CAPTURE:
        orig = CU._frames

        def cap(ch, times, dt, *a, **k):
            fr = orig(ch, times, dt, *a, **k)
            if ch.id == "a" and "frames" not in got:
                got.update(ch=ch, frames=fr, times=list(times))
            return fr
        orig_all = CU.all_frames_of

        def cap_all(chars, times, dt):
            out, loop = orig_all(chars, times, dt)
            if "all" not in got:
                got["all"] = (chars, out)
            return out, loop
        CU._frames = cap
        CU.all_frames_of = cap_all
        try:
            yield got
        finally:
            CU._frames = orig
            CU.all_frames_of = orig_all


def beat_for(clip: Dict[str, Any], name: str, start_x: float, width: float) -> Dict[str, Any]:
    """The beat that plays ``name`` once through (a travelling cycle walks across the stage)."""
    if name.startswith("state:"):
        return {"who": "a", "do": name[6:]}
    if clip["kind"] == "cycle" and clip.get("travel"):
        return {"who": "a", "do": name, "to": width - start_x}
    if clip["kind"] == "cycle":
        return {"who": "a", "do": name, "length": round(min(4.0, max(1.2, clip["length"])), 2)}
    return {"who": "a", "do": name}


def _aim_body(rig: Dict[str, Any]) -> str:
    """How the rig reaches: "arm" (a free hand), "muzzle" (chest / neck / head, no free hand), "" (neither)."""
    from src.gallery.visuals import aim as AIM
    if AIM.arms(rig):
        return "arm"
    return "muzzle" if any(p["std"] == "head" for p in AIM._muzzle(rig)) else ""


def _front_of_head(rig: Dict[str, Any]) -> str:
    """The muzzle / beak part that meets first (aim.muzzle_tip: the head's mouth parts only, never an ornament
    past the beak such as a turkey's snood)."""
    from src.gallery.visuals import aim as AIM
    return AIM.muzzle_tip(rig)[0]


def aim_setup(rig: Dict[str, Any], raw: Dict[str, Any], name: str, x0: float, width: int, height: int,
              stand: Optional[Tuple[float, float, float]] = None
              ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(extra characters, beats) that play an aim clip on "a" at a target placed per body plan, through the real
    engine. ``stand`` = (x, y, k) where "a" stands and its scale (a still first): reach: a stage point ahead
    of the shoulder at chest height (arms) or just ahead of and below the snout / beak tip (a sniff), moved
    along that line until the solver lands there from rest: the beat must match point: up and ahead, past
    the shoulder (the arm passes the face there) give:  a held box to a second copy after a walk with gap
    "reach" (arms: hand to hand, the other takes; muzzle / beak: to the other's snout / beak)."""
    from src.gallery.visuals import aim as AIM
    body = _aim_body(rig)
    if name == "point":
        return [], [{"who": "a", "do": "point", "to": [round(width * 0.95), round(height * 0.12)], "length": 1.2}]
    if name == "reach":
        x, y, k = stand or (x0, height * 0.8, 1.0)

        class _Ch:
            def height_px(self):
                from src.gallery.visuals import rigs as R
                _x0, y0, _x1, y1 = R.bounds(rig)
                return max(1.0, y1 - y0) * k
        c = _Ch()
        c.rig, c.k = rig, k
        if body == "arm":
            bx, by = AIM._base_rest(c, "near")
        else:
            from src.gallery.visuals import rigs as R
            pid, q = AIM.muzzle_tip(rig)
            bx, by = R.apply(R.pose_transforms(rig, {})[pid], *q)
        r = AIM.reach_px(c)
        ok = C.MOTION_MATRIX_AIM_MARGIN * C.CUTOUT_AIM_MISS_PX * max(1.0, k)
        best = None
        for ahead, down in C.MOTION_MATRIX_AIM_AT["arm" if body == "arm" else "muzzle"]:
            for share in C.MOTION_MATRIX_AIM_SHARES:
                to = (round(x + k * bx + share * ahead * r, 1),
                      round(min(y + k * by + share * down * r, y - C.CUTOUT_GROUND_LEVEL_PX), 1))
                miss = AIM.probe_miss(c, x, y, 1, to)
                if best is None or miss < best[0]:
                    best = (miss, to)
                if miss <= ok:
                    break
            if best[0] <= ok:
                break
        to = best[1]
        return [], [{"who": "a", "do": "reach", "length": 1.2, "to": list(to)}]
    twin = {"id": "b", "rig": raw, "at": width * 0.8, "facing": "left", "blink": False, "vary": False,
            "scale": "large"}
    part = "hand_r" if body == "arm" else _front_of_head(rig)
    box = {"id": "box", "rig": "rounded/package", "scale": 0.12,
           "attach": {"to": "a", "part": part,
                      **({} if body == "arm" else {"point": "grip", "fit": C.MOTION_MATRIX_MOUTH_FIT})}}
    beats = [{"who": "a", "do": "walk", "to": "b", "gap": "reach"},
             {"who": "a", "do": "give", "what": "box", "to": {"id": "b", "part": part}, "length": 1.4}]
    if body == "arm":
        beats.append({"who": "b", "do": "reach", "to": {"id": "a", "part": part}, "start": "with_previous",
                      "length": 1.4})
    return [twin, box], beats


def _clip_of(rig: Dict[str, Any], name: str) -> Dict[str, Any]:
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import motions as M
    if name.startswith("state:"):
        return AS.state_clip(rig, name[6:]) or {"kind": "once", "length": 1.0, "channels": {}, "contacts": {}}
    return M.for_rig(M.builtin(name), rig)


def play(raw: Dict[str, Any], name: str, *, width: int = 640, height: int = 360, scale: float = 0.25
         ) -> Dict[str, Any]:
    """Render ``name`` on the rig once (real cutout engine, one small still) and keep the character's frames:
    {"ch", "frames", "times", "notes", "errors", "seconds", "clip"}."""
    from src.gallery.visuals import render
    from src.gallery.visuals import rigs as R
    rig, errs = R.validate_rig(copy.deepcopy(raw))
    if errs:
        return {"errors": errs, "notes": [], "frames": [], "times": [], "ch": None, "seconds": 0.0, "clip": None}
    clip = _clip_of(rig, name)
    x0 = width * 0.15
    from src.gallery.visuals import prop_motion as PM
    st = "" if name.startswith("state:") else PM.clip_state(rig, name)
    me = {"id": "a", "rig": raw, "at": x0, "facing": "right", "blink": False, "vary": False, "scale": "large",
          **({"state": st} if st else {})}
    base = {"recipe": "cutout", "still": 0.1, "width": width, "height": height, "scenery": "none",
            "captions": False, "camera": False, "background": "#ffffff"}
    stand = None
    if name == "reach":
        with _captured() as got:
            try:
                render("recipe", {**base, "characters": [me], "beats": []}, fmt="png", scale=scale)
            except Exception:  # noqa: BLE001
                pass
        if got.get("ch") is not None and got.get("frames"):
            stand = (*got["frames"][0]["xy"], got["ch"].k)
    extra, beats = aim_setup(rig, raw, name, x0, width, height, stand) if name in C.CUTOUT_AIM_CLIPS else \
        ([], [beat_for(clip, name, x0, width)])
    spec = {**base, "characters": [me] + extra, "beats": beats}
    t = time.thread_time()  # CPU: parallel builders share the machine
    errors: List[str] = []
    notes: List[str] = []
    with _captured() as got:
        try:
            v = render("recipe", spec, fmt="png", scale=scale)
            notes = list(getattr(v, "notes", None) or [])
        except Exception as exc:  # the engine refused the call: that is the finding
            errors.append(str(exc)[:400])
    return {"ch": got.get("ch"), "frames": got.get("frames") or [], "times": got.get("times") or [],
            "notes": notes, "errors": errors, "seconds": time.thread_time() - t, "clip": clip,
            "all": got.get("all")}


def missing_notes(notes: Sequence[str]) -> List[str]:
    return [n for n in notes if _MISSING.match(n.strip())]


def _main_seg(ch) -> Any:
    segs = [s for s in ch.segs if not s.additive and not s.idle]
    aimed = [s for s in segs if getattr(s, "aim_beat", None) is not None]
    return (aimed or segs or [None])[0]


def _pts(rig: Dict[str, Any]) -> Dict[str, List[Tuple[float, float]]]:
    from src.gallery.visuals import rigs as R
    out = {}
    for p in rig["parts"]:
        pts = [q for pp, _c in R._all_points(p["drawing"]) for q in pp]
        if pts:
            out[p["id"]] = pts[:: max(1, len(pts) // 48)]
    return out


def _drawn_parent(rig: Dict[str, Any], pid: str, pts: Dict[str, Any]) -> Optional[str]:
    by_id = {p["id"]: p for p in rig["parts"]}
    up = by_id[pid]["parent"]
    while up and up not in pts:
        up = by_id[up]["parent"]
    return up


def _hulls(rig: Dict[str, Any]) -> Dict[str, List[List[Tuple[float, float]]]]:
    """{part id: closed filled outlines} (part coords), for the overlap test in ``_Posed.gap``."""
    from src.gallery.visuals import rigs as R
    out: Dict[str, List[List[Tuple[float, float]]]] = {}
    for p in rig["parts"]:
        for sh in p["drawing"].get("shapes") or []:
            if sh.get("fill") in (None, "none", "transparent"):
                continue
            for pp, closed in R.shape_points(sh):
                if closed and len(pp) > 2:
                    out.setdefault(p["id"], []).append(list(pp))
    return out


class _Posed:
    """Posed outlines of one frame, each part worked out once: its points and its filled outlines' edges."""

    def __init__(self, T, pose, by_id, pts, hulls):
        self.T, self.pose, self.by_id, self.pts, self.hulls = T, pose or {}, by_id, pts, hulls
        self._got: Dict[str, Any] = {}

    def part(self, pid: str) -> Tuple[Any, Any, Any, Any, Tuple[float, float, float, float]]:
        """(points, edge starts, edge ends, first edge of each outline, box); a part's own squash (scale_x /
        scale_y: children do not follow it) applied."""
        import numpy as np
        if pid not in self._got:
            hulls = self.hulls.get(pid) or []
            pts = np.asarray(list(self.pts[pid]) + [q for h in hulls for q in h], dtype=float)
            props = self.pose.get(pid) or {}
            sx, sy = float(props.get("scale_x", 1.0)), float(props.get("scale_y", 1.0))
            if sx != 1.0 or sy != 1.0:
                joint = np.asarray(self.by_id[pid]["joint"], dtype=float)
                pts = joint + (pts - joint) * (sx, sy)
            s, a, tx, ty = self.T[pid]
            sn, cs = math.sin(math.radians(a)) * s, math.cos(math.radians(a)) * s
            pts = np.stack([pts[:, 0] * cs - pts[:, 1] * sn + tx, pts[:, 0] * sn + pts[:, 1] * cs + ty], axis=1)
            n = len(self.pts[pid])
            ends = pts[n:]
            starts, firsts, k = [], [], 0
            for h in hulls:
                starts += [k + len(h) - 1, *range(k, k + len(h) - 1)]
                firsts.append(k)
                k += len(h)
            x0, y0 = pts.min(axis=0)
            x1, y1 = pts.max(axis=0)
            self._got[pid] = (np.concatenate([pts[:n], ends[firsts]]) if firsts else pts[:n], ends[starts], ends,
                              firsts, (x0, y0, x1, y1))
        return self._got[pid]

    def gap(self, a: str, b: str, far: float = math.inf) -> float:
        """Nearest distance between a's and b's outlines; 0 while their filled shapes overlap. Boxes more than
        ``far`` apart: that distance."""
        import numpy as np
        pa, ua, va, fa, (ax0, ay0, ax1, ay1) = self.part(a)
        pb, ub, vb, fb, (bx0, by0, bx1, by1) = self.part(b)
        away = math.hypot(max(ax0 - bx1, bx0 - ax1, 0.0), max(ay0 - by1, by0 - ay1, 0.0))
        if away > far:
            return away
        if not away:
            for ps, u, v, first in ((pa, ub, vb, fb), (pb, ua, va, fa)):
                if first and _any_inside(ps, u, v, first):
                    return 0.0
            if fa and fb and _cross(ua, va, ub, vb):
                return 0.0
        best = float(((pa[:, None] - pb[None]) ** 2).sum(axis=2).min())
        for ps, u, v, first in ((pa, ub, vb, fb), (pb, ua, va, fa)):
            if first:  # a long straight side has no points of its own
                d = v - u
                n = (d * d).sum(axis=1)
                w = ps[:, None] - u[None]
                t = np.clip((w * d).sum(axis=2) / np.where(n > 0, n, 1.0), 0.0, 1.0)
                best = min(best, float(((w - t[..., None] * d) ** 2).sum(axis=2).min()))
        return math.sqrt(best)


def _inside(x: float, y: float, poly: Sequence[Tuple[float, float]]) -> bool:
    hit, n = False, len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[i - 1]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def _any_inside(ps: Any, u: Any, v: Any, first: List[int]) -> bool:
    """One of ``ps`` is in one of the closed outlines with edges u-v (each from its ``first`` edge on)."""
    import numpy as np
    y, dy = ps[:, 1:2], v[:, 1] - u[:, 1]
    up = (v[:, 1] > y) != (u[:, 1] > y)
    x = v[:, 0] + (y - v[:, 1]) * (u[:, 0] - v[:, 0]) / np.where(dy, -dy, 1.0)
    return bool((np.add.reduceat(up & (ps[:, 0:1] < x), first, axis=1, dtype=int) % 2).any())


def _cross(p: Any, q: Any, r: Any, s: Any) -> bool:
    """An edge p-q crosses an edge r-s."""
    def side(a, b, c):
        d = b - a
        return d[:, None, 0] * (c[None, :, 1] - a[:, None, 1]) - d[:, None, 1] * (c[None, :, 0] - a[:, None, 0]) > 0
    return bool(((side(p, q, r) != side(p, q, s)) & (side(r, s, p) != side(r, s, q)).T).any())


def _joins(rig: Dict[str, Any], rest: _Posed, height: float
           ) -> List[Tuple[str, Optional[Tuple[str, float]], List[str]]]:
    """[(part, (its drawn parent, gap at rest) or None, the other parts it touches at rest)]. None = drawn away from
    its parent: it hangs on what it touches (an antenna fixed to the body and drawn on the head)."""
    from src.gallery.visuals import rigs as R
    pts, by_id = rest.pts, rest.by_id
    out = []
    for p in rig["parts"]:
        pid = p["id"]
        up = _drawn_parent(rig, pid, pts) if pid in pts and not p.get("emit") else None
        if not up:
            continue
        g0 = rest.gap(pid, up)
        below, grew = {pid, up}, True
        while grew:
            more = {q["id"] for q in rig["parts"] if q["parent"] in below - {up}} - below
            below |= more
            grew = bool(more)
        limb = R._part_word(p) in ("arm", "hand", "leg", "foot")
        near = [q for q in pts if q not in below and not by_id[q].get("emit")
                and not (limb and R._part_word(by_id[q]) in ("arm", "hand", "leg", "foot"))
                and rest.gap(pid, q, C.MOTION_MATRIX_TOUCH * height) <= C.MOTION_MATRIX_TOUCH * height]
        away = g0 > C.MOTION_MATRIX_LOOSE * height and near
        out.append((pid, None if away else (up, g0), near))
    return out


def _past(rig: Dict[str, Any], fr: Dict[str, Any], bear: Dict[str, Any]) -> Tuple[float, float, float]:
    """(how far the body's middle is past what touches the ground, the most it may be), shares of its size; degrees
    it would fall."""
    from src.gallery.visuals import rigs as R
    if not R.can_tip(rig):
        return 0.0, C.MOTION_MATRIX_BALANCE_MAX, 0.0
    size = R.ground_size(rig)
    drawn, band = R.as_drawn(rig, fr["pose"], bear), C.MOTION_MATRIX_CONTACT_BAND * size
    past, turn = R.balance(fr["T"], drawn, band)
    hold = R.feet_hold(turn) if past and R.on_feet(rig, fr["T"], drawn, band) else 0.0
    past, most = (past - R.rest_past(rig)) / size, max(C.MOTION_MATRIX_BALANCE_MAX, hold)
    return past, most, abs(turn) if past > most else 0.0


def _face_lines(ch: Any, frs: Sequence[Dict[str, Any]], times: Sequence[float], idx: Sequence[int], line: float,
                H: float) -> List[str]:
    """A head, snout or jaw under the ground, in any clip that is not in the air or carried off it."""
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    face = R.face_parts(ch.rig)
    worst = (0.0, "", 0.0)
    for i in idx:
        fr = frs[i]
        if not face or fr.get("air") or ((fr.get("att") or (0, 0, 0, 1, 0))[4] > 0 and not CU.on_support(ch, times[i])):
            continue
        low, at = R.lowest(fr["T"], R.as_drawn(ch.rig, fr["pose"], face))
        if (low - max(0.0, line)) / H > worst[0]:
            worst = ((low - max(0.0, line)) / H, at, times[i])
    if worst[0] <= C.MOTION_MATRIX_SINK_MAX:
        return []
    return [f"{worst[1]} goes {worst[0]:.0%} of the height under the ground at {worst[2]:.2f}s"]


def _drift_lines(ch: Any, seg: Any, frs: Sequence[Dict[str, Any]], times: Sequence[float], H: float) -> List[str]:
    """A held pose whose body turns, sinks or rises on after its own keys stand still."""
    from src.gallery.visuals import cutout as CU
    if not seg.clip.get("hold") or seg.clip["kind"] != "once" or getattr(seg, "aim_beat", None) is not None:
        return []
    end = min([s.t0 for s in ch.segs if not s.additive and s.t0 >= seg.t1 - 1e-6] + [times[-1] + 1.0])
    span = [i for i, t in enumerate(times) if seg.t0 - 1e-9 <= t < end - 1e-9]
    if len(span) < 3:
        return []
    still = CU._keys_stop(frs, times, [i for i in span if times[i] <= seg.t1 + 1e-6] or span, seg)
    span = [i for i in span if seg.phase(times[i]) >= still + 1e-6 and times[i] >= seg.t0 + (seg.blend or 0.0)
            and (frs[i].get("att") or (0, 0, 0, 1, 0))[4] <= 0]
    if len(span) < 3:
        return []
    turns = [frs[i]["root"].get("rotate", 0.0) - (frs[i].get("keyed") or {}).get("rotate", 0.0) for i in span]
    ups = [(frs[i]["root"].get("y", 0.0) - (frs[i].get("keyed") or {}).get("y", 0.0)) * float(ch.rig.get("unit") or 1.0) / H
           for i in span]
    out = []
    if max(turns) - min(turns) > C.MOTION_MATRIX_DRIFT_DEG:
        out.append(f"held pose drifts: the body turns {max(turns) - min(turns):.0f} deg while its keys stand still "
                   f"(from {times[span[0]]:.2f}s)")
    if abs(ups[-1] - ups[0]) > C.MOTION_MATRIX_DRIFT_MAX:
        out.append(f"held pose drifts: the body {'sinks' if ups[-1] > ups[0] else 'rises'} {abs(ups[-1] - ups[0]):.0%} "
                   f"of the height while its keys stand still (from {times[span[0]]:.2f}s)")
    return out


def ground_lines(ch: Any, seg: Any, frs: Sequence[Dict[str, Any]], times: Sequence[float], idx: Sequence[int]
                 ) -> List[str]:
    """Lines for a body that hangs over the ground, sinks into it, or is held up by the wrong part, where the clip
    keeps it on the ground (cutout.ground_share; not in the air on purpose, carried or in a gait)."""
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    rig = ch.rig
    if not R.on_ground(rig) or seg is None:
        return []
    bear, soft = R.ground_parts(rig)
    if not bear:
        return []
    _x0, y0, _x1, y1 = R.rest_bounds(rig)
    H, line = max(1.0, y1 - y0), CU.rest_line(rig)
    share = {i: CU.ground_share(ch, frs[i], times[i]) for i in idx}
    ease = C.CUTOUT_SETTLE_EASE_SECONDS
    on = [i for i in idx if share[i] >= 0.999
          and all(share[j] >= 0.999 for j in idx if abs(times[j] - times[i]) <= ease)]
    out: List[str] = []
    worst: Dict[str, Tuple[float, str]] = {}
    for i in on:
        low, at = R.lowest(frs[i]["T"], R.as_drawn(rig, frs[i]["pose"], bear))
        off = (line - low) / H
        for key, v in (("floats", off), ("sinks", -off)):
            if v > worst.get(key, (0.0, ""))[0]:
                worst[key] = (v, f"{at} at {times[i]:.2f}s")
    v, at = worst.get("floats", (0.0, ""))
    if v > C.MOTION_MATRIX_FLOAT_MAX:
        out.append(f"body floats {v:.0%} of the height over the ground (lowest: {at}); in the air on purpose: "
                   "clip air true or [[u0, u1]]")
    v, at = worst.get("sinks", (0.0, ""))
    if v > C.MOTION_MATRIX_SINK_MAX:
        out.append(f"body sinks {v:.0%} of the height into the ground ({at})")
    last = idx[-1]
    held = last in on and bool(seg.clip.get("hold") or seg.clip["kind"] == "cycle")
    dips = {i: R.lowest(frs[i]["T"], R.as_drawn(rig, frs[i]["pose"], soft)) for i in idx
            if soft and share[i] >= 0.999}
    if held and soft and (dips[last][0] - max(0.0, line)) / H > C.MOTION_MATRIX_SOFT_SINK_MAX:
        low, at = dips[last]
        out.append(f"{at} goes {(low - max(0.0, line)) / H:.0%} of the height into the ground in the held pose")
    elif dips:
        i = max(dips, key=lambda n: dips[n][0])
        low, at = dips[i]
        if (low - max(0.0, line)) / H > C.MOTION_MATRIX_SOFT_DIP_MAX:
            out.append(f"{at} dips {(low - max(0.0, line)) / H:.0%} of the height into the ground at {times[i]:.2f}s")
    out += _face_lines(ch, frs, times, idx, line, H)
    lies = [i for run in CU._lies_turned(rig, frs, times, idx, [share.get(i, 0.0) for i in range(len(frs))]) for i in run]
    if lies and -line <= C.MOTION_MATRIX_FLOAT_MAX * R.ground_size(rig):
        falls = sorted(_past(rig, frs[i], bear)[2] for i in lies[::max(1, len(lies) // 8)])
        if falls[len(falls) // 2] > C.MOTION_MATRIX_PROPPED_DEG:
            out.append(f"lies turned over but propped up at {times[lies[len(lies) // 2]]:.2f}s: {falls[len(falls) // 2]:.0f} "
                       "deg short of lying on the ground")
    out += _drift_lines(ch, seg, frs, times, H)
    if not held or (seg.clip["kind"] == "cycle" and seg.clip.get("contacts")):
        return out
    if -line <= C.MOTION_MATRIX_FLOAT_MAX * R.ground_size(rig) and getattr(seg, "aim_beat", None) is None:
        past, most, _deg = _past(rig, frs[last], bear)
        if past > most:
            out.append(f"held pose is not held up: the body's middle is {past:.0%} of its size past what touches "
                       "the ground (it would tip over)")
    return out


def measure(raw: Dict[str, Any], name: str, *, frames: int = C.MOTION_MATRIX_SAMPLES) -> Dict[str, Any]:
    """Play ``name`` on ``raw`` and measure: missing-joint notes, joints past their limits, planted ends that slide
    (share of the figure height), parts that come off what they hang on (gap growth, share of the height), a body that
    floats, sinks or is not held up (``ground_lines``), CPU seconds."""
    from src.gallery.visuals import rigs as R
    from src.gallery.visuals import cutout as CU
    got = play(raw, name)
    out = {"name": name, "errors": got["errors"], "missing": missing_notes(got["notes"]), "limit": [],
           "slip": 0.0, "slip_at": "", "gap": 0.0, "gap_at": "", "seconds": got["seconds"], "frames": 0, "pose": [],
           "miss": 0.0, "miss_ok": 0.0, "body": [], "ground": []}
    from src.gallery.visuals import aim as AIM
    if name in C.CUTOUT_AIM_CLIPS:  # a body that cannot reach its partner even touching: the engine refuses
        out["body"] = [e for e in out["errors"] if AIM.TOUCHING in e]
        out["errors"] = [e for e in out["errors"] if AIM.TOUCHING not in e]
    ch, frs, times = got["ch"], got["frames"], got["times"]
    if not ch or not frs:
        if not got["errors"] and not out["body"]:
            out["errors"] = ["no frames"]
        return out
    rig = ch.rig
    seg = _main_seg(ch)
    t0, t1 = (seg.t0, seg.t1) if seg else (times[0], times[-1])
    idx = [i for i, t in enumerate(times) if t0 - 1e-9 <= t <= t1 + 1e-9] or list(range(len(times)))
    out["frames"] = len(idx)
    height = ch.height_px()
    lims = R.joint_limits(rig)
    by_id = {p["id"]: p for p in rig["parts"]}
    for i in idx:
        T = frs[i]["T"]
        for pid, (lo, hi, _s) in lims.items():
            par = by_id[pid]["parent"]
            if not par:
                continue
            rot = CU._wrap180(T[pid][1] - T[par][1]) - by_id[pid]["rest"]
            mid = (lo + hi) / 2
            rot = ((rot - mid + 180.0) % 360.0) - 180.0 + mid
            if rot < lo - C.MOTION_MATRIX_LIMIT_SLACK or rot > hi + C.MOTION_MATRIX_LIMIT_SLACK:
                out["limit"].append(f"{pid} {rot:.0f} deg at {times[i]:.2f}s (range {lo:.0f}..{hi:.0f})")
                break
    clip = seg.clip if seg else None
    if seg is not None and clip and clip.get("contacts") and (clip["kind"] == "once" or seg.moves):
        idx_j = R.joint_index(rig)
        if clip["kind"] == "once":
            rate = 1.0 / max(1e-6, (seg.t1 - seg.t0))
        else:
            rate = abs(seg.phase(seg.t1) - seg.phase(seg.t0)) / max(1e-6, seg.t1 - seg.t0)
        margin = max(C.MOTION_MATRIX_CONTACT_MARGIN, C.CUTOUT_PLANT_FADE_SECONDS * rate)
        from src.gallery.visuals import cutout as CU
        grounds = {e[0] for e in CU.ground_ends(rig)}
        for joint, spans in clip["contacts"].items():
            for end in R.resolve_joint(idx_j, joint, ch.mapping or None):
                if (rig["kind"] == "biped" or (clip.get("builtin") and end not in grounds)) \
                        and re.match(r"^hand_", by_id[end]["std"] or ""):
                    continue  # the engine's rule: a library clip's front-paw contacts never pin a hand it does
                if not any(R._all_points(by_id[end]["drawing"])):
                    continue
                held: Optional[Tuple[float, float, Any]] = None
                for i in idx:
                    t = times[i]
                    ph = seg.phase(t) if clip["kind"] == "once" else seg.phase(t) % 1.0
                    span = next(((a, b) for a, b in spans if a + margin <= ph <= b - margin), None)
                    if span is None:
                        held = None
                        continue
                    fr = frs[i]
                    x, y = CU._stage_pt(ch, fr, *R.apply(fr["T"][end], *by_id[end]["joint"]))
                    if held is None or held[2] != span:
                        held = (x, y, span)
                        continue
                    d = math.hypot(x - held[0], y - held[1]) / height
                    if d > out["slip"]:
                        out["slip"], out["slip_at"] = d, f"{end} at {t:.2f}s"
    pts, hulls = _pts(rig), _hulls(rig)
    joins = _joins(rig, _Posed(R.pose_transforms(rig, {}), {}, by_id, pts, hulls), height / max(1e-6, ch.k))
    step = max(1, len(idx) // max(1, frames))
    for i in idx[::step]:
        fr = frs[i]
        moved = {pid for pid, props in fr["pose"].items() if props.get("x") or props.get("y")}
        now = _Posed(fr["T"], fr["pose"], by_id, pts, hulls)
        if name.startswith("state:"):  # a state sizes its parts on purpose
            moved |= {pid for pid, props in fr["pose"].items() if props.get("scale_x", 1.0) != 1.0}

        def holds(pid: str, q: str, g0: float) -> float:
            return (now.gap(pid, q) - g0) * ch.k / height
        loose = []
        for pid, up, near in joins:
            if pid in moved or (up and up[0] in moved):
                continue
            g, q = (holds(pid, *up), up[0]) if up else min((holds(pid, r, 0.0), r) for r in near)
            if g > C.MOTION_MATRIX_GAP_MAX:
                loose.append((g, pid, q))
            elif g > out["gap"]:
                out["gap"], out["gap_at"] = g, f"{pid} from {q} at {times[i]:.2f}s"
        if not loose:
            continue
        ties: Dict[str, set] = {}
        for pid, up, near in joins:  # still held through a part both touch (a scarf over head and body)
            for q, g0 in ([up] if up else []) + [(r, 0.0) for r in near]:
                if holds(pid, q, g0) <= C.MOTION_MATRIX_GAP_MAX:
                    ties.setdefault(pid, set()).add(q)
                    ties.setdefault(q, set()).add(pid)
        for g, pid, q in loose:
            seen, todo = {pid}, [pid]
            while todo:
                more = ties.get(todo.pop(), set()) - seen
                seen |= more
                todo += more
            if q not in seen and g > out["gap"]:
                out["gap"], out["gap_at"] = g, f"{pid} from {q} at {times[i]:.2f}s"
    out["ground"] = ground_lines(ch, seg, frs, times, idx)
    from src.gallery.visuals import pose_read as PR
    out["pose"] = [PR.fault_text(ch, f) for f in PR.measure(ch, frs, times)]
    cast = got.get("all")
    out["all"] = cast
    if cast and len(cast[0]) > 1:
        out["pose"] += [PR.cross_text(r) for r in PR.cross_measure(
            {c: x for c, x in cast[0].items() if c in cast[1]}, cast[1], times)]
    if seg is not None and getattr(seg, "aim_beat", None) is not None and seg.aim_beat.kind != "point":
        miss, ok = float(getattr(seg, "aim_miss", 0.0)), C.CUTOUT_AIM_MISS_PX * max(1.0, ch.k)
        came = [s for s in ch.segs if not s.additive and s.t1 <= seg.t0 + 1e-6]
        if miss > ok and came and getattr(max(came, key=lambda s: s.t1), "reach_touch", False):
            out["body"].append(f"stands touching and stops {miss:.1f}px short (its body: the render says so)")
        else:
            out["miss"], out["miss_ok"] = miss, ok
    return out


def findings(m: Dict[str, Any]) -> List[str]:
    """Lines for the matrix row (empty = clear)."""
    out = [f"error: {e}" for e in m["errors"]] + [f"note: {n}" for n in m["missing"]]
    out += [f"joint limit: {x}" for x in m["limit"][:2]]
    if m["slip"] > C.MOTION_MATRIX_SLIP_MAX:
        out.append(f"planted end slides {m['slip']:.1%} of the height ({m['slip_at']})")
    if m["gap"] > C.MOTION_MATRIX_GAP_MAX:
        out.append(f"part comes off {m['gap']:.1%} of the height ({m['gap_at']})")
    out += [f"ground: {x}" for x in m.get("ground") or []]
    out += [f"pose: {x}" for x in (m.get("pose") or [])[:2]]
    if m.get("miss", 0.0) > m.get("miss_ok", 0.0):
        out.append(f"contact: stops {m['miss']:.1f}px short of its target (at most {m['miss_ok']:.1f})")
    if m["seconds"] > C.MOTION_MATRIX_SECONDS_MAX:
        out.append(f"slow: {m['seconds']:.1f}s of CPU")
    return out


def _lift(rig: Dict[str, Any], clip: Dict[str, Any], name: str, t: float) -> float:
    from src.gallery.visuals import motions as M
    from src.gallery.visuals import rigs as R
    if name.startswith("state:") or not clip:
        return 0.0
    b = M.retarget(clip, rig)
    if "y" not in b.root:
        return 0.0
    L = float(clip.get("length") or 1.0)
    p = (t / L) % 1.0 if clip.get("kind") == "cycle" else max(0.0, min(1.0, t / L))
    try:
        _pose, root = M.sample(b, p, t, M.param_env(clip, {}))
    except Exception:  # noqa: BLE001
        return 0.0
    ys = [pt[1] for q in rig["parts"] for pts, _c in R._all_points(q["drawing"]) for pt in pts]
    h = -min(ys) if ys and min(ys) < 0 else 1.0
    from src.gallery.visuals import cutout as CU
    if R.on_ground(rig) and CU.aloft_share(rig, clip, p, root) < 1.0:
        return 0.0
    lift = -float(root.get("y", 0.0)) * float(rig.get("unit") or 1.0) / h
    return lift if lift > 0.25 else 0.0


def contact_strip(raw: Dict[str, Any], names: Optional[Sequence[str]] = None, *, frames: int = 6,
                  tile_h: int = 150, theme: str = "light", view: str = ""):
    """One picture: a row per clip (its name, plan), ``frames`` stills across one cycle / the whole one-shot, the
    camera following a travelling clip. Default clips: ``applicable``. ``view``: played in that view."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as R
    rig, errs = R.validate_rig(copy.deepcopy(raw))
    if errs:
        raise ValueError("; ".join(errs[:3]))
    names = list(names or applicable(rig))
    bg = C.ASSET_SHEET_LIGHT if theme == "light" else C.ASSET_SHEET_DARK
    ink = "#1e1a16" if theme == "light" else "#e8e4dc"
    label_w = 170
    rows = []
    for name in names:
        clip = _clip_of(rig, name)
        L = float(clip.get("length") or 1.0)
        beat = {**beat_for(clip, name, 0, 0), "who": SH._ID}
        if beat.pop("to", None) is not None:
            beat["length"] = round(L * 2, 2)
        shots = []
        extra, t0 = None, 0.0
        from src.gallery.visuals import prop_motion as PM
        st = "" if name.startswith("state:") else PM.clip_state(rig, name)
        if st:
            extra = {"state": st}
        if name.startswith("state:"):
            others = [s for s in applicable(rig) if s.startswith("state:") and s != name]
            if others:
                extra, t0 = {"state": others[0][6:]}, C.MOTION_MATRIX_STATE_LEAD
                beat["start"] = t0
                L = C.ASSET_STATE_BLEND_SECONDS * 1.2
        for i in range(frames):
            t = t0 + L * i / max(1, frames - 1) if t0 else L * (i + 0.5) / frames
            ex = {**(extra or {}), **({"view": view} if view else {})} or None
            shots.append(SH._shot(raw, t=t, beats=[beat], wide=1.6, camera=SH._FOLLOW, px=360, theme=theme,
                                  extra=ex)[0])
        k = tile_h / max(1, max(im.height for im in shots))
        tiles = [im.resize((max(1, round(im.width * k)), max(1, round(im.height * k)))) for im in shots]
        times = [t0 + L * i / max(1, frames - 1) if t0 else L * (i + 0.5) / frames for i in range(frames)]
        lifts = [_lift(rig, clip, name, t) for t in times]
        top = max(lifts + [0.0])
        squeeze = min(1.0, 2.0 / top) if top > 0 else 1.0
        ups = [round(max(0.0, h) * squeeze * tile_h) for h in lifts]
        air = max(ups + [0])
        w = label_w + sum(t.width + 8 for t in tiles) + 8
        row = Image.new("RGB", (w, tile_h + 16 + air), bg)
        d = ImageDraw.Draw(row)
        d.text((8, 8), name + (f" ({st})" if st else ""), fill=ink, font=SH._font(15))
        d.text((8, 28), f"{L:g} s, {clip.get('kind', '')}", fill=ink, font=SH._font(12))
        if air:
            d.text((8, 44), f"lift up to {top:.1f} x height", fill=ink, font=SH._font(12))
            d.line([(label_w, 8 + air + tile_h), (w - 8, 8 + air + tile_h)], fill="#b8b0a2", width=1)
        x = label_w
        for tile, up in zip(tiles, ups):
            row.paste(tile, (x, 8 + air + tile_h - tile.height - up), tile)
            x += tile.width + 8
        rows.append(row)
    meta = rig.get("asset") or {}
    head = (f"{meta.get('style', '?')}/{meta.get('id', rig.get('name', '?'))}  ·  template "
            f"{AS.template_of(rig)}  ·  plan {AS.plan_of(rig)}  ·  {len(names)} clips" + (f"  ·  {view} view" if view else ""))
    width = max([r.width for r in rows] + [600])
    sheet = Image.new("RGB", (width, 36 + sum(r.height for r in rows)), bg)
    d = ImageDraw.Draw(sheet)
    d.text((8, 8), head, fill=ink, font=SH._font(18))
    y = 36
    for r in rows:
        sheet.paste(r, (0, y))
        d.line([(0, y), (width, y)], fill="#d6d0c4" if theme == "light" else "#3a3d44", width=1)
        y += r.height
    return sheet
