"""Pose readability, measured per frame in the rig's view.

Rules (data in ``C.POSE_READ_*``; every threshold is relative to the rig's own rest pose):
- ``limb_head``: a free limb (arm chain whose end is not a ground end) covering the face: the most of any one face
  feature (the head inside a padded box round an eye, the mouth, nose, beak; the whole head without features) the
  limb paints over, past the rest share by ``POSE_READ_FACE_SHARE``.
- ``pair``: in side view the two legs that carry a body (two ground ends), bent and both off the ground, under
  ``POSE_READ_PAIR_APART_DEG`` apart: drawn as one leg.
- ``prop_head``: what a hand holds by the rig's own drawing (a staff, a club) over the face, same share.
- ``gap``: the head coming off its drawn parent (gap growth over ``POSE_READ_HEAD_GAP`` of the height).

``measure(ch, frames, times)`` -> faults; ``fix(ch, frames, times)`` corrects frames played by the engine's own
library motions (never the call's pose / keys / own clips) and returns what it did; ``check(facts)`` (render report)
measures the delivered frames and turns what is left into ``not met`` notes naming the joint, time and value to
change. Screen-size rows (mouth opening, nod travel) come from the same check.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src import constants as C


# ── geometry ──────────────────────────────────────────────────────────────

def _polys(rig: Dict[str, Any]) -> Dict[str, List[List[Tuple[float, float]]]]:
    """{part id: filled closed outlines (part coords)} cached on the rig."""
    got = rig.get("_pose_polys")
    if got is None:
        from src.gallery.visuals import motion_matrix as MM
        got = rig["_pose_polys"] = MM._hulls(rig)
    return got


def _height(rig: Dict[str, Any]) -> float:
    got = rig.get("_pose_height")
    if got is None:
        from src.gallery.visuals import rigs as R
        _x0, y0, _x1, y1 = R.bounds(rig)
        got = rig["_pose_height"] = max(1.0, y1 - y0)
    return got


def _desc(rig: Dict[str, Any], root: str) -> List[str]:
    kids: Dict[str, List[str]] = {}
    for p in rig["parts"]:
        if p["parent"]:
            kids.setdefault(p["parent"], []).append(p["id"])
    out, todo = [], [root]
    while todo:
        q = todo.pop()
        out.append(q)
        todo += kids.get(q, [])
    return out


def groups(rig: Dict[str, Any]) -> Dict[str, Any]:
    """Part groups the rules read: head (head + its parts + neck, ears left out), free limbs per side (arm chain
    whose end does not stand on the ground), carry (what is drawn in such a limb's hand), limb pairs (arm / leg chains, side l / r: upper, lower, end)."""
    got = rig.get("_pose_groups")
    if got is not None:
        return got
    from src.gallery.visuals import cutout as CU
    std = {p["id"]: (p["std"] or p["id"]) for p in rig["parts"]}
    by_std = {s: pid for pid, s in std.items()}
    head = by_std.get("head")
    head_ids: List[str] = []
    if head:
        head_ids = [q for q in _desc(rig, head) if not std[q].startswith(C.POSE_READ_HEAD_SKIP)]
        if by_std.get("neck"):
            head_ids.append(by_std["neck"])
    ground = {e[0] for e in CU.ground_ends(rig)}
    chains: Dict[str, Dict[str, List[str]]] = {}
    for limb, names in C.POSE_READ_CHAINS.items():
        for side in ("l", "r"):
            ids = [by_std[f"{n}_{side}"] for n in names if f"{n}_{side}" in by_std]
            if len(ids) >= 2:
                chains.setdefault(limb, {})[side] = ids
    free = {f"{limb}_{side}": ids for limb, sides in chains.items() for side, ids in sides.items()
            if ids[-1] not in ground and head_ids}
    support = [limb for limb, sides in chains.items() if len(sides) == 2 and all(ids[-1] in ground for ids in sides.values())]
    support = support if len(ground) == 2 else []
    face = [q for q in head_ids if std[q].split("_")[0] in C.POSE_READ_FACE_PARTS]
    carry = {name: [q for q in _desc(rig, ids[-1]) if q != ids[-1]] for name, ids in free.items()}
    got = rig["_pose_groups"] = {"head": head_ids, "free": free, "pairs": chains, "support": support, "face": face,
                                 "carry": {name: ids for name, ids in carry.items() if ids}}
    return got


def _face_boxes(rig: Dict[str, Any], T: Dict[str, Any]) -> List[List[Tuple[float, float]]]:
    """One box per face feature (an eye, the mouth, nose, beak: its drawing and joint) in frame T, padded by
    POSE_READ_FACE_PAD of the head's height; [] = no features (the whole head stands for the face)."""
    from src.gallery.visuals import rigs as R
    g = groups(rig)
    by_id = {p["id"]: p for p in rig["parts"]}
    hy = [R.apply(T[pid], *q)[1] for pid in g["head"] for poly in _polys(rig).get(pid, ()) for q in poly] or [0.0]
    pad = C.POSE_READ_FACE_PAD * max(1.0, max(hy) - min(hy))
    out = []
    for pid in g["face"]:
        p = by_id[pid]
        pts = [R.apply(T[pid], *q) for pp, _c in R._all_points(p["drawing"]) for q in pp]
        pts.append(R.apply(T[pid], *p["joint"]))
        x0, x1 = min(q[0] for q in pts) - pad, max(q[0] for q in pts) + pad
        y0, y1 = min(q[1] for q in pts) - pad, max(q[1] for q in pts) + pad
        out.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    return out


def _face_masks(rig: Dict[str, Any], T: Dict[str, Any], ras: "_Raster") -> list:
    """Painted cells of each face feature (the head's mask inside its box); [the whole head] without features."""
    hm = ras.mask(groups(rig)["head"])
    boxes = _face_boxes(rig, T)
    if not boxes:
        return [hm]
    return [m for m in (hm & ras.poly_mask(b) for b in boxes) if m.any()] or [hm]


def _over_head(rig: Dict[str, Any], chain: Sequence[str], pose: Dict[str, Any]) -> List[str]:
    """The chain's parts drawn over the head (their z, or the frame's z, above the head's): a far arm drawn
    behind the head never covers the face."""
    by_id = {p["id"]: p for p in rig["parts"]}

    def z(pid: str) -> float:
        return float((pose.get(pid) or {}).get("z", by_id[pid].get("z", 0.0)))
    head = groups(rig)["head"]
    hz = max([z(h) for h in head if _polys(rig).get(h)] or [0.0])
    return [pid for pid in chain if z(pid) > hz]


def _covered(lm, masks) -> float:
    """The most of any one face feature a limb mask covers (share of its cells)."""
    return max([float((lm & m).sum()) / int(m.sum()) for m in masks if m.any()] + [0.0])


def view_of(rig: Dict[str, Any]) -> str:
    return str(rig.get("_view") or (rig.get("asset") or {}).get("drawn") or "side")


class _Raster:
    """Painted masks of part groups in one frame (rig space, ``POSE_READ_GRID`` cells over the rig height)."""

    def __init__(self, rig: Dict[str, Any], T: Dict[str, Any], ids: Sequence[str]):
        from src.gallery.visuals import rigs as R
        polys = _polys(rig)
        self.k = C.POSE_READ_GRID / _height(rig)
        self.world: Dict[str, List[List[Tuple[float, float]]]] = {}
        xs, ys = [], []
        for pid in ids:
            for poly in polys.get(pid, ()):
                wp = [R.apply(T[pid], *q) for q in poly]
                self.world.setdefault(pid, []).append(wp)
                xs += [p[0] for p in wp]
                ys += [p[1] for p in wp]
        self.x0, self.y0 = (min(xs), min(ys)) if xs else (0.0, 0.0)
        self.w = int((max(xs) - self.x0) * self.k) + 3 if xs else 1
        self.h = int((max(ys) - self.y0) * self.k) + 3 if ys else 1

    def mask(self, ids: Sequence[str]):
        import numpy as np
        from PIL import Image, ImageDraw
        im = Image.new("1", (self.w, self.h), 0)
        d = ImageDraw.Draw(im)
        for pid in ids:
            for wp in self.world.get(pid, ()):
                d.polygon([((x - self.x0) * self.k + 1, (y - self.y0) * self.k + 1) for x, y in wp], fill=1)
        return np.asarray(im, dtype=bool)

    def poly_mask(self, wp: Sequence[Tuple[float, float]]):
        import numpy as np
        from PIL import Image, ImageDraw
        im = Image.new("1", (self.w, self.h), 0)
        ImageDraw.Draw(im).polygon([((x - self.x0) * self.k + 1, (y - self.y0) * self.k + 1) for x, y in wp],
                                   fill=1)
        return np.asarray(im, dtype=bool)


def _bend(rig: Dict[str, Any], pose: Dict[str, Any], ids: Sequence[str]) -> float:
    """Largest turn (deg) of a chain's joints below its top, from the rest drawing."""
    return max([abs(float((pose.get(pid) or {}).get("rotate", 0.0))) for pid in ids[1:]] + [0.0])


def _wrap(d: float) -> float:
    return ((d + 180.0) % 360.0) - 180.0


def frame_faults(rig: Dict[str, Any], T: Dict[str, Any], pose: Dict[str, Any], rest: Optional[Dict[str, float]]
                 = None, loose: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """Faults of one posed frame: [{"rule", "parts", "value"}]. ``rest``: the rest shares (``rest_shares``);
    ``loose``: limb ends not planted in this frame (a pair is read only while both its ends are loose)."""
    g = groups(rig)
    rest = rest if rest is not None else rest_shares(rig)
    out: List[Dict[str, Any]] = []
    side = view_of(rig) == "side"
    ids = list(dict.fromkeys(g["head"] + [i for c in [*g["free"].values(), *g["carry"].values()] for i in c]))
    if ids and g["head"] and g["free"]:
        ras = _Raster(rig, T, ids)
        fms = _face_masks(rig, T, ras)
        for name, chain in g["free"].items():
            lm = ras.mask(_over_head(rig, chain, pose))
            if not lm.any():
                continue
            share = _covered(lm, fms)
            if share > max(C.POSE_READ_FACE_SHARE, rest.get(name, 0.0) + C.POSE_READ_FACE_SHARE):
                out.append({"rule": "limb_head", "parts": chain, "limb": name, "value": round(share, 3)})
        for name, own in g["carry"].items():
            share = _covered(ras.mask(_over_head(rig, own, pose)), fms)
            if share > rest.get(f"{name}:carry", 0.0) + C.POSE_READ_FACE_SHARE:
                out.append({"rule": "prop_head", "parts": own, "limb": name, "value": round(share, 3)})
    if side and loose:
        for limb, sides in g["pairs"].items():
            if len(sides) < 2 or not g["support"] or limb not in g["support"]:
                continue
            a, b = sides["l"], sides["r"]
            if a[-1] not in loose or b[-1] not in loose:
                continue
            if min(_bend(rig, pose, a), _bend(rig, pose, b)) < C.POSE_READ_PAIR_BENT_DEG:
                continue
            apart = max(abs(_wrap(T[p][1] - T[q][1])) for p, q in zip(a[:2], b[:2]))
            if apart < C.POSE_READ_PAIR_APART_DEG:
                out.append({"rule": "pair", "parts": a + b, "limb": limb, "value": round(apart, 1)})
    return out


def _rest_T(rig: Dict[str, Any]) -> Dict[str, Any]:
    from src.gallery.visuals import rigs as R
    return R.pose_transforms(rig, {})


def rest_shares(rig: Dict[str, Any]) -> Dict[str, float]:
    """Limb-over-head shares (and pair IoUs) of the rest pose: a rig drawn with its arm by its chin is not a fault."""
    got = rig.get("_pose_rest")
    if got is not None:
        return got
    from src.gallery.visuals import rigs as R
    T0 = R.pose_transforms(rig, {})
    g = groups(rig)
    got: Dict[str, float] = {}
    ids = list(dict.fromkeys(g["head"] + [i for c in [*g["free"].values(), *g["carry"].values()] for i in c]))
    if ids:
        ras = _Raster(rig, T0, ids)
        fms = _face_masks(rig, T0, ras) if g["head"] else []
        for name, chain in g["free"].items():
            got[name] = _covered(ras.mask(_over_head(rig, chain, {})), fms)
        for name, own in g["carry"].items():
            got[f"{name}:carry"] = _covered(ras.mask(_over_head(rig, own, {})), fms)
    rig["_pose_rest"] = got
    return got


def head_off(rig: Dict[str, Any], T: Dict[str, Any]) -> Optional[float]:
    """Painted gap (share of the height) between the head group and the rest of the body, None when they touch
    (within ``POSE_READ_HEAD_GAP``) or the rig has no head. Measured on painted masks: a head turning on its
    joint stays on, a head lifted off shows the gap."""
    import numpy as np
    g = groups(rig)
    if not g["head"]:
        return None
    body = [p["id"] for p in rig["parts"] if p["id"] not in g["head"] and _polys(rig).get(p["id"])]
    if not body:
        return None
    ras = _Raster(rig, T, g["head"] + body)
    hm, bm = ras.mask(g["head"]), ras.mask(body)
    if not hm.any() or (hm & bm).any():
        return None
    reach = max(1, math.ceil(C.POSE_READ_HEAD_GAP * C.POSE_READ_GRID))
    ys, xs = np.nonzero(hm)
    by, bx = np.nonzero(bm)
    if not len(by):
        return None
    edge = hm & ~(np.roll(hm, 1, 0) & np.roll(hm, -1, 0) & np.roll(hm, 1, 1) & np.roll(hm, -1, 1))
    ey, ex = np.nonzero(edge)
    step = max(1, len(ey) // 200)
    ey, ex = ey[::step], ex[::step]
    bstep = max(1, len(by) // 4000)
    by, bx = by[::bstep], bx[::bstep]
    d = np.sqrt(((ey[:, None] - by[None, :]) ** 2 + (ex[:, None] - bx[None, :]) ** 2).min())
    return None if d <= reach else float(d) / C.POSE_READ_GRID


# ── per character ─────────────────────────────────────────────────────────

def _sample_idx(times: Sequence[float]) -> List[int]:
    n = len(times)
    step = max(1, math.ceil(n / C.POSE_READ_SAMPLES))
    return list(range(0, n, step)) + ([n - 1] if (n - 1) % step else [])


def seg_at(ch, t: float):
    """(main beat at t, additive beats live at t)."""
    main = [s for s in ch.segs if not s.additive and s.t0 <= t + 1e-9]
    cur = max(main, key=lambda s: s.t0) if main else None
    add = [s for s in ch.segs if s.additive and s.t0 <= t <= s.t1 + 1e-9]
    return cur, add


def own_at(ch, t: float) -> Optional[Any]:
    """The call's own beat (pose / keys / its own clip) playing at t, else None (engine library motion)."""
    cur, add = seg_at(ch, t)
    for s in ([cur] if cur is not None else []) + add:
        if getattr(s, "own", False):
            return s
    return None


def loose_ends(ch, t: float) -> List[str]:
    """Ground ends (feet) not planted at t: the playing beat's clip has contacts and t is outside that end's spans.
    A clip without contacts stands (feet down)."""
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    rig = ch.rig
    ends = rig.get("_pose_ends")
    if ends is None:
        ends = rig["_pose_ends"] = [e[0] for e in CU.ground_ends(rig)]
    cur, _add = seg_at(ch, t)
    if cur is None or not ends:
        return []
    contacts = (cur.clip or {}).get("contacts") or {}
    if not contacts:
        return []
    ph = cur.phase(t)
    if cur.clip.get("kind") == "cycle":
        ph %= 1.0
    idx = R.joint_index(rig)
    down = set()
    for joint, spans in contacts.items():
        if any(a - 1e-6 <= ph <= b + 1e-6 for a, b in spans):
            down.update(R.resolve_joint(idx, joint, getattr(ch, "mapping", None) or None))
    return [e for e in ends if e not in down]


def measure(ch, frames: List[Dict[str, Any]], times: Sequence[float], idx: Optional[List[int]] = None
            ) -> List[Dict[str, Any]]:
    """Faults over the character's frames, merged into runs: [{"rule", "limb", "parts", "t0", "t1", "worst_t",
    "value", "own", "where", "i"}] (``i`` = frame index of the worst sample)."""
    rig = ch.rig
    if rig.get("kind") in ("plant", "object") or not frames:
        return []
    g = groups(rig)
    if not g["head"] and not g["pairs"]:
        return []
    rest = rest_shares(rig)
    hg = groups(rig)["head"] and head_off(rig, _rest_T(rig)) is None
    runs: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    idx = idx if idx is not None else _sample_idx(times)
    gap_step = max(1, len(idx) // C.POSE_READ_GAP_SAMPLES)
    for n, i in enumerate(idx):
        fr = frames[i]
        t = float(times[i])
        found = frame_faults(rig, fr["T"], fr["pose"], rest, loose_ends(ch, t))
        if hg and n % gap_step == 0:
            off = head_off(rig, fr["T"])
            if off is not None:
                found.append({"rule": "gap", "parts": groups(rig)["head"], "limb": "head", "value": round(off, 3)})
        own = own_at(ch, t)
        cur, _add = seg_at(ch, t)
        placed = set(getattr(cur, "placed", ()) or ()) | set(getattr(cur, "aim_own", ()) or ())
        if placed:
            found = [f for f in found if f["rule"] != "limb_head" or not placed & set(f.get("parts") or ())]
        for f in found:
            key = (f["rule"], f["limb"])
            lst = runs.setdefault(key, [])
            last = lst[-1] if lst else None
            if last is not None and last["_n"] == n - 1 and bool(last["own"]) == bool(own):
                last.update(t1=t, _n=n)
                if f["value"] > last["value"]:
                    last.update(value=f["value"], worst_t=t, i=i)
            else:
                aim = getattr(own, "aim_beat", None) if own is not None else None
                lst.append({**f, "t0": t, "t1": t, "worst_t": t, "i": i, "_n": n, "own": own is not None,
                            "where": getattr(own, "where", "") if own is not None else "",
                            "aim": aim.kind if aim is not None else ""})
    out = []
    for lst in runs.values():
        for r in lst:
            r.pop("_n", None)
            out.append(r)
    out.sort(key=lambda r: (r["t0"], r["rule"]))
    return out


# ── fixing the engine's own motions ───────────────────────────────────────

def _try(rig, fr, pid: str, delta: float, rest, loose=(), limits: bool = False) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    from src.gallery.visuals import rigs as R
    pose = {q: dict(p) for q, p in fr["pose"].items()}
    pose.setdefault(pid, {})["rotate"] = float(pose.get(pid, {}).get("rotate", 0.0)) + delta
    if limits:
        R.limit_pose(rig, pose)
    T = R.pose_transforms(rig, {**pose, "__root__": fr["root"]})
    return frame_faults(rig, T, pose, rest, loose), T


def _low(rig: Dict[str, Any], T: Dict[str, Any], ids: Sequence[str]) -> float:
    """y of the lowest point of these parts (rig px, y down)."""
    from src.gallery.visuals import rigs as R
    polys = _polys(rig)
    return max([R.apply(T[pid], *q)[1] for pid in ids for poly in polys.get(pid, ()) for q in poly] + [-math.inf])


def _digs(rig: Dict[str, Any], fr: Dict[str, Any], pid: str, turn: float, ids: Sequence[str]) -> bool:
    """``turn`` at ``pid`` puts one of the parts ``ids`` into the ground, or deeper than it was."""
    from src.gallery.visuals import rigs as R
    pose = {**fr["pose"], pid: {**(fr["pose"].get(pid) or {})}}
    pose[pid]["rotate"] = float(pose[pid].get("rotate", 0.0)) + turn
    T = R.pose_transforms(rig, {**pose, "__root__": fr["root"]})
    floor = _floor(rig)
    return any(_low(rig, T, [q]) > max(floor, _low(rig, fr["T"], [q])) + 1e-6 for q in ids)


def _floor(rig: Dict[str, Any]) -> float:
    from src.gallery.visuals import rigs as R
    return _low(rig, _rest_T(rig), list(R.ground_parts(rig)[0]) or [p["id"] for p in rig["parts"]])


def clearing_turn(rig: Dict[str, Any], fr: Dict[str, Any], fault: Dict[str, Any], loose: Sequence[str] = (),
                  prefer: int = 0) -> Optional[Tuple[str, float]]:
    """(joint, turn in degrees) that clears ``fault`` in frame ``fr`` with the least change: the limb's top joint
    (what a hand holds: turned in the hand; a pair: the near chain's top) in ``POSE_READ_STEP_DEG`` steps up to ``POSE_READ_MAX_TURN_DEG`` (pairs
    ``POSE_READ_PAIR_SPREAD_MAX_DEG``); ``prefer`` +1 / -1 = only that way (one way over a whole run: no flip
    through the fault between two frames). None when no turn in range clears it."""
    rest = rest_shares(rig)
    if fault["rule"] in ("limb_head", "prop_head"):
        pid = fault["parts"][0]
    elif fault["rule"] == "pair":
        pid = fault["parts"][len(fault["parts"]) // 2]
    else:
        return None
    step, most = C.POSE_READ_STEP_DEG, C.POSE_READ_MAX_TURN_DEG
    if fault["rule"] == "pair":
        most = C.POSE_READ_PAIR_SPREAD_MAX_DEG
    elif fault["rule"] == "prop_head":
        most = 180.0
    k = step
    while k <= most + 1e-9:
        for d in ((k,) if prefer > 0 else (-k,) if prefer < 0 else (k, -k)):
            held = fault["rule"] == "prop_head"
            if held and _digs(rig, fr, pid, d, fault["parts"]):
                continue  # never turned into the ground
            left, _T = _try(rig, fr, pid, d, rest, loose, held)
            if not any(f["rule"] == fault["rule"] and f["limb"] == fault["limb"] for f in left):
                return pid, d
        k += step
    return None


def fix(ch, frames: List[Dict[str, Any]], times: Sequence[float]) -> List[Dict[str, Any]]:
    """``fix_pass`` until nothing is left or POSE_READ_FIX_PASSES (a turn that cleared one frame can leave the
    frames round it, a limit can stop it short); rows of one joint and window merged."""
    found: Optional[List[Dict[str, Any]]] = measure(ch, frames, times)
    done: List[Dict[str, Any]] = []
    if any(f["own"] and f["rule"] == "limb_head" for f in found):
        done = tuck(ch, frames, times)
        found = None if done else found
    for _ in range(C.POSE_READ_FIX_PASSES):
        got = fix_pass(ch, frames, times, found)
        found = None
        if not got:
            break
        for g in got:
            same = next((d for d in done if d["joint"] == g["joint"] and d["rule"] == g["rule"]
                         and g["t0"] <= d["t1"] + 1e-6 and d["t0"] <= g["t1"] + 1e-6), None)
            if same is None:
                done.append(g)
            else:
                same["t0"], same["t1"] = min(same["t0"], g["t0"]), max(same["t1"], g["t1"])
                same["turn"] += g["turn"]
    return done


def _callers(ch, t: float, fault: Dict[str, Any]) -> bool:
    """The call's own beat poses the faulty part at t. What the rig itself holds is the call's only where its beat
    keys that very part."""
    own = own_at(ch, t)
    if own is None or fault["rule"] != "prop_head":
        return own is not None
    bound = getattr(own, "bound", None)
    return bound is not None and any(set(fault["parts"]) & set(b[0]) for b in bound.bindings)


def fix_pass(ch, frames: List[Dict[str, Any]], times: Sequence[float],
             found: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Correct faults in frames the engine's own motions play (never the call's own beats). Runs of one fault
    closer than two eases merge into one window; every sampled frame of it gets the least turn that clears it, one
    way for the whole window, held between samples and eased in / out over ``POSE_READ_EASE_SECONDS``; one pass
    (``found``: ``measure`` of these very frames, where known).
    Returns [{"rule", "limb", "joint", "turn" (largest), "t0", "t1"}]."""
    from src.gallery.visuals import rigs as R
    faults = [f for f in (measure(ch, frames, times) if found is None else found) if f["rule"] == "prop_head" or (
        not f["own"] and f["rule"] in ("limb_head", "pair"))]
    if not faults:
        return []
    rig = ch.rig
    ease = C.POSE_READ_EASE_SECONDS
    idx = _sample_idx(times)
    hold = (times[idx[1]] - times[idx[0]]) if len(idx) > 1 else 0.0
    wins: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for f in faults:
        lst = wins.setdefault((f["rule"], f["limb"]), [])
        if lst and f["t0"] - lst[-1]["t1"] <= 2 * ease + 1e-9:
            lst[-1]["t1"] = f["t1"]
        else:
            lst.append(dict(f))
    adds: Dict[str, List[float]] = {}
    done = []
    from src.gallery.visuals import cutout as CU
    ends = {j: e for e, lo, up, _o, _p in CU.ground_ends(rig) for j in (lo, up) if j}
    for key, lst in wins.items():
        signs = ch.__dict__.setdefault("_pose_signs", {})
        sign = signs.get(key, 0)
        for w in lst:
            joint, needs, stuck = None, [], None
            for i in idx:
                t = times[i]
                if t < w["t0"] - 1e-9 or t > w["t1"] + 1e-9 or _callers(ch, t, w):
                    continue
                if not any(f["rule"] == w["rule"] and f["limb"] == w["limb"]
                           for f in frame_faults(rig, frames[i]["T"], frames[i]["pose"], None,
                                                 loose_ends(ch, t))):
                    continue
                c = clearing_turn(rig, frames[i], w, loose_ends(ch, t), sign)
                if c is None:
                    stuck = i
                    continue
                joint, sign = joint or c[0], sign or (1 if c[1] > 0 else -1)
                needs.append((t, c[1]))
            own = [0.0] * len(times)
            end = ends.get(joint) if w["rule"] != "prop_head" else None  # what a hand holds stands on nothing
            for j, t in enumerate(times):
                if _callers(ch, t, w):
                    continue  # never the call's own frames
                if end is not None and end not in loose_ends(ch, t):
                    continue  # never a leg while its foot is planted (it would slide)
                for tn, need in needs:
                    gap = abs(t - tn) - hold - 2 * ease
                    k = 1.0 if gap <= 0 else _smooth(1.0 - gap / ease) if gap < ease else 0.0
                    if abs(need * k) > abs(own[j]):
                        own[j] = need * k
                if stuck is None and own[j] and w["rule"] == "prop_head" and _digs(rig, frames[j], joint, own[j], w["parts"]):
                    stuck = max(range(len(times)), key=lambda n: -abs(times[n] - needs[0][0]))
            if stuck is not None and w["rule"] == "prop_head":  # no turn in the hand clears it all: behind the head
                span = _under_head(ch, frames, w["parts"], stuck)
                if span is not None:
                    done.append({"rule": w["rule"], "limb": w["limb"], "joint": "", "turn": 0.0,
                                 "t0": float(times[span[0]]), "t1": float(times[span[1]])})
                    continue
            if joint is None:
                continue
            signs[key] = sign
            row = adds.setdefault(joint, [0.0] * len(times))
            for j, best in enumerate(own):
                if abs(best) > abs(row[j]):
                    row[j] = best
            done.append({"rule": w["rule"], "limb": w["limb"], "joint": joint,
                         "turn": max((n for _t, n in needs), key=abs), "t0": w["t0"], "t1": w["t1"]})
    for i, fr in enumerate(frames):
        moved = False
        for pid, row in adds.items():
            if row[i]:
                p = fr["pose"].setdefault(pid, {})
                p["rotate"] = float(p.get("rotate", 0.0)) + row[i]
                moved = True
        if moved:
            R.limit_pose(rig, fr["pose"])
            fr["T"] = R.pose_transforms(rig, {**fr["pose"], "__root__": fr["root"]})
    return done


def tuck(ch, frames: List[Dict[str, Any]], times: Sequence[float]) -> List[Dict[str, Any]]:
    """An arm that crosses its own face to reach (a big head bent over a short arm) is drawn behind the head for that
    reach, from the last frame clear of the head to the next one: the target and the arm's way stay."""
    rig = ch.rig
    spans: List[List[int]] = []  # sampled frames of the reaches, one list per reach
    was = None
    for i in _sample_idx(times):
        own = own_at(ch, float(times[i]))
        own = own if getattr(own, "aim_beat", None) is not None else None
        if own is not None:
            if own is not was:
                spans.append([])
            spans[-1].append(i)
        was = own
    faults = [f for idx in spans for f in measure(ch, frames, times, idx)
              if f["rule"] == "limb_head" and f.get("aim")]
    if not faults:
        return []
    g = groups(rig)
    done: List[Dict[str, Any]] = []
    for f in faults:
        span = _under_head(ch, frames, g["free"][f["limb"]] + g["carry"].get(f["limb"], []), f["i"])
        if span is not None:
            done.append({"rule": "limb_head", "limb": f["limb"], "joint": "", "turn": 0.0, "t0": float(times[span[0]]),
                         "t1": float(times[span[1]])})
    return done


def _under_head(ch, frames: List[Dict[str, Any]], ids: Sequence[str], i: int) -> Optional[Tuple[int, int]]:
    """Draw parts ``ids`` behind the head (over the trunk) round frame i, from the last frame they are clear of the
    head to the next one: (first, last) frame; None where the rig has no room there or they are there already."""
    rig = ch.rig
    by_id = {p["id"]: p for p in rig["parts"]}
    head = next((p for p in rig["parts"] if p["std"] == "head"), None)
    if head is None:
        return None
    under = float(head["z"])
    trunk = max([float(p["z"]) for p in rig["parts"] if p["std"] in ("hips", "spine", "chest", "neck")] or [under])
    order = sorted(ids, key=lambda q: float(by_id[q]["z"]))
    z = {q: under - (under - trunk) * 0.5 * (1 - n / (len(order) + 1)) for n, q in enumerate(order)}
    if trunk >= under or (frames[i]["pose"].get(ids[0]) or {}).get("z") == z[ids[0]]:
        return None
    skull = [q for q in groups(rig)["head"] if by_id[q]["std"] != "neck"]

    def over(n: int) -> bool:
        ras = _Raster(rig, frames[n]["T"], skull + list(ids))
        return bool((ras.mask(skull) & ras.mask(ids)).any())
    a = b = i
    while a > 0 and over(a - 1):
        a -= 1
    while b < len(frames) - 1 and over(b + 1):
        b += 1
    for fr in frames[a:b + 1]:
        for q in ids:
            fr["pose"].setdefault(q, {})["z"] = z[q]
    return a, b


def fix_held(chars: Dict[str, Any], frames: Dict[str, List[Dict[str, Any]]], times: Sequence[float]) -> None:
    """A tool at work before its holder's own face (a short arm, a big head): the head leans back from it for those
    beats, the least that clears it; where no lean clears it (a thing big for its holder) the thing is drawn
    behind its holder from the grip on, unless the call orders it. Never where something rides on the head."""
    from src.gallery.visuals import rigs as R
    for tid, tool in chars.items():
        for hid in dict.fromkeys(e["to"] for e in getattr(tool, "attach_events", None) or () if not e.get("flight")):
            ch = chars.get(hid)
            if ch is None or not frames.get(hid) or not frames.get(tid) or ch.rig.get("kind") in C.VERB_THING_KINDS:
                continue
            g = groups(ch.rig)
            turn = [p["id"] for n in ("neck", "head") for p in ch.rig["parts"] if p["std"] == n]
            if not g["face"] or not turn or any(e.get("part") in g["head"] for c in chars.values()
                                                for e in getattr(c, "attach_events", None) or () if e["to"] == hid):
                continue
            needs, stuck, shows = [], [], 1.0
            for i in _sample_idx(times):
                t = float(times[i])
                cur, _add = seg_at(ch, t)
                if getattr(cur, "aim_beat", None) is None or getattr(cur.aim_beat, "own", None) \
                        or _had(tool, t) != hid:
                    continue
                need = _head_back(ch, frames[hid][i], tool, frames[tid][i], turn)
                if need[1] > C.POSE_READ_FACE_SHARE:
                    stuck.append(t)
                    shows = min(shows, _shows_behind(ch, frames[hid][i], tool, frames[tid][i]))
                if need[0]:
                    needs.append((t, need[0]))
            for t0 in _behind(tool, hid, stuck) if shows >= C.POSE_READ_BEHIND_SHOWS else ():
                needs = [(t, n) for t, n in needs if _grip_t0(tool, t) != t0]
            if not needs:
                continue
            ease = C.POSE_READ_BACK_EASE_SECONDS
            for i, t in enumerate(times):
                own = own_at(ch, t)
                if own is not None and getattr(own, "aim_beat", None) is None:
                    continue
                k = max((n * _smooth(1.0 - max(0.0, abs(t - tn) - ease / 2) / ease) for tn, n in needs), default=0.0)
                if k <= 0:
                    continue
                fr = frames[hid][i]
                for pid in turn:
                    p = fr["pose"].setdefault(pid, {})
                    p["rotate"] = float(p.get("rotate", 0.0)) - k / len(turn)
                R.limit_pose(ch.rig, fr["pose"])
                fr["T"] = R.pose_transforms(ch.rig, {**fr["pose"], "__root__": fr["root"]})


def _grip_t0(tool, t: float) -> Optional[float]:
    """When whoever has ``tool`` at t (or had it last) took it."""
    return max((e["t0"] for e in tool.attach_events if e["t0"] <= t), default=None)


def _behind(tool, hid: str, stuck: Sequence[float]) -> List[float]:
    """Restack ``tool`` behind its holder for the grips it covers the face in (``stuck``): their start times."""
    if not stuck or getattr(tool, "place_given", False) or getattr(tool, "z", None) is not None \
            or getattr(tool, "z_keys", None) or getattr(tool, "restack", None):
        return []
    grips = sorted({t0 for t0 in (_grip_t0(tool, t) for t in stuck) if t0 is not None})
    tool.restack = [(t0, {"below": hid}, getattr(tool, "where", tool.id)) for t0 in grips]
    return grips


def _shows_behind(ch, fr: Dict[str, Any], tool, tool_fr: Dict[str, Any]) -> float:
    """Share of ``tool`` in sight with its holder drawn over it."""
    mine = _stage_polys(ch, fr, [p["id"] for p in ch.rig["parts"]])
    polys = _stage_polys(tool, tool_fr, [p["id"] for p in tool.rig["parts"]])
    xs, ys = [q[0] for p in polys for q in p], [q[1] for p in polys for q in p]
    k = C.POSE_READ_CROSS_CELLS / max(1.0, max(ys) - min(ys), max(xs) - min(xs))
    box = (min(xs) - 1, min(ys) - 1, int((max(xs) - min(xs) + 2) * k) + 1, int((max(ys) - min(ys) + 2) * k) + 1)
    return 1.0 - _covered(_mask_of(mine, box, k), [_mask_of(polys, box, k)])


def _head_back(ch, fr: Dict[str, Any], tool, tool_fr: Dict[str, Any], turn: Sequence[str]) -> Tuple[float, float]:
    """(degrees the head leans back so ``tool`` leaves the face, the share it covers then); 0: no lean helps."""
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    g = groups(ch.rig)
    polys = _stage_polys(tool, tool_fr, [p["id"] for p in tool.rig["parts"]])
    if not polys:
        return 0.0, 0.0

    def cover(deg: float) -> float:
        T = fr["T"]
        if deg:
            pose = {q: dict(p) for q, p in fr["pose"].items()}
            for pid in turn:
                pose.setdefault(pid, {})["rotate"] = float(pose.get(pid, {}).get("rotate", 0.0)) - deg / len(turn)
            R.limit_pose(ch.rig, pose)
            T = R.pose_transforms(ch.rig, {**pose, "__root__": fr["root"]})
        posed = {**fr, "T": T}
        head = _stage_polys(ch, posed, g["head"])
        xs, ys = [q[0] for poly in head for q in poly], [q[1] for poly in head for q in poly]
        if not xs or not any(min(q[0] for q in p) <= max(xs) and max(q[0] for q in p) >= min(xs)
                             and min(q[1] for q in p) <= max(ys) and max(q[1] for q in p) >= min(ys) for p in polys):
            return 0.0
        k = C.POSE_READ_CROSS_CELLS / max(1.0, max(ys) - min(ys))
        box = (min(xs) - 1, min(ys) - 1, int((max(xs) - min(xs) + 2) * k) + 1, int((max(ys) - min(ys) + 2) * k) + 1)
        hm, tm = _mask_of(head, box, k), _mask_of(polys, box, k)
        return _covered(tm, [hm & _mask_of([[CU._stage_pt(ch, posed, *q) for q in b]], box, k)
                             for b in _face_boxes(ch.rig, T)])
    at = cover(0.0)
    if at <= C.POSE_READ_FACE_SHARE:
        return 0.0, at
    best = (at, 0.0)
    deg = C.POSE_READ_STEP_DEG
    while deg <= C.POSE_READ_BACK_MAX_DEG:
        got = cover(deg)
        if got <= C.POSE_READ_FACE_SHARE * 0.8:  # the ease between two samples stays clear too
            return deg, got
        best = min(best, (got, deg))
        deg += C.POSE_READ_STEP_DEG
    return (best[1], best[0]) if best[0] <= at / 2 else (0.0, at)


def _smooth(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


# ── words ─────────────────────────────────────────────────────────────────

_WHAT = {"limb_head": "{limb} covers the face ({value:.0%} of an eye / the mouth)",
         "prop_head": "what the {limb} holds covers the face ({value:.0%} of an eye / the mouth)",
         "pair": "both {limb}s draw as one shape (only {value:.0f} deg apart, bent and off the ground)",
         "gap": "head comes off the body ({value:.1%} of the height)"}


def _limb_word(name: str) -> str:
    base, _, side = name.rpartition("_")
    return f"{'near' if side == 'r' else 'far'} {base}" if side in ("l", "r") else name


def fault_text(ch, f: Dict[str, Any], frames: Optional[List[Dict[str, Any]]] = None) -> str:
    what = _WHAT[f["rule"]].format(limb=_limb_word(f["limb"]) if f["rule"] != "pair" else f["limb"],
                                   value=f["value"])
    span = f"{f['t0']:.2f}s" if f["t1"] - f["t0"] < 1e-6 else f"{f['t0']:.2f}-{f['t1']:.2f}s"
    text = f"{ch.id}: {what} at {span}"
    if f["own"]:
        text += f" ({f['where'] or 'your pose'})"
    if f.get("aim") and f["rule"] == "limb_head":
        from src.gallery.visuals import aim as AIM
        far = f["limb"].endswith("_r") and AIM.arms(ch.rig, "far")
        text += (f"; the arm crosses the face to {f['aim']} at that target: {f['aim']} at a point lower or further "
                 "ahead of it" + (', or with hand "far" (drawn behind the head)' if far else ""))
    elif frames is not None and f["rule"] in ("limb_head", "prop_head", "pair"):
        fr = frames[f["i"]]
        c = clearing_turn(ch.rig, fr, f, loose_ends(ch, fr.get("t", f["worst_t"])))
        if c is not None:
            now = float((fr["pose"].get(c[0]) or {}).get("rotate", 0.0))
            text += (f"; set {c[0]} rotate about {now + c[1]:.0f} (now {now:.0f}) at {f['worst_t']:.2f}s"
                     + (" in your keys" if f["own"] else ""))
        else:
            text += f"; pose {f['parts'][0]} clear of it at {f['worst_t']:.2f}s"
    elif f["rule"] == "gap":
        text += "; an engine fault: report it"
    return text


# ── after the render (render report) ──────────────────────────────────────

NOT_MET = "not_met"  # report note class: the plan cannot tick a point on this render while it stands
FIXED = "fix"


def check(facts) -> List[Dict[str, Any]]:
    """Render report check: pose faults left in the delivered frames (any beat: the call's own are never
    rewritten, so it is told what to change; the engine's own after its fix pass) as ``not met`` notes, and the
    engine's own corrections as info."""
    poses = facts.cut.get("poses") or {}
    times = facts.cut.get("times") or []
    out: List[Dict[str, Any]] = []
    for cid, ch in facts.chars.items():
        frames = poses.get(cid)
        if not frames or len(frames) != len(times):
            continue
        for fx in getattr(ch, "pose_fixes", None) or []:
            span = f"{fx['t0']:.2f}s" if fx["t1"] - fx["t0"] < 1e-6 else f"{fx['t0']:.2f}-{fx['t1']:.2f}s"
            out.append({"kind": "pose", "class": FIXED, "t": [fx["t0"], fx["t1"]],
                        "text": f"{cid}: engine motion re-posed for readability ({_WHAT[fx['rule']].split(' (')[0].format(limb=_limb_word(fx['limb']) if fx['rule'] != 'pair' else fx['limb'])}): "
                                + (f"{fx['joint']} turned {fx['turn']:+.0f} deg" if fx["joint"] else
                                   "drawn behind the head") + f" at {span}"})
        for sg in ch.segs:
            if getattr(sg, "hand_note", "") == "far":
                out.append({"kind": "pose", "class": FIXED, "t": [sg.t0, sg.t1],
                            "text": f"{cid}: {sg.aim_beat.kind} ({getattr(sg, 'where', '')}) uses the far hand: the "
                                    "near arm crossed the face there (hand \"near\" keeps the near one)"})
        try:
            faults = measure(ch, frames, times)
        except Exception:  # noqa: BLE001  # one character's measure never hides the rest
            import logging
            logging.getLogger(__name__).warning("pose_read check failed for %s", cid, exc_info=True)
            continue
        for f in faults:
            b = facts.box(cid, f["worst_t"])
            if b is not None and facts.on_share(b) <= 0:
                continue
            who = "your pose" if f["own"] else "the engine's motion (a fault: tell the user)"
            out.append({"kind": "pose", "class": NOT_MET, "t": [f["t0"], f["t1"]],
                        "text": f"pose not readable, {who}: {fault_text(ch, f, frames)}"})
    return out


def _screen_k(facts, cid: str, t: float) -> float:
    from src.gallery.visuals import scene as SC
    got = facts.mats.get(cid) or {}
    if not got:
        return 1.0
    return SC._size_of(got[min(got, key=lambda k: abs(k - t))])


def check_gestures(facts) -> List[Dict[str, Any]]:
    """Gestures the call asked that do not read at their size / pace on screen: a one-shot gesture's time per swing
    under CUTOUT_GESTURE_MIN_SECONDS (cut by the clip's end or a short length), a line's open mouth under
    FACE_MOUTH_OPEN_MIN_PX on screen: not met, with what to change."""
    from src.gallery.visuals import cutout as CU
    out: List[Dict[str, Any]] = []
    end = float((facts.rep or {}).get("last_frame") or 0.0)
    for cid, ch in facts.chars.items():
        for s in ch.segs:
            if s.additive or not getattr(s, "where", "") or (s.clip or {}).get("kind") != "once" or s.moves:
                continue
            dips = CU._dips(s.clip)
            if not dips:
                continue
            play = getattr(s, "play", None) or (s.t1 - s.t0)
            shown = max(0.0, min(s.t1, end + 1e-6) - s.t0)
            per = min(play, shown) / dips if shown < play else play / dips
            if per < C.CUTOUT_GESTURE_MIN_SECONDS - 1e-3:
                need = dips * C.CUTOUT_GESTURE_MIN_SECONDS
                why = (f"the clip ends at {end:.2f}s (start it by {max(0.0, end - need):.2f}s or give a longer "
                       "length / fit)" if shown < play - 1e-6 else f"give it length {need:.2f}")
                out.append({"kind": "gesture", "class": NOT_MET, "t": [s.t0, min(s.t1, end)],
                            "text": f"{cid}'s {s.clip.get('name')} ({s.where}) gets {per:.2f}s a swing at "
                                    f"{s.t0:.2f}s (needs {C.CUTOUT_GESTURE_MIN_SECONDS:g}s to read): {why}"})
        for s in ch.segs:
            aim = getattr(s, "aim_beat", None)
            miss = getattr(s, "aim_miss", 0.0)
            if aim is None or aim.kind == "point" or miss <= C.CUTOUT_AIM_MISS_PX * max(1.0, ch.k):
                continue
            from src.gallery.visuals import aim as AIM
            what = aim.ev["to"] + (f"'s {aim.ev['part']}" if aim.ev.get("part") else "") if aim.ev else \
                f"[{aim.xy[0]:.0f}, {aim.xy[1]:.0f}]"
            limb = (aim.use or "hand") if AIM.arms(ch.rig, aim.hand, aim.use) else ("beak" if ch.rig.get("kind") == "bird" else "muzzle")
            low = getattr(s, "aim_below", 0.0) > C.CUTOUT_AIM_LOW_SHARE * miss  # short downwards: nearer won't help
            came = [c for c in ch.segs if not c.additive and c.t1 <= s.t0 + 1e-6]
            placed = bool(came) and getattr(max(came, key=lambda c: c.t1), "reach_touch", False)
            if low or placed:
                fix = (f"it cannot lower its {limb} further (feet planted, no kneel)" if low else
                       "it stands touching already")
                fix += ": aim at a higher / nearer point, raise the target, or give the reacher a smaller scale"
            else:
                fix = ("stand it nearer (gap \"reach\" or a smaller one on the walk before) or aim at a nearer "
                       "point")
            out.append({"kind": "reach", "class": NOT_MET, "t": [s.t0, s.t1],
                        "text": f"{cid}'s {limb} stops {miss:.0f}px short of {what} ({s.where or 'its ' + aim.kind}; "
                                f"bend and crouch at their limits): {fix}"})
        track = getattr(ch, "face_track", None)
        if track is None or not track.visemes:
            continue
        mouths = [p for p in track.parts.get("mouth") or []]
        if not mouths:
            continue
        opens = [t for t, vname in track.visemes if vname not in ("rest",)]
        if not opens:
            continue
        t = opens[len(opens) // 2]
        best = 0.0
        for p in mouths:
            for name in C.FACE_OPEN_MOUTHS:
                drawing = (p.get("swaps") or {}).get(name)
                if not drawing:
                    continue
                from src.gallery.visuals import rigs as R
                pts = [q for pp, _c in R._all_points(drawing) for q in pp]
                if pts:
                    h = max(q[1] for q in pts) - min(q[1] for q in pts)
                    best = max(best, h * ch.k * track._open_gain(p, name, name) * _screen_k(facts, cid, t))
        if 0 < best < C.FACE_MOUTH_OPEN_MIN_PX - 0.5 and getattr(ch, "said", None):
            out.append({"kind": "mouth", "class": NOT_MET, "t": [t, t],
                        "text": f"{cid}'s mouth opens {best:.1f}px on screen while it talks (needs "
                                f"{C.FACE_MOUTH_OPEN_MIN_PX:g}px to read): frame it closer (camera) or give it a "
                                "larger scale"})
    return out


def _register() -> None:
    from src.gallery.visuals import render_report as RR
    RR.register_check(check)
    RR.register_check(check_gestures)


_register()


def _stage_polys(ch, fr, ids: Sequence[str]) -> List[List[Tuple[float, float]]]:
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    polys = _polys(ch.rig)
    return [[CU._stage_pt(ch, fr, *R.apply(fr["T"][pid], *q)) for q in poly]
            for pid in ids if pid in fr["T"] for poly in polys.get(pid, ())]


def _holder(ch, t: float) -> Optional[str]:
    """Who holds ``ch`` at t (its attach event to a character), else None."""
    for e in getattr(ch, "attach_events", None) or []:
        if not e.get("flight") and e["t0"] <= t < e["t1"]:
            return e["to"]
    return None


def _had(ch, t: float) -> Optional[str]:
    """Who holds ``ch`` at t, or held it last (set down, the hand still at it)."""
    last = max((e for e in getattr(ch, "attach_events", None) or [] if e["t0"] <= t), key=lambda e: e["t0"], default=None)
    return last["to"] if last is not None and not last.get("flight") else None


def _mask_of(polys, box, k):
    import numpy as np
    from PIL import Image, ImageDraw
    x0, y0, w, h = box
    im = Image.new("1", (w, h), 0)
    d = ImageDraw.Draw(im)
    for poly in polys:
        if len(poly) > 2:
            d.polygon([((x - x0) * k, (y - y0) * k) for x, y in poly], fill=1)
    return np.asarray(im, dtype=bool)


def draw_rank(chars: Dict[str, Any], depth: Optional[Tuple[List[str], Dict[str, Any]]], t: float) -> List[str]:
    """Ids in drawing order at t: the render's own (depth order + z keys) when known, else the cast order with held
    things after their holder; then what the call stacks itself (above / below / layer, from its beat on, and z)."""
    if depth:
        from src.gallery.visuals import depth as DEPTH
        ids, keys = depth
        got = [chars[c] for c in ids if c in chars]
        order = [c.id for c in DEPTH._rank_at(got, keys or {}, t)] + [c for c in chars if c not in ids]
    else:
        order = list(chars)
        for cid in list(order):
            h = _holder(chars[cid], t)
            if h in order and order.index(h) > order.index(cid):
                order.remove(cid)
                order.insert(order.index(h) + 1, cid)
    return _stacked(chars, order, t)


def _stacked(chars: Dict[str, Any], order: List[str], t: float) -> List[str]:
    """``order`` with the places live at t (cutout ``_layered_scene``: the character's own, or its last restack)."""
    from src.gallery.visuals import layering as LY
    places = {}
    for cid in order:
        ch = chars[cid]
        place = dict(getattr(ch, "place", None) or {})
        if not place and getattr(ch, "attach_events", None):
            place = {"above": ch.attach_events[0]["to"]}
        for t0, pl, _w in sorted(getattr(ch, "restack", None) or [], key=lambda r: r[0]):
            if t0 <= t + 1e-6:
                place = pl
        places[cid] = {k: x for k, x in place.items() if k not in ("above", "below") or x in chars and x != cid}
    zs = {cid: _z_now(chars[cid], t) for cid in order}
    if not any(zs.values()) and not any(getattr(chars[c], "place", None) or getattr(chars[c], "restack", None)
                                        for c in order):
        return order
    rows = LY.stack([{"id": c, "default": C.LAYER_DEFAULT, "where": c, **places[c]} for c in order], C.LAYER_NAMES, [])
    out = [order[i] for n in C.LAYER_NAMES for i in sorted(rows.get(n, []), key=lambda i: zs[order[i]])]
    return out + [c for c in order if c not in out]


def _z_now(ch, t: float) -> float:
    z = getattr(ch, "z", None)
    for t0, x in sorted(getattr(ch, "z_keys", None) or []):
        if t0 <= t + 1e-6:
            z = x
    if z == C.VISUAL_Z_GROUND:
        return float(ch.pos_at(t)[1])
    return float(z) if isinstance(z, (int, float)) else 0.0


def cross_faults(chars: Dict[str, Any], frames: Dict[str, List[Dict[str, Any]]], times: Sequence[float],
                 i: int, depth: Optional[Tuple[List[str], Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Frame i's faces covered by ANOTHER body's free limb (an arm, a paw, a muzzle's head) drawn in front of it,
    or by any held / flying thing (a ball before the thrower's own face): [{"viewer", "by", "what",
    "value"}] past POSE_READ_FACE_SHARE of one face feature, counted only when drawn over the face's owner
    (``draw_rank``)."""
    t = float(times[i])
    order = draw_rank(chars, depth, t)
    out: List[Dict[str, Any]] = []
    for vid, b in chars.items():
        frs = frames.get(vid)
        if not frs or b.rig.get("kind") in ("plant", "object", "vehicle") or _holder(b, t):
            continue
        g = groups(b.rig)
        if not g["head"]:
            continue
        fr = frs[i]
        head = _stage_polys(b, fr, g["head"])
        if not head:
            continue
        xs = [p[0] for poly in head for p in poly]
        ys = [p[1] for poly in head for p in poly]
        hh = max(1.0, max(ys) - min(ys))
        k = C.POSE_READ_CROSS_CELLS / hh
        box = (min(xs) - 1, min(ys) - 1, int((max(xs) - min(xs) + 2) * k) + 1, int((hh + 2) * k) + 1)
        hm = _mask_of(head, box, k)
        feats = []
        from src.gallery.visuals import cutout as CU
        std = {p["id"]: str(p.get("std") or p["id"]) for p in b.rig["parts"]}
        for pid, fb in zip(g["face"], _face_boxes(b.rig, fr["T"])):
            feats.append((std[pid], hm & _mask_of([[CU._stage_pt(b, fr, x, y) for x, y in fb]], box, k)))
        feats = [(n, m) for n, m in feats if m.any()] or [("head", hm)]
        eyes = [m for n, m in feats if n.startswith("eye")]
        bx0, by0, bx1, by1 = min(xs), min(ys), max(xs), max(ys)
        for aid, a in chars.items():
            afr = (frames.get(aid) or [None] * len(times))[i] if frames.get(aid) else None
            if afr is None or aid == vid:
                continue
            hold = _holder(a, t)
            flying = any(e.get("flight") and e["t0"] <= t < e["t1"] for e in getattr(a, "attach_events", ()) or ())
            if hold is None and not flying and a.rig.get("kind") in ("plant", "object", "vehicle") and any(
                    e.get("to") == vid and not e.get("flight") and e["t0"] <= t for e in a.attach_events):
                hold = vid
            if aid not in order or vid not in order or order.index(aid) < order.index(vid):
                continue
            if hold is not None or flying:
                ids, what = [p["id"] for p in a.rig["parts"]], aid
            else:
                if a.rig.get("kind") in ("plant", "object", "vehicle"):
                    continue
                ids = [x for chain in groups(a.rig)["free"].values() for x in chain]
                what = f"{aid}'s " + ("arm" if any("arm" in x or "hand" in x for x in ids) else "limb")
            polys = _stage_polys(a, afr, ids)
            if not polys or not any(min(q[0] for q in poly) <= bx1 and max(q[0] for q in poly) >= bx0
                                    and min(q[1] for q in poly) <= by1 and max(q[1] for q in poly) >= by0
                                    for poly in polys):
                continue
            lm = _mask_of(polys, box, k)
            in_mouth = (hold is not None or flying) and any(
                e.get("to") == vid and e.get("part") in g["head"] and not e.get("flight") for e in a.attach_events)
            if hold == vid and not in_mouth:
                cur, _add = seg_at(b, t)
                in_mouth = any(e.get("to") == vid and e.get("part") in (getattr(cur, "aim_own", ()) or ())
                               and not e.get("flight") and e["t0"] <= t < e["t1"] for e in a.attach_events)
            share = _covered(lm, eyes if in_mouth else [m for _n, m in feats])
            if share > C.POSE_READ_FACE_SHARE:
                out.append({"viewer": vid, "by": aid, "what": what, "value": round(share, 3),
                            "held": hold is not None or flying, "holder": hold})
    return out


def _inside_any(poly, x, y) -> bool:
    from src.gallery.visuals import motion_matrix as MM
    return MM._inside(x, y, poly)


def cross_measure(chars: Dict[str, Any], frames: Dict[str, List[Dict[str, Any]]], times: Sequence[float],
                  depth: Optional[Tuple[List[str], Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """``cross_faults`` over sampled frames, merged into runs per (viewer, by): [{"viewer", "by", "what", "t0",
    "t1", "worst_t", "value", "own", "where"}]; own = the coverer's (or holder's) beat there is the call's own."""
    runs: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    idx = _sample_idx(times)
    for n, i in enumerate(idx):
        t = float(times[i])
        for f in cross_faults(chars, frames, times, i, depth):
            src = chars.get(f["holder"] or f["by"])
            if f["held"] and not f["holder"]:
                fl = next((e for e in chars[f["by"]].attach_events if e.get("flight") and e["t0"] <= t < e["t1"]),
                          None)
                src = chars.get(((fl or {}).get("flight") or {}).get("from", {}).get("to")) or src
            own = own_at(src, t) if src is not None else None
            cur = seg_at(src, t)[0] if src is not None else None
            if own is None and cur is not None and getattr(cur, "aim_beat", None) is not None:
                own = cur
            f["pass"] = any(getattr(seg_at(chars[c], t)[0], "moves", False) for c in (f["viewer"], f["by"])
                            if not f["held"])
            if f["pass"]:
                own = None
            key = (f["viewer"], f["by"])
            lst = runs.setdefault(key, [])
            last = lst[-1] if lst else None
            if last is not None and last["_n"] == n - 1:
                last.update(t1=t, _n=n)
                if f["value"] > last["value"]:
                    last.update(value=f["value"], worst_t=t)
            else:
                lst.append({**f, "t0": t, "t1": t, "worst_t": t, "_n": n, "own": own is not None,
                            "where": getattr(own, "where", "") if own is not None else ""})
    out = [dict(r) for lst in runs.values() for r in lst]
    for r in out:
        r.pop("_n", None)
    return sorted(out, key=lambda r: r["t0"])


def cross_text(r: Dict[str, Any]) -> str:
    span = f"{r['t0']:.2f}s" if r["t1"] - r["t0"] < 1e-6 else f"{r['t0']:.2f}-{r['t1']:.2f}s"
    if r.get("pass"):
        fix = (f"{r['viewer']} passes behind {r['by']}: draw {r['viewer']} in front (z / place) or walk round "
               f"{r['by']}")
    elif r["held"]:
        fix = "carry / release it lower or further ahead (below the face)"
    else:
        fix = "aim the hand lower or beside the face (meet chest or low) or stand them further apart"
    return (f"{r['what']} covers {r['viewer']}'s face ({r['value']:.0%} of an eye / the mouth) at {span}"
            + (f" ({r['where']})" if r.get("where") else "") + f": {fix}")


def check_cross(facts) -> List[Dict[str, Any]]:
    """Render report: faces covered by another body or a held thing (the same rule as a character's own limbs)."""
    poses = facts.cut.get("poses") or {}
    times = facts.cut.get("times") or []
    if len(facts.chars) < 2 or not times:
        return []
    frames = {cid: f for cid, f in poses.items() if f and len(f) == len(times)}
    try:
        rows = cross_measure({c: ch for c, ch in facts.chars.items() if c in frames}, frames, times,
                             facts.cut.get("depth"))
    except Exception:  # noqa: BLE001  # one check never hides the rest of the report
        import logging
        logging.getLogger(__name__).warning("pose_read cross check failed", exc_info=True)
        return []
    out = []
    for r in rows:
        b = facts.box(r["viewer"], r["worst_t"])
        if b is not None and facts.on_share(b) <= 0:
            continue
        who = ("your scene's walk path" if r.get("pass") else
               "your pose" if r["own"] else "the engine's motion (a fault: tell the user)")
        out.append({"kind": "pose", "class": NOT_MET, "t": [r["t0"], r["t1"]],
                    "text": f"pose not readable, {who}: {cross_text(r)}"})
    for cid, ch in facts.chars.items():
        for s in ch.segs:
            note = getattr(getattr(s, "aim_beat", None), "meet_fixed", "")
            if note:
                out.append({"kind": "pose", "class": FIXED, "t": [s.t0, s.t1], "text": f"{cid}: {note}"})
    return out


def _register_cross() -> None:
    from src.gallery.visuals import render_report as RR
    RR.register_check(check_cross)


_register_cross()
