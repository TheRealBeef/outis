"""Checks every verb gets, and the verb review strip.

Measured on the real engine's frames (never a stand-in):
  contact   a reach / give / pet stops short of its target on arrival, or drifts off it over the hold (px, the
            limit CUTOUT_AIM_MISS_PX x scale)
  grip      a held thing (on a hand, or gripped by a beat) has the holder's grip point (palm / mouth) off its
            drawn outline (px, same limit), frame by frame while held
  placed    a thing let go in place (release place) left hanging above its ground line
  feet      a planted foot / paw slides during an action beat or in the verb's own clip (its contacts) (share of the
            height, MOTION_MATRIX_SLIP_MAX); the paw / foot that reaches is free
  pose      pose_read faults (limb over the face, legs as one, head off) left in the frames
  face      another body's limb or a held / thrown thing over a face (pose_read.cross_measure: one rule)
  hide      a step's ``hide``: the body still shows past the thing while hidden, or stays out of sight while shown
  body      the engine refused at touching distance (the body's limit: a fact, not a fault)
  reads     arrive, behind, edge, height, heads, tool, layer: ``verb_reads``
  eyes      its own arm, paw or leg over its eyes for most of the verb (a fact; ``covers_eyes`` = meant, no line)

``grip_rows`` / ``placed_rows`` / ``hide_rows`` also run as render-report checks (registered below), so the agent's own renders say
it too. ``demo(verb, body)`` = the review cast for one body plan; ``measure(verb, body)`` = its findings; ``strip``
= one picture, a row per body plan; ``review`` = strips, checks and matrix of many verbs at once
(``scripts/dev/assets/asset_tool.py verbs`` / ``verb-save``).
"""
from __future__ import annotations

import contextlib
import copy
import functools
import io
import math
import threading
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from src import constants as C

_CAPTURE = threading.Lock()


# ── measures on frames ────────────────────────────────────────────────────

def _ok(ch) -> float:
    return C.CUTOUT_AIM_MISS_PX * max(1.0, ch.k)


def _polys_stage(ch, fr) -> List[List[Tuple[float, float]]]:
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    out = []
    for p in ch.rig["parts"]:
        for pp, closed in R._all_points(p["drawing"]):
            if closed and len(pp) > 2:
                out.append([CU._stage_pt(ch, fr, *R.apply(fr["T"][p["id"]], *q)) for q in pp])
    return out


def _dist_to(polys: List[List[Tuple[float, float]]], x: float, y: float) -> float:
    """0 inside any outline, else the distance to the nearest edge."""
    from src.gallery.visuals import motion_matrix as MM
    best = math.inf
    for poly in polys:
        if MM._inside(x, y, poly):
            return 0.0
        n = len(poly)
        for k in range(n):
            (ax, ay), (bx, by) = poly[k], poly[(k + 1) % n]
            dx, dy = bx - ax, by - ay
            L = dx * dx + dy * dy
            u = 0.0 if L <= 1e-12 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L))
            best = min(best, math.hypot(ax + u * dx - x, ay + u * dy - y))
    return best


def _played(ch) -> List[Any]:
    """The clips a held thing plays of its own (``plays`` on the beat that holds it) that move its parts."""
    return [s for s in ch.segs if getattr(s, "plays", False)]


def grip_rows(chars: Dict[str, Any], frames: Dict[str, List[Dict[str, Any]]], times: Sequence[float]
              ) -> List[Dict[str, Any]]:
    """Held things whose holder's grip point (the palm, or the mouth a grip beat used) leaves their drawn outline:
    [{"who", "by", "miss", "t", "ok"}] (worst per held span)."""
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    out = []
    for cid, ch in chars.items():
        frs = frames.get(cid)
        if not frs or not ch.attach_events:
            continue
        for e in ch.attach_events:
            if e.get("flight") or e["to"] not in frames:
                continue
            holder = chars[e["to"]]
            part = AT.find_part(holder.rig, e["part"])
            if part is None or not (e.get("keep") or AT.point_for(part, e) == "grip"):
                continue
            q = AT.grip_point(holder.rig, part)
            worst = (0.0, None)
            loose = _played(ch)
            for i, t in enumerate(times):
                if not (e["t0"] + 1e-6 < t < e["t1"] - 1e-6) or frs[i].get("att") is None:
                    continue
                hf = frames[e["to"]][i]
                gx, gy = CU._stage_pt(holder, hf, *R.apply(hf["T"][part["id"]], *q))
                fr = frs[i]
                if any(s.t0 - 1e-6 <= t <= s.t1 + s.blend + 1e-6 for s in loose):  # its pieces fly by design: the set at rest
                    fr = {**fr, "T": R.pose_transforms(ch.rig, {})}
                d = _dist_to(_polys_stage(ch, fr), gx, gy)
                if d > worst[0]:
                    worst = (d, t)
            if worst[1] is not None and worst[0] > _ok(ch) * C.VERB_GRIP_SLACK:
                out.append({"who": cid, "by": e["to"], "part": part["id"], "miss": worst[0], "t": worst[1],
                            "ok": _ok(ch) * C.VERB_GRIP_SLACK})
    return out


def placed_rows(chars: Dict[str, Any], frames: Dict[str, List[Dict[str, Any]]], times: Sequence[float]
                ) -> List[Dict[str, Any]]:
    """Things let go in place (release place / attach until with no landing) left above their own ground line."""
    out = []
    for cid, ch in chars.items():
        frs = frames.get(cid)
        if not frs:
            continue
        for e in ch.attach_events:
            if not e.get("hold") or e.get("landed") or e.get("flight") or e["t1"] == float("inf"):
                continue
            later = [i for i, t in enumerate(times) if t > e["t1"] + 0.05
                     and not any(x["t0"] <= t < x["t1"] for x in ch.attach_events)]
            if not later:
                continue
            i = later[0]
            ground = ch.pos_at(times[i])[1]
            up = ground - frs[i]["xy"][1]
            if up > _ok(ch) * 2:
                out.append({"who": cid, "by": e["to"], "up": up, "t": e["t1"]})
                continue
            low = max((q[1] for poly in _polys_stage(ch, frs[i]) for q in poly), default=ground)
            if low - ground > _ok(ch) * 2:
                out.append({"who": cid, "by": e["to"], "up": ground - low, "t": e["t1"]})
    return out


def feet_rows(ch, frs: List[Dict[str, Any]], times: Sequence[float]) -> List[Dict[str, Any]]:
    """Planted ends that slide during this character's action beats (reach / point / give, verb steps): the
    paw / foot that reaches is free."""
    from src.gallery.visuals import aim as AIM
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    out = []
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    h = max(1.0, ch.height_px())
    for s in ch.segs:
        aim = getattr(s, "aim_beat", None)
        if aim is None or s.moves:
            continue
        free = AIM.free_ends(ch, aim)
        idx = [i for i, t in enumerate(times) if s.t0 + 1e-6 <= t <= s.t1 + 1e-6 and frs[i].get("att") is None]
        if len(idx) < 2:
            continue
        for end, lower, upper, _o, _p in CU.ground_ends(ch.rig):
            if end in free or end not in by_id or not upper or not lower:
                continue
            p0 = None
            worst = (0.0, 0.0)
            for i in idx:
                fr = frs[i]
                x, y = CU._stage_pt(ch, fr, *R.apply(fr["T"][lower], *by_id[end]["joint"]))
                if p0 is None:
                    p0 = (x, y)
                    continue
                d = math.dist((x, y), p0) / h
                if d > worst[0]:
                    worst = (d, times[i])
            if worst[0] > C.MOTION_MATRIX_SLIP_MAX and worst[0] * h > C.VERB_FEET_MIN_PX:
                out.append({"who": ch.id, "end": end, "share": worst[0], "t": worst[1]})
    return out


def planted_rows(ch, segs: Sequence[Any], frs: List[Dict[str, Any]], times: Sequence[float]) -> List[Dict[str, Any]]:
    """Ends the beats' own clips keep on the ground (``contacts``) that slide inside one contact span (action beats:
    ``feet_rows``)."""
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    out = []
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    index, ground = R.joint_index(ch.rig), {e[0] for e in CU.ground_ends(ch.rig)}
    h = max(1.0, ch.height_px())
    for s in segs:
        if s.additive or getattr(s, "aim_beat", None) is not None or not (s.clip or {}).get("contacts"):
            continue
        once = s.clip["kind"] == "once"
        rate = abs(s.phase(s.t1) - s.phase(s.t0)) / max(1e-6, s.t1 - s.t0)
        edge = max(C.MOTION_MATRIX_CONTACT_MARGIN, C.CUTOUT_PLANT_FADE_SECONDS * rate)
        # out of a gait: its last step comes down while the clip blends in
        gait = any(q.moves and not q.additive and abs(q.t1 - s.t0) < 1e-3 for q in ch.segs)
        down = s.t0 + (float(s.blend or 0.0) if gait else 0.0)
        for joint, spans in s.clip["contacts"].items():
            for end in R.resolve_joint(index, joint, ch.mapping or None):
                if end not in ground:
                    continue
                held, worst = None, (0.0, 0.0)
                for i, t in enumerate(times):
                    if not down - 1e-6 <= t <= s.t1 + 1e-6 or frs[i].get("att") is not None:
                        continue
                    ph = s.phase(t) if once else s.phase(t) % 1.0
                    span = next(((a, b) for a, b in spans if a + edge <= ph <= b - edge), None)
                    if span is None:
                        held = None
                        continue
                    x, y = CU._stage_pt(ch, frs[i], *R.apply(frs[i]["T"][end], *by_id[end]["joint"]))
                    if held is None or held[2] != span:
                        held = (x, y, span)
                    d = math.dist((x, y), held[:2]) / h
                    if d > worst[0]:
                        worst = (d, t)
                if worst[0] > C.MOTION_MATRIX_SLIP_MAX:
                    out.append({"who": ch.id, "end": end, "share": worst[0], "t": worst[1]})
    return out


def eyes_covered(ch, frs: List[Dict[str, Any]], times: Sequence[float], segs: Sequence[Any]) -> float:
    """Share of ``segs``' time with the body's own limbs over at least VERB_EYES_COVERED of a drawn eye."""
    from src.gallery.visuals import pose_read as PR
    from src.gallery.visuals import rigs as R
    g = PR.groups(ch.rig)
    eyes = [p for p in ch.rig["parts"] if (p["std"] or p["id"]).startswith("eye")
            and any(R._all_points(p["drawing"]))]
    limbs = [pid for sides in g["pairs"].values() for ids in sides.values() for pid in ids]
    limbs += [p["id"] for p in ch.rig["parts"] if (p["std"] or p["id"]).startswith("wing")]
    idx = [i for i, t in enumerate(times) if any(s.t0 - 1e-6 <= t <= s.t1 + 1e-6 for s in segs)]
    if not eyes or not limbs or not idx:
        return 0.0
    over = 0
    for i in idx:
        T, pose = frs[i]["T"], frs[i]["pose"]
        ras = PR._Raster(ch.rig, T, list(dict.fromkeys(g["head"] + limbs)))
        lm = ras.mask(PR._over_head(ch.rig, limbs, pose))
        if not lm.any():
            continue
        whites = [max((pp for pp, closed in R._all_points(p["drawing"]) if closed and len(pp) > 2),
                      key=lambda pp: max(q[0] for q in pp) - min(q[0] for q in pp), default=None) for p in eyes]
        masks = [ras.poly_mask([R.apply(T[p["id"]], *q) for q in pp]) for p, pp in zip(eyes, whites) if pp]
        over += PR._covered(lm, masks) >= C.VERB_EYES_COVERED
    return over / len(idx)


def _cover(ca, fa, cb, fb) -> Optional[Tuple[int, int, int]]:
    """(area of a, area of b, area both cover) of two bodies' drawn outlines in one frame (mask cells)."""
    import numpy as np
    from src.gallery.visuals import pose_read as PR
    pa = PR._stage_polys(ca, fa, [p["id"] for p in ca.rig["parts"]])
    pb = PR._stage_polys(cb, fb, [p["id"] for p in cb.rig["parts"]])
    if not pa or not pb:
        return None
    xs = [q[0] for poly in pa + pb for q in poly]
    ys = [q[1] for poly in pa + pb for q in poly]
    k = 2.0 / max(1.0, min(ca.height_px(), cb.height_px()) / 48.0)
    box = (min(xs) - 1, min(ys) - 1, int((max(xs) - min(xs) + 2) * k) + 1, int((max(ys) - min(ys) + 2) * k) + 1)
    ma, mb = PR._mask_of(pa, box, k), PR._mask_of(pb, box, k)
    return int(ma.sum()), int(mb.sum()), int(np.logical_and(ma, mb).sum())


def hiding(chars: Dict[str, Any]) -> List[Tuple[str, str, Any]]:
    """(actor, the thing it hides behind, the beat) of every verb step with a ``hide``."""
    return [(cid, s.where.hide["behind"], s) for cid, ch in chars.items() for s in ch.segs
            if not s.idle and getattr(getattr(s, "where", None), "hide", None)
            and s.where.hide["behind"] in chars]


def _hide_from(ch, seg) -> float:
    """When the verb that hides began (its walk in behind the thing overlaps too)."""
    t = seg.t0
    for s in sorted((s for s in ch.segs if not s.idle and not s.additive and s.t0 <= seg.t0), key=lambda s: -s.t0):
        if getattr(getattr(s, "where", None), "verb", "") != seg.where.verb:
            break
        t = s.t0
    return t


def hide_rows(chars: Dict[str, Any], frames: Dict[str, List[Dict[str, Any]]], times: Sequence[float]
              ) -> List[Dict[str, Any]]:
    """Bodies a verb hides that show, or that it shows but stay out of sight: [{"who", "behind", "want", "share"
    (of the body in sight), "t"}] (the worst moment per kind)."""
    out = []
    for cid, thing, s in hiding(chars):
        if not frames.get(cid) or not frames.get(thing):
            continue
        for want in ("hidden", "shown"):
            worst = None
            for a, b in s.where.hide.get(want) or ():
                t0, t1 = s.t0 + a * (s.t1 - s.t0), s.t0 + b * (s.t1 - s.t0)
                idx = [i for i, t in enumerate(times) if t0 - 1e-6 <= t <= t1 + 1e-6] or \
                    [min(range(len(times)), key=lambda i: abs(times[i] - (t0 + t1) / 2))]
                for i in idx:
                    got = _cover(chars[cid], frames[cid][i], chars[thing], frames[thing][i])
                    if got is None or not got[0]:
                        continue
                    share = 1.0 - got[2] / got[0]
                    if worst is None or (share > worst[0]) == (want == "hidden"):
                        worst = (share, float(times[i]))
            if worst and (worst[0] > C.VERB_HIDDEN_MAX if want == "hidden" else worst[0] < C.VERB_SHOWN_MIN):
                out.append({"who": cid, "behind": thing, "want": want, "share": worst[0], "t": worst[1],
                            "verb": s.where.verb})
    return out


def hide_text(r: Dict[str, Any]) -> str:
    if r["want"] == "hidden":
        return (f"{r['who']} is not out of sight behind {r['behind']} at {r['t']:.2f}s ({r['share']:.0%} of it shows, "
                f"at most {C.VERB_HIDDEN_MAX:.0%}): {r['verb']} needs a solid thing at least as tall and wide as "
                f"{r['who']}")
    return (f"{r['who']} stays out of sight behind {r['behind']} at {r['t']:.2f}s, where {r['verb']} shows it "
            f"({r['share']:.0%} of it in sight, at least {C.VERB_SHOWN_MIN:.0%}): {r['behind']} is too wide for it")


def overlap_rows(chars: Dict[str, Any], frames: Dict[str, List[Dict[str, Any]]], times: Sequence[float],
                 t0: float = 0.0) -> List[Dict[str, Any]]:
    """Two bodies (never a thing and the body that holds it at any time, nor a held tool and what its holder reaches
    for) drawn over each other past VERB_OVERLAP_SHARE of the smaller one from ``t0`` on: [{"a", "b", "share", "t"}]
    (worst per pair). A body a verb
    hides behind the other (``hide``) is meant to: ``hide_rows`` checks that pair from the verb's start on."""
    from src.gallery.visuals import pose_read as PR
    ids = [c for c in chars if frames.get(c)]
    out = []
    meant: Dict[frozenset, float] = {}
    for cid, thing, s in hiding(chars):
        pair, t = frozenset((cid, thing)), _hide_from(chars[cid], s)
        meant[pair] = min(t, meant.get(pair, t))
    for n, a in enumerate(ids):
        for b in ids[n + 1:]:
            ca, cb = chars[a], chars[b]
            if any(e.get("to") == b for e in getattr(ca, "attach_events", ()) or ()) or \
                    any(e.get("to") == a for e in getattr(cb, "attach_events", ()) or ()):
                continue  # a thing ever held / carried / caught by the other: never "drawn over" its holder
            worst = (0.0, 0.0)
            for i in PR._sample_idx(times):
                t = float(times[i])
                if t < t0 - 1e-6 or t >= meant.get(frozenset((a, b)), math.inf) - 1e-6 \
                        or PR._holder(ca, t) == b or PR._holder(cb, t) == a \
                        or _works_on(chars, ca, b, t) or _works_on(chars, cb, a, t):
                    continue
                got = _cover(ca, frames[a][i], cb, frames[b][i])
                small = min(got[:2]) if got else 0
                share = got[2] / small if small else 0.0
                if share > worst[0]:
                    worst = (share, t)
            if worst[0] > C.VERB_OVERLAP_SHARE:
                out.append({"a": a, "b": b, "share": worst[0], "t": worst[1]})
    return out


def _works_on(chars: Dict[str, Any], tool, thing: str, t: float) -> bool:
    """``tool`` is in the hand (mouth) of a body whose reach / give goes to ``thing``, a thing itself, or to what stands
    on it."""
    from src.gallery.visuals import pose_read as PR
    holder = chars.get(PR._holder(tool, t) or "")
    return holder is not None and chars[thing].rig.get("kind") in C.VERB_THING_KINDS and any(
        to in chars and thing in (to, chars[to].stands_on(t).id) for to in (
            (getattr(getattr(s, "aim_beat", None), "ev", None) or {}).get("to") for s in holder.segs))


def contact_rows(ch) -> List[Dict[str, Any]]:
    """Aim beats that stop short on arrival or drift off over the hold. A point in the open air (ahead / up of its own
    shoulder) has nothing to touch: a share of the reach is near enough."""
    from src.gallery.visuals import aim as AIM
    out = []
    for s in ch.segs:
        aim = getattr(s, "aim_beat", None)
        if aim is None or aim.kind == "point":
            continue
        ok = _ok(ch)
        if getattr(aim, "rel", None) is not None and not aim.ground:
            ok = max(ok, C.VERB_AIR_MISS_SHARE * AIM.reach_px(ch, aim.hand, aim.use))
        for what, miss, t in (("arrives", getattr(s, "aim_miss", 0.0), s.t1),
                              ("over the hold", getattr(s, "aim_hold_miss", 0.0), getattr(s, "aim_hold_at", None))):
            if miss > ok:
                out.append({"who": ch.id, "what": what, "miss": miss, "ok": ok, "t": t,
                            "where": getattr(s, "where", "")})
    return out


def touch_rows(ch, chars: Dict[str, Any]) -> List[str]:
    """Lunges with gap "touch" whose drawn outline never met the target's."""
    from src.gallery.visuals import aim as AIM
    return [x for s in ch.segs if getattr(s, "lands", None) is not None
            for x in [AIM.touch_text(ch, s, chars)] if x]


def cycle_rows(ch) -> List[Dict[str, Any]]:
    """Contact cycles (stroke, pat, peck ...) whose end travels too little to read: measured on the solved
    frames against ``aim.cycle_min_px`` (a share of the actor's head height)."""
    from src.gallery.visuals import aim as AIM
    out = []
    for s in ch.segs:
        aim = getattr(s, "aim_beat", None)
        got = getattr(s, "cycle_travel", None)
        if aim is None or got is None:
            continue
        need = AIM.cycle_min_px(ch)
        if got < need * C.CUTOUT_AIM_CYCLE_SLACK:
            out.append({"who": ch.id, "travel": got, "need": need, "t": s.t0, "t1": s.t1,
                        "own": bool(aim.cycle.get("_own")), "where": getattr(s, "where", ""),
                        "planned": AIM.planned_travel(aim, ch, s),
                        "then": aim.then if isinstance(aim.then, str) else "the cycle"})
    return out


def raise_rows(ch) -> List[Dict[str, Any]]:
    """Raises (to {"raise"}) with no arm angle that reads on this rig: the hand stays behind / over its head."""
    from src.gallery.visuals import aim as AIM
    out = []
    for s in ch.segs:
        aim = getattr(s, "aim_beat", None)
        if aim is None or not (getattr(aim, "raise_how", None) or aim.meet == "high") \
                or getattr(aim, "raise_reads", True):
            continue
        bx, by = AIM._base_rest(ch, "near")
        out.append({"who": ch.id, "t": s.t0, "t1": s.t1, "where": getattr(s, "where", ""),
                    "reach": AIM.reach_px(ch, "near"), "crown": ch.height_px() + ch.k * by})
    return out


def raise_text(r: Dict[str, Any]) -> str:
    why = (f"its arm ({r['reach']:.0f}px) is shorter than shoulder to crown ({r['crown']:.0f}px)"
           if r["reach"] < r["crown"] else
           f"its arm ({r['reach']:.0f}px) barely passes shoulder to crown ({r['crown']:.0f}px)")
    return (f"{r['who']}'s raised hand ({r['where']}) has no arm angle that reads: {why}, so a raised hand stays "
            "behind or over its head or crosses the face (the rig's proportions): raise it forward to shoulder "
            'height instead ({"ahead": 0.9, "up": 0.4}), or use a rig with longer arms')


def cycle_text(r: Dict[str, Any]) -> str:
    capped = r.get("planned") is not None and r["planned"] < r["need"] * C.CUTOUT_AIM_CYCLE_SLACK
    fix = ("your then amplitude (span / lift / size) is under it: raise it, or leave it out (the engine's default "
           "is lifted to the minimum)" if r["own"] else
           # The default's own size, not the body (was always "the body cannot follow")
           f"the default {r['then']} moves at most {r['planned']:.1f}px on this body (its size is a share of the "
           f"arm's reach, lifted at most {C.CUTOUT_AIM_CYCLE_MAX_GAIN:g}x; a big head asks more): give then a cycle "
           "of its own with a bigger lift / span / size, or another then" if capped else
           "the body cannot follow at that size (a stiff neck, a short arm): aim at a part it reaches more freely, "
           "give the actor a bigger scale, or another then")
    return (f"{r['who']}'s {r['then']} ({r['where']}) moves its end {r['travel']:.1f}px from the contact (needs "
            f"{r['need']:.1f}: {C.CUTOUT_AIM_CYCLE_MIN_TRAVEL:g} of its head height to read): {fix}")


# ── render report (the agent's own renders) ───────────────────────────────

def check(facts) -> List[Dict[str, Any]]:
    """Render report: a held thing out of its holder's grip, a thing let go in mid-air, a body that hides but shows
    (not met: what to change)."""
    poses = facts.cut.get("poses") or {}
    times = facts.cut.get("times") or []
    if not poses or not times:
        return []
    out: List[Dict[str, Any]] = []
    try:
        grips = grip_rows(facts.chars, poses, times)
        placed = placed_rows(facts.chars, poses, times)
        hides = hide_rows(facts.chars, poses, times)
    except Exception:  # noqa: BLE001  # one check never hides the rest of the report
        import logging
        logging.getLogger(__name__).warning("verb_check failed", exc_info=True)
        return []
    for g in grips:
        out.append({"kind": "grip", "class": "not_met", "t": [g["t"], g["t"]],
                    "text": f"{g['who']} slips out of {g['by']}'s {g['part']}: its grip point is {g['miss']:.0f}px "
                            f"off {g['who']} at {g['t']:.2f}s (at most {g['ok']:.0f}): the engine's attach: tell "
                            "the user"})
    from src.gallery.visuals import aim as AIM
    from src.gallery.visuals import verb_reads as RD
    for ch in facts.chars.values():
        for r in raise_rows(ch):
            out.append({"kind": "pose", "class": "not_met", "t": [r["t"], r["t1"]],
                        "text": "raise does not read: " + raise_text(r)})
        for s in ch.segs:
            x = AIM.touch_text(ch, s, facts.chars) if getattr(s, "lands", None) is not None else None
            if x:
                out.append({"kind": "reach", "class": "not_met", "t": [s.t0, s.t1], "text": x})
        for r in RD.layer_rows(ch):
            out.append({"kind": "gesture", "t": [r["t0"], r["t1"]], "text": RD.layer_text(r)})
        for r in cycle_rows(ch):
            out.append({"kind": "gesture", "class": "not_met", "t": [r["t"], r["t1"]],
                        "text": "cycle does not read: " + cycle_text(r)})
    for r in hides:
        out.append({"kind": "hide", "class": "not_met", "t": [r["t"], r["t"]], "text": hide_text(r)})
    for p in placed:
        out.append({"kind": "grip", "class": "not_met", "t": [p["t"], p["t"]], "text": placed_text(p)})
    return out


def placed_text(p: Dict[str, Any]) -> str:
    if p["up"] > 0:
        return (f"{p['who']} is let go by {p['by']} at {p['t']:.2f}s {p['up']:.0f}px above its ground line and stays "
                "in the air: put it down lower (a reach to its ground / a surface), or release drop (it falls)")
    return (f"{p['who']} is let go by {p['by']} at {p['t']:.2f}s drawn {-p['up']:.0f}px under its ground line: put "
            "it down higher (the reach ends on its ground, not below it)")


def _register() -> None:
    from src.gallery.visuals import render_report as RR
    RR.register_check(check)


_register()


# ── the review cast and strip ─────────────────────────────────────────────

def _entry(verb: str) -> Dict[str, Any]:
    from src.gallery.visuals import verbs as VB
    e = VB.find(verb)
    if e is None:
        raise ValueError(f"no verb {verb!r}; the table has {', '.join(VB.names()) or 'none'}"
                         + (f" (left out: {'; '.join(VB.problems()[:3])})" if VB.problems() else ""))
    return e


def _pack(item: str) -> Dict[str, Any]:
    from src.gallery.visuals import assets as AS
    if "/" in item:
        return AS.pack_rig(item) or {}
    styles = AS.styles_of(item)
    return AS.pack_rig(f"{styles[0]}/{item}") if styles else {}


@functools.lru_cache(maxsize=None)
def stock_actor(body: str, plan: str = "") -> str:
    """The review's item for a body, or for one plan of it (the first library item drawn so)."""
    from src.gallery.visuals import assets as AS
    own = C.VERB_DEMO_ACTORS[body]
    if not plan or AS.plan_of(_pack(own)) == plan:
        return own
    for i in sorted({r["id"] for r in AS.rows()}):
        rig = _pack(i)
        if rig.get("kind") == body and AS.plan_of(rig) == plan:
            return i
    return own


def review_rows(entry: Dict[str, Any]) -> List[str]:
    """The review strip's rows: each body the verb suits, "body/plan" where the stock actor's own plan is left out or
    only some plans were added (``for_plans``)."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import verbs as VB
    out = []
    kinds = list(entry.get("bodies") or ()) or (entry.get("clip") or {}).get("for") or list(C.VERB_BODIES)
    for b, plans in VB.plans_for(entry).items():
        stock = AS.plan_of(_pack(C.VERB_DEMO_ACTORS[b])) if plans != ("",) else ""
        if stock in plans:
            out.append(b)
        if stock not in plans or b not in kinds:
            more = [f"{b}/{p}" for p in plans if p != stock]
            out += more[:1] if b in kinds else more
    return out


def _item_out(entry: Dict[str, Any], body: str, rig: Dict[str, Any]) -> bool:
    """The verb names this very item in ``not_plans``."""
    from src.gallery.visuals import motions as M
    spec = (entry.get("bodies") or {}).get(body) or entry.get("clip") or {}
    return bool(M.left_out({"not_plans": M.item_refs(spec.get("not_plans"))}, rig))


def item_row(entry: Dict[str, Any], item: str) -> Tuple[str, str]:
    """(the review row ``item`` plays, "") or ("", why the verb does not suit it)."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import verbs as VB
    style, _, name = item.rpartition("/")
    known = {(r["style"], r["id"]) for r in AS.rows()}
    rig = _pack(item) if (style, name) in known or (not style and any(i == name for _s, i in known)) else {}
    if not rig:
        return "", f"no library item {item!r}" + AS.unknown_note(item)
    body, plan = VB.body_of(rig), AS.plan_of(rig)
    plans = VB.plans_for(entry)
    if _item_out(entry, body, rig):
        return "", f"the verb leaves {item} out"
    if body not in plans:
        return "", f"{item} is a {VB._noun(rig)}; the verb suits {', '.join(plans)}"
    if plans[body] != ("",) and plan not in plans[body]:
        return "", f"{item} is a {body}/{plan}; the verb leaves that plan out"
    stock = AS.plan_of(_pack(C.VERB_DEMO_ACTORS[body]))
    return body if plan in ("", stock) else f"{body}/{plan}", ""


# ── the non-stock cast ────────────────────────────────────────────────────

def _proportions(rig: Dict[str, Any]) -> Dict[str, float]:
    """Drawn proportions at rest: legs, tail and head as shares of the height, trunk (no tail, wings) length over
    height, cm (real height)."""
    from src.gallery.visuals import rigs as R
    x0, y0, x1, y1 = R.rest_bounds(rig)
    h = max(1e-6, y1 - y0)
    T = R.pose_transforms(rig, {})

    def box(want) -> Optional[Tuple[float, float, float, float]]:
        pts = [R.apply(T[p["id"]], *q) for p in rig["parts"] if want(p["std"] or p["id"])
               for d, _closed in R._all_points(p["drawing"]) for q in d]
        return (min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts)) \
            if pts else None
    out: Dict[str, float] = {}
    hips = [-p["joint"][1] / h for p in rig["parts"] if (p["std"] or p["id"]).startswith("leg_upper")]
    if hips:
        out["legs"] = max(hips)
    head, tail = box(lambda n: n == "head"), box(lambda n: n.startswith("tail"))
    trunk = box(lambda n: not n.startswith(("tail", "wing", "fin")))
    if head:
        out["head"] = (head[3] - head[1]) / h
    if tail:
        out["tail"] = math.hypot(tail[2] - tail[0], tail[3] - tail[1]) / h
    if trunk:
        out["trunk"] = (trunk[2] - trunk[0]) / h
    cm = ((rig.get("asset") or {}).get("size_cm") or {}).get("h")
    if cm and cm >= C.VERB_CAST_MIN_CM:
        out["cm"] = float(cm)
    return out


@functools.lru_cache(maxsize=1)
def _measured() -> List[Tuple[str, str, str, Dict[str, float]]]:
    """(pack, body, plan, proportions) of every library pack with a body plan for verbs."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import verbs as VB
    out = []
    for name in sorted(f"{r['style']}/{r['id']}" for r in AS.rows()):
        rig = AS.pack_rig(name)
        body = VB.body_of(rig) if rig else ""
        if body:
            out.append((name, body, AS.plan_of(rig), _proportions(rig)))
    return out


def review_cast(entry: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    """``--cast``: [(pack, its traits, body)]: per body the verb suits, the library's extremes (VERB_CAST) among the
    plans it is made for; a trait hardly off the median is left out."""
    import statistics
    from src.gallery.visuals import verbs as VB
    from src.gallery.visuals import motions as M
    out: List[Tuple[str, str, str]] = []
    for body, plans in VB.plans_for(entry).items():
        spec = (entry.get("bodies") or {}).get(body) or entry.get("clip") or {}
        less = set(M.item_refs(spec.get("not_plans")))
        got: Dict[str, List[str]] = {}
        for trait, key, sign in C.VERB_CAST:
            of = [(m[key], n) for n, b, p, m in _measured() if b == body and p in plans and key in m
                  and not less & {n, n.rpartition("/")[2]}]
            if not of:
                continue
            v, name = max(of, key=lambda x: (sign * x[0], x[1] in got, x[1]))
            mid = statistics.median(x[0] for x in of)
            if max(v, mid) >= C.VERB_CAST_APART * min(v, mid):
                got.setdefault(name, []).append(trait)
        out += [(n, ", ".join(t), body) for n, t in got.items()]
    return out


def style_rows(entry: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    """[(row name, body, pack)]: a step verb's biped review actor in every style of VERB_ROW_STYLES but its stock one
    (the same steps meet other proportions)."""
    from src.gallery.visuals import assets as AS
    if "biped" not in (entry.get("bodies") or {}) or "biped" not in review_rows(entry):
        return []
    who = stock_actor("biped")
    has = AS.styles_of(who)
    return [(f"biped, {st}", "biped", f"{st}/{who}") for st in C.VERB_ROW_STYLES if st in has and st != has[0]]


def _row_label(body: str) -> str:
    b, _, plan = body.partition("/")
    return C.VERB_BODY_LABELS[b] + (f", {plan}" if plan else "")


def demo(verb: str, body: str, item: str = "", partner: str = "") -> Dict[str, Any]:
    """The review call for one body plan (a ``review_rows`` name): {"characters", "beats", "focus"} (a walk to reach
    first when the verb goes to something and its own steps do not walk); ``item`` / ``partner`` swap the actor /
    the target. An ``item`` of one style plays with a cast of that style where the library has it."""
    from src.gallery.visuals import verbs as VB
    e = _entry(verb)
    body, _, plan = body.partition("/")
    if body not in VB.bodies_of(e) or (plan and plan not in C.ASSET_PLANS.get(body, ())):
        raise ValueError(f"{verb} suits {', '.join(VB.bodies_of(e))}, not {body + ('/' + plan if plan else '')}")
    d = {**{k: x for k, x in (e.get("demo") or {}).items() if k != "bodies"},
         **(((e.get("bodies") or {}).get(body) or {}).get("demo") or {}),
         **((e.get("demo") or {}).get("bodies", {}).get(body) or {})}
    view = d.get("view") or {}
    actor = item or stock_actor(body, plan)
    style = item.partition("/")[0] if "/" in item else ""
    me = {"id": "a", "rig": actor, "at": C.VERB_DEMO_AT[0], "facing": "right", "blink": False, "vary": False}
    cast = [me]
    beat: Dict[str, Any] = {"who": "a", "do": verb}
    pre: List[Dict[str, Any]] = []
    steps = ((e.get("bodies") or {}).get(body) or {}).get("steps") or []
    walks = bool(steps) and steps[0].get("do") in ("walk", "run", "hop")
    if e["needs"] in ("target", "partner"):
        tgt = _in_style(partner or d.get("target") or actor, style)
        t = {"id": "b", "rig": tgt, "at": C.VERB_DEMO_AT[1], "facing": "left", "blink": False, "vary": False}
        if view.get("target") and not partner:
            t["view"] = view["target"]
        if d.get("on"):  # raised on something: carried by it, reached for over its edge
            s = {"id": "t", "rig": _in_style(d["on"], style), "at": t["at"], "facing": t["facing"]}
            cast.append({**s, "view": view["on"]} if view.get("on") else s)
            t["attach"] = {"to": "t", "part": "body", "point": "top"}
        cast.append(t)
        beat["to"] = "b"
        if not walks:
            pre.append({"who": "a", "do": "walk", "to": "b", "gap": "reach"})
    clip = e.get("clip") or {}
    if (clip.get("travel") or 0) > 0 and clip.get("kind", "cycle") == "cycle":
        beat["to"] = C.VERB_DEMO_AT[1]
    import json as _json
    if e["needs"] == "prop" or (d.get("prop") and ("$what" in _json.dumps(steps) or d.get("holds"))):
        p = {"id": "p", "rig": _in_style(d.get("prop") or "package", style), "at": C.VERB_DEMO_AT[2]}
        if view.get("prop"):
            p["view"] = view["prop"]
        if d.get("holds") in ("actor", "target") and (d["holds"] == "actor" or len(cast) > 1):
            p["attach"] = {"to": "a" if d["holds"] == "actor" else "b", "part": "grip"}
        cast.append(p)
        beat["what"] = "p"
    cast, W = _apart(cast, _stage_of(steps, len(cast)))
    return {"characters": cast, "beats": pre + [beat], "focus": [c["id"] for c in cast], "width": W}


def _in_style(item: str, style: str) -> str:
    """``item`` as ``style/item`` where the library has it so (a name with a style keeps it)."""
    from src.gallery.visuals import assets as AS
    return f"{style}/{item}" if style and "/" not in item and style in AS.styles_of(item) else item


def _stage_of(steps: Sequence[Dict[str, Any]], n: int) -> str:
    """"back": the actor takes the thing and then goes to the target with it: the thing lies on the far side from the
    target; "run_up": it rushes at the target (a run, or a travelling clip after a wind-up); "" neither."""
    mine = [s for s in steps if s.get("who") in (None, "$actor") and "state" not in s]
    goes = [s.get("to") for s in mine if s.get("to") in ("$what", "$target")]
    if n > 2 and "$what" in goes and "$target" in goes[goes.index("$what"):]:
        return "back"
    stood = False
    for s in mine:
        do = s.get("do")
        if s.get("to") != "$target":
            stood = True
        elif do in ("run", "gallop") or (stood and isinstance(do, dict) and (do.get("travel") or 0) > 0):
            return "run_up"
        elif s.get("facing") != "$target":
            stood = False
    return ""


_APART: Dict[str, Tuple[Dict[str, int], int]] = {}


def _apart(cast: List[Dict[str, Any]], stage: str = "") -> Tuple[List[Dict[str, Any]], int]:
    """(the cast, stage width): a target or prop the actor stands too near moved off: at least the actor's reach free
    between their outlines at rest (a walk never backs off); ``stage`` (``_stage_of``): "run_up" more room, "back" the
    target behind the actor, the prop ahead. A held thing starts in its holder's grip."""
    free = [c for c in cast[1:] if "attach" not in c]
    W = C.VERB_DEMO_STAGE[0]
    if not free:
        return cast, W
    key = repr([stage] + [(c["id"], c["rig"], c["at"], c.get("facing", "")) for c in [cast[0]] + free])
    if key not in _APART:
        from src.gallery.visuals import aim as AIM
        from src.gallery.visuals import rigs as R
        chars = play({"characters": [cast[0]] + free, "beats": []})["chars"]

        def side(c, d: int, faces: str = "") -> float:
            ch = chars[c["id"]]
            x0, _y0, x1, _y1 = R.rest_bounds(ch.rig)
            return ch.k * (x1 if ((faces or c.get("facing")) == "left") == (d < 0) else -x0)
        at = {}
        if "a" in chars:
            me, reach = cast[0], AIM.reach_px(chars["a"])
            long = side(me, 1) + side(me, -1)
            mine = me["at"]
            free = [c for c in free if c["id"] in chars]
            if stage == "back":
                b = next((c for c in free if c["id"] == "b"), None)
                if b is not None:
                    at["b"] = math.ceil(side(b, -1, "right") + 10)
                    mine = at["a"] = math.ceil(at["b"] + side(b, 1, "right") + reach + side(me, -1))
                reach += C.VERB_DEMO_RUN_UP * long
            elif stage == "run_up":
                mine = at["a"] = math.ceil(side(me, -1) + 10)
                reach = max(reach, C.VERB_DEMO_RUN_UP * long)
            need = mine + side(me, 1) + reach
            for c in free:
                if c["id"] not in at:
                    at[c["id"]] = max(c["at"], math.ceil(need + side(c, -1)))
            if stage:
                W = max(W, math.ceil(max(at[c["id"]] + side(c, 1) for c in free) + 10))
        _APART[key] = at, W
    at, W = _APART[key]
    for c in cast:
        c["at"] = at.get(c["id"], c["at"])
        if stage == "back" and c["id"] == "b" and c["id"] in at:
            c["facing"] = "right"
    return cast, W


@contextlib.contextmanager
def _captured() -> Iterator[Dict[str, Any]]:
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import depth as DEPTH
    got: Dict[str, Any] = {}
    with _CAPTURE:
        orig, orig_plan = CU.all_frames_of, DEPTH.plan

        def plan(order, duration, unit):
            out, keys = orig_plan(order, duration, unit)
            got["depth"] = [c.id for c in out], dict(keys or {})
            return out, keys

        def cap(chars, times, dt):
            out, loop = orig(chars, times, dt)
            if "frames" not in got:
                got.update(chars=chars, frames=out, times=list(times))
            return out, loop
        CU.all_frames_of, DEPTH.plan = cap, plan
        try:
            yield got
        finally:
            CU.all_frames_of, DEPTH.plan = orig, orig_plan


def _base(W: int, H: int) -> Dict[str, Any]:
    return {"recipe": "cutout", "width": W, "height": H, "scenery": "none", "captions": False, "camera": False,
            "background": "#ffffff", "fps": C.VERB_DEMO_FPS}


def play(call: Dict[str, Any]) -> Dict[str, Any]:
    """Render the review call once (a still) and keep every character's frames."""
    from src.gallery.visuals import render
    errors: List[str] = []
    notes: List[str] = []
    W, H = call.get("width") or C.VERB_DEMO_STAGE[0], C.VERB_DEMO_STAGE[1]
    spec = {**_base(W, H), "characters": copy.deepcopy(call["characters"]), "beats": copy.deepcopy(call["beats"]),
            "still": 0.1}
    with _captured() as got:
        try:
            v = render("recipe", spec, fmt="png", scale=0.25)
            notes = list(getattr(v, "notes", None) or [])
        except Exception as exc:  # the engine refused the call: that is the finding
            errors.append(str(exc).split("\n\nReference")[0][:600])
    return {"depth": got.get("depth"), "chars": got.get("chars") or {}, "frames": got.get("frames") or {}, "times": got.get("times") or [],
            "errors": errors, "notes": notes}


def _own_beats(chars: Dict[str, Any], verb: str) -> List[Any]:
    """The beats of the verb itself, in time order (the walk up to it and the idle after it left out)."""
    name = _entry(verb)["name"]
    return sorted((s for c in chars.values() for s in c.segs if not s.idle
                   and (getattr(getattr(s, "where", None), "verb", "") == name
                        or ((s.clip or {}).get("name") == name and s.clip.get("builtin")))), key=lambda s: s.t0)


def moments(got: Dict[str, Any], verb: str, n: int) -> List[float]:
    """``n`` times that show the verb: only its own beats (and what it threw, until it lands); one for a walk up to
    the thing, the rest over what it does, closer where the cast moves more (a looping clip: evenly over one loop),
    its peak (farthest from how it starts and ends) and its end among them; each still a pose unlike the others (a
    motion that repeats is never caught at one phase only)."""
    chars, frames, times = got["chars"], got["frames"], got["times"]
    mine = _own_beats(chars, verb)
    actor = chars.get("a")
    acts = [s for s in mine if actor is not None and s in actor.segs and not s.additive]
    if not acts or n < 2:
        return []
    t0, t1 = min(s.t0 for s in mine), max(s.t1 for s in mine)
    if max(mine, key=lambda s: s.t1).clip["kind"] == "cycle":
        t1 += C.CUTOUT_BLEND_SECONDS  # no end pose of its own: where it leaves the body
    t1 = min(max([t1] + [e["t1"] for c in chars.values() for e in getattr(c, "attach_events", None) or ()
                         if e.get("flight") and t0 <= e["t0"] <= t1 + 1e-6]), times[-1])
    lead = t0
    for s in acts[:-1]:
        if not (s.moves and s.clip["kind"] == "cycle" and s.clip.get("builtin")) or getattr(s.where, "main", False):
            break
        lead = s.t1
    dt = times[1] - times[0] if len(times) > 1 else 0.05
    out = [(t0 + lead) / 2] if lead > t0 + dt else []
    m = n - len(out)
    a, b, loop = lead, t1, False
    one = acts[0]
    if len(acts) == 1 and one.clip["kind"] == "cycle" and one.rate > 0 and one.t1 - one.t0 > 1.0 / one.rate:
        a = (one.t0 + one.t1) / 2 - 0.5 / one.rate
        b, loop = a + 1.0 / one.rate, True
    peak = _peak(actor, frames["a"], times, a, b)
    rest = _phases(actor, frames["a"], times, a, b, m, peak) if loop else _spread(got, a, b, m)
    if peak is not None:
        near = min(range(m if loop or m < 2 else m - 1), key=lambda k: abs(rest[k] - peak))
        rest[near] = peak
    if not loop and m > 1:
        rest[-1] = max(a, b - dt)
    return sorted(out + _with_turn(got, a, b, sorted(rest)))


def _turn_at(ch, fr) -> float:
    """Which way the body's root is turned on the stage (deg)."""
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    T = fr["T"][ch.rig["parts"][0]["id"]]
    (x0, y0), (x1, y1) = (CU._stage_pt(ch, fr, *R.apply(T, *q)) for q in ((0.0, 0.0), (0.0, -10.0)))
    return math.degrees(math.atan2(x1 - x0, y0 - y1))


def _with_turn(got: Dict[str, Any], a: float, b: float, ts: List[float]) -> List[float]:
    """``ts`` with the far end of a short turn of a held or used thing among them (a cup tipped), in place of the
    still nearest to it; the last still stays."""
    chars, frames, times = got["chars"], got["frames"], got["times"]
    idx = [i for i, t in enumerate(times) if a - 1e-6 <= t <= b + 1e-6]
    if len(ts) < 3 or len(idx) < 3:
        return ts
    best = None
    for cid, ch in chars.items():
        if ch.rig.get("kind") not in C.VERB_THING_KINDS or not frames.get(cid):
            continue
        turn = {i: _turn_at(ch, frames[cid][i]) for i in idx}
        off = {i: abs((v - turn[idx[0]] + 180.0) % 360.0 - 180.0) for i, v in turn.items()}
        far = max(off.values())
        shown = max(off[min(idx, key=lambda i: abs(times[i] - t))] for t in ts)
        if far - shown >= C.VERB_TURN_READS_DEG and (best is None or far - shown > best[0]):
            top = [i for i in idx if off[i] >= 0.95 * far]
            best = far - shown, float(times[top[len(top) // 2]])
    if best is None:
        return ts
    near = min(range(len(ts) - 1), key=lambda k: abs(ts[k] - best[1]))
    return sorted(ts[:near] + [best[1]] + ts[near + 1:])


def _joints(ch, fr) -> List[Tuple[float, float]]:
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    return [CU._stage_pt(ch, fr, *R.apply(fr["T"][q["id"]], *q["joint"])) for q in ch.rig["parts"]]


def _own_pose(ch, fr, t: float) -> List[Tuple[float, float]]:
    x, y = ch.pos_at(t)
    return [(px - x, py - y) for px, py in _joints(ch, fr)]


def _pose_gap(p, q) -> float:
    return sum(math.dist(u, v) for u, v in zip(p, q))


def _phases(ch, frs: List[Dict[str, Any]], times: Sequence[float], a: float, b: float, m: int,
            first: Optional[float]) -> List[float]:
    """``m`` times in a..b whose poses differ most from each other (``first`` among them)."""
    idx = [i for i, t in enumerate(times) if a - 1e-6 <= t <= b + 1e-6]
    if len(idx) <= m:
        return [a + (k + 0.5) * (b - a) / m for k in range(m)]
    poses = {i: _own_pose(ch, frs[i], times[i]) for i in idx}
    got = [min(idx, key=lambda i: abs(times[i] - (a if first is None else first)))]
    while len(got) < m:
        got.append(max((i for i in idx if i not in got), key=lambda i: min(_pose_gap(poses[i], poses[j]) for j in got)))
    return sorted(float(times[i]) for i in got)


def _spread(got: Dict[str, Any], a: float, b: float, m: int) -> List[float]:
    """``m`` times in a..b at even steps of (half) the clock and (half) the way the cast's joints go, each moved
    within its step to the actor's pose least like the ones before."""
    times = got["times"]
    idx = [i for i, t in enumerate(times) if a - 1e-6 <= t <= b + 1e-6]
    if len(idx) < 3:
        return [a + (k + 0.5) * (b - a) / m for k in range(m)]
    way = [0.0]
    casts = [(got["chars"][c], f) for c, f in got["frames"].items()]
    last = [_joints(ch, f[idx[0]]) for ch, f in casts]
    for i in idx[1:]:
        now = [_joints(ch, f[i]) for ch, f in casts]
        way.append(way[-1] + sum(sum(math.dist(p, q) for p, q in zip(u, v)) / max(1, len(u))
                                 for u, v in zip(last, now)))
        last = now
    T0, span = times[idx[0]], max(1e-6, times[idx[-1]] - times[idx[0]])
    share = [0.5 * (times[i] - T0) / span + 0.5 * (w / way[-1] if way[-1] > 0 else (times[i] - T0) / span)
             for i, w in zip(idx, way)]
    out: List[int] = []
    poses: List[Any] = []
    for k in range(m):
        near = [i for i, s in zip(idx, share) if abs(s - (k + 0.5) / m) <= 0.3 / m and i not in out] or \
            [idx[min(range(len(idx)), key=lambda j: abs(share[j] - (k + 0.5) / m))]]
        of = {i: _own_pose(got["chars"]["a"], got["frames"]["a"][i], times[i]) for i in near}
        best = max(near, key=lambda i: min((_pose_gap(of[i], p) for p in poses), default=0.0))
        out.append(best)
        poses.append(of[best])
    return [float(times[i]) for i in out]


def _peak(ch, frs: List[Dict[str, Any]], times: Sequence[float], a: float, b: float) -> Optional[float]:
    """When in a..b the body is farthest from both its first and its last pose there (height above the ground
    counts)."""
    idx = [i for i, t in enumerate(times) if a - 1e-6 <= t <= b + 1e-6]
    if len(idx) < 3:
        return None

    poses = [_own_pose(ch, frs[i], times[i]) for i in idx]
    far = [min(_pose_gap(p, poses[0]), _pose_gap(p, poses[-1])) for p in poses]
    k = max(range(len(far)), key=far.__getitem__)
    return float(times[idx[k]]) if far[k] > 0 else None


def measure(verb: str, body: str, item: str = "", partner: str = "", got: Optional[Dict[str, Any]] = None
            ) -> Dict[str, Any]:
    """Every check on the verb's review call for one body plan: {"verb", "body", "lines", "body_lines", "facts"
    (nothing to fix by itself)}; ``got``: its review call, played already."""
    from src.gallery.visuals import aim as AIM
    from src.gallery.visuals import motion_matrix as MM
    from src.gallery.visuals import pose_read as PR
    call = demo(verb, body, item, partner)
    got = got or play(call)
    out = {"verb": verb, "body": body, "lines": [], "body_lines": [], "facts": [], "t0": 0.0, "call": call,
           "cycle": None}
    for e in got["errors"]:
        e = " ".join(ln.strip().lstrip("- ") for ln in e.splitlines()
                     if ln.strip() and not ln.strip().startswith("Invalid cutout"))
        (out["body_lines"] if AIM.TOUCHING in e else out["lines"]).append(("body: " if AIM.TOUCHING in e else
                                                                         "error: ") + e)
    chars, frames, times = got["chars"], got["frames"], got["times"]
    if not frames:
        if not out["lines"] and not out["body_lines"]:
            out["lines"].append("error: no frames")
        return out
    mine = _own_beats(chars, verb)
    out["t0"] = min((s.t0 for s in mine), default=0.0)
    from src.gallery.visuals import aim as AIM
    cyc = next((s for s in mine if getattr(s, "aim_beat", None) is not None
                and s.aim_beat.cycle.get("path", "none") != "none"), None)
    if cyc is not None:
        a = cyc.aim_beat
        peak = {"tap": 0.5, "circle": 0.5, "line": 0.25}.get(a.cycle["path"],
                                                           0.25 if a.cycle.get("mode") == "rock" else 0.7)
        out["cycle"] = (cyc.t0 + AIM.in_seconds(cyc), float(a.cycle.get("period", 1.0)), peak, cyc.t1)
    out["lines"] += [f"note: {n}" for n in MM.missing_notes(got["notes"])]
    meant = _entry(verb).get("covers_eyes")
    if "a" in frames and not (meant is True or meant and body.partition("/")[0] in meant):
        hid = eyes_covered(chars["a"], frames["a"], times, [s for s in mine if s in chars["a"].segs])
        if hid > C.VERB_EYES_COVERED_TIME:
            out["facts"].append(f"eyes: its own limb covers its eyes for {hid:.0%} of the verb: turn the limb or the "
                                "head so they show, or covers_eyes true if that is the act")
    for cid in call["focus"]:
        ch = chars.get(cid)
        if ch is None or cid not in frames:
            continue
        stops: Dict[str, float] = {}  # where it arrives as near as its body gets: the hold after it is no other fault
        for r in contact_rows(ch):
            came = [s for s in ch.segs if not s.additive and s.t1 <= r["t"] - 1e-6] if r["t"] else []
            touching = bool(came) and getattr(max(came, key=lambda s: s.t1), "reach_touch", False)
            if touching and r["what"] == "arrives":
                stops[r["where"]] = r["miss"]
            elif r["what"] != "arrives" and r["miss"] <= stops.get(r["where"], -1.0) + _ok(ch):
                continue
            text = (f"contact: {cid} {r['what']} {r['miss']:.1f}px off its target at {r['t'] or 0:.2f}s "
                    f"(at most {r['ok']:.1f})")
            (out["body_lines"] if touching and r["what"] == "arrives" else out["lines"]).append(
                text + (" (stands touching: its body's limit)" if touching and r["what"] == "arrives" else ""))
        out["lines"] += [f"contact: {x}" for x in touch_rows(ch, chars)]
        out["lines"] += ["cycle: " + cycle_text(r) for r in cycle_rows(ch)]
        out["lines"] += [f"stand: {s.too_near}" for s in ch.segs if getattr(s, "too_near", None)]
        out["body_lines"] += ["body: " + raise_text(r) for r in raise_rows(ch)]
        for r in feet_rows(ch, frames[cid], times) + planted_rows(ch, [s for s in mine if s in ch.segs], frames[cid],
                                                                  times):
            out["lines"].append(f"feet: {cid}'s {r['end']} slides {r['share']:.1%} of its height by {r['t']:.2f}s")
        if ch.rig.get("kind") not in ("object", "plant", "vehicle"):
            out["lines"] += [f"pose: {cid}: {PR.fault_text(ch, f)}" for f in PR.measure(ch, frames[cid], times)][:3]
        out["lines"] += [f"joint limit: {cid} {x}" for x in limit_rows(ch, frames[cid], times)[:2]]
    seen = {c: ch for c, ch in chars.items() if c in frames}
    out["lines"] += [f"face: {PR.cross_text(r)}" for r in PR.cross_measure(seen, frames, times,
                                                                                  got.get("depth"))][:3]
    for r in overlap_rows({c: x for c, x in seen.items() if c in call["focus"]}, frames, times, out["t0"]):
        out["lines"].append(f"overlap: {r['a']} and {r['b']} are drawn over each other ({r['share']:.0%} of the "
                            f"smaller) at {r['t']:.2f}s: they hide each other; stop them touching, not stacked")
    out["lines"] += ["hide: " + hide_text(r) for r in hide_rows(seen, frames, times)]
    for g in grip_rows(chars, frames, times):
        out["lines"].append(f"grip: {g['who']} {g['miss']:.1f}px out of {g['by']}'s {g['part']} at {g['t']:.2f}s")
    for p in placed_rows(chars, frames, times):
        where = f"{p['up']:.0f}px above" if p["up"] > 0 else f"{-p['up']:.0f}px under"
        out["lines"].append(f"placed: {p['who']} let go {where} its ground at {p['t']:.2f}s")
    from src.gallery.visuals import verb_reads as RD
    out["lines"] += RD.lines({c: x for c, x in seen.items() if c in call["focus"]}, frames, times, mine, out["t0"],
                             _unreached(_entry(verb), body.partition("/")[0], seen.get("b")))
    return out


def _unreached(entry: Dict[str, Any], body: str, other) -> Optional[str]:
    """The part of the target the verb is at, when no step of the actor reaches for it or is carried onto it."""
    from src.gallery.visuals import verbs as VB
    mine = [s for s in ((entry.get("bodies") or {}).get(body) or {}).get("steps") or []
            if s.get("who") in (None, "$actor") and "state" not in s]
    if other is None or not mine or any(s.get("do") in C.CUTOUT_AIM_CLIPS or s.get("attach") for s in mine):
        return None
    return VB._part_for(entry, other.rig, body) or None


def limit_rows(ch, frs: List[Dict[str, Any]], times: Sequence[float]) -> List[str]:
    """Joints past their limits during the character's action beats (one line per joint)."""
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    lims = R.joint_limits(ch.rig)
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    spans = [(s.t0, s.t1) for s in ch.segs if getattr(s, "aim_beat", None) is not None]
    out, seen = [], set()
    for i, t in enumerate(times):
        if not any(a <= t <= b for a, b in spans):
            continue
        T = frs[i]["T"]
        for pid, (lo, hi, _s) in lims.items():
            par = by_id[pid]["parent"]
            if not par or pid in seen:
                continue
            rot = CU._wrap180(T[pid][1] - T[par][1]) - by_id[pid]["rest"]
            mid = (lo + hi) / 2
            rot = ((rot - mid + 180.0) % 360.0) - 180.0 + mid
            if rot < lo - C.MOTION_MATRIX_LIMIT_SLACK or rot > hi + C.MOTION_MATRIX_LIMIT_SLACK:
                out.append(f"{pid} {rot:.0f} deg at {t:.2f}s (range {lo:.0f}..{hi:.0f})")
                seen.add(pid)
    return out


def _box_of(got: Dict[str, Any], ts: Sequence[float], who: Sequence[str]) -> Optional[Tuple[float, ...]]:
    """The stage box round these bodies at every one of ``ts``."""
    from src.gallery.visuals import cutout as CU
    from src.gallery.visuals import rigs as R
    times = got["times"]
    pts = []
    for t in ts:
        i = min(range(len(times)), key=lambda k: abs(times[k] - t))
        for cid in who:
            ch, fr = got["chars"][cid], got["frames"][cid][i]
            pts += [CU._stage_pt(ch, fr, *R.apply(fr["T"][p["id"]], *q)) for p in ch.rig["parts"]
                    for d in (p["drawing"], p["swaps"].get((fr["pose"].get(p["id"]) or {}).get("swap") or "")) if d
                    for poly, _closed in R._all_points(d) for q in poly]
    if not pts:
        return None
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def _view(got: Dict[str, Any], verb: str, ts: Sequence[float], drawn: Optional[Tuple[float, ...]]
          ) -> Optional[Tuple[float, ...]]:
    """The stage box a row shows: the whole cast and all that is drawn round it (``drawn``: a splash is higher than
    its rig); where the actor is small in that, the acting bodies and what is no bigger than them, and only the near side of
    a far bigger one."""
    from src.gallery.visuals import rig_render as RR
    ids = [c for c in got["chars"] if got["frames"].get(c)]
    cast = _box_of(got, ts, ids)
    if cast is None:
        return None
    whole = tuple(f(a, b) for f, a, b in zip((min, min, max, max), cast, drawn or cast))
    tall = max(1e-6, whole[3] - whole[1])
    pad = max(C.VERB_STRIP_PAD * max(whole[2] - whole[0], tall), 4.0)
    box = whole
    one = [_box_of(got, [t], ["a"]) for t in ts] if "a" in ids else []
    high = max((b[3] - b[1] for b in one if b), default=tall)
    if high < C.VERB_STRIP_ACTOR_MIN * tall:
        mine = _own_beats(got["chars"], verb)
        size = {c: max(b[2] - b[0], b[3] - b[1]) for c in ids for b in [_box_of(got, ts[:1], [c])]}
        acting = ["a"] + [c for c in ids if c != "a" and (size[c] <= size["a"] * 1.5 or (
            size[c] <= size["a"] * C.VERB_STRIP_PARTNER_MAX and any(s in got["chars"][c].segs for s in mine)))]
        near = _box_of(got, ts, acting)
        pad = C.VERB_STRIP_ACTOR_PAD * high
        for b in (_box_of(got, ts, [c]) for c in ids if c not in acting):  # the side of a big one it acts at
            near = (max(min(near[0], b[0]), near[0] - size["a"]), near[1],
                    min(max(near[2], b[2]), near[2] + size["a"]), near[3])
        # what is drawn past the rigs (drops, bubbles) stays in
        rim = max(RR.outline_of(ch.rig, RR.options(ch.rig))[1] * ch.k for ch in (got["chars"][c] for c in ids))
        slack = max(0.1 * high, C.VERB_STRIP_DRAFT_PX + rim)
        box = tuple(w if abs(w - c) > slack else n for n, w, c in zip(near, whole, cast))
        box = (max(box[0], whole[0] - 4), max(box[1], whole[1] - 4), min(box[2], whole[2] + 4), min(box[3], whole[3] + 4))
    return box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad


def _scenes(call: Dict[str, Any], ts: Sequence[float], theme: str) -> List[Any]:
    """The review call's scene at each of ``ts``; the error text of one that fails."""
    from src.gallery.visuals.recipes import to_scene
    out: List[Any] = []
    for t in ts:
        spec = {**_base(call.get("width") or C.VERB_DEMO_STAGE[0], C.VERB_DEMO_STAGE[1]), "background": "none",
                "characters": copy.deepcopy(call["characters"]), "beats": copy.deepcopy(call["beats"]),
                "still": round(t, 3)}
        try:
            scene, _notes = to_scene("cutout", spec, theme)
            order = {n: i for i, n in enumerate(C.LAYER_NAMES)}  # one group: its children take no layer
            scene["elements"] = [{k: x for k, x in el.items() if k != "layer"} for el in sorted(
                scene["elements"], key=lambda el: order.get(el.get("layer") or C.LAYER_DEFAULT, 1))]
            out.append(scene)
        except Exception as exc:  # noqa: BLE001
            out.append(f"{t:.2f}s: {type(exc).__name__}: {str(exc)[:160]}")
    return out


def _zoomed(els: List[Dict[str, Any]], k: float) -> Dict[str, Any]:
    """``els`` scaled by k, in steps the scene takes (a frog fills a still too)."""
    from src.gallery.visuals import scene as SC
    most = SC._RANGE["scale"][1]
    out = {"type": "group", "x": 0, "y": 0, "origin": [0, 0], "scale": min(k, most), "children": els}
    return out if k <= most else _zoomed([out], k / most)


def _draw(scene: Dict[str, Any], box: Sequence[float], px: float, theme: str) -> Any:
    """``box`` of the scene on a transparent ground, ``px`` tall; the error text when it fails."""
    from PIL import Image
    from src.gallery.visuals import render
    x0, y0, x1, y1 = box
    k = min(px / (y1 - y0), C.VERB_STRIP_MAX_SIDE / (x1 - x0))
    spec = {**scene, "elements": [{"type": "group", "x": -x0 * k, "y": -y0 * k, "children": [
        _zoomed(copy.deepcopy(scene["elements"]), k)]}],
        "width": round((x1 - x0) * k), "height": round((y1 - y0) * k)}
    try:
        return Image.open(io.BytesIO(render("scene", spec, fmt="png", theme=theme).png)).convert("RGBA")
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {str(exc)[:160]}"


def _drawn_box(scenes: Sequence[Any], theme: str, W: float) -> Optional[Tuple[float, ...]]:
    """The stage box of everything drawn in these scenes (a small draft of a stage with a margin all round)."""
    H = float(C.VERB_DEMO_STAGE[1])
    x0, y0, x1, y1 = -0.25 * W, -H, 1.25 * W, 1.25 * H
    out = None
    for s in scenes:
        im = _draw(s, (x0, y0, x1, y1), C.VERB_DEMO_STAGE[1], theme) if not isinstance(s, str) else s
        b = im.getchannel("A").getbbox() if not isinstance(im, str) else None
        if b:
            k = im.height / (y1 - y0)
            b = (x0 + b[0] / k, y0 + b[1] / k, x0 + b[2] / k, y0 + b[3] / k)
            out = b if out is None else tuple(f(p, q) for f, p, q in zip((min, min, max, max), out, b))
    return out


def _colours(theme: str) -> Tuple[str, str, str]:
    """(ground, ink, fault)"""
    return (C.ASSET_SHEET_LIGHT, "#1e1a16", "#b3261e") if theme == "light" else (
        C.ASSET_SHEET_DARK, "#e8e4dc", "#ff8a80")


def _wrapped(text: str, font: Any, width: int) -> List[str]:
    out, line = [], ""
    for word in str(text).split():
        if line and font.getlength(f"{line} {word}") > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return out + [line]


def _times(verb: str, played: Dict[str, Any], m: Dict[str, Any], frames: int) -> List[float]:
    """When a row's stills are taken: ``moments``, or a contact cycle's contact and farthest in turn."""
    ts = moments(played, verb, frames) or [4.0 * (k + 0.5) / frames for k in range(frames)]
    if not m.get("cycle"):
        return ts
    t0 = m.get("t0", 0.0)
    t_in, per, peak, t1 = m["cycle"]
    got = [t0 + (t_in - t0) * 0.5]
    n = 0
    while len(got) < frames:
        t = t_in + per * (n // 2) + (per * peak if n % 2 else 0.0)
        if t >= t1:
            break
        got.append(t)
        n += 1
    ts = got + ts[len(got):] if len(got) < frames else got
    then = next((s for s in _own_beats(played["chars"], verb) if s.t0 >= t1 - 1e-6 and not s.additive
                 and s in played["chars"]["a"].segs), None)
    if then is not None:  # what follows the cycle
        ts[-1] = (then.t0 + then.t1) / 2
    return ts


def strip_row(verb: str, body: str, *, frames: int = C.VERB_STRIP_FRAMES, theme: str = "light", item: str = "",
              partner: str = "", check: bool = True, picture: bool = True, label: str = "") -> Tuple[Any, Dict[str, Any]]:
    """(one row of the strip or None, its ``measure``)."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import asset_sheet as SH
    call = demo(verb, body, item, partner)
    played = play(call)
    m = measure(verb, body, item, partner, played) if check else {
        "verb": verb, "body": body, "lines": [], "body_lines": [], "facts": [], "call": call}
    if not picture:
        return None, m
    ts = _times(verb, played, m, frames)
    scenes = _scenes(call, ts, theme)
    W = call["width"]
    drawn = _drawn_box(scenes, theme, W) if played["frames"] else None
    box = _view(played, verb, ts, drawn) if played["frames"] else None
    tile_h, most = C.VERB_STRIP_TILE_PX
    if box:
        own = max(b[3] - b[1] for b in (_box_of(played, [t], ["a"]) for t in ts)) if played["frames"].get("a") else 0
        tile_h = min(most, max(tile_h, round(C.VERB_STRIP_ACTOR_PX * (box[3] - box[1]) / max(1e-6, own))))
    ims = [s if isinstance(s, str) else _draw(s, box or (0, 0, W, C.VERB_DEMO_STAGE[1]), tile_h * 2, theme)
           for s in scenes]
    marks = [f"{t:.2f}s" for t in ts]
    if box and drawn and box[3] - box[1] < C.VERB_STRIP_ACTOR_MIN * (drawn[3] - drawn[1]):  # cropped: once the whole too
        k = len(ts) // 2
        if not isinstance(scenes[k], str):
            ims.insert(0, _draw(scenes[k], drawn, tile_h * 2, theme))
            marks.insert(0, f"{ts[k]:.2f}s, whole cast")
    lost = [im for im in ims if isinstance(im, str)]
    if lost and played["frames"]:
        m["lines"].append(f"error: {len(lost)} of {len(ims)} stills not drawn ({lost[0]})")
    tiles = [Image.new("RGBA", (tile_h, tile_h), (0, 0, 0, 0)) if isinstance(im, str) else im.resize(
        (max(1, round(im.width * tile_h / im.height)), tile_h), Image.LANCZOS) for im in ims]
    bg, ink, bad = _colours(theme)
    small, big = SH._font(12), SH._font(15)
    label_w = 230
    n_look = len(m["lines"]) + len(m["body_lines"])
    side = [(x, big, ink) for x in _wrapped(f"{verb} · {label or _row_label(body)}", big, label_w - 16)]
    side += [(x, small, ink) for x in _wrapped(f"actor {call['characters'][0]['rig']}" + (
        f", with {', '.join(str(c['rig']) for c in call['characters'][1:])}" if len(call["characters"]) > 1 else ""),
        small, label_w - 16)]
    side.append(("checks clear" if check and not n_look else (
        f"{n_look} to look at" + (f" ({len(m['body_lines'])} body limit)" if m["body_lines"] else "")
        if check else "pictures only"), small, ink if not n_look else bad))
    places, x, y = [], label_w, 8
    for tile in tiles:
        if x > label_w and x + tile.width > C.VERB_STRIP_WIDTH:
            x, y = label_w, y + tile_h + 24
        places.append((x, y))
        x += tile.width + 8
    width = max([900] + [p[0] + t.width + 8 for p, t in zip(places, tiles)])
    lines = [(w, bad if not ln.startswith(("body:", "eyes:")) else ink)
             for ln in m["lines"] + m["body_lines"] + m["facts"] for w in _wrapped(ln, small, width - 16)]
    foot = max(y + tile_h + 24, 8 + 20 * len(side))
    row = Image.new("RGB", (width, foot + 16 * len(lines) + 6), bg)
    d = ImageDraw.Draw(row)
    for k, (text, font, colour) in enumerate(side):
        d.text((8, 8 + 20 * k), text, fill=colour, font=font)
    for tile, (x, y), mark in zip(tiles, places, marks):
        row.paste(tile, (x, y), tile)
        d.text((x + 2, y + tile_h + 2), mark, fill=ink, font=SH._font(10))
    for k, (text, colour) in enumerate(lines):
        d.text((8, foot + 16 * k), text, fill=colour, font=small)
    return row, m


def compose(verb: str, rows: Sequence[Any], theme: str = "light", note: str = "", about: str = ""):
    """The strip: a title (``note``: a trial entry), the rows under each other."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import asset_sheet as SH
    bg, ink, _bad = _colours(theme)
    font = SH._font(16)
    width = max([900] + [r.width for r in rows])
    title = _wrapped(f"verb {verb}{f' ({note})' if note else ''}: {about or _entry(verb)['description']}", font, width - 16)
    top = 14 + 22 * len(title)
    sheet = Image.new("RGB", (width, top + sum(r.height for r in rows)), bg)
    d = ImageDraw.Draw(sheet)
    for k, text in enumerate(title):
        d.text((8, 8 + 22 * k), text, fill=ink, font=font)
    y = top
    for r in rows:
        sheet.paste(r, (0, y))
        d.line([(0, y), (width, y)], fill="#d6d0c4" if theme == "light" else "#3a3d44", width=1)
        y += r.height
    return sheet


def strip(verb: str, bodies: Optional[Sequence[str]] = None, *, frames: int = C.VERB_STRIP_FRAMES,
          theme: str = "light", item: str = "", check: bool = True, partner: str = ""):
    """One picture: a row per body plan (label, the findings), ``frames`` stills over the verb's own time (``moments``;
    one stage per row, sizes comparable within the row). Returns (image, {body: measure})."""
    rows, results = [], {}
    for body in _bodies(_entry(verb), bodies):
        row, results[body] = strip_row(verb, body, frames=frames, theme=theme, item=item, partner=partner, check=check)
        rows.append(row)
    return compose(verb, rows, theme), results


def _bodies(entry: Dict[str, Any], bodies: Optional[Sequence[str]]) -> List[str]:
    rows = review_rows(entry)
    return [r for b in bodies for r in ([x for x in rows if b in (x, x.partition("/")[0])] or [b])] if bodies else rows


# ── many verbs at once ────────────────────────────────────────────────────

def _review_one(job: Tuple[Any, ...]) -> Tuple[Any, ...]:
    try:
        return _matrix_one(job[1:]) if job[0] == "matrix" else strip_row(job[1], job[2], **job[3])
    except Exception as exc:  # noqa: BLE001  # one broken row never loses the others
        line = f"error: {type(exc).__name__}: {exc}"
        return (job[1], [line]) if job[0] == "matrix" else (
            None, {"verb": job[1], "body": job[2], "lines": [line], "body_lines": [], "facts": []})


def review(names: Sequence[str], *, bodies: Optional[Sequence[str]] = None, item: str = "", partner: str = "",
           frames: int = C.VERB_STRIP_FRAMES, theme: str = "light", check: bool = True, picture: bool = True,
           matrix: str = "plans", cast: bool = False, entries: Optional[Dict[str, Dict[str, Any]]] = None,
           workers: int = 0, styles: bool = False) -> Dict[str, Dict[str, Any]]:
    """Strips, checks and motion matrix of ``names`` in one process pool: {verb: {"rows": [(row name, picture,
    measure)], "matrix": {pack: findings}, "left_out": [why a row is not played]}}. ``matrix``: "" | "plans" (a pack
    per style and plan) | "all" (every pack); ``cast``: the non-stock cast instead of the stock actors; ``styles``:
    also the stock actors of a step verb in their other styles (``style_rows``); ``entries``: table entries on trial (not
    saved); ``workers``: rows and packs at once (0: ``jobs_default``)."""
    import json
    from src.gallery.visuals import verbs as VB
    from src.gallery.visuals.words import snake
    given = {snake(n): e for n, e in (entries or {}).items()}
    with trial(given) if given else contextlib.nullcontext():
        bad = [x for x in VB.problems() if x.split(":")[0] in given]
        if bad:
            raise ValueError("; ".join(bad))
        with open(C.VERBS_FILE, encoding="utf-8") as fh:
            raws = json.load(fh).get("verbs") or {}
        out: Dict[str, Dict[str, Any]] = {}
        jobs: List[Tuple[Any, ...]] = []
        into: List[Tuple[str, str, str]] = []
        tries: Dict[str, Dict[str, Any]] = {}
        for name in names:
            e = _entry(name)
            name = e["name"]
            got = out[name] = {"rows": [], "matrix": {}, "left_out": []}
            opts = {"frames": frames, "theme": theme, "partner": partner, "check": check, "picture": picture}
            suits = VB.plans_for(e)
            rows: List[Tuple[str, str, Dict[str, Any]]] = []
            if cast:
                rows = [(f"{pack}", body, {"item": pack, "label": f"{body}, {traits}"})
                        for pack, traits, body in review_cast(e)
                        if not bodies or body in {b.partition("/")[0] for b in bodies}]
            elif item:
                body, why = item_row(e, item)
                if why:
                    got["left_out"].append(why)
                elif bodies and not {body, body.partition("/")[0]} & set(bodies):
                    got["left_out"].append(f"{item} is a {body}, not {', '.join(bodies)}")
                else:
                    rows = [(body, body, {"item": item})]
            else:
                for b in _bodies(e, bodies):
                    kind, _, plan = b.partition("/")
                    if kind not in suits or (plan and plan not in suits[kind]):
                        got["left_out"].append(f"the verb does not suit {b}; it suits {', '.join(review_rows(e))}")
                    else:
                        rows.append((b, b, {}))
            if styles and not (cast or item):
                rows += [(key, body, {"item": pack, "label": key}) for key, body, pack in style_rows(e)
                         if not bodies or body in bodies]
            for key, body, more in rows:
                jobs.append(("row", name, body, {**opts, **more}))
                into.append((name, key, ""))
            if check and matrix and not (item or cast) and name in raws:
                extra, label, packs = _matrix_jobs(name, raws[name], matrix == "all")
                tries.update(extra)
                for pack, key in packs:
                    jobs.append(("matrix", pack, key))
                    into.append((name, pack, label.get(key, "")))
        with trial(tries) if tries else contextlib.nullcontext():
            lost = [x for x in VB.problems() if x.split(":")[0] in tries]
            if lost:
                raise ValueError("; ".join(lost))
            for (name, key, label), job, res in zip(into, jobs, _pooled(_review_one, jobs, workers or jobs_default())):
                if job[0] == "row":
                    out[name]["rows"].append((key, *res))
                elif res[1]:
                    out[name]["matrix"].setdefault(key, []).extend(label + x for x in res[1])
    return out


def jobs_default() -> int:
    """Rows and packs checked at once: a share of the cores this process may use."""
    import os
    cores = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    return max(1, min(C.VERB_CHECK_WORKERS_MAX, round(cores * C.VERB_CHECK_CORES)))


def full_adds(entry: Dict[str, Any], name: str) -> int:
    """How many packs ``matrix="all"`` plays past ``matrix="plans"``."""
    return len(_matrix_jobs(name, entry, True)[2]) - len(_matrix_jobs(name, entry)[2])


def _pooled(fn, jobs: Sequence[Any], workers: int) -> List[Any]:
    if workers > 1 and len(jobs) > 1:
        import multiprocessing as mp
        from src.gallery.visuals import cutout, motion_matrix, scene  # noqa: F401  # loaded once, before the fork
        with mp.get_context("fork").Pool(min(workers, len(jobs))) as pool:
            return pool.map(fn, jobs, chunksize=1)
    return [fn(j) for j in jobs]


# ── save gate: a verb's own clips join every pack's motion matrix ───────────────

def matrix_packs(kinds: Sequence[str], full: bool = False, clip: Optional[Dict[str, Any]] = None) -> List[str]:
    """Library packs a clip of these rig kinds plays on: one per style, kind and body plan (``full``: every one), with
    the ``for_plans`` of ``clip`` and without its ``not_plans``; the hand glyphs for "object"-kind clips the hand
    body plan takes."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import motions as M
    clip = clip or {}
    who = {"for": list(kinds), "for_plans": M.plan_refs(clip.get("for_plans") or [])[0],
           "not_plans": M.leave_refs(clip.get("not_plans") or [])[0]}
    got: Dict[Tuple[str, str, str], str] = {}
    out: List[str] = []
    for r in sorted(AS.rows(), key=lambda r: (r["style"], r["id"])):
        name = f"{r['style']}/{r['id']}"
        try:
            rig = AS.pack_rig(name)
        except Exception:  # noqa: BLE001
            continue
        if not M.suits(who, rig):
            continue
        if full:
            out.append(name)
            continue
        got.setdefault((r["style"], rig["kind"], AS.plan_of(rig)), name)
    return out if full else sorted(got.values())


@contextlib.contextmanager
def trial(entries: Dict[str, Dict[str, Any]]) -> Iterator[None]:
    """The verb table with ``entries`` in it, for this process only (a temp copy), so the matrix plays their clips
    before they are saved."""
    import json
    import os
    import tempfile
    from src.gallery.visuals import motions as M
    from src.gallery.visuals import verbs as VB
    from src.gallery.visuals.words import snake
    try:
        with open(C.VERBS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {"verbs": {}}
    data.setdefault("verbs", {}).update({snake(name): e for name, e in entries.items()})
    fd, path = tempfile.mkstemp(prefix="outis-verbs-trial-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    was = C.VERBS_FILE
    C.VERBS_FILE = path
    for name in entries:
        M.forget(name)
    try:
        VB.load(path)
        yield
    finally:
        C.VERBS_FILE = was
        for name in entries:
            M.forget(name)
        os.unlink(path)


def _matrix_one(args: Tuple[str, str]) -> Tuple[str, List[str]]:
    import copy as _copy
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import motion_matrix as MM
    from src.gallery.visuals import rigs as R
    pack, clip = args
    raw = AS.load(pack)
    rig, errs = R.validate_rig(_copy.deepcopy(raw))
    if errs or clip not in MM.applicable(rig):
        return pack, []
    return pack, MM.findings(MM.measure(raw, clip))


def _matrix_jobs(name: str, entry: Dict[str, Any], full: bool = False
                 ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str], List[Tuple[str, str]]]:
    """The verb's own clips on the motion matrix: (table entries to try, {entry: label}, [(pack, entry)]): a clip
    verb's on the packs of its ``for`` kinds (``matrix_packs``), a clip inside a step's ``do`` on the packs of its
    body plan (a partner's: of its own kinds), each played as the table would play it. Empty without clips."""
    from src.gallery.visuals import verbs as VB
    from src.gallery.visuals.words import snake
    clean, errs = VB.validate(name, entry, None, set(VB.names()) | {snake(name)})
    entries: Dict[str, Dict[str, Any]] = {}
    label: Dict[str, str] = {}
    jobs: List[Tuple[str, str]] = []
    if errs:
        return entries, label, jobs
    if clean.get("clip"):
        entries[clean["name"]] = entry
        clip = clean["clip"]
        jobs = [(p, clean["name"]) for p in matrix_packs(_rig_kinds(clip.get("for") or C.VERB_BODIES), full, clip)]
    for n, c in enumerate(VB.inline_clips(clean)):
        clip = c["clip"]
        kinds = (clip.get("for") or list(clip.get("by_kind") or ()) or _rig_kinds(C.VERB_BODIES)) if c["partner"] \
            else _rig_kinds(c["bodies"])
        key = f"{clean['name']}_{c['name']}_{n + 1}"
        less = list(clip.get("not_plans") or ()) + [f"{b}/{p}" if p in C.ASSET_PLANS.get(b, ()) else p for b in c["bodies"]
                                                    for p in c["not_plans"]]
        clip = {**clip, **({"not_plans": less} if less else {})}
        entries[key] = {"description": c["name"], "needs": "none", "clip": {
            **({"air": True} if c["carried"] else {}),  # goes up / onto the target: not on its own ground line
            **{k: v for k, v in clip.items() if k != "name"}, "for": kinds,
            **({"hold": False} if c["held_up"] else {})}}  # what it leans on holds the end pose, not its feet
        label[key] = f"{c['name']} ({'partner' if c['partner'] else '/'.join(c['bodies'])}): "
        jobs += [(p, key) for p in matrix_packs(kinds, full, clip)]
    return entries, label, jobs


def _rig_kinds(bodies: Sequence[str]) -> List[str]:
    """The rig kinds of these body plans (a hand glyph is an object)."""
    return [b for b in bodies if b != "hand"] + (["object"] if "hand" in bodies else [])


# ── the builder prompt ────────────────────────────────────────────────────

def prompt_template() -> str:
    """The ``## Prompt`` block of the actions guide (Manual/Agent/Guides/Making actions.md)."""
    import os
    import re
    path = os.path.join(C.MANUAL_SOURCE_DIR, C.MANUAL_AGENT_FOLDER, C.MANUAL_AGENT_GUIDES_FOLDER,
                        C.VERB_GUIDE_PAGE + ".md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"^## Prompt\s*\n.*?^```text\n(.*?)^```", text, re.S | re.M)
    if not m:
        raise ValueError(f"{C.VERB_GUIDE_PAGE}: no ## Prompt section with a ```text block")
    return m.group(1)


def prompt(verb: str, about: str = "", bodies: str = "") -> str:
    """The verb prompt filled for one verb (new or existing)."""
    import json
    from src.gallery.visuals import verbs as VB
    from src.gallery.visuals.words import snake
    name = snake(verb)
    have = VB.find(name)
    with open(C.VERBS_FILE, encoding="utf-8") as fh:
        example = json.dumps({"pet": json.load(fh)["verbs"]["pet"]}, ensure_ascii=False)
    fill = {
        "verb": name,
        "about": about or (have or {}).get("description") or "(say what the verb does)",
        "bodies": bodies or ", ".join(VB.bodies_of(have) if have else C.VERB_BODIES),
        "state": "existing verb: check and improve it" if have else "new verb",
        "plans": "; ".join(f"{b} ({C.VERB_DEMO_ACTORS[b]})" for b in C.VERB_BODIES),
        "cycles": ", ".join(C.CUTOUT_AIM_CYCLES), "paces": ", ".join(C.CUTOUT_AIM_PACES),
        "meets": ", ".join(C.CUTOUT_AIM_MEETS), "uses": ", ".join(C.CUTOUT_AIM_USES),
        "needs": ", ".join(C.VERB_NEEDS), "params": ", ".join(C.VERB_PARAMS),
        "verbs": ", ".join(VB.names()) or "none",
        "example": example,
    }
    return prompt_template().format(**fill)
