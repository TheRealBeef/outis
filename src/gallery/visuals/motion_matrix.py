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
        joints = (set(clip["channels"]) | set((clip.get("by_kind") or {}).get(kind, {}))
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
    t = time.perf_counter()
    errors: List[str] = []
    notes: List[str] = []
    with _captured() as got:
        try:
            v = render("recipe", spec, fmt="png", scale=scale)
            notes = list(getattr(v, "notes", None) or [])
        except Exception as exc:  # the engine refused the call: that is the finding
            errors.append(str(exc)[:400])
    return {"ch": got.get("ch"), "frames": got.get("frames") or [], "times": got.get("times") or [],
            "notes": notes, "errors": errors, "seconds": time.perf_counter() - t, "clip": clip,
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
    """{part id: closed filled outlines} (part coords), for the overlap test in ``_gap``."""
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


def _inside(x: float, y: float, poly: Sequence[Tuple[float, float]]) -> bool:
    hit, n = False, len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[i - 1]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def _gap(T: Dict[str, Any], a: str, b: str, pts: Dict[str, Any], hulls: Optional[Dict[str, Any]] = None) -> float:
    """Nearest distance between a's and b's sampled points; 0 while a overlaps a filled shape of b (a prop lying
    over its body: its outline points can be far from b's vertices and still sit on it)."""
    from src.gallery.visuals import rigs as R
    pa = [R.apply(T[a], *q) for q in pts[a]]
    for poly in (hulls or {}).get(b, ()):
        wp = [R.apply(T[b], *q) for q in poly]
        if any(_inside(x, y, wp) for x, y in pa):
            return 0.0
    pb = [R.apply(T[b], *q) for q in pts[b]]
    best = math.inf
    for x, y in pa:
        for u, w in pb:
            d = (x - u) * (x - u) + (y - w) * (y - w)
            if d < best:
                best = d
    return math.sqrt(best)


def measure(raw: Dict[str, Any], name: str, *, frames: int = C.MOTION_MATRIX_SAMPLES) -> Dict[str, Any]:
    """Play ``name`` on ``raw`` and measure: missing-joint notes, joints past their limits, planted ends that slide
    (share of the figure height), parts that come off their parent (gap growth, share of the height), seconds."""
    from src.gallery.visuals import rigs as R
    from src.gallery.visuals import cutout as CU
    got = play(raw, name)
    out = {"name": name, "errors": got["errors"], "missing": missing_notes(got["notes"]), "limit": [],
           "slip": 0.0, "slip_at": "", "gap": 0.0, "gap_at": "", "seconds": got["seconds"], "frames": 0, "pose": [],
           "miss": 0.0, "miss_ok": 0.0, "body": []}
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
    T0 = R.pose_transforms(rig, {})
    pairs = []
    for p in rig["parts"]:
        if p["id"] not in pts or p.get("emit"):
            continue
        up = _drawn_parent(rig, p["id"], pts)
        if up:
            pairs.append((p["id"], up, _gap(T0, p["id"], up, pts, hulls)))
    step = max(1, len(idx) // max(1, frames))
    for i in idx[::step]:
        fr = frs[i]
        moved = {pid for pid, props in fr["pose"].items() if props.get("x") or props.get("y")}
        for a, b, g0 in pairs:
            if a in moved or b in moved:
                continue
            g = (_gap(fr["T"], a, b, pts, hulls) - g0) / height
            if g > out["gap"]:
                out["gap"], out["gap_at"] = g, f"{a} from {b} at {times[i]:.2f}s"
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
    out += [f"pose: {x}" for x in (m.get("pose") or [])[:2]]
    if m.get("miss", 0.0) > m.get("miss_ok", 0.0):
        out.append(f"contact: stops {m['miss']:.1f}px short of its target (at most {m['miss_ok']:.1f})")
    if m["seconds"] > C.MOTION_MATRIX_SECONDS_MAX:
        out.append(f"slow: {m['seconds']:.1f}s")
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
