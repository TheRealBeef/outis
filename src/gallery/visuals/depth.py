"""One ground-plane depth model for the cutout recipe.

Ground line, in plain words: the height on screen where a thing's feet (or base) touch the ground; lower on screen =
nearer the camera. A character's ground line is its feet y (``at [x, y]``, ``y``, the scene ``ground``; a walk ``to``
another character ends on that character's line). From it:

- draw order inside a layer: who stands lower is drawn in front (``plan``: one fixed order, or z keys when the order
  changes during the clip); a character with its own ``z``, ``layer``, ``above`` / ``below``, beat z or attach keeps
  what the call says, and the render report notes where that contradicts the ground line;
- scenery: front grass rows stand below the nearest feet near their x, back grass and flowers at or above the
  furthest, trees in rows clearly behind it, further rows higher and smaller (cutout ``_scenery``); front rows move a
  little faster than the cast under the camera (parallax: nearer);
- render report checks (``register_check``): drawn in front while standing further back and overlapping
  (``check_depth``), every ground-line change by a beat (``check_ground_lines``), jumps kept past the live camera
  frame (``check_jump_kept``, from staging).
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from src import constants as C
from src.gallery.visuals import render_report as RR


def base(ch: Any, t: float) -> Tuple[float, float]:
    """(x, ground y) of a character at t in scene px: its feet on the ground, whatever a jump lifts."""
    return ch.pos_at(t)


def explicit(ch: Any) -> bool:
    """The call orders this character itself (z, beat z, layer / above / below / front / back, attach)."""
    return (getattr(ch, "z", None) is not None or bool(getattr(ch, "z_keys", None))
            or bool(getattr(ch, "place", None)) or bool(getattr(ch, "restack", None))
            or bool(getattr(ch, "attach_events", None)))


def _near(a: Any, b: Any, t: float) -> bool:
    """Close enough across the frame to overlap (their order can show)."""
    return abs(base(a, t)[0] - base(b, t)[0]) < 0.6 * (a.body + b.body)


def _settle(order: List[Any], t: float, tol: float) -> List[Any]:
    """``order`` with every near pair put back to front by ground line (lower = later); level pairs (within
    ``tol``) and pairs far apart keep their place, so the order only changes where it shows."""
    out = list(order)
    for _ in range(len(out) * len(out) + 1):
        moved = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                a, b = out[i], out[j]
                if base(a, t)[1] > base(b, t)[1] + tol and _near(a, b, t):
                    out.insert(j, out.pop(i))
                    moved = True
                    break
            if moved:
                break
        if not moved:
            return out
    return out


def plan(order: List[Any], duration: float, unit: float) -> Tuple[List[Any], Dict[str, List[Tuple[float, float]]]]:
    """(drawing order, z keys) for the cast in ``order`` (cast order; chase / attach rules applied). Characters the
    call orders itself keep their place. A fixed order is returned when the ground lines never cross while near;
    otherwise each ground-ordered character gets step z keys [(t, z)] (rank x CUTOUT_GROUND_RANK_Z)."""
    free = [c for c in order if not explicit(c)]
    carriers = {e.get("to") for c in order for e in getattr(c, "attach_events", ()) or ()}
    free = [c for c in free if c.id not in carriers]
    if len(free) < 2:
        return order, {}
    tol = C.CUTOUT_GROUND_LEVEL_PX * unit
    step = C.CUTOUT_GROUND_SAMPLE_SECONDS
    n = max(1, int(duration / step + 0.5))
    times = [round(min(duration, i * step), 4) for i in range(n + 1)]
    cur = _settle(free, 0.0, tol)
    seq = [(0.0, cur)]
    for t in times[1:]:
        nxt = _settle(cur, t, tol)
        if [c.id for c in nxt] != [c.id for c in cur]:
            seq.append((t, nxt))
            cur = nxt
    slots = [i for i, c in enumerate(order) if c in free]
    if len(seq) == 1:
        out = list(order)
        for i, c in zip(slots, seq[0][1]):
            out[i] = c
        return out, {}
    keys: Dict[str, List[Tuple[float, float]]] = {c.id: [] for c in free}
    for t, o_ in seq:
        for rank, c in enumerate(o_):
            z = round(rank * C.CUTOUT_GROUND_RANK_Z, 6)
            ks = keys[c.id]
            if not ks or ks[-1][1] != z:
                ks.append((t, z))
    out = list(order)
    for i, c in zip(slots, seq[0][1]):
        out[i] = c
    return out, keys


def _rank_at(order: List[Any], keys: Dict[str, List[Tuple[float, float]]], t: float) -> List[Any]:
    """The cast's drawing order at t: ``order`` with the z-keyed members (``plan``) refilled by their z then."""
    def z(c):
        ks = keys.get(c.id) or []
        cur = ks[0][1] if ks else 0.0
        for kt, kz in ks:
            if kt <= t + 1e-9:
                cur = kz
        return cur
    keyed = [c for c in order if keys.get(c.id)]
    if not keyed:
        return list(order)
    slots = [i for i, c in enumerate(order) if keys.get(c.id)]
    out = list(order)
    for i, c in zip(slots, sorted(keyed, key=z)):
        out[i] = c
    return out


def ground_slots(statics: List[Tuple[float, float, float]], movers: List[Any],
                 keys: Dict[str, List[Tuple[float, float]]], duration: float, unit: float,
                 carrier: Dict[str, str]) -> Tuple[Dict[str, List[Tuple[float, int]]], int]:
    """One ground-line order for scenery and cast. ``statics`` = (base y, x0, x1) of each scenery plant, sorted
    back to front; ``movers`` = the cast in drawing order (``plan``'s ``keys`` reorder it over time). Each
    mover sits at a slot (it is drawn after statics[:slot]): after every static it overlaps across the frame
    that stands level or further back (its ground line <= the mover's + CUTOUT_GROUND_LEVEL_PX), before
    every one it overlaps that stands nearer; never before a mover ranked under it; a rider at its carrier's
    slot. Slots stay put while allowed (fewest reorders = fewest SVG copies). Over
    VISUAL_VECTOR_Z_EXTRA_COPIES slot changes, slots are rounded to every m-th static (m doubles until
    under). -> ({mover id: [(t, slot)] step keys}, m)."""
    tol = C.CUTOUT_GROUND_LEVEL_PX * unit
    step = C.CUTOUT_GROUND_SAMPLE_SECONDS
    n = max(1, int(duration / step + 0.5))
    times = [round(min(duration, i * step), 4) for i in range(n + 1)]
    N = len(statics)
    m = 1
    while True:
        tracks: Dict[str, List[Tuple[float, int]]] = {c.id: [] for c in movers}
        last: Dict[str, int] = {}
        changes = 0
        for t in times:
            prev = 0
            got: Dict[str, int] = {}
            for c in _rank_at(movers, keys, t):
                if carrier.get(c.id) in got:
                    s_ = max(prev, got[carrier[c.id]])
                else:
                    x, y = base(c, t)
                    half = 0.5 * c.body * max(1.0, float(getattr(c, "depth_k", 1.0) or 1.0)) + C.CUTOUT_GROUND_LEVEL_PX * unit
                    lo, hi, level = 0, N, 0
                    for i, (sy, x0, x1) in enumerate(statics):
                        if sy <= y + tol:
                            level = i + 1
                        if x1 < x - half or x0 > x + half:
                            continue
                        if sy <= y + tol:
                            lo = i + 1
                        elif i < hi:
                            hi = i
                    lo = max(lo, prev)
                    hi = max(hi, lo)
                    keep = last.get(c.id)
                    want = keep if keep is not None and lo <= keep <= hi else min(max(level, lo), hi)
                    if m > 1:
                        cand = [k for k in range(0, N + m, m) if lo <= min(k, N) <= hi] or [lo]
                        want = min(min(cand, key=lambda k: abs(k - want)), N)
                    s_ = want
                got[c.id] = s_
                prev = s_
                if last.get(c.id) != s_:
                    if c.id in last:
                        changes += 1
                    tracks[c.id].append((t, s_))
                    last[c.id] = s_
        if changes <= C.VISUAL_VECTOR_Z_EXTRA_COPIES or m >= max(1, N):
            return tracks, m
        m *= 2


def ground_track(ch: Any, duration: float) -> List[List[Any]]:
    """A character's z "ground" as linear z keys of its ground line (scene px), so a jump never moves it back."""
    step = C.CUTOUT_GROUND_SAMPLE_SECONDS
    n = max(1, int(duration / step + 0.5))
    keys: List[List[Any]] = []
    for i in range(n + 1):
        t = round(min(duration, i * step), 4)
        y = round(base(ch, t)[1], 2)
        if len(keys) >= 2 and keys[-1][1] == y and keys[-2][1] == y:
            keys[-1][0] = t
            continue
        keys.append([t, y, "linear"])
    return keys


# ── render report checks ──────────────────────────────────────────────────

def _label(facts: RR.Facts, own: str) -> str:
    plants = {pc.id: (layer, pc) for layer, pc in facts.cut.get("plants") or []}
    if own in plants:
        layer, pc = plants[own]
        return getattr(pc, "piece", None) or ("front_grass" if layer == "front" else "back plants")
    return own


def _overlap(ba, bb) -> bool:
    ix = max(0.0, min(ba[2], bb[2]) - max(ba[0], bb[0]))
    iy = max(0.0, min(ba[3], bb[3]) - max(ba[1], bb[1]))
    small = min((ba[2] - ba[0]) * (ba[3] - ba[1]), (bb[2] - bb[0]) * (bb[3] - bb[1]))
    return ix * iy > 0.02 * max(1.0, small)


def _fix(a: str, b: str, chars: Dict[str, Any]) -> str:
    if a not in chars or b not in chars:
        return ("a scenery \"layer\" set in the call orders that whole piece; drop it so the ground line orders "
                "each plant")
    if explicit(chars[a]) or explicit(chars[b]):
        who = a if explicit(chars[a]) else b
        return (f"{who}'s own z / layer / above / below / attach order wins over the ground line here: drop it so "
                f"the ground line orders them, or stand {a} lower on screen than {b} (a larger y)")
    return f"stand {a} lower on screen than {b} (a larger y), or give {b} a z above {a}"


def _linked(chars: Dict[str, Any], a: str, b: str) -> bool:
    """A rides / is held by / jumps onto the other (attach or a beat aimed at its part): the carrier's order wins,
    never a depth mistake."""
    for x, y in ((a, b), (b, a)):
        ch = chars.get(x)
        if ch is None:
            continue
        if any(isinstance(e, dict) and e.get("to") == y for e in getattr(ch, "attach_events", None) or []):
            return True
        if any(isinstance(getattr(s, "aim", None), dict) and s.aim.get("to") == y for s in getattr(ch, "segs", [])):
            return True
    return False


def _carried(ch: Any, t: float) -> bool:
    """Attached to a carrier, or on a beat aimed at a part (jumping onto it), at t: its feet stand on that part,
    not on a ground line."""
    from src.gallery.visuals import attach as AT
    if ch is None:
        return False
    try:
        if AT.active(getattr(ch, "attach_events", None) or [], t):
            return True
    except (KeyError, TypeError):
        pass
    return any(isinstance(getattr(s, "aim", None), dict) and s.t0 - 1e-6 <= t <= s.t1 + 1e-6
               for s in getattr(ch, "segs", []))


def check_depth(facts: RR.Facts) -> List[Dict[str, Any]]:
    """Drawn in front of something while its ground line is higher on screen (further back) and overlapping it."""
    chars = facts.chars
    plants = {pc.id: pc for _layer, pc in facts.cut.get("plants") or []}
    if not chars:
        return []
    found: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for t in facts.times:
        here = {o: facts.boxes[o][t] for o in list(chars) + list(plants) if t in facts.boxes.get(o, {})}
        if len(here) < 2 or not any(o in chars for o in here):
            continue
        feet: Dict[str, float] = {}
        for o in here:
            x, y = base(chars[o], t) if o in chars else (plants[o].x, plants[o].y)
            sy = facts.screen_y(o, t, x, y)
            if sy is not None:
                feet[o] = sy
        for a, ba in here.items():
            for b, bb in here.items():
                if a == b or (a in plants and b in plants) or a not in feet or b not in feet or _linked(chars, a, b) \
                        or _carried(chars.get(a), t) or _carried(chars.get(b), t):
                    continue
                if ba[4] <= bb[4]:
                    continue
                hs = [x[3] - x[1] for o, x in ((a, ba), (b, bb)) if o in chars]
                tol = max(C.RENDER_REPORT_DEPTH_TOLERANCE_PX, C.RENDER_REPORT_DEPTH_TOLERANCE_SHARE * max(hs))
                if feet[a] >= feet[b] - tol or not _overlap(ba, bb):
                    continue
                key = (_label(facts, a), _label(facts, b))
                got = found.setdefault(key, {"ts": [], "worst": None, "who": set()})
                got["ts"].append(t)
                got["who"].add(a if a in plants else b if b in plants else "")
                gap = feet[b] - feet[a]
                if got["worst"] is None or gap > got["worst"][0]:
                    got["worst"] = (gap, feet[a], feet[b], t)
    out = []
    for (a, b), got in found.items():
        ts = sorted(got["ts"])
        _gap, fa, fb, _t = got["worst"]
        span = (ts[0], ts[-1])
        out.append({"kind": "depth", "t": [round(span[0], 2), round(span[1], 2)],
                    "text": f"{a} drawn in front of {b} but stands further back (base {fa:.0f} vs {fb:.0f} px on "
                            f"screen) while they overlap {RR._span(*span)}; fix: {_fix(a, b, chars)}"})
    return out


def check_ground_lines(facts: RR.Facts) -> List[Dict[str, Any]]:
    """Every beat that moves a character onto another ground line (lower on screen = nearer)."""
    out = []
    for cid, ch in facts.chars.items():
        for s in sorted(ch.segs, key=lambda s: s.t0):
            if s.additive or getattr(s, "idle", False) or not s.moves:
                continue
            y0, y1 = s.pos(s.t0)[1], s.pos(s.t1)[1]
            if abs(y1 - y0) < C.RENDER_REPORT_GROUND_CHANGE_PX:
                continue
            tgt = getattr(s, "target", None)
            onto = f"onto {tgt}'s ground line" if tgt else "onto another ground line"
            way = "nearer the camera" if y1 > y0 else "further back"
            dep = getattr(s, "depth", None)
            if dep:
                f0 = dep[1]
                way += (f", drawn {f0 * s.drawn_size(y0):.2f}x -> {f0 * s.drawn_size(y1):.2f}x its size on the "
                        "scene's ground line")
            out.append({"kind": "ground_line", "t": [round(s.t0, 2), round(s.t1, 2)],
                        "text": f"{cid} moves {onto} ({y0:.0f} -> {y1:.0f} px scene y, {way}) in "
                                f"{getattr(s, 'where', 'a beat')} {RR._span(s.t0, s.t1)}"})
    return out


def check_jump_kept(facts: RR.Facts) -> List[Dict[str, Any]]:
    """Jumps kept as asked whose head leaves the camera frame (the camera could not rise: the call's y holds it, or
    the drawing's top edge); the cause and the fix."""
    out = []
    for j in facts.cam.get("jump_kept") or []:
        key = f"camera.keys[{j['key']}]" if j.get("key") is not None else "camera"
        why = {"y": f"{key} fixes y, so the camera cannot rise for it; drop that y or zoom out at the jump",
               "tall": f"its stretched body is taller than the frame at {key}'s zoom (the camera rose as far as its "
                       "feet allow); a lower zoom at the jump"}.get(
            j["why"], "the frame is held inside the drawing's top edge; draw a taller backdrop or camera bounds "
                      "\"none\"")
        out.append({"kind": "jump_kept", "t": [j["t"], j["t"]],
                    "text": f"{j['who']}'s jump at {j['t']:.2f}s kept as asked: its head passes the frame top by "
                            f"{j['over']:.0f} px (zoom {j['zoom']:.2f}); {why}"})
    return out


for _fn in (check_depth, check_ground_lines, check_jump_kept):
    RR.register_check(_fn)
