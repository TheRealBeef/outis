"""
Biped (MoveNet, 17 COCO joints; side-on footage works best): low-confidence points are filled from neighbouring
frames, left / right swaps are undone frame to frame, positions are smoothed; facing left is mirrored to face right.
Bone angles in the picture become joint rotations relative to the standing rest pose (spine up, limbs down) and
to the parent joint: hips (still), spine (lean), neck (head), arm_upper / arm_lower, leg_upper / leg_lower (r = the
near side). Root y = bounce, travel = how far the hips move per cycle (hip-height units). A cycle is cut at the
period found by autocorrelation and closed so it loops; contacts (feet down) come from the ankles' lowest band.

Quadruped (best effort, no animal pose model): the moving silhouette gives the gait period, speed (body lengths /
s), bounce and lean; the clip is C's built-in walk / trot / gallop retimed to that period and scaled to that bounce
and lean. Legs are the library's, not the video's: say so to the user.
"""
from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals.schema import VisualError

NAMES = ("nose", "eye_l", "eye_r", "ear_l", "ear_r", "shoulder_l", "shoulder_r", "elbow_l", "elbow_r",
         "wrist_l", "wrist_r", "hip_l", "hip_r", "knee_l", "knee_r", "ankle_l", "ankle_r")
IDX = {n: i for i, n in enumerate(NAMES)}
_SIDE_BONES = {
    "leg_upper": ("hip", "knee", None, 90.0),
    "leg_lower": ("knee", "ankle", "leg_upper", 90.0),
    "arm_upper": ("shoulder", "elbow", "spine", 90.0),
    "arm_lower": ("elbow", "wrist", "arm_upper", 90.0),
}
SPINE_REST = -90.0
LIMIT = {"spine": 45.0, "neck": 50.0, "leg_upper": 120.0, "leg_lower": 160.0, "arm_upper": 180.0, "arm_lower": 170.0}
SUBJECTS = ("biped", "quadruped")


def _np():
    import numpy as np
    return np


def load_pose(path: str) -> Dict[str, Any]:
    from src import constants as C
    cap = C.MOCAP_MAX_FRAMES * 17 * 3 * 16 + 4096
    try:
        if os.path.getsize(path) > cap:
            raise VisualError(f"pose: {os.path.basename(path)} is over {cap // 1_000_000} MB; a pose_track file "
                              f"holds at most {C.MOCAP_MAX_FRAMES} frames")
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        raise VisualError(f"pose: cannot read {os.path.basename(path)} ({exc})")
    return check_pose(doc)


def check_pose(doc: Any) -> Dict[str, Any]:
    from src import constants as C
    if not isinstance(doc, dict) or not isinstance(doc.get("frames"), list):
        raise VisualError('pose: a pose_track file {"subject", "fps", "frames": [...]} (outis_anim.pose_track)')
    subject = str(doc.get("subject") or "biped")
    if subject not in SUBJECTS:
        raise VisualError(f"pose.subject: one of {', '.join(SUBJECTS)}")
    try:
        fps = float(doc.get("fps") or C.MOCAP_DEFAULT_FPS)
    except (TypeError, ValueError):
        raise VisualError("pose.fps: frames per second (a number)")
    frames = doc["frames"][:C.MOCAP_MAX_FRAMES]
    clamped: List[str] = []  # A cut is said, never silent
    if len(doc["frames"]) > C.MOCAP_MAX_FRAMES:
        clamped.append(f"pose: {len(doc['frames'])} frames; the first {C.MOCAP_MAX_FRAMES} used (a shorter clip, or "
                       "start / end on motion_from_video, keeps the part you want)")
    if not 1.0 <= fps <= 60.0:
        clamped.append(f"pose.fps {fps:g} read as {max(1.0, min(60.0, fps)):g} (1-60)")
    if len(frames) < 4:
        raise VisualError(f"pose: {len(frames)} frames; a clip needs at least 4 (a longer or slower clip)")
    if subject == "biped":
        for i, f in enumerate(frames):
            if not isinstance(f, list) or len(f) != 17 or not all(
                    isinstance(p, list) and len(p) == 3 and all(_finite(q) for q in p) for p in f):
                raise VisualError(f"pose.frames[{i}]: 17 points [x, y, score] (MoveNet order: {', '.join(NAMES)})")
    return {**doc, "subject": subject, "fps": max(1.0, min(60.0, fps)), "frames": frames, "_notes": clamped}


def _finite(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ── signal helpers ────────────────────────────────────────────────────────

def _fill(values, ok):
    """Linear fill of the values where ``ok`` is False (edges hold the nearest good value)."""
    np = _np()
    v = np.asarray(values, dtype=np.float64).copy()
    good = np.nonzero(ok)[0]
    if len(good) == 0:
        return v, False
    bad = np.nonzero(~np.asarray(ok))[0]
    if len(bad):
        v[bad] = np.interp(bad, good, v[good])
    return v, True


def _smooth(v, k: int = 5):
    np = _np()
    if len(v) < k or k < 2:
        return v
    w = np.hanning(k + 2)[1:-1]
    w = w / w.sum()
    pad = np.pad(v, (k // 2, k // 2), mode="edge")
    return np.convolve(pad, w, mode="valid")[: len(v)]


def _angle(ax, ay, bx, by):
    np = _np()
    return np.degrees(np.unwrap(np.arctan2(by - ay, bx - ax)))


def _wrap(d):
    """Degrees into -180..180 (keeps the unwrapped run's continuity elsewhere)."""
    np = _np()
    return (np.asarray(d) + 180.0) % 360.0 - 180.0


def period_of(signal, fps: float, lo: float = 0.35, hi: float = 3.0) -> Tuple[Optional[int], float]:
    """(frames per cycle, strength 0-1) by autocorrelation; (None, 0) when nothing repeats."""
    np = _np()
    x = np.asarray(signal, dtype=np.float64)
    x = x - x.mean()
    if len(x) < 8 or np.allclose(x, 0):
        return None, 0.0
    ac = np.correlate(x, x, mode="full")[len(x) - 1:]
    ac = ac / (ac[0] or 1.0)
    a, b = max(2, int(lo * fps)), min(len(ac) - 2, int(hi * fps))
    peaks = [(k, float(ac[k])) for k in range(a, b + 1) if ac[k] > ac[k - 1] and ac[k] >= ac[k + 1] and ac[k] > 0]
    if not peaks:
        return None, 0.0
    best = max(v for _k, v in peaks)
    lag, val = next((k, v) for k, v in peaks if v >= 0.85 * best)
    return lag, val


# ── biped ─────────────────────────────────────────────────────────────────

def _side_flips(arr, chain):
    """Bool per frame: swap that limb's left / right points. In a side view the legs (and arms) cross every step
    and MoveNet flips the labels on and off near each crossing, so frame-to-frame position or angle
    continuity picks "bounce back" as often as "cross". The spread between the two first bones does not care
    about labels: each clear dip in it is a crossing, so which limb is ahead alternates there; every frame
    is labelled to match, then the labels follow the pose model's majority."""
    from src import constants as C
    np = _np()
    n = arr.shape[0]
    flips = np.zeros(n, dtype=bool)
    if n < 5:
        return flips
    p, q = chain[0], chain[1]

    def first_bone(side):
        i, j = IDX[f"{p}_{side}"], IDX[f"{q}_{side}"]
        return np.degrees(np.arctan2(arr[:, j, 0] - arr[:, i, 0], arr[:, j, 1] - arr[:, i, 1]))
    diff = _wrap(first_bone("l") - first_bone("r"))
    spread = _smooth(np.abs(diff), 3)
    dips = []
    prom = max(C.MOCAP_CROSS_MIN_DEGREES, 0.3 * float(np.percentile(spread, 90)))
    lo_i, peak, falling = None, -1.0, False
    run_max = float(spread[0])
    for i in range(1, n):
        v = float(spread[i])
        if not falling:
            run_max = max(run_max, v)
            if run_max - v >= prom:
                falling, lo_i = True, i
        else:
            if v < float(spread[lo_i]):
                lo_i = i
            elif v - float(spread[lo_i]) >= prom:
                dips.append(lo_i)
                falling, run_max = False, v
    sign = np.ones(n)
    for d in dips:
        sign[d:] *= -1
    want = np.sign(np.median(diff[: dips[0]] if dips else diff) or 1.0)
    flips = (np.sign(diff) * sign * want) < 0
    flips &= np.abs(diff) > 0.5
    return ~flips if flips.sum() * 2 > n else flips


def _tracks(doc: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """{joint name: (x array, y array, ok mask)} filled, de-swapped, smoothed, mirrored to face right."""
    from src import constants as C
    np = _np()
    notes: List[str] = []
    arr = np.asarray(doc["frames"], dtype=np.float64)
    n = arr.shape[0]
    ok = arr[:, :, 2] >= C.MOCAP_MIN_SCORE
    for limb, chain in (("knee", ("hip", "knee", "ankle")), ("elbow", ("shoulder", "elbow", "wrist"))):
        flips = _side_flips(arr, chain)
        L = [IDX[f"{j}_l"] for j in chain]
        R = [IDX[f"{j}_r"] for j in chain]
        for i in np.nonzero(flips)[0]:
            arr[i, L + R] = arr[i, R + L]
            ok[i, L + R] = ok[i, R + L]
        if int(flips.sum()):
            notes.append(f"{int(flips.sum())} frame(s) had the {limb}s' sides swapped by the pose model; put back")
    out: Dict[str, Any] = {}
    missing = []
    for name, j in IDX.items():
        x, gx = _fill(arr[:, j, 0], ok[:, j])
        y, gy = _fill(arr[:, j, 1], ok[:, j])
        share = float(ok[:, j].mean())
        if not (gx and gy) or share < 0.35:
            missing.append(name)
        out[name] = [_smooth(x), _smooth(y), share]
    if missing:
        notes.append("hardly seen (their joints are left out): " + ", ".join(missing))
    sx = (out["shoulder_l"][0] + out["shoulder_r"][0]) / 2
    head_x = out["nose"][0] if "nose" not in missing else (out["ear_l"][0] + out["ear_r"][0]) / 2
    facing_left = float(np.median(head_x - sx)) < 0
    if facing_left:
        w = float(doc.get("width") or 1000)
        for name in out:
            out[name][0] = w - out[name][0]
        notes.append("the person faces left in the video: mirrored to face right (rigs face right)")
    if facing_left:
        for a in ("shoulder", "elbow", "wrist", "hip", "knee", "ankle", "eye", "ear"):
            out[f"{a}_l"], out[f"{a}_r"] = out[f"{a}_r"], out[f"{a}_l"]
    return {"j": out, "missing": set(missing), "n": n}, notes


def _biped_channels(tr: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """({std joint: degrees array}, extra: {root_y, hips_x, unit, ankles})."""
    np = _np()
    J, miss = tr["j"], tr["missing"]

    def mid(a, b):
        return (J[a][0] + J[b][0]) / 2, (J[a][1] + J[b][1]) / 2
    hx, hy = mid("hip_l", "hip_r")
    sx, sy = mid("shoulder_l", "shoulder_r")
    world: Dict[str, Any] = {}
    world["spine"] = _angle(hx, hy, sx, sy)
    ch: Dict[str, Any] = {}
    spine = _wrap(world["spine"] - SPINE_REST)
    spine_rest = float(np.median(spine))
    ch["spine"] = np.clip(spine - spine_rest, -LIMIT["spine"], LIMIT["spine"])
    world["spine_rest"] = spine_rest
    head_pts = [n for n in ("nose", "ear_l", "ear_r") if n not in miss]
    if head_pts:
        cx = np.mean([J[n][0] for n in head_pts], axis=0)
        cy = np.mean([J[n][1] for n in head_pts], axis=0)
        head = _angle(sx, sy, cx, cy)
        neck = _wrap(head - world["spine"])
        rest = float(np.median(neck))
        ch["neck"] = np.clip(neck - rest, -LIMIT["neck"], LIMIT["neck"])
        world["neck_rest"] = rest
    for side in ("l", "r"):
        for std, (a, b, parent, rest) in _SIDE_BONES.items():
            pa, pb = f"{a}_{side}", f"{b}_{side}"
            if pa in miss or pb in miss:
                continue
            w = _angle(J[pa][0], J[pa][1], J[pb][0], J[pb][1])
            world[f"{std}_{side}"] = w
            if parent is None:
                local = _wrap(w - rest)
            elif parent == "spine":
                local = _wrap(w - rest - (world["spine"] - SPINE_REST))
            else:
                pw = world.get(f"{parent}_{side}")
                if pw is None:
                    continue
                local = _wrap(w - pw)
            lo, hi = -LIMIT[std], LIMIT[std]
            from src.constants import RIG_JOINT_LIMITS
            row = RIG_JOINT_LIMITS["biped"].get(std)
            if row:
                lo, hi = (-row[2], hi) if row[0] > 0 else (lo, row[2])
            ch[f"{std}_{side}"] = np.clip(local, lo, hi)
    legs = []
    for side in ("l", "r"):
        if not ({f"hip_{side}", f"knee_{side}", f"ankle_{side}"} & miss):
            legs.append(np.hypot(J[f"knee_{side}"][0] - J[f"hip_{side}"][0], J[f"knee_{side}"][1] - J[f"hip_{side}"][1])
                        + np.hypot(J[f"ankle_{side}"][0] - J[f"knee_{side}"][0],
                                   J[f"ankle_{side}"][1] - J[f"knee_{side}"][1]))
    unit = float(np.median(np.concatenate(legs))) if legs else float(np.median(np.abs(sy - hy))) * 1.6 or 1.0
    ankles = {s: J[f"ankle_{s}"][1] for s in ("l", "r") if f"ankle_{s}" not in miss}
    ankles_x = {s: J[f"ankle_{s}"][0] - hx for s in ("l", "r") if f"ankle_{s}" not in miss}
    return ch, {"hips_x": hx, "hips_y": hy, "unit": max(1.0, unit), "ankles": ankles, "ankles_x": ankles_x,
                "neck_rest": world.get("neck_rest"), "spine_rest": world.get("spine_rest")}


def _cycle(ch: Dict[str, Any], fps: float, want: Any) -> Tuple[int, int, bool, List[str]]:
    """(start frame, frames, cyclic, notes)."""
    from src import constants as C
    np = _np()
    n = len(next(iter(ch.values())))
    notes: List[str] = []
    # The thighs' difference (after the side fix) repeats most cleanly: the legs swing in opposite phase, so
    # it doubles the swing over the pose model's noise; one thigh / arm / spine otherwise
    sig = None
    if "leg_upper_r" in ch and "leg_upper_l" in ch:
        sig = _smooth(np.asarray(ch["leg_upper_r"]) - np.asarray(ch["leg_upper_l"]), 5)
    else:
        sig = next((_smooth(np.asarray(ch[k]), 5) for k in ("leg_upper_r", "leg_upper_l", "arm_upper_r", "spine")
                    if k in ch), None)
    lag, strength = period_of(sig, fps) if sig is not None else (None, 0.0)
    floor = C.MOCAP_CYCLE_MIN_STRENGTH
    found = lag is not None and strength >= floor and n >= 1.5 * lag
    if want is True and lag is None:
        notes.append("no repeating step found: kept the whole clip as a one-shot (cycle false)")
        return 0, n, False, notes
    if want in (None, "auto") and not found:
        why = ("no repeating step in the thigh swing" if lag is None
               else f"the step repeats only weakly (strength {strength:.2f}, needs {floor:g})" if strength < floor
               else f"the clip holds {n / lag:.1f} steps of {lag / fps:.2f}s (needs 1.5 to be sure)")
        notes.append(f"saved as a one-shot (once): {why}; pass \"cycle\": true to loop it anyway")
        return 0, n, False, notes
    if want is not True and want not in (None, "auto"):
        return 0, n, False, notes
    if lag + 1 > n:
        return 0, n, False, notes + ["shorter than one cycle: kept as a one-shot"]
    keys = list(ch)
    best, start = None, 0
    for s in range(0, max(1, n - lag)):
        if s + lag >= n:
            break
        d = sum(abs(float(_wrap(ch[k][s + lag] - ch[k][s]))) for k in keys)
        if best is None or d < best:
            best, start = d, s
    notes.append(f"one cycle = {lag / fps:.2f}s ({lag} frames, repeat strength {strength:.2f})")
    return start, lag, True, notes


def _keys(values, frames: int, cyclic: bool, tol: float) -> List[List[float]]:
    np = _np()
    v = np.asarray(values, dtype=np.float64)
    if cyclic:
        gap = float(_wrap(v[-1] - v[0])) if len(v) > 1 else 0.0
        v = v - gap * np.linspace(0, 1, len(v))
        v[-1] = v[0]
    pts = [[round(i / max(1, frames), 4), round(float(x), 2)] for i, x in enumerate(v)]
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = out[-1], pts[i], pts[i + 1]
        u = (b[0] - a[0]) / max(1e-9, c[0] - a[0])
        if abs(a[1] + (c[1] - a[1]) * u - b[1]) > tol:
            out.append(b)
    out.append(pts[-1])
    return [[k[0], k[1], "linear"] for k in out]


def _contacts(ankle_y, cyclic: bool) -> List[List[float]]:
    """Feet-down intervals (phase) where the ankle sits in its lowest 18% band."""
    np = _np()
    y = np.asarray(ankle_y, dtype=np.float64)
    lo, hi = float(y.min()), float(y.max())
    if hi - lo < 1e-6:
        return [[0.0, 1.0]]
    down = y >= hi - (hi - lo) * 0.18
    out, start = [], None
    n = len(y)
    for i, d in enumerate(down):
        if d and start is None:
            start = i
        if (not d or i == n - 1) and start is not None:
            end = i if not d else n - 1
            out.append([round(start / max(1, n - 1), 3), round(end / max(1, n - 1), 3)])
            start = None
    return out


def _arm_swing(ch: Dict[str, Any], sl, channels: Dict[str, Dict[str, Any]], notes: List[str], cyclic: bool,
               tol: float) -> None:
    """Measured shoulder swing kept; under MOCAP_MIN_ARM_SWING (deg, half the range) the arms swing against the
    same-side leg like the library walk (arm ~ -1.1 x thigh about its mean), elbows bent a little."""
    np = _np()
    from src.constants import MOCAP_MIN_ARM_SWING
    amp = max([float(np.ptp(np.asarray(ch[f"arm_upper_{s}"])[sl])) / 2 for s in "lr" if f"arm_upper_{s}" in ch]
              or [0.0])
    legs = {s: np.asarray(ch[f"leg_upper_{s}"])[sl] for s in "lr" if f"leg_upper_{s}" in ch}
    if amp >= MOCAP_MIN_ARM_SWING or not legs:
        return
    for s, leg in legs.items():
        swing = -1.1 * (leg - float(np.mean(leg)))
        top = float(np.max(np.abs(swing))) or 1.0
        swing = swing * min(1.0, 26.0 / top)
        channels[f"arm_upper_{s}"] = {"rotate": _keys(swing, len(swing) - 1, cyclic, tol)}
        elbow = -6.0 - 0.8 * np.maximum(0.0, -swing)
        channels[f"arm_lower_{s}"] = {"rotate": _keys(elbow, len(elbow) - 1, cyclic, tol)}
    notes.append(f"the arms swung only {amp:.0f} deg in the video: arm swing against the legs added "
                 "(as in the library walk)")


def _trim_still(ch: Dict[str, Any], sl: slice, fps: float, notes: List[str]) -> slice:
    """A one-shot clip's still lead-in / tail (the person stands before or after the move) is cut, so the beat ends
    with the motion instead of a dead hold; noted. Still = the summed joint change, smoothed
    (MOCAP_STILL_SMOOTH frames) and averaged over a MOCAP_STILL_WINDOW_SECONDS window, under
    MOCAP_STILL_SHARE of the clip's own peak and under MOCAP_STILL_NOISE_TIMES x the track's jitter (or
    MOCAP_STILL_DEGREES a frame), forearms left out: measured against the track, so pose model jitter on a
    standing person reads as still; a move hardly above the jitter is never cut. A still run counts from
    MOCAP_STILL_TRIM_MIN_SECONDS; MOCAP_STILL_KEEP_SECONDS of it stay next to the motion (anticipation /
    settle)."""
    from src import constants as C
    np = _np()
    judge = []
    for j, v in ch.items():
        if j.startswith("arm_lower") or j.endswith("_r") and j[:-1] + "l" in ch:
            continue
        v = np.asarray(v, float)[sl]
        if j.endswith("_l") and j[:-1] + "r" in ch:
            o = np.asarray(ch[j[:-1] + "r"], float)[sl]
            judge += [(v + o) / 2] + ([] if j.startswith("leg_lower") else [np.abs(v - o) / 2])
        else:
            judge.append(v)
    if not judge:
        judge = [np.asarray(v, float)[sl] for v in ch.values()]
    raw = np.asarray(judge)
    if raw.ndim != 2 or raw.shape[1] < 4:
        return sl
    arr = np.asarray([_smooth(v, C.MOCAP_STILL_SMOOTH) for v in raw])
    noise = float(np.median(np.abs(np.diff(raw - arr, axis=1)), axis=1).sum())
    speed = np.abs(np.diff(arr, axis=1)).sum(axis=0)
    win = max(1, int(round(C.MOCAP_STILL_WINDOW_SECONDS * fps)))
    if len(speed) > win:
        speed = np.convolve(np.pad(speed, (win // 2, win - 1 - win // 2), mode="edge"), np.ones(win) / win,
                            mode="valid")
    peak = float(np.percentile(speed, 95))
    floor = max(C.MOCAP_STILL_DEGREES, C.MOCAP_STILL_NOISE_TIMES * noise)
    if peak < 2 * floor:
        return sl
    moving = speed >= max(floor, C.MOCAP_STILL_SHARE * peak)
    idx = np.nonzero(moving)[0]
    if len(idx) == 0:
        return sl
    n = arr.shape[1]
    keep = int(round(C.MOCAP_STILL_KEEP_SECONDS * fps))
    spread = (win + C.MOCAP_STILL_SMOOTH) // 4
    a0, b0 = int(idx[0]) + spread, int(idx[-1]) - spread
    if a0 > b0:
        a0, b0 = int(idx[0]), int(idx[-1])
    a, b = max(0, a0 - keep), min(n - 1, b0 + 1 + keep)
    least = C.MOCAP_STILL_TRIM_MIN_SECONDS * fps
    lead = a if a >= least else 0
    tail = (n - 1 - b) if (n - 1 - b) >= least else 0
    if not lead and not tail:
        return sl
    parts = ([f"{lead / fps:.2f}s at the start"] if lead else []) + ([f"{tail / fps:.2f}s at the end"] if tail else [])
    notes.append(f"trimmed to the motion: the person stood still for {' and '.join(parts)} of the video "
                 f"(the clip is {(n - 1 - lead - tail) / fps:.2f}s); give start / end to choose the span")
    return slice(sl.start + lead, sl.start + n - tail)


def clip_from_biped(doc: Dict[str, Any], *, name: str, cycle: Any = "auto", tol: float = 0.6) -> Tuple[Dict[str, Any], List[str]]:
    np = _np()
    tr, notes = _tracks(doc)
    ch, extra = _biped_channels(tr)
    if not ch:
        raise VisualError("pose: no limb was seen well enough to make a clip (score too low); try a clearer, "
                          "side-on clip with the whole body in frame")
    fps = doc["fps"]
    start, frames, cyclic, cn = _cycle(ch, fps, cycle)
    notes += cn
    sl = slice(start, start + frames + (1 if cyclic else 0))
    if not cyclic:
        sl = _trim_still(ch, sl, fps, notes)
    channels: Dict[str, Dict[str, Any]] = {}
    for j, vals in ch.items():
        seg = np.asarray(vals)[sl]
        if np.ptp(seg) < 0.5 and abs(float(np.mean(seg))) < 0.5:
            continue
        channels[j] = {"rotate": _keys(seg, len(seg) - 1, cyclic, tol)}
    if cyclic:
        _arm_swing(ch, sl, channels, notes, cyclic, tol)
    unit = extra["unit"]
    hy = np.asarray(extra["hips_y"])[sl]
    bounce = (hy - float(np.mean(hy))) / unit
    if np.ptp(bounce) > 0.01:
        channels["root"] = {"y": _keys(bounce, len(bounce) - 1, cyclic, 0.004)}
    hx = np.asarray(extra["hips_x"])[sl]
    travel = round(float(hx[-1] - hx[0]) / unit, 3)
    seconds = (len(hx) - 1) / fps
    if cyclic and extra["ankles_x"]:
        sweep = max(float(np.ptp(np.asarray(x)[sl])) for x in extra["ankles_x"].values())
        stride = round(2.0 * sweep / unit, 3)
        if travel < 0.2:
            travel = stride
            notes.append(f"the person walks in place: travel {travel:g} per cycle taken from the feet's sweep")
        elif travel < 0.6 * stride:
            notes.append(f"the hips move {travel:g} per cycle but the feet sweep {stride:g}: travel set to "
                         f"{stride:g} so the feet stay planted")
            travel = stride
    if extra.get("spine_rest") is not None and abs(extra["spine_rest"]) > 4:
        notes.append(f"body leaned {extra['spine_rest']:+.0f} deg in the video (camera tilt or a stoop): taken as "
                     "upright, the clip keeps only the sway")
    if extra.get("neck_rest") is not None and abs(extra["neck_rest"]) > 5:
        notes.append(f"head held {extra['neck_rest']:+.0f} deg from the spine in the video (face points / camera "
                     "tilt): taken as its rest, the clip keeps only the nod")
    clip: Dict[str, Any] = {"name": name, "kind": "cycle" if cyclic else "once", "length": round(max(0.1, seconds), 3),
                            "travel": max(0.0, travel), "for": ["biped"], "channels": channels,
                            "description": f"From video {doc.get('source') or ''} ({doc.get('method') or 'pose'}); "
                                           f"{len(channels)} joints, {seconds:.2f}s".strip()}
    if not cyclic and travel > 0:
        adv = (hx - hx[0]) / max(1e-6, hx[-1] - hx[0])
        clip["advance"] = [[round(i / max(1, len(adv) - 1), 3), round(float(np.clip(a, 0, 1)), 3)]
                           for i, a in enumerate(adv)][:: max(1, len(adv) // 24)]
        clip["advance"][-1] = [1.0, 1.0]
    contacts = {f"foot_{s}": _contacts(np.asarray(y)[sl], cyclic) for s, y in extra["ankles"].items()}
    if contacts:
        clip["contacts"] = contacts
    if travel < 0:
        notes.append("the hips moved backwards over the clip; travel set to 0 (plays in place)")
    return clip, notes


# ── quadruped (best effort) ───────────────────────────────────────────────

def clip_from_silhouette(doc: Dict[str, Any], *, name: str) -> Tuple[Dict[str, Any], List[str]]:
    np = _np()
    from src.gallery.visuals import motions as MO
    rows = [f for f in doc["frames"] if isinstance(f, dict)]
    if len(rows) < 6:
        raise VisualError("pose: the subject was found in too few frames; use a steady camera and a clip where "
                          "the animal moves against a still background")
    fps = doc["fps"]
    box = np.asarray([f["box"] for f in rows], dtype=np.float64)
    cx = np.asarray([f["centre"][0] for f in rows])
    top = np.asarray([f["top"] for f in rows])
    spread = np.asarray([f["spread"] for f in rows])
    tilt = np.asarray([f.get("tilt", 0.0) for f in rows])
    body_len = float(np.median(box[:, 2] - box[:, 0])) or 1.0
    body_h = float(np.median(box[:, 3] - box[:, 1])) or 1.0
    seconds = len(rows) / fps
    speed = abs(float(cx[-1] - cx[0])) / body_len / max(1e-6, seconds)
    base = "walk" if speed < 0.9 else ("trot" if speed < 2.2 else "gallop")
    if MO.builtin(base) is None:
        base = "gallop" if speed >= 1.5 and MO.builtin("gallop") else "walk"
    lag, strength = period_of(_smooth(spread, 3), fps, 0.12, 2.0)
    notes = [f"quadruped (best effort, from the silhouette): speed {speed:.2f} body lengths/s -> built on the "
             f"library {base}; the legs follow that clip, not the video"]
    clip_raw = MO.raw_of(MO.builtin(base))
    length = float(clip_raw.get("length") or 1.0)
    if lag:
        stride = lag * (1 if base == "gallop" else 2) / fps
        length = round(max(0.2, min(4.0, stride)), 3)
        notes.append(f"stride {length:.2f}s from the leg spread (repeat strength {strength:.2f})")
    else:
        notes.append(f"no clear stride rhythm; kept the library length {length:.2f}s")
    bounce = float(np.ptp(_smooth(top, 5))) / body_h
    lean = float(np.median(tilt))
    clip = dict(clip_raw)
    clip.update(name=name, length=length, description=f"From video {doc.get('source') or ''}: {base} retimed "
                                                       f"(best effort)")
    params = dict(clip.get("params") or {})
    params["bounce"] = {"default": round(max(0.0, min(4.0, bounce * 6.0)), 2), "min": 0.0, "max": 4.0}
    params["lean"] = {"default": round(max(-30.0, min(30.0, lean)), 1), "min": -30.0, "max": 30.0}
    clip["params"] = params
    clip.pop("builtin", None)
    return clip, notes


# ── entry ─────────────────────────────────────────────────────────────────

def clip_from_pose(doc: Dict[str, Any], *, name: str, cycle: Any = "auto") -> Tuple[Dict[str, Any], List[str]]:
    """(validated clip, notes); VisualError naming the fix."""
    from src.gallery.visuals import motions as MO
    doc = check_pose(doc)
    if cycle not in (True, False, None, "auto"):
        raise VisualError(f"cycle: true, false or \"auto\", got {cycle!r}")
    try:  # A malformed file is a repairable error, not a crash
        if doc["subject"] == "quadruped":
            clip, notes = clip_from_silhouette(doc, name=name)
        else:
            clip, notes = clip_from_biped(doc, name=name, cycle=cycle)
    except VisualError:
        raise
    except (TypeError, IndexError, ValueError, KeyError) as exc:
        raise VisualError(f"pose: the frames do not have the pose_track shape ({type(exc).__name__}: {exc}); "
                          "make the file again with outis_anim.pose_track or motion_from_video video=")
    clean, errors = MO.validate_clip(clip)
    if errors:
        raise VisualError("The clip made from the video does not validate: " + "; ".join(errors[:6]))
    notes += MO.seam_notes(clean) if clean.get("kind") == "cycle" else []
    return clip, list(doc.get("_notes") or []) + notes


def pose_command(src: str, *, fps: float, subject: str, start: Optional[float], end: Optional[float]) -> str:
    """App-built sandbox command (never agent text): outis_anim.pose_track -> <src>.pose.json."""
    import shlex
    code = ("import sys, outis_anim; a = sys.argv; outis_anim.pose_track(a[1], fps=float(a[2]), subject=a[3], "
            "start=float(a[4]) or None, end=float(a[5]) or None)")
    return (f"python3 -c {shlex.quote(code)} {shlex.quote(src)} {fps:g} {shlex.quote(subject)} "
            f"{float(start or 0):g} {float(end or 0):g}")


def run_pose(path: str, *, fps: float, subject: str, start: Optional[float] = None,
             end: Optional[float] = None) -> str:
    """Run pose_track in the sandbox on a workspace video; returns the .pose.json path (beside the video)."""
    from src import constants as C
    from src.gallery.visual_import import _run_coro
    from src.sandbox.remote_shell import remote_target, run_remote, sandbox_path
    name = os.path.basename(path)
    if not remote_target():
        raise VisualError(f"video: {name} needs the pose model, which runs only in the sandbox container, and no "
                          "sandbox is set up here (outis_anim.pose_track cannot run either). Instead: use a library "
                          'motion by name (do: "walk", "run", "wave", ...; about=motion lists them), or give a pose '
                          "file made elsewhere (pose: <name>.pose.json = {fps, frames: [17 MoveNet [x, y, score] per frame]}).")
    remote = sandbox_path(path)
    if not remote:
        raise VisualError(f"video: {name} is outside the shared workspace, so the sandbox cannot read it.")
    res = _run_coro(run_remote(pose_command(remote, fps=fps, subject=subject, start=start, end=end), tool="bash",
                               timeout=C.MOCAP_TIMEOUT_SECONDS, pyenv=False))
    out = os.path.splitext(path)[0] + ".pose.json"
    if int(res.get("exit_code") or 0) != 0 or not os.path.isfile(out):
        detail = str(res.get("error") or res.get("output") or "")[-400:]
        raise VisualError(f"video: the pose model could not read {name} in the sandbox ({detail}).")
    return out


def describe() -> str:
    from src import constants as C
    return "\n".join([
        "Motion from video (a reference clip -> a motion clip in your library, playable on any rig):",
        'L1: {"action": "motion_from_video", "video": "walk.mp4", "name": "My walk"} (person, side-on, whole body '
        "in frame; the clip loops when a step repeats).",
        'L2: + "subject": "biped" | "quadruped" (animals: best effort from the silhouette, built on the library '
        'walk / trot / gallop), "start" / "end" (s), "fps" (default 24), "cycle": true | false | "auto".',
        'L3: "pose": "walk.pose.json" instead of video (re-use a tracked clip; edit it first if you like).',
        "L4: python: outis_anim.pose_track(\"walk.mp4\") writes walk.pose.json (17 MoveNet joints [x, y, score] per "
        "frame); change it or build channels yourself, then save_motion.",
        f"The pose model (MoveNet Lightning, Apache-2.0) runs in the sandbox; {C.MOCAP_MAX_FRAMES} frames max. Joints: "
        "spine, neck, arm_upper/lower, leg_upper/lower (_r = near side), root bounce, travel, foot contacts.",
    ])
