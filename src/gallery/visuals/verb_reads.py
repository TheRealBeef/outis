"""What a verb shows against what its data says, measured on the frames (``verb_check.measure``).

  arrive    a clip's placed hand / foot (``to`` / ``ahead`` / ``up``) or aimed wing never gets there
  edge      a reach at a part inside a thing ends on that part's rim, or beside it
  height    a verb at a part of the other, with no reach step: the head stays off that part
  heads     two heads drawn over each other
  tool      a held tool meets the target with the end the hand holds, not its far end
  behind    a hand / wing the clip places is hidden behind its own body
  layer     a cycle layered over a held reach plays once and stops

Each ``*_rows`` gives what is past its limit (``C.VERB_*``), ``lines`` the texts.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src import constants as C

Frames = List[Dict[str, Any]]


# ── a clip's hand, foot or wing ───────────────────────────────────────────

def _wanted(seg, ch, t: float) -> Dict[str, Dict[str, Any]]:
    """The clip's own values at t, before limits, blends and other beats."""
    from src.gallery.visuals import motions as M
    return M.sample(seg.bound, seg.phase(t), max(0.0, t - seg.t0), seg.env)[0]


def _spans(seg, times: Sequence[float]) -> List[int]:
    return [i for i, t in enumerate(times) if seg.t0 - 1e-6 <= t <= seg.t1 + 1e-6]


def limb_rows(ch, segs: Sequence[Any], frs: Frames, times: Sequence[float]) -> List[Dict[str, Any]]:
    """Per placed hand / foot: how far it is from where the clip puts it (share of the body's height; the middle one
    of the moments the clip has it all the way there); ``has``: the body has the part it goes to."""
    from src.gallery.visuals import aim as AIM
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import motions as M
    from src.gallery.visuals import rigs as R
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    index = R.joint_index(ch.rig)
    _x0, y0, _x1, y1 = R.bounds(ch.rig)
    h = max(1.0, y1 - y0)
    out = []
    for s in segs:
        if getattr(s, "aim_beat", None) is not None or not any(
                k in M.TARGET_PROPS for props in _wanted(s, ch, s.t0).values() for k in props):
            continue
        got: Dict[str, List[Tuple[float, float, str, bool, float]]] = {}
        for i in _spans(s, times):
            T = frs[i]["T"]
            for pid, props in _wanted(s, ch, times[i]).items():
                if not any(k in props for k in M.TARGET_PROPS) or props.get("reach", 1.0) < C.VERB_ARRIVE_REACH:
                    continue
                p = by_id[pid]
                upper = by_id[by_id[p["parent"]]["parent"]] if p["parent"] and by_id[p["parent"]]["parent"] else None
                if upper is None:
                    continue
                to = props.get("to") or ""
                spot = CU.face_point(ch.rig, to) if to else None
                if spot is not None:  # as cutout._limb_targets: the tip at the brow, the palm at the ear, offsets x the arm
                    lower = by_id[p["parent"]]
                    away = p["joint"][0] - lower["joint"][0], p["joint"][1] - lower["joint"][1]
                    end = AT.grip_point(ch.rig, p) if to == "ear" else AIM._tip(ch.rig, p, away)
                    arm = math.dist(upper["joint"], lower["joint"]) + math.dist(lower["joint"], p["joint"])
                    bx, by = R.apply(T[spot[0]], *spot[1])
                    goal = bx + props.get("ahead", 0.0) * arm, by - props.get("up", 0.0) * arm
                    got.setdefault(pid, []).append((math.dist(R.apply(T[pid], *end), goal) / h, float(times[i]), to, True,
                                                    _shown(ch, frs[i], pid)))
                    continue
                ref = R.resolve_joint(index, to, None) if to else []
                pts = [R.apply(T[ref[0]], *q) for pp, _c in R._all_points(by_id[ref[0]]["drawing"]) for q in pp] or [
                    R.apply(T[ref[0]], *by_id[ref[0]]["joint"])] if ref and ref[0] in T else []
                bx, by = ((min(q[0] for q in pts) + max(q[0] for q in pts)) / 2,
                          (min(q[1] for q in pts) + max(q[1] for q in pts)) / 2) if pts else \
                    R.apply(T[upper["id"]], *upper["joint"])
                goal = (bx + props.get("ahead", 0.0) * h, by - props.get("up", 0.0) * h)
                miss = math.dist(R.apply(T[p["parent"]], *p["joint"]), goal) / h
                got.setdefault(pid, []).append((miss, float(times[i]), to, bool(pts) or not to, _shown(ch, frs[i], pid)))
        for pid, rows in got.items():
            m, t, to, has, _v = sorted(rows)[len(rows) // 2]
            out.append({"who": ch.id, "end": pid, "share": m, "t": t, "to": to, "has": has, "seg": s,
                        "shown": max(r[4] for r in rows)})
    return out


def _clock(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    """The way from a to b (deg: 0 up, 90 ahead, 180 down, 270 behind)."""
    return math.degrees(math.atan2(b[0] - a[0], a[1] - b[1]))


def wing_rows(ch, segs: Sequence[Any], frs: Frames, times: Sequence[float]) -> List[Dict[str, Any]]:
    """Per aimed wing: ``off`` = the turn (deg) between where the clip points it and where the drawn wing, tip and all,
    points (the middle one of its moments); ``shown`` = the most of it that shows past its own body."""
    from src.gallery.visuals import motions as M
    from src.gallery.visuals import pose_read as PR
    from src.gallery.visuals import rigs as R
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    T0 = R.pose_transforms(ch.rig, {})
    out = []
    for s in segs:
        for parts, _prop, turn, _d, _g in s.bound.bindings:
            pid = parts[0]
            if not isinstance(turn, M._Aimed) or not pid.startswith("wing") or pid.startswith("wing_tip"):
                continue
            all_, up = PR._desc(ch.rig, pid), by_id[pid]["parent"]
            got = []
            for i in _spans(s, times):
                t = float(times[i])
                want = _wanted(s, ch, t).get(pid, {}).get("rotate", 0.0)
                if abs(want) < C.VERB_WING_TURN_MIN:
                    continue
                T = frs[i]["T"]
                x, y = R.apply(T[pid], *by_id[pid]["joint"])
                pts = [R.apply(T[q], *z) for q in all_ for pp in PR._polys(ch.rig).get(q, ()) for z in pp]
                if not pts:
                    continue
                fx, fy = max(pts, key=lambda q: math.dist(q, (x, y)))
                is_, lean = _clock((x, y), (fx, fy)), T[up][1] - T0[up][1] if up else 0.0
                aim = turn.rest + want + lean
                got.append((abs((aim - is_ + 180.0) % 360.0 - 180.0), t, i, aim % 360.0, is_ % 360.0))
            if got:
                off = sorted(got)[len(got) // 2]
                step = max(1, len(got) // C.VERB_WING_SAMPLES)
                out.append({"who": ch.id, "end": pid, "off": off[0], "want": off[3], "is": off[4], "t": off[1],
                            "shown": max(_shown(ch, frs[g[2]], pid) for g in got[::step]), "seg": s})
    return out


def _shown(ch, fr: Dict[str, Any], pid: str) -> float:
    """Share of a part's painted area (its tips too) that no nearer part of the body covers, its outline too."""
    import numpy as np
    from PIL import Image, ImageFilter
    from src.gallery.visuals import pose_read as PR
    from src.gallery.visuals import rig_render as RR
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    mine = [q for q in PR._desc(ch.rig, pid) if PR._polys(ch.rig).get(q)]

    def z(q: str) -> float:
        return float((fr["pose"].get(q) or {}).get("z", by_id[q].get("z", 0.0)))
    ids = [p["id"] for p in ch.rig["parts"] if PR._polys(ch.rig).get(p["id"])]
    if not mine:
        return 1.0
    ras = PR._Raster(ch.rig, fr["T"], ids)
    m = ras.mask(mine)
    over = ras.mask([q for q in ids if q not in mine and z(q) > max(z(x) for x in mine)])
    rim = round((RR.outline_of(ch.rig, RR.options(ch.rig))[1] or 0.0) * ras.k)
    if rim:
        over = np.asarray(Image.fromarray(over).convert("L").filter(ImageFilter.MaxFilter(2 * rim + 1)), dtype=bool)
    return float((m & ~over).sum()) / max(1, int(m.sum()))


# ── a reach's end on the target ───────────────────────────────────────────

def _contact(ch, seg, times: Sequence[float]) -> Optional[int]:
    """The frame the end is on the thing: once arrived, between the cycle's lifts."""
    from src.gallery.visuals import aim as AIM
    t_in = seg.t0 + AIM.in_seconds(seg)
    idx = [i for i, t in enumerate(times) if t_in - 1e-6 <= t <= seg.t1 + 1e-6]
    if not idx:
        return None
    return min(idx, key=lambda i: (abs(AIM._profile(seg.aim_beat, times[i], t_in)[1]), i))


def edge_rows(ch, chars: Dict[str, Any], frames: Dict[str, Frames], times: Sequence[float]) -> List[Dict[str, Any]]:
    """Reaches at a named part that lies inside a thing: how deep the end is in the part (share of its half width;
    under 0 = beside it)."""
    from src.gallery.visuals import aim as AIM
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    from src.gallery.visuals import verb_check as VC
    out = []
    for s in ch.segs:
        aim = getattr(s, "aim_beat", None)
        if aim is None or aim.kind != "reach" or aim.ev is None or not aim.ev.get("part"):
            continue
        thing = chars.get(aim.ev["to"])
        if thing is None or thing.rig.get("kind") not in C.VERB_THING_KINDS or not frames.get(thing.id):
            continue
        p = AT.find_part(thing.rig, aim.ev["part"])
        i = _contact(ch, s, times)
        if p is None or i is None:
            continue
        fr = frames[thing.id][i]

        def polys(ids):
            return [[CU._stage_pt(thing, fr, *R.apply(fr["T"][q["id"]], *x)) for x in pp] for q in ids
                    for pp, closed in R._all_points(q["drawing"]) if closed and len(pp) > 2]
        mine = polys([p])
        rest = polys([q for q in thing.rig["parts"] if q["id"] != p["id"]])
        if not mine or not rest or not _inside(mine, rest):
            continue
        x, y = AIM._end_at(ch, frames[ch.id][i], aim) or (0.0, 0.0)
        xs, ys = [q[0] for pp in mine for q in pp], [q[1] for pp in mine for q in pp]
        half = max(1.0, min(max(xs) - min(xs), max(ys) - min(ys)) / 2)
        off = VC._dist_to(mine, x, y)
        deep = -off if off else min(math.dist((x, y), q) for pp in mine for q in _dense(pp))
        out.append({"who": ch.id, "thing": thing.id, "part": p["id"], "deep": deep / half, "off": off,
                    "t": float(times[i]), "where": getattr(s, "where", "")})
    return out


def _dense(poly: Sequence[Tuple[float, float]], step: float = 2.0) -> List[Tuple[float, float]]:
    out = []
    for (ax, ay), (bx, by) in zip(poly, list(poly[1:]) + [poly[0]]):
        n = max(1, int(math.hypot(bx - ax, by - ay) / step))
        out += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(n)]
    return out


def _inside(part: List[Any], rest: List[Any]) -> bool:
    """The part is drawn within the thing's other parts."""
    from src.gallery.visuals import pose_read as PR
    pts = [q for pp in part + rest for q in pp]
    x0, y0 = min(q[0] for q in pts), min(q[1] for q in pts)
    w, h = max(q[0] for q in pts) - x0, max(q[1] for q in pts) - y0
    k = 200.0 / max(1.0, w, h)
    box = (x0 - 1, y0 - 1, int((w + 2) * k) + 1, int((h + 2) * k) + 1)
    a, b = PR._mask_of(part, box, k), PR._mask_of(rest, box, k)
    return bool(a.any()) and float((a & b).sum()) / int(a.sum()) >= C.VERB_PART_INSIDE_SHARE


def tool_rows(ch, chars: Dict[str, Any], frames: Dict[str, Frames], times: Sequence[float]) -> List[Dict[str, Any]]:
    """Beats that work on the target with a held tool: where along the tool the target is met (0 = at the hand, 1 = its
    working end, ``attach.work_point``, or the one its ``tip`` names; under 0 = its butt)."""
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    out = []
    for s in ch.segs:
        aim = getattr(s, "aim_beat", None)
        tool = chars.get(aim.what) if aim is not None and aim.what else None
        if tool is None or aim.ev is None or aim.ev["to"] not in frames or aim.release is not None \
                or aim.cycle.get("path", "none") == "none" or not frames.get(tool.id):
            continue
        i = _contact(ch, s, times)
        e = next((e for e in tool.attach_events if e["to"] == ch.id and not e.get("flight")
                  and i is not None and e["t0"] <= times[i] <= e["t1"]), None)
        if e is None or "hand" in str(aim.ev.get("part") or ""):
            continue
        part = AT.find_part(ch.rig, e["part"])
        if part is None:
            continue
        fr = frames[ch.id][i]
        hx, hy = CU._stage_pt(ch, fr, *R.apply(fr["T"][part["id"]], *AT.grip_point(ch.rig, part)))
        def on(q, tf=frames[tool.id][i], root=tool.rig.get("root") or tool.rig["parts"][0]["id"]):
            return CU._stage_pt(tool, tf, *R.apply(tf["T"][root], *q))
        o, ex, ey = on((0.0, 0.0)), on((1.0, 0.0)), on((0.0, 1.0))
        a, b, c, d = ex[0] - o[0], ey[0] - o[0], ex[1] - o[1], ey[1] - o[1]
        det = a * d - b * c
        if abs(det) < 1e-9:
            continue
        grip = (d * (hx - o[0]) - b * (hy - o[1])) / det, (a * (hy - o[1]) - c * (hx - o[0])) / det
        tip = aim.tip or {}
        end = AT.work_point(tool.rig, tip.get("part") or "", tip.get("point") or "", grip)
        if end is None:
            continue
        fx, fy = on(end)
        far = math.dist((fx, fy), (hx, hy))
        tx, ty, _a, _s = CU._attach_point(aim.ev, i, chars, frames)
        along = ((tx - hx) * (fx - hx) + (ty - hy) * (fy - hy)) / max(1e-6, far * far)
        out.append({"who": ch.id, "tool": tool.id, "thing": aim.ev["to"], "along": along, "t": float(times[i]),
                    "where": getattr(s, "where", "")})
    return out


# ── two bodies ────────────────────────────────────────────────────────────

def _head(ch) -> List[str]:
    from src.gallery.visuals import pose_read as PR
    std = {p["id"]: p["std"] for p in ch.rig["parts"]}
    got = [q for q in PR.groups(ch.rig)["head"] if std[q] != "neck"]
    return [q for q in got if std[q]] or got  # no hat, no crest


def height_rows(ch, other, segs: Sequence[Any], frames: Dict[str, Frames], times: Sequence[float], part: str
                ) -> List[Dict[str, Any]]:
    """How far over (+) / under (-) the part of the other the verb is at the actor's mouth stays, at its nearest over
    ``segs`` (``gap``: share of the other's height)."""
    from src.gallery.visuals import aim as AIM
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import pose_read as PR
    p = AT.find_part(other.rig, part) if part else None
    if p is None or not _head(ch):
        return []
    pid, q = AIM.mouth_end(ch.rig)
    best = None
    for s in segs:
        for i in _spans(s, times)[::2]:
            ys = [y for pp in PR._stage_polys(other, frames[other.id][i], [p["id"]]) for _x, y in pp]
            if not ys:
                continue
            _x, y = AIM._pt(ch, frames[ch.id][i], pid, q)
            up = min(ys) - y if y < min(ys) else min(0.0, max(ys) - y)
            gap = abs(up) / max(1.0, other.height_px())
            if best is None or gap < best["gap"]:
                best = {"who": ch.id, "of": other.id, "part": p["id"], "gap": gap, "up": up, "t": float(times[i])}
    return [best] if best else []


def _embrace(ch, other: str) -> bool:
    return any(getattr(getattr(s, "aim_beat", None), "meet", "") == "embrace" and (s.aim_beat.ev or {}).get("to") == other
               for s in ch.segs)


def _bite_of(ch, other) -> bool:
    """``other`` is no taller than the head of ``ch``, whose mouth goes to it."""
    from src.gallery.visuals import aim as AIM
    return other.height_px() <= AIM.head_px(ch) and any(
        a is not None and (a.ev or {}).get("to") == other.id and not AIM.arms(ch.rig, a.hand, a.use)
        for a in (getattr(s, "aim_beat", None) for s in ch.segs))


def head_rows(chars: Dict[str, Any], frames: Dict[str, Frames], times: Sequence[float], t0: float
              ) -> List[Dict[str, Any]]:
    """Pairs of heads: the most of the smaller one the two share, and for how much of the time since ``t0`` they share
    over VERB_HEADS_SHARE (not a pair in an embrace, a body carried by the other, nor one whose whole body is a bite
    for the other's mouth)."""
    from src.gallery.visuals import pose_read as PR
    ids = [c for c, x in chars.items() if frames.get(c) and _head(x) and x.rig.get("kind") not in C.VERB_THING_KINDS]
    out = []
    for n, a in enumerate(ids):
        for b in ids[n + 1:]:
            ca, cb = chars[a], chars[b]
            if any(e.get("to") == y.id for x, y in ((ca, cb), (cb, ca)) for e in x.attach_events) or _embrace(ca, b) \
                    or _embrace(cb, a) or _bite_of(ca, cb) or _bite_of(cb, ca):
                continue
            got = []
            for i in [i for i in PR._sample_idx(times) if times[i] >= t0 - 1e-6]:
                pa = PR._stage_polys(chars[a], frames[a][i], _head(chars[a]))
                pb = PR._stage_polys(chars[b], frames[b][i], _head(chars[b]))
                pts = [q for pp in pa + pb for q in pp]
                if not pa or not pb:
                    continue
                x0, y0 = min(q[0] for q in pts), min(q[1] for q in pts)
                w, h = max(q[0] for q in pts) - x0, max(q[1] for q in pts) - y0
                small = min(max(q[1] for pp in x for q in pp) - min(q[1] for pp in x for q in pp) for x in (pa, pb))
                k = C.POSE_READ_CROSS_CELLS / max(1.0, small)
                box = (x0 - 1, y0 - 1, int((w + 2) * k) + 1, int((h + 2) * k) + 1)
                ma, mb = PR._mask_of(pa, box, k), PR._mask_of(pb, box, k)
                got.append((float((ma & mb).sum()) / max(1, min(int(ma.sum()), int(mb.sum()))), float(times[i])))
            if got:
                worst = max(got)
                out.append({"a": a, "b": b, "share": worst[0], "t": worst[1],
                            "time": sum(g[0] > C.VERB_HEADS_SHARE for g in got) / len(got)})
    return out


# ── a layer over a held reach ─────────────────────────────────────────────

def layer_rows(ch) -> List[Dict[str, Any]]:
    """Looping clips layered over a reach that is held still, over after one round while the reach goes on."""
    out = []
    for s in ch.segs:
        if not s.additive or s.idle or (s.clip or {}).get("kind") != "cycle" or not getattr(s, "where", "") \
                or getattr(s, "state", False) or s.rate <= 0:
            continue
        rounds = (s.t1 - s.t0) * s.rate
        led = next((m for m in ch.segs if not m.additive and m.t0 - 1e-6 <= s.t0 < m.t1
                    and getattr(m, "aim_beat", None) is not None
                    and m.aim_beat.cycle.get("path", "none") == "none"), None)
        if led is not None and rounds < 1.05 and led.t1 - s.t1 > 0.5 / s.rate:
            out.append({"who": ch.id, "clip": s.clip.get("name") or "layer", "t0": s.t0, "t1": s.t1, "end": led.t1,
                        "where": s.where})
    return out


def layer_text(r: Dict[str, Any]) -> str:
    return (f"{r['who']}'s {r['clip']} ({r['where']}) loops, but plays one round ({r['t0']:.2f}-{r['t1']:.2f}s) and "
            f"stops while the reach under it is held to {r['end']:.2f}s: give the layer length "
            f"{r['end'] - r['t0']:.1f}, or times")


# ── all of them ───────────────────────────────────────────────────────────

def _deg(a: float) -> str:
    a %= 360.0
    way = ("up", "ahead", "down", "behind")[int((a + 45.0) % 360.0 // 90.0)]
    return f"{a:.0f} deg ({way})"


def lines(chars: Dict[str, Any], frames: Dict[str, Frames], times: Sequence[float], segs: Sequence[Any], t0: float,
          part: Optional[str] = None) -> List[str]:
    """The lines of one played verb: ``segs`` its own beats, ``t0`` its start, ``part`` the part of the target it is at
    when none of the actor's steps reaches (else None)."""
    out: List[str] = []
    for cid, ch in chars.items():
        mine = [s for s in segs if s in ch.segs]
        limbs = limb_rows(ch, mine, frames[cid], times)
        for r in limbs:
            if r["to"] and not r["has"]:
                out.append(f"arrive: {cid} has no {r['to']}, so its {r['end']} goes to a spot by its own shoulder / hip: "
                           "name a part it has")
            elif r["to"] and r["share"] > C.VERB_ARRIVE_MISS:
                out.append(f"arrive: {cid}'s {r['end']} is {r['share']:.2f} of its height off its {r['to']} at "
                           f"{r['t']:.2f}s, where the clip puts it (at most {C.VERB_ARRIVE_MISS:g}): out of the limb's "
                           "reach or its joint limits; place it nearer the shoulder, or bend the neck / chest to it")
        for s in {id(r["seg"]): r["seg"] for r in limbs}.values():
            of = [r for r in limbs if r["seg"] is s]
            if max(r["shown"] for r in of) < C.VERB_LIMB_SHOWN_MIN:
                r = of[0]
                out.append(f"behind: {cid}'s {' and '.join(x['end'] for x in of)} stays behind its own body where the "
                           f"clip puts it ({max(x['shown'] for x in of):.0%} shows, at least "
                           f"{C.VERB_LIMB_SHOWN_MIN:.0%}): use the near one ({r['end'][:-1]}r), or place it past the "
                           "outline")
        wings = wing_rows(ch, mine, frames[cid], times)
        for r in wings:
            if r["off"] > C.VERB_WING_OFF_DEG:
                out.append(f"arrive: {cid}'s {r['end']} points to {_deg(r['is'])} at {r['t']:.2f}s, the clip aims it at "
                           f"{_deg(r['want'])} (at most {C.VERB_WING_OFF_DEG:.0f} deg off)")
            if max(w["shown"] for w in wings if w["seg"] is r["seg"]) < C.VERB_LIMB_SHOWN_MIN:
                out.append(f"behind: {cid}'s {r['end']} stays behind its own body while the clip aims it "
                           f"({r['shown']:.0%} shows, at least {C.VERB_LIMB_SHOWN_MIN:.0%}): aim it past the outline, or "
                           "leave it out")
        for r in edge_rows(ch, chars, frames, times):
            if r["deep"] < C.VERB_PART_EDGE_SHARE:
                how = f"{r['off']:.0f}px beside" if r["off"] else "on the rim of"
                out.append(f"edge: {cid}'s touch is {how} {r['thing']}'s {r['part']} at {r['t']:.2f}s ({r['where']}), not "
                           "the part itself: point centre, or stand nearer")
        for r in tool_rows(ch, chars, frames, times):
            if r["along"] < C.VERB_TOOL_ALONG:
                out.append(f"tool: {cid} meets {r['thing']} with the hand's end of {r['tool']} at {r['t']:.2f}s "
                           f"({r['along']:.2f} of the way from the hand to its working end, at least "
                           f"{C.VERB_TOOL_ALONG:g}): that end has to touch: give the reach tip")
        out += ["layer: " + layer_text(r) for r in layer_rows(ch)]
    if part and "a" in chars and "b" in chars:
        own = [s for s in segs if s in chars["a"].segs]
        main = [s for s in own if getattr(getattr(s, "where", None), "main", False)] or own
        for r in height_rows(chars["a"], chars["b"], main, frames, times, part):
            if r["gap"] > C.VERB_HEIGHT_GAP:
                out.append(f"height: a's mouth stays {abs(r['up']):.0f}px {'over' if r['up'] > 0 else 'under'} b's "
                           f"{r['part']} ({r['gap']:.2f} of b's height, at most {C.VERB_HEIGHT_GAP:g}) and no step "
                           "reaches for it: a reach with mouth, or a partner of its size")
    for r in head_rows(chars, frames, times, t0):
        if r["share"] > C.VERB_HEADS_SHARE and r["time"] > C.VERB_HEADS_TIME:
            out.append(f"heads: {r['a']}'s and {r['b']}'s heads are drawn over each other ({r['share']:.0%} of the "
                       f"smaller at {r['t']:.2f}s, over {C.VERB_HEADS_SHARE:.0%} for {r['time']:.0%} of the verb): reach "
                       "a lower or nearer part, or stand further back")
    return out
