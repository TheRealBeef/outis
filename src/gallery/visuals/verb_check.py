"""Checks every verb gets, and the verb review strip.

Measured on the real engine's frames (never a stand-in):
  contact   a reach / give / pet stops short of its target on arrival, or drifts off it over the hold (px, the
            limit CUTOUT_AIM_MISS_PX x scale)
  grip      a held thing (on a hand, or gripped by a beat) has the holder's grip point (palm / mouth) off its
            drawn outline (px, same limit), frame by frame while held
  placed    a thing let go in place (release place) left hanging above its ground line
  feet      a planted foot / paw slides during an action beat (share of the height, MOTION_MATRIX_SLIP_MAX); the
            paw / foot that reaches is free
  pose      pose_read faults (limb over the face, legs as one, head off) left in the frames
  face      another body's limb or a held / thrown thing over a face (pose_read.cross_measure: one rule)
  body      the engine refused at touching distance (the body's limit: a fact, not a fault)

``grip_rows`` / ``placed_rows`` also run as render-report checks (registered below), so the agent's own renders say
it too. ``demo(verb, body)`` = the review cast for one body plan; ``measure(verb, body)`` = its findings; ``strip``
= one picture, a row per body plan (``scripts/dev/assets/asset_tool.py verbs``).
"""
from __future__ import annotations

import contextlib
import copy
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
            for i, t in enumerate(times):
                if not (e["t0"] + 1e-6 < t < e["t1"] - 1e-6) or frs[i].get("att") is None:
                    continue
                hf = frames[e["to"]][i]
                gx, gy = CU._stage_pt(holder, hf, *R.apply(hf["T"][part["id"]], *q))
                d = _dist_to(_polys_stage(ch, frs[i]), gx, gy)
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
            if worst[0] > C.MOTION_MATRIX_SLIP_MAX:
                out.append({"who": ch.id, "end": end, "share": worst[0], "t": worst[1]})
    return out


def overlap_rows(chars: Dict[str, Any], frames: Dict[str, List[Dict[str, Any]]], times: Sequence[float],
                 t0: float = 0.0) -> List[Dict[str, Any]]:
    """Two bodies (never a thing and the body that holds it at any time) drawn over each other past
    VERB_OVERLAP_SHARE of the smaller one from ``t0`` on: [{"a", "b", "share", "t"}] (worst per pair)."""
    import numpy as np
    from src.gallery.visuals import pose_read as PR
    ids = [c for c in chars if frames.get(c)]
    out = []
    for n, a in enumerate(ids):
        for b in ids[n + 1:]:
            ca, cb = chars[a], chars[b]
            if any(e.get("to") == b for e in getattr(ca, "attach_events", ()) or ()) or \
                    any(e.get("to") == a for e in getattr(cb, "attach_events", ()) or ()):
                continue  # a thing ever held / carried / caught by the other: never "drawn over" its holder
            worst = (0.0, 0.0)
            for i in PR._sample_idx(times):
                t = float(times[i])
                if t < t0 - 1e-6 or PR._holder(ca, t) == b or PR._holder(cb, t) == a:
                    continue
                pa = PR._stage_polys(ca, frames[a][i], [p["id"] for p in ca.rig["parts"]])
                pb = PR._stage_polys(cb, frames[b][i], [p["id"] for p in cb.rig["parts"]])
                if not pa or not pb:
                    continue
                xs = [q[0] for poly in pa + pb for q in poly]
                ys = [q[1] for poly in pa + pb for q in poly]
                k = 2.0 / max(1.0, min(ca.height_px(), cb.height_px()) / 48.0)
                box = (min(xs) - 1, min(ys) - 1, int((max(xs) - min(xs) + 2) * k) + 1,
                       int((max(ys) - min(ys) + 2) * k) + 1)
                ma, mb = PR._mask_of(pa, box, k), PR._mask_of(pb, box, k)
                small = min(int(ma.sum()), int(mb.sum()))
                share = float(np.logical_and(ma, mb).sum()) / small if small else 0.0
                if share > worst[0]:
                    worst = (share, t)
            if worst[0] > C.VERB_OVERLAP_SHARE:
                out.append({"a": a, "b": b, "share": worst[0], "t": worst[1]})
    return out


def contact_rows(ch) -> List[Dict[str, Any]]:
    """Aim beats that stop short on arrival or drift off over the hold."""
    out = []
    for s in ch.segs:
        aim = getattr(s, "aim_beat", None)
        if aim is None or aim.kind == "point":
            continue
        for what, miss, t in (("arrives", getattr(s, "aim_miss", 0.0), s.t1),
                              ("over the hold", getattr(s, "aim_hold_miss", 0.0), getattr(s, "aim_hold_at", None))):
            if miss > _ok(ch):
                out.append({"who": ch.id, "what": what, "miss": miss, "ok": _ok(ch), "t": t,
                            "where": getattr(s, "where", "")})
    return out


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
    """Render report: a held thing out of its holder's grip, a thing let go in mid-air (not met: what to change)."""
    poses = facts.cut.get("poses") or {}
    times = facts.cut.get("times") or []
    if not poses or not times:
        return []
    out: List[Dict[str, Any]] = []
    try:
        grips = grip_rows(facts.chars, poses, times)
        placed = placed_rows(facts.chars, poses, times)
    except Exception:  # noqa: BLE001  # one check never hides the rest of the report
        import logging
        logging.getLogger(__name__).warning("verb_check failed", exc_info=True)
        return []
    for g in grips:
        out.append({"kind": "grip", "class": "not_met", "t": [g["t"], g["t"]],
                    "text": f"{g['who']} slips out of {g['by']}'s {g['part']}: its grip point is {g['miss']:.0f}px "
                            f"off {g['who']} at {g['t']:.2f}s (at most {g['ok']:.0f}): the engine's attach: tell "
                            "the user"})
    for ch in facts.chars.values():
        for r in raise_rows(ch):
            out.append({"kind": "pose", "class": "not_met", "t": [r["t"], r["t1"]],
                        "text": "raise does not read: " + raise_text(r)})
        for r in cycle_rows(ch):
            out.append({"kind": "gesture", "class": "not_met", "t": [r["t"], r["t1"]],
                        "text": "cycle does not read: " + cycle_text(r)})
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


def demo(verb: str, body: str, item: str = "", partner: str = "") -> Dict[str, Any]:
    """The review call for one body plan: {"characters", "beats", "focus"} (a walk to reach first when the verb
    goes to something and its own steps do not walk); ``item`` / ``partner`` swap the actor / the target."""
    from src.gallery.visuals import verbs as VB
    e = _entry(verb)
    if body not in VB.bodies_of(e):
        raise ValueError(f"{verb} suits {', '.join(VB.bodies_of(e))}, not {body}")
    d = {**{k: x for k, x in (e.get("demo") or {}).items() if k != "bodies"},
         **(((e.get("bodies") or {}).get(body) or {}).get("demo") or {}),
         **((e.get("demo") or {}).get("bodies", {}).get(body) or {})}
    actor = item or C.VERB_DEMO_ACTORS[body]
    me = {"id": "a", "rig": actor, "at": C.VERB_DEMO_AT[0], "facing": "right", "blink": False, "vary": False}
    cast = [me]
    beat: Dict[str, Any] = {"who": "a", "do": verb}
    pre: List[Dict[str, Any]] = []
    steps = ((e.get("bodies") or {}).get(body) or {}).get("steps") or []
    walks = bool(steps) and steps[0].get("do") in ("walk", "run", "hop")
    if e["needs"] in ("target", "partner"):
        tgt = partner or d.get("target") or actor
        t = {"id": "b", "rig": tgt, "at": C.VERB_DEMO_AT[1], "facing": "left", "blink": False, "vary": False}
        cast.append(t)
        beat["to"] = "b"
        if not walks:
            pre.append({"who": "a", "do": "walk", "to": "b", "gap": "reach"})
    import json as _json
    if e["needs"] == "prop" or (d.get("prop") and ("$what" in _json.dumps(steps) or d.get("holds"))):
        p = {"id": "p", "rig": d.get("prop") or "package", "at": C.VERB_DEMO_AT[2]}
        if d.get("holds") in ("actor", "target") and (d["holds"] == "actor" or len(cast) > 1):
            p["attach"] = {"to": "a" if d["holds"] == "actor" else "b", "part": "grip"}
        cast.append(p)
        beat["what"] = "p"
    return {"characters": cast, "beats": pre + [beat], "focus": [c["id"] for c in cast]}


@contextlib.contextmanager
def _captured() -> Iterator[Dict[str, Any]]:
    from src.gallery.visuals import cutout as CU
    got: Dict[str, Any] = {}
    with _CAPTURE:
        orig = CU.all_frames_of

        def cap(chars, times, dt):
            out, loop = orig(chars, times, dt)
            if "frames" not in got:
                got.update(chars=chars, frames=out, times=list(times))
            return out, loop
        CU.all_frames_of = cap
        try:
            yield got
        finally:
            CU.all_frames_of = orig


def _base(W: int, H: int) -> Dict[str, Any]:
    return {"recipe": "cutout", "width": W, "height": H, "scenery": "none", "captions": False, "camera": False,
            "background": "#ffffff", "fps": C.VERB_DEMO_FPS}


def play(call: Dict[str, Any], W: int = 640, H: int = 360) -> Dict[str, Any]:
    """Render the review call once (a still) and keep every character's frames."""
    from src.gallery.visuals import render
    errors: List[str] = []
    notes: List[str] = []
    spec = {**_base(W, H), "characters": copy.deepcopy(call["characters"]), "beats": copy.deepcopy(call["beats"]),
            "still": 0.1}
    with _captured() as got:
        try:
            v = render("recipe", spec, fmt="png", scale=0.25)
            notes = list(getattr(v, "notes", None) or [])
        except Exception as exc:  # the engine refused the call: that is the finding
            errors.append(str(exc).split("\n\nReference")[0][:600])
    return {"chars": got.get("chars") or {}, "frames": got.get("frames") or {}, "times": got.get("times") or [],
            "errors": errors, "notes": notes}


def measure(verb: str, body: str, item: str = "", partner: str = "") -> Dict[str, Any]:
    """Every check on the verb's review call for one body plan: {"verb", "body", "lines", "body_lines", "end"}."""
    from src.gallery.visuals import aim as AIM
    from src.gallery.visuals import motion_matrix as MM
    from src.gallery.visuals import pose_read as PR
    call = demo(verb, body, item, partner)
    got = play(call)
    out = {"verb": verb, "body": body, "lines": [], "body_lines": [], "end": 0.0, "t0": 0.0, "call": call,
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
    out["end"] = max((s.t1 for c in chars.values() for s in c.segs), default=0.0)
    mine = [s for c in chars.values() for s in c.segs if f"({verb} step" in str(getattr(s, "where", ""))
            or (s.clip or {}).get("name") == verb]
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
    for cid in call["focus"]:
        ch = chars.get(cid)
        if ch is None or cid not in frames:
            continue
        for r in contact_rows(ch):
            came = [s for s in ch.segs if not s.additive and s.t1 <= r["t"] - 1e-6] if r["t"] else []
            touching = bool(came) and getattr(max(came, key=lambda s: s.t1), "reach_touch", False)
            text = (f"contact: {cid} {r['what']} {r['miss']:.1f}px off its target at {r['t'] or 0:.2f}s "
                    f"(at most {r['ok']:.1f})")
            (out["body_lines"] if touching and r["what"] == "arrives" else out["lines"]).append(
                text + (" (stands touching: its body's limit)" if touching and r["what"] == "arrives" else ""))
        out["lines"] += ["cycle: " + cycle_text(r) for r in cycle_rows(ch)]
        out["lines"] += [f"stand: {s.too_near}" for s in ch.segs if getattr(s, "too_near", None)]
        out["body_lines"] += ["body: " + raise_text(r) for r in raise_rows(ch)]
        for r in feet_rows(ch, frames[cid], times):
            out["lines"].append(f"feet: {cid}'s {r['end']} slides {r['share']:.1%} of its height by {r['t']:.2f}s")
        if ch.rig.get("kind") not in ("object", "plant", "vehicle"):
            out["lines"] += [f"pose: {cid}: {PR.fault_text(ch, f)}" for f in PR.measure(ch, frames[cid], times)][:3]
        out["lines"] += [f"joint limit: {cid} {x}" for x in limit_rows(ch, frames[cid], times)[:2]]
    seen = {c: ch for c, ch in chars.items() if c in frames}
    out["lines"] += [f"face: {PR.cross_text(r)}" for r in PR.cross_measure(seen, frames, times)][:3]
    for r in overlap_rows({c: x for c, x in seen.items() if c in call["focus"]}, frames, times, out["t0"]):
        out["lines"].append(f"overlap: {r['a']} and {r['b']} are drawn over each other ({r['share']:.0%} of the "
                            f"smaller) at {r['t']:.2f}s: they hide each other; stop them touching, not stacked")
    for g in grip_rows(chars, frames, times):
        out["lines"].append(f"grip: {g['who']} {g['miss']:.1f}px out of {g['by']}'s {g['part']} at {g['t']:.2f}s")
    for p in placed_rows(chars, frames, times):
        where = f"{p['up']:.0f}px above" if p["up"] > 0 else f"{-p['up']:.0f}px under"
        out["lines"].append(f"placed: {p['who']} let go {where} its ground at {p['t']:.2f}s")
    return out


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


def _stills(call: Dict[str, Any], ts: Sequence[float], theme: str, px: int) -> List[Any]:
    from PIL import Image
    from src.gallery.visuals import render
    ims = []
    for t in ts:
        spec = {**_base(round(px * 16 / 9), px), "background": "none", "characters": copy.deepcopy(call["characters"]),
                "beats": copy.deepcopy(call["beats"]), "still": round(t, 3)}
        try:
            v = render("recipe", spec, fmt="png", scale=1.0, theme=theme)
            ims.append(Image.open(io.BytesIO(v.png)).convert("RGBA"))
        except Exception:  # noqa: BLE001
            ims.append(None)
    return ims


def strip(verb: str, bodies: Optional[Sequence[str]] = None, *, frames: int = C.VERB_STRIP_FRAMES,
          theme: str = "light", item: str = "", check: bool = True, partner: str = ""):
    """One picture: a row per body plan (label, the findings), ``frames`` stills over the verb (one crop per row:
    the whole cast, sizes comparable within the row). Returns (image, {body: measure})."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import verbs as VB
    e = _entry(verb)
    bodies = list(bodies or VB.bodies_of(e))
    bg = C.ASSET_SHEET_LIGHT if theme == "light" else C.ASSET_SHEET_DARK
    ink = "#1e1a16" if theme == "light" else "#e8e4dc"
    bad = "#b3261e" if theme == "light" else "#ff8a80"
    label_w, tile_h = 230, C.VERB_STRIP_TILE_PX
    rows, results = [], {}
    for body in bodies:
        m = measure(verb, body, item, partner) if check else {"lines": [], "body_lines": [], "end": 0.0,
                                                                "call": demo(verb, body, item, partner)}
        results[body] = m
        call = m["call"]
        t_end = m["end"] or 4.0
        verb_t0 = m.get("t0", 0.0)
        ts = [verb_t0 + (t_end - verb_t0) * (k + 0.5) / frames for k in range(frames)]
        if m.get("cycle"):
            t_in, per, peak, t1 = m["cycle"]
            got = [verb_t0 + (t_in - verb_t0) * 0.5]
            n = 0
            while len(got) < frames:
                t = t_in + per * (n // 2) + (per * peak if n % 2 else 0.0)
                if t >= t1:
                    break
                got.append(t)
                n += 1
            ts = got + ts[len(got):] if len(got) < frames else got
        ims = _stills(call, ts, theme, 360)
        box = None
        for im in ims:
            if im is None:
                continue
            b = im.getchannel("A").getbbox()
            if b:
                box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
        tiles = []
        for im in ims:
            if im is None or box is None:
                tiles.append(Image.new("RGBA", (tile_h, tile_h), (0, 0, 0, 0)))
                continue
            c = im.crop(box)
            k = tile_h / max(1, c.height)
            tiles.append(c.resize((max(1, round(c.width * k)), tile_h)))
        lines = m["lines"] + m["body_lines"]
        text_h = 16 * max(1, min(len(lines), 8))
        w = label_w + sum(t.width + 8 for t in tiles) + 8
        row = Image.new("RGB", (max(w, 900), tile_h + 24 + text_h), bg)
        d = ImageDraw.Draw(row)
        d.text((8, 8), f"{verb} · {C.VERB_BODY_LABELS[body]}", fill=ink, font=SH._font(15))
        d.text((8, 28), f"actor {call['characters'][0]['rig']}" + (
            f", with {', '.join(str(c['rig']) for c in call['characters'][1:])}" if len(call["characters"]) > 1
            else ""), fill=ink, font=SH._font(12))
        n_look = len(m["lines"]) + len(m["body_lines"])
        d.text((8, 46), "checks clear" if check and not n_look else (
            f"{n_look} to look at" + (f" ({len(m['body_lines'])} body limit)" if m["body_lines"] else "")
            if check else "pictures only"), fill=ink if not n_look else bad, font=SH._font(12))
        x = label_w
        for tile, t in zip(tiles, ts):
            row.paste(tile, (x, 8), tile)
            d.text((x + 2, 8), f"{t:.1f}s", fill=ink, font=SH._font(10))
            x += tile.width + 8
        for k, ln in enumerate(lines[:8]):
            d.text((8, tile_h + 16 + 16 * k), ln[:180], fill=bad if not ln.startswith("body:") else ink,
                   font=SH._font(12))
        rows.append(row)
    width = max(r.width for r in rows)
    sheet = Image.new("RGB", (width, 36 + sum(r.height for r in rows)), bg)
    d = ImageDraw.Draw(sheet)
    d.text((8, 8), f"verb {verb}: {e['description'][:140]}", fill=ink, font=SH._font(16))
    y = 36
    for r in rows:
        sheet.paste(r, (0, y))
        d.line([(0, y), (width, y)], fill="#d6d0c4" if theme == "light" else "#3a3d44", width=1)
        y += r.height
    return sheet, results


# ── save gate: a clip verb joins every pack's motion matrix ───────────────

def matrix_packs(kinds: Sequence[str], full: bool = False) -> List[str]:
    """Library packs of these rig kinds a clip verb plays on: one per style, kind and body plan (``full``: every
    one), plus the hand glyphs for "object"-kind clips the hand body plan takes."""
    from src.gallery.visuals import assets as AS
    got: Dict[Tuple[str, str, str], str] = {}
    out: List[str] = []
    for r in sorted(AS.rows(), key=lambda r: (r["style"], r["id"])):
        name = f"{r['style']}/{r['id']}"
        try:
            rig = AS.pack_rig(name)
        except Exception:  # noqa: BLE001
            continue
        if rig.get("kind") not in kinds:
            continue
        if full:
            out.append(name)
            continue
        got.setdefault((r["style"], rig["kind"], AS.plan_of(rig)), name)
    return out if full else sorted(got.values())


@contextlib.contextmanager
def trial(name: str, entry: Dict[str, Any]) -> Iterator[None]:
    """The verb table with ``entry`` in it, for this process only (a temp copy), so the matrix plays the clip
    before it is saved."""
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
    data.setdefault("verbs", {})[snake(name)] = entry
    fd, path = tempfile.mkstemp(prefix="outis-verbs-trial-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    was = C.VERBS_FILE
    C.VERBS_FILE = path
    M.forget(name)
    try:
        VB.load(path)
        yield
    finally:
        C.VERBS_FILE = was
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


def matrix_check(name: str, entry: Dict[str, Any], full: bool = False, workers: int = 0) -> Dict[str, List[str]]:
    """A clip verb on the motion matrix before it is saved ({pack: findings}, failures only): the packs of its
    clip's ``for`` kinds (``matrix_packs``), the clip played as the table would play it. A step verb
    (bodies) never joins the matrix: {}."""
    from src.gallery.visuals import verbs as VB
    from src.gallery.visuals.words import snake
    clean, errs = VB.validate(name, entry, None, set(VB.names()) | {snake(name)})
    if errs or not clean.get("clip"):
        return {}
    kinds = list(clean["clip"].get("for") or C.VERB_BODIES)
    kinds = [k for k in kinds if k != "hand"] + (["object"] if "hand" in kinds else [])
    packs = matrix_packs(kinds, full)
    jobs = [(p, clean["name"]) for p in packs]
    with trial(name, entry):
        if workers > 1 and len(jobs) > workers:
            import multiprocessing as mp
            with mp.get_context("fork").Pool(workers) as pool:
                got = pool.map(_matrix_one, jobs, chunksize=4)
        else:
            got = [_matrix_one(j) for j in jobs]
    return {p: f for p, f in got if f}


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
