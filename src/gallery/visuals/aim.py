"""Actions with an object: ``do reach | point | give`` with ``to`` = a target (another character's part {id,
part}, a character id, or a stage point [x, y]).

The clip (motions.py) only settles the body; frame by frame the cutout solves toward the target, in order:
  1. arm two-bone (the near hand; ``hand far`` / ``both``); a point holds the arm straight toward it
  2. chest bend toward it (at most CUTOUT_AIM_BEND_MAX_DEG)
  3. crouch, feet planted (at most CUTOUT_AIM_CROUCH_MAX of the height)
  4. neck / head look toward it
A rig without arms (quadruped, bird) reaches with its muzzle / beak: chest, neck and head turn (CCD) so the head's
tip lands on it. Out of reach: no automatic step: an error before rendering names the distance, the reach and the
fix (a walk before it with ``gap: "reach"``). ``then still | pat | stroke`` moves the hand once there; ``give``
hands its ``what`` (a prop attached to the giver) to the target's hand at the beat's end.

    parse(v, where, bl, ch, chars, stage) -> Aim | None     (beat time, cutout._beats)
    check(v, where, aim, ch, chars, t)                      (out of reach -> error)
    solve(ch, frames, times, chars, carriers)               (per frame, after planting)
    reach_px(ch) -> stage px the rig's reaching limb spans
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src import constants as C
from src.gallery.visuals import rigs as R

ARM = ("arm_upper", "arm_lower", "hand")
LEG = ("leg_upper", "leg_lower", "foot")
USES = C.CUTOUT_AIM_USES
TOUCHING = "even standing at touching distance it is out of reach"


def _snake(s: Any) -> str:
    return str(s or "").strip().lower().replace(" ", "_").replace("-", "_")


class Aim:
    """One aim beat: target (event dict like attach's, or a fixed stage point), hand side, then, what."""

    def __init__(self, kind: str, ev: Optional[Dict[str, Any]], xy: Optional[Tuple[float, float]], hand: str,
                 then: str, what: str, use: str = ""):
        self.kind, self.ev, self.xy, self.hand, self.then, self.what = kind, ev, xy, hand, then, what
        self.use = use
        self.cycle: Dict[str, Any] = dict(C.CUTOUT_AIM_CYCLES.get(then) or {"path": "none"})
        self.repeats: Optional[int] = None
        self.grip = False
        self.release: Any = None
        self.meet = ""
        self.ground = False
        self.slide = False
        self.held_end = False

    def grips(self) -> bool:
        """The palm / mouth's grip point is the end that reaches (a grip, or a held thing set down)."""
        return bool(self.grip or self.held_end)


def _by_std(rig: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Standard name -> part; "chest" = the spine where a rig has one instead."""
    out = {p["std"]: p for p in rig["parts"] if p.get("std")}
    if "chest" not in out and "spine" in out:
        out["chest"] = out["spine"]
    return out


def arms(rig: Dict[str, Any], hand: str = "near", use: str = "") -> List[Tuple[str, str, str]]:
    """[(upper, lower, end) part ids] of the limbs used: near (_r) / far (_l) / both. ``use`` : "" / "hand" = free
    arms (front legs it stands on are no hands: [] = it reaches with its muzzle), "paw" = the front legs
    even when it stands on them (lifted for the beat), "foot" = the legs, "mouth" = [] (muzzle / beak)."""
    from src.gallery.visuals import cutout as CU
    std = _by_std(rig)
    sides = {"near": ("_r",), "far": ("_l",), "both": ("_r", "_l")}[hand]
    out = []
    if use == "mouth":
        return out
    chain = LEG if use == "foot" else ARM
    if use in ("", "hand") and any(e == (std.get("hand" + sides[0]) or {}).get("id") for e, *_r in CU.ground_ends(rig)):
        return out
    for s in sides:
        ids = [std.get(n + s) for n in chain]
        if all(ids):
            out.append(tuple(p["id"] for p in ids))
    return out


def uses(rig: Dict[str, Any]) -> List[str]:
    """What this body can reach with (``with`` values that work on it)."""
    out = [u for u in ("hand", "paw", "foot") if arms(rig, "near", u)]
    if "hand" in out and "paw" in out:
        out.remove("paw")
    if any(p["std"] == "head" for p in _muzzle(rig)):
        out.append("mouth")
    return out


def free_ends(ch, aim: "Aim") -> set:
    """Ground ends the beat lifts (a paw / foot reaching): never planted for it."""
    from src.gallery.visuals import cutout as CU
    if aim.use not in ("paw", "foot"):
        return set()
    ends = {e for e, *_r in CU.ground_ends(ch.rig)}
    return {c[2] for c in arms(ch.rig, aim.hand, aim.use)} & ends


def _tip(rig: Dict[str, Any], part: Dict[str, Any], away: Tuple[float, float]) -> Tuple[float, float]:
    """The drawing point of ``part`` farthest along ``away`` from its joint (rest, rig px)."""
    pts = [q for pp, _c in R._all_points(part["drawing"]) for q in pp]
    jx, jy = part["joint"]
    if not pts:
        return jx, jy
    return max(pts, key=lambda q: (q[0] - jx) * away[0] + (q[1] - jy) * away[1])


def _muzzle(rig: Dict[str, Any]) -> List[Tuple[Dict[str, Any], ...]]:
    std = _by_std(rig)
    return [{**std[n], "std": n} if n == "chest" else std[n] for n in ("chest", "neck", "head") if n in std]


def reach_px(ch, hand: str = "near", use: str = "") -> float:
    """Stage px from the shoulder (arm) or neck base (muzzle) to the hand tip / head tip, straight."""
    rig = ch.rig
    by_id = {p["id"]: p for p in rig["parts"]}
    got = arms(rig, hand, use)
    if got:
        u, lo, h = (by_id[x] for x in got[0])
        hl = math.dist(h["joint"], _tip(rig, h, (h["joint"][0] - lo["joint"][0], h["joint"][1] - lo["joint"][1])))
        return (math.dist(u["joint"], lo["joint"]) + math.dist(lo["joint"], h["joint"]) + hl) * ch.k
    chain = [p for p in _muzzle(rig) if p["std"] != "chest"]
    if not chain:
        return 0.0
    head = chain[-1]
    pid, q = muzzle_tip(rig)
    tip = R.apply(R.pose_transforms(rig, {})[pid], *q)
    return (math.dist(chain[0]["joint"], head["joint"]) + math.dist(head["joint"], tip)) * ch.k


_MOUTH_STDS = ("head", "jaw", "mouth", "beak", "snout", "muzzle", "nose", "trunk", "teeth", "tongue")


def muzzle_tip(rig: Dict[str, Any]) -> Tuple[str, Tuple[float, float]]:
    """(part id, point) of the head's foremost drawn point at rest: the snout, or a beak drawn as its own part (was
    the head drawing alone: a bird reached with the back of its beak)."""
    from src.gallery.visuals import pose_read as PR
    std = _by_std(rig)
    head = std["head"]
    T0 = R.pose_transforms(rig, {})
    best = (-math.inf, head["id"], tuple(head["joint"]))
    by_id = {p["id"]: p for p in rig["parts"]}
    for pid in PR.groups(rig)["head"]:
        if pid == (std.get("neck") or {}).get("id"):
            continue
        if re.sub(r"(_\d+|_[lr])$", "", by_id[pid].get("std") or pid) not in _MOUTH_STDS:
            continue  # or eye past the beak never takes the parcel
        for pp, _c in R._all_points(by_id[pid]["drawing"]):
            for q in pp:
                x = R.apply(T0[pid], *q)[0]
                if x > best[0]:
                    best = (x, pid, (float(q[0]), float(q[1])))
    return best[1], best[2]


def mouth_end(rig: Dict[str, Any], grip: bool = False) -> Tuple[str, Tuple[float, float]]:
    """The muzzle / beak point that touches: its tip, or for a grip its grip point (where the held thing hangs), as
    a hand's grip touches with the palm."""
    pid, q = muzzle_tip(rig)
    if not grip:
        return pid, q
    from src.gallery.visuals import attach as AT
    part = next((p for p in rig["parts"] if p["id"] == pid), None)
    return (pid, AT.grip_point(rig, part)) if part is not None else (pid, q)


def _base_rest(ch, hand: str, use: str = "") -> Tuple[float, float]:
    """Rig point the reach is measured from (shoulder / hip / neck base), rest pose."""
    rig = ch.rig
    by_id = {p["id"]: p for p in rig["parts"]}
    T0 = R.pose_transforms(rig, {})
    got = arms(rig, hand, use)
    if got:
        u = by_id[got[0][0]]
        return R.apply(T0[u["parent"]] if u["parent"] else R.IDENT, *u["joint"])
    chain = [p for p in _muzzle(rig) if p["std"] != "chest"]
    if not chain:
        return 0.0, 0.0
    p = chain[0]
    return R.apply(T0[p["parent"]] if p["parent"] else R.IDENT, *p["joint"])


def parse(v, where: str, bl: Dict[str, Any], kind: str, ch, chars: Dict[str, Any], stage) -> Optional[Aim]:
    """The beat's target (errors into v); None when it has none."""
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import units as U
    to = bl.get("to")
    hand = _snake(bl.get("hand") or "near")
    if hand not in ("near", "far", "both"):
        v.err(where + ".hand", "near | far | both (the arm that reaches; near = the one toward the camera)")
        hand = "near"
    then = _snake(bl.get("then") or "still") if not isinstance(bl.get("then"), dict) else "custom"
    if then not in C.CUTOUT_AIM_CYCLES and then != "custom":
        from src.gallery.visuals.words import close as _close
        v.err(where + ".then", f"one of {', '.join(C.CUTOUT_AIM_CYCLES)} (what the hand / mouth does once "
                               "there), or a cycle {path, span, lift, size, period}" + _close(then, C.CUTOUT_AIM_CYCLES))
        then = "still"
    use = _snake(bl.get("with") or "")
    if use and use not in USES:
        v.err(where + ".with", f"one of {', '.join(USES)} (what reaches: a free hand, a lifted paw, a foot, the "
                               f"muzzle / beak); {ch.id} can use {', '.join(uses(ch.rig)) or 'nothing'}")
        use = ""
    elif use and use not in uses(ch.rig):
        v.err(where + ".with", f"{ch.id} ({ch.rig.get('kind')}) has no {use} to reach with; it can use "
                               f"{', '.join(uses(ch.rig)) or 'nothing'}")
        use = ""
    what = _snake(bl.get("what") or "")
    if kind == "give" and (not what or what not in chars):
        v.err(where + ".what", "the prop it gives: the id of a character attached to the giver's hand "
                               f"({', '.join(c for c in chars if c != ch.id) or 'none here'})")
    if to in (None, "", []):
        v.err(where + ".to", f'{kind} needs a target: {{"id": "<character>", "part": "<part>"}} or [x, y]')
        return None
    if isinstance(to, (list, tuple)) and len(to) == 2 and not isinstance(to[0], dict):
        try:
            xy = (U.position(to[0], "x", (stage.W, stage.H), where=where + ".to[0]"),
                  U.position(to[1], "y", (stage.W, stage.H), where=where + ".to[1]"))
        except U.UnitError as exc:
            v.err("", str(exc))
            return None
        aim = Aim(kind, None, xy, hand, then, what, use)
        aim.hand_given = bl.get("hand") not in (None, "")
        return _extras(v, where, bl, aim, ch, chars, stage)
    if isinstance(to, dict) and [_snake(k) for k in to] == ["raise"]:
        how = _snake(to.get("raise") if not isinstance(next(iter(to.values())), bool) else "up") or "up"
        if how not in C.CUTOUT_AIM_RAISES:
            v.err(where + ".to.raise", f"one of {', '.join(C.CUTOUT_AIM_RAISES)} (the arm straight up beside the "
                                       "head, clear of the face; back = behind it, a wind-up)")
            return None
        if not arms(ch.rig, hand if hand != "both" else "near", use):
            v.err(where + ".to.raise", f"{ch.id} has no arm to raise (a raise is a hand's)")
            return None
        aim = Aim(kind, None, None, hand, then, what, use)
        aim.raise_how = how
        aim.rel = (0.0, 0.0)
        aim.hand_given = bl.get("hand") not in (None, "")
        return _extras(v, where, bl, aim, ch, chars, stage)
    if isinstance(to, dict) and [_snake(k) for k in to] == ["own"]:
        name = _snake(to.get("own") if not isinstance(to.get("own"), bool) else "")
        part = AT.find_part(ch.rig, name) if name else None
        if part is None:
            from src.gallery.visuals.words import close as _close
            names = AT.part_names(ch.rig)
            v.err(where + ".to.own", f"one of {ch.id}'s own parts ({', '.join(names[:24])}): the hand / held "
                                     "thing goes to its front (a cup to the mouth)" + _close(name, names))
            return None
        if not arms(ch.rig, hand if hand != "both" else "near", use):
            v.err(where + ".to.own", f"{ch.id} has no arm to bring to its own {name} (a muzzle / beak cannot reach "
                                     "itself)")
            return None
        aim = Aim(kind, None, None, hand, then, what, use)
        aim.own, aim.own_ch = part["id"], ch
        aim.hand_given = bl.get("hand") not in (None, "")
        return _extras(v, where, bl, aim, ch, chars, stage)
    if isinstance(to, dict) and {_snake(k) for k in to} & {"ahead", "up", "ground"} and not any(
            _snake(k) in ("id", "to", "who") for k in to):
        rel = {_snake(k): x for k, x in to.items()}
        bad = [k for k in rel if k not in ("ahead", "up", "ground")]
        nums = [rel.get("ahead", 0.0), rel.get("up", 0.0)]
        ground = rel.get("ground")
        if bad or not all(isinstance(n, (int, float)) and not isinstance(n, bool) and -1.5 <= n <= 1.5 for n in nums) \
                or ground not in (None, True, False) or (ground and "up" in rel):
            v.err(where + ".to", '{"ahead": 0-1, "up": -1-1}: a point ahead of / above its own shoulder (shares of '
                                 'its reach; hands held out, raised, a catch); {"ahead": 0-1, "ground": true}: what '
                                 'it holds set on the ground that far ahead (its bottom on its ground line)')
            return None
        aim = Aim(kind, None, None, hand, then, what, use)
        aim.rel = (float(nums[0]), float(nums[1]))
        aim.ground = bool(ground)
        aim.level = "up" not in rel and not ground
        aim.hand_given = bl.get("hand") not in (None, "")
        return _extras(v, where, bl, aim, ch, chars, stage)
    raw = to if isinstance(to, dict) else {"to": to}
    if isinstance(to, dict) and not any(_snake(k) == "part" for k in to) and kind == "give":
        raw = {**to, "part": "hand_r"}
    evs, errs = AT.parse(raw, where + ".to", chars, ch.id, timed=False, frame=v.frame,
                         point_default="centre" if kind == "give" else "top")
    for e in errs[:3]:
        v.err("", e)
    if not evs:
        return None
    if kind == "give" and evs[0].get("part") in (None, "") and AT.find_part(chars[evs[0]["to"]].rig, "hand_r"):
        evs[0]["part"] = "hand_r"
    tgt = chars[evs[0]["to"]].rig
    tp = AT.find_part(tgt, evs[0].get("part") or "")
    if mouth_front(kind, evs[0], ch, tgt, hand, use):
        evs[0]["point"] = "_front"
    if tp is None:  # An unknown part (was a crash)
        from src.gallery.visuals.words import close as _close
        names = AT.part_names(tgt)
        v.err(where + ".to.part", f"{evs[0]['to']} has parts {', '.join(names[:24])}"
              + _close(evs[0].get("part") or "", names))
        return None
    aim = Aim(kind, evs[0], None, hand, then, what, use)
    aim.hand_given = bl.get("hand") not in (None, "")
    aim.nearest = not (kind == "give" and "hand" in str(evs[0].get("part") or "")) \
        and not (isinstance(to, dict) and any(_snake(k) == "point" for k in to)) and evs[0]["point"] != "_front"
    return _extras(v, where, bl, aim, ch, chars, stage)


def _extras(v, where: str, bl: Dict[str, Any], aim: Aim, ch, chars: Dict[str, Any], stage) -> Aim:
    """The beat's cycle (then + repeats / pace), grip / release, meet."""
    raw = bl.get("then")
    if isinstance(raw, dict):
        cyc, errs = cycle_of(raw, where + ".then")
        for e in errs:
            v.err("", e)
        aim.cycle = cyc
    rep = bl.get("repeats")
    if rep not in (None, ""):
        if isinstance(rep, bool) or not isinstance(rep, (int, float)) or not 1 <= rep <= C.CUTOUT_AIM_REPEATS_MAX:
            v.err(where + ".repeats", f"how many strokes / pats, 1-{C.CUTOUT_AIM_REPEATS_MAX}")
        elif aim.cycle.get("path", "none") == "none":
            v.err(where + ".repeats", "repeats goes with a cycle: then " + " | ".join(
                k for k in C.CUTOUT_AIM_CYCLES if k != "still"))
        else:
            aim.repeats = int(round(rep))
    pace = bl.get("pace")
    if pace not in (None, ""):
        k = C.CUTOUT_AIM_PACES.get(_snake(pace)) if isinstance(pace, str) else None
        if k is not None:
            aim.cycle["period"] = aim.cycle.get("period", 1.0) * k
        elif isinstance(pace, (int, float)) and not isinstance(pace, bool) and 0.1 <= pace <= 10:
            aim.cycle["period"] = float(pace)
        else:
            v.err(where + ".pace", f"{' | '.join(C.CUTOUT_AIM_PACES)} or seconds per stroke / pat (0.1-10)")
    aim.grip = _bool_word(bl.get("grip"))
    aim.slide = _snake(bl.get("grip")) == "slide" if isinstance(bl.get("grip"), str) else False
    aim.grip = aim.grip or aim.slide
    if bl.get("grip") not in (None, "", False) and aim.grip:
        if aim.ev is None:
            v.err(where + ".grip", "grip takes hold of the target: to {\"id\": \"<prop>\"} (a character / prop), "
                                   "not a point")
            aim.grip = False
    rel = bl.get("release")
    if rel not in (None, "", False):
        aim.release = release_of(v, where + ".release", rel, ch, chars, stage)
    meet = _snake(bl.get("meet") or "")
    if meet and meet not in C.CUTOUT_AIM_MEETS:
        v.err(where + ".meet", f"one of {', '.join(C.CUTOUT_AIM_MEETS)} (where two hands meet: a handshake low, "
                               "a high five above the heads; embrace = arms round the other, chest to chest)")
        meet = ""
    aim.meet = meet
    return aim


def _bool_word(x: Any) -> bool:
    return x is True or _snake(x) in ("true", "yes", "on")


def cycle_of(raw: Dict[str, Any], where: str) -> Tuple[Dict[str, Any], List[str]]:
    """A cycle dict checked: ({path, ...}, errors). ``use`` names a preset to start from (then {"use": "stroke",
    "span": 0.9})."""
    low = {_snake(k): x for k, x in raw.items()}
    base = dict(C.CUTOUT_AIM_CYCLES.get(_snake(low.pop("use", "")) or "", {}))
    errs: List[str] = []
    for k, x in low.items():
        if k == "path":
            if _snake(x) not in C.CUTOUT_AIM_CYCLE_PATHS:
                errs.append(f"{where}.path: one of {', '.join(C.CUTOUT_AIM_CYCLE_PATHS)}")
                continue
            base[k] = _snake(x)
        elif k == "axis":
            if _snake(x) not in ("x", "y"):
                errs.append(f"{where}.axis: x | y")
                continue
            base[k] = _snake(x)
        elif k == "mode":
            if _snake(x) not in ("sweep", "rock"):
                errs.append(f"{where}.mode: sweep (one way, lifted back) | rock (to and fro)")
                continue
            base[k] = _snake(x)
        elif k in C.CUTOUT_AIM_CYCLE_NUMBERS:
            lo, hi = C.CUTOUT_AIM_CYCLE_NUMBERS[k]
            if isinstance(x, bool) or not isinstance(x, (int, float)) or not lo <= x <= hi:
                errs.append(f"{where}.{k}: a number {lo:g}-{hi:g}")
                continue
            base[k] = float(x)
        else:
            errs.append(f"{where}.{k}: unknown cycle key; use use, path, mode, axis, "
                        + ", ".join(C.CUTOUT_AIM_CYCLE_NUMBERS))
    base.setdefault("path", "none")
    base["_own"] = tuple(k for k in ("span", "lift", "size") if k in low)  # the call's own amplitude wins
    return base, errs


def release_of(v, where: str, raw: Any, ch, chars: Dict[str, Any], stage) -> Optional[Dict[str, Any]]:
    """What letting go does: place (keeps its world place), drop (falls to its ground), or a throw {to: [x, y] |
    {id, part} (caught there), height (px above the higher end)}."""
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import units as U
    if raw is True or _snake(raw) in ("true", "yes", "on", "place", "put", "put_down", "let_go"):
        return {"how": "place"}
    if _snake(raw) == "drop":
        return {"how": "drop"}
    if isinstance(raw, dict):
        low = {_snake(k): x for k, x in raw.items()}
        bad = [k for k in low if k not in ("to", "height", "spin")]
        if bad:
            v.err(where, f"a throw takes to, height, spin (not {', '.join(bad)})")
            return None
        to = low.get("to")
        out: Dict[str, Any] = {"how": "throw", "height": None, "spin": 0.0}
        h = low.get("height")
        if h not in (None, ""):
            if isinstance(h, bool) or not isinstance(h, (int, float)) or h < 0:
                v.err(where + ".height", "px the arc rises above its higher end (0 = a flat toss)")
            else:
                out["height"] = float(h)
        sp = low.get("spin")
        if sp not in (None, ""):
            if isinstance(sp, bool) or not isinstance(sp, (int, float)) or abs(sp) > 10:
                v.err(where + ".spin", "turns in the air (-10 to 10; 0 = stays upright)")
            else:
                out["spin"] = float(sp)
        if isinstance(to, dict) and [_snake(k) for k in to] == ["ahead"]:
            a = to.get("ahead") if "ahead" in to else next(iter(to.values()))
            if isinstance(a, bool) or not isinstance(a, (int, float)) or not 0 <= a <= C.CUTOUT_THROW_AHEAD_MAX:
                v.err(where + ".to.ahead", f"how far ahead it lands, in the thrower's heights (0-"
                                           f"{C.CUTOUT_THROW_AHEAD_MAX:g}): a kick, a toss with no catcher")
                return None
            out["ahead"] = float(a)
            return out
        if isinstance(to, (list, tuple)) and len(to) == 2 and not isinstance(to[0], dict):
            try:
                out["xy"] = (U.position(to[0], "x", (stage.W, stage.H), where=where + ".to[0]"),
                             U.position(to[1], "y", (stage.W, stage.H), where=where + ".to[1]"))
            except U.UnitError as exc:
                v.err("", str(exc))
                return None
            return out
        if to not in (None, ""):
            evs, errs = AT.parse(to if isinstance(to, dict) else {"to": to}, where + ".to", chars, ch.id,
                                 timed=False, frame=v.frame)
            for e in errs[:3]:
                v.err("", e)
            if not evs:
                return None
            if AT.find_part(chars[evs[0]["to"]].rig, evs[0].get("part") or "") is None:
                v.err(where + ".to.part", f"{evs[0]['to']} has parts {', '.join(AT.part_names(chars[evs[0]['to']].rig)[:24])}")
                return None
            out["ev"] = evs[0]
            return out
        v.err(where + ".to", 'where the throw lands: [x, y], {"ahead": n} (n of its own heights ahead, on the '
                             'ground), or {"id": "<catcher>", "part": "hand_r"} (caught)')
        return None
    v.err(where, 'place (keeps its place) | drop (falls to the ground) | {"to": [x, y] | {"id", "part"}, '
                 '"height": px} (a throw; a part = caught there)')
    return None


def nearest(aim: Aim, ch, target, t: float, from_xy: Tuple[float, float]) -> None:
    """No point given: the target part's outline point nearest ``from_xy`` (the reacher's shoulder / neck base)
    at t, fixed on the part for the beat (a nose goes to the ball's near side, a hand onto the back's top)."""
    from src.gallery.visuals import attach as AT
    T0 = R.pose_transforms(target.rig, {})
    x, y = target.pos_at(t)
    f = target.facing_at(t)

    def stage_of(part):
        def stage(q):
            px, py = R.apply(T0[part["id"]], *q)
            return x + f * target.k * px, y + target.k * py
        return stage
    if aim.ev.get("part"):
        p = AT.find_part(target.rig, aim.ev["part"])
        cands = [p] if p is not None else []
    else:
        cands = [q for q in target.rig["parts"] if any(pp for pp, _c in R._all_points(q["drawing"]))]
    got = [(min((math.dist(stage_of(c)(q), from_xy), q) for pp, _c in R._all_points(c["drawing"]) for q in pp), c)
           for c in cands if any(pp for pp, _c in R._all_points(c["drawing"]))]
    if not got:
        return
    (_d, best), p = min(got, key=lambda g: g[0][0])
    pts = [q for pp, _c in R._all_points(p["drawing"]) for q in pp]
    cx = sum(q[0] for q in pts) / len(pts)
    cy = sum(q[1] for q in pts) / len(pts)
    k = C.CUTOUT_AIM_INSET
    aim.ev["_q"] = (p["id"], (best[0] + (cx - best[0]) * k, best[1] + (cy - best[1]) * k))
    aim.ev["_inset"] = math.dist(best, (cx, cy)) * k * target.k


def solid_bounds(rig: Dict[str, Any]) -> Tuple[float, float, float, float]:
    """Rest bounds of a rig's solid (closed) shapes: a cup, not the steam lines over it; R.bounds when it has none."""
    T0 = R.pose_transforms(rig, {})
    pts = [R.apply(T0[p["id"]], *q) for p in rig["parts"] for pp, closed in R._all_points(p["drawing"])
           if closed and len(pp) > 2 for q in pp]
    if not pts:
        return R.bounds(rig)
    return min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts)


def _held_box(ch, thing, e: Dict[str, Any], chars: Dict[str, Any]) -> Tuple[float, float, float, float]:
    """(back, top, front, bottom) stage px of a held thing from the holder's grip point, the holder facing right (+
    = ahead / down): gripped in the call = where the grip beat touched it, held from the start = from its
    own held point (attach's self / hang)."""
    from src.gallery.visuals import cutout as CU
    x0, y0, x1, y1 = solid_bounds(thing.rig)
    t0 = e["t0"]
    fh = ch.facing_at(t0)
    seg = next((s for s in ch.segs if getattr(s, "aim_beat", None) is not None and s.aim_beat.grip
                and s.aim_beat.ev is not None and s.aim_beat.ev["to"] == thing.id
                and abs(s.t1 - t0) < 1e-6), None) if e.get("keep") else None
    if seg is not None:
        gx, gy = target_rest(seg.aim_beat, chars, t0)
        ax, ay = thing.pos_at(t0)
        ox, oy = (ax - gx) * fh, ay - gy
    else:
        sx, sy = CU._self_off(thing, e, t0, 0.0, 1.0)
        ox, oy = -sx * fh, -sy
    ft = thing.facing_at(t0) * fh
    xs = (ox + ft * thing.k * x0, ox + ft * thing.k * x1)
    return min(xs), oy + thing.k * y0, max(xs), oy + thing.k * y1


def _own_point(aim: Aim, ch, chars: Dict[str, Any], t: float, fr: Optional[Dict[str, Any]] = None
               ) -> Tuple[float, float]:
    """A step to one of its own parts (``to {"own": "mouth"}``): the part's front point (as it stands in fr, else
    at rest at t); holding a thing, the palm goes where the thing's back top corner touches that point (a
    cup's rim at the lips, the ear of corn's tip at the mouth)."""
    from src.gallery.visuals import attach as AT
    part = next(p for p in ch.rig["parts"] if p["id"] == aim.own)
    q = AT.part_point(ch.rig, part, "_front")
    fr = fr or _rest_frame(ch, t)
    x, y = _pt(ch, fr, part["id"], q)
    held = _held_by(aim, ch, chars, t)
    if held is None:
        return x, y
    aim.held_end = True
    back, top, _front, _bottom = _held_box(ch, held[0], held[1], chars)
    return x - fr["face"] * back, y - top


def target_rest(aim: Aim, chars: Dict[str, Any], t: float) -> Tuple[float, float]:
    if getattr(aim, "own", None):
        return _own_point(aim, aim.own_ch, chars, t)
    if aim.xy is not None:
        return aim.xy
    from src.gallery.visuals import cutout as CU
    if getattr(aim, "mouths", False):
        return _mouth_point(chars[aim.ev["to"]], None, t)
    return CU._attach_rest_point(chars[aim.ev["to"]], aim.ev, t)


def limits(ch, hand: str, use: str = "") -> Tuple[float, float, float]:
    """(reach px, extra px a chest bend adds, crouch px) for the out-of-reach check."""
    r = reach_px(ch, hand, use)
    h = ch.height_px()
    bend = 0.0
    chest = _by_std(ch.rig).get("chest")
    if chest is not None and use != "foot":
        rest = _base_at(ch, hand, {}, use)
        bent = _base_at(ch, hand, {chest["id"]: {"rotate": C.CUTOUT_AIM_BEND_MAX_DEG}}, use)
        bend = abs(bent[0] - rest[0]) * ch.k
    return r, bend, C.CUTOUT_AIM_CROUCH_MAX * h


def _base_at(ch, hand: str, pose: Dict[str, Any], use: str = "") -> Tuple[float, float]:
    rig = ch.rig
    by_id = {p["id"]: p for p in rig["parts"]}
    T = R.pose_transforms(rig, pose)
    got = arms(rig, hand, use)
    chain = [by_id[got[0][0]]] if got else [p for p in _muzzle(rig) if p["std"] != "chest"][:1]
    if not chain:
        return 0.0, 0.0
    p = chain[0]
    return R.apply(T[p["parent"]] if p["parent"] else R.IDENT, *p["joint"])


def _held_by(aim: Aim, ch, chars: Dict[str, Any], t: float) -> Optional[Tuple[Any, Dict[str, Any]]]:
    """(thing, its attach event) the reaching end (hand / mouth) holds at t, else None."""
    from src.gallery.visuals import attach as AT
    got = arms(ch.rig, "near" if aim.hand == "both" else aim.hand, aim.use)
    ends = {got[0][2]} if got else {muzzle_tip(ch.rig)[0]}
    for c in chars.values():
        if c is ch or (aim.what and c.id != aim.what):
            continue
        for e in getattr(c, "attach_events", None) or []:
            if e["to"] != ch.id or e.get("flight") or not e["t0"] <= t + 1e-6 < e["t1"]:
                continue
            part = AT.find_part(ch.rig, e.get("part") or "")
            if part is not None and part["id"] in ends and (e.get("keep") or AT.point_for(part, e) == "grip"):
                return c, e
    return None


def _below_grip(thing, e: Dict[str, Any], ch, chars: Dict[str, Any]) -> float:
    """Stage px from the holder's grip point down to the held thing's bottom: gripped in the call = as it stood
    when gripped (the grip beat's touch point above its ground); held from the start = its drawing below the
    point it is held by (its own grip / wear part, or its top when it hangs from a mouth)."""
    from src.gallery.visuals import attach as AT
    if e.get("keep"):
        seg = next((s for s in ch.segs if getattr(s, "aim_beat", None) is not None and s.aim_beat.grip
                    and s.aim_beat.ev is not None and s.aim_beat.ev["to"] == thing.id
                    and abs(s.t1 - e["t0"]) < 1e-6), None)
        if seg is not None:
            return max(0.0, thing.pos_at(e["t0"])[1] - target_rest(seg.aim_beat, chars, e["t0"])[1])
    x0, y0, x1, y1 = R.bounds(thing.rig)
    p = AT.self_part(thing.rig, e)
    sy = R.apply(R.pose_transforms(thing.rig, {})[p["id"]], *p["joint"])[1] if p is not None else \
        (y0 if e.get("hang") else 0.0)
    return max(0.0, (y1 - sy) * thing.k)


def slide_y(aim: Aim, ch, chars: Dict[str, Any], t: float) -> Optional[float]:
    """A reach with no up while its end holds a slid thing (grip "slide"): the height the end gripped it at (a push
    / pull keeps the hands on the handle); None otherwise."""
    held = _held_by(aim, ch, chars, t)
    if held is None or not held[1].get("slide"):
        return None
    thing, e = held
    seg = next((s for s in ch.segs if getattr(s, "aim_beat", None) is not None and s.aim_beat.grip
                and s.aim_beat.ev is not None and s.aim_beat.ev["to"] == thing.id
                and abs(s.t1 - e["t0"]) < 1e-6), None)
    if seg is None:
        return None
    aim.held_end = True
    return target_rest(seg.aim_beat, chars, e["t0"])[1]


def ground_y(aim: Aim, ch, chars: Dict[str, Any], t: float) -> float:
    """The stage y a ``ground`` reach aims its end at: what it holds stands on its own ground line (the end touches
    with its grip point), or with nothing held the end itself touches the ground."""
    held = _held_by(aim, ch, chars, t)
    if held is None:
        aim.held_end = False
        return ch.pos_at(t)[1]
    thing, e = held
    aim.held_end = True
    return thing.pos_at(t)[1] - _below_grip(thing, e, ch, chars)


def check(v, where: str, aim: Aim, ch, chars: Dict[str, Any], t: float) -> None:
    """Out of reach at the beat's start -> an error naming distance, reach and fix (no step-in)."""
    x, y = ch.pos_at(t)
    f = ch.facing_at(t)
    bx, by = _base_rest(ch, aim.hand, aim.use)
    sx, sy = x + f * ch.k * bx, y + ch.k * by
    if getattr(aim, "raise_how", None):
        side = "near" if aim.hand == "both" else aim.hand
        if not aim.hand_given and aim.hand == "near" and arms(ch.rig, "far") and raise_ok(ch, "far", aim.raise_how) \
                and not holds(ch, chars, "near", t):
            if not raise_ok(ch, "near", aim.raise_how):
                aim.hand = side = "far"
                aim.raise_far = True
        aim.rel = raise_rel(ch, side, aim.raise_how)
        aim.raise_reads = raise_ok(ch, side, aim.raise_how)
    if not getattr(aim, "raise_how", None) and not aim.grip and _held_by(aim, ch, chars, t) is not None:
        aim.held_end = True
    if getattr(aim, "rel", None) is not None:
        r0 = reach_px(ch, aim.hand, aim.use)
        aim.xy = (sx + f * aim.rel[0] * r0, sy - aim.rel[1] * r0)
        if aim.ground:
            aim.xy = (aim.xy[0], ground_y(aim, ch, chars, t))
        elif getattr(aim, "level", False):
            y = slide_y(aim, ch, chars, t)
            if y is not None:
                aim.xy = (aim.xy[0], y)
    if aim.ev is not None and getattr(aim, "nearest", False):
        nearest(aim, ch, chars[aim.ev["to"]], t, (sx, sy))
    aim.give_gap = None
    _give_gap(aim, ch, chars, t)
    tx, ty = (_meeting(aim, ch, t, chars) if aim.ev is not None else None) or \
        _gapped(aim, ch, t, target_rest(aim, chars, t))
    r, bend, crouch = limits(ch, aim.hand, aim.use)
    if aim.ground:
        crouch = C.CUTOUT_AIM_KNEEL_MAX * ch.height_px()
    dx = abs(tx - sx)
    dy = ty - sy
    eff_dy = max(0.0, dy - crouch) if dy > 0 else -dy
    dist = math.hypot(dx, eff_dy)
    inset = (aim.ev or {}).get("_inset", 0.0)
    if aim.kind == "point" or r <= 0 or dist <= r + bend + inset:
        return
    if max(0.0, probe_miss(ch, x, y, f, (tx, ty), aim.hand, aim.use, aim.grips(), aim.ground) - inset) \
            <= C.CUTOUT_AIM_MISS_PX * max(1.0, ch.k):
        return
    who = aim.ev["to"] if aim.ev else f"[{tx:.0f}, {ty:.0f}]"
    part = f"'s {aim.ev.get('part')}" if aim.ev and aim.ev.get("part") else ""
    fix = (f'put a walk before it: {{"who": "{ch.id}", "do": "walk", "to": "{aim.ev["to"]}", "gap": "reach"}}'
           if aim.ev else f"move {ch.id} nearer (to x about {tx - f * r * 0.8:.0f}) first")
    came = [s for s in ch.segs if not s.additive and s.t1 <= t + 1e-6]
    if came and getattr(max(came, key=lambda s: s.t1), "gap_reach", False):
        near = _reachable_parts(aim, chars, t, (sx, sy), r + bend, crouch) if aim.ev else []
        fix = (TOUCHING + (f": aim at a part it reaches ({', '.join(near)})" if near else
                           ": no part of it is in reach from here") + ", or make the character bigger (scale)")
    elif -dy > r:
        fix = "the target is above its reach: lower the target or raise the character"
    base = ("hip" if aim.use == "foot" else "shoulder") if arms(ch.rig, aim.hand, aim.use) else "neck"
    v.err(where, f"{aim.kind}: {who}{part} is {dist:.0f}px from {ch.id}'s "
                 f"{base} at {t:.2f}s; it reaches {r + bend:.0f}px "
                 f"(limb {r:.0f} + bend {bend:.0f}, crouch {crouch:.0f}). {fix}")


def _rows(c, x: float, y: float, face: int) -> Dict[int, Tuple[float, float]]:
    """{row: (min x, max x)} of a character's rest outline on stage (rows CUTOUT_AIM_ROW_PX tall; edges sampled)."""
    T0 = R.pose_transforms(c.rig, {})
    out: Dict[int, Tuple[float, float]] = {}
    step = C.CUTOUT_AIM_ROW_PX
    for p in c.rig["parts"]:
        for pp, closed in R._all_points(p["drawing"]):
            pts = [R.apply(T0[p["id"]], *q) for q in pp]
            pts = [(x + face * c.k * px, y + c.k * py) for px, py in pts]
            n = len(pts)
            for k in range(n if closed else n - 1):
                (ax, ay), (bx, by) = pts[k], pts[(k + 1) % n]
                m = max(1, int(abs(by - ay) / step) + 1)
                for j in range(m + 1):
                    u = j / m
                    qx, qy = ax + (bx - ax) * u, ay + (by - ay) * u
                    r = int(qy // step)
                    lo, hi = out.get(r, (qx, qx))
                    out[r] = (min(lo, qx), max(hi, qx))
    return out


def row_touch_x(ch, target, t: float, d: int, y: float, touch_x: float) -> float:
    """Where ``ch`` (facing d) stands touching ``target`` row by row: the outlines meet only where both are drawn
    at that height (a dog's head passes under a person's head to the shins; feet on the ground, the lowest
    CUTOUT_AIM_FEET_ROWS, pass beside each other); never further than ``touch_x``."""
    tx, ty = target.pos_at(t)
    theirs = _rows(target, tx, ty, target.facing_at(t))
    mine = _rows(ch, 0.0, y, d)
    need = None
    feet = min(ty, y) - C.CUTOUT_AIM_FEET_ROWS * min(ch.height_px(), target.height_px())
    for r, (lo, hi) in mine.items():
        if r not in theirs or r * C.CUTOUT_AIM_ROW_PX > feet:
            continue
        tlo, thi = theirs[r]
        x = (tlo - hi) if d > 0 else (thi - lo)
        need = x if need is None else (min(need, x) if d > 0 else max(need, x))
    if need is None:
        return touch_x
    pad = C.CUTOUT_TOUCH_PAD * getattr(ch, "body", 0.0)
    need -= d * pad
    return max(touch_x, need) if d > 0 else min(touch_x, need)


def _raise_arc(ch, fr, aim: Aim, target: Tuple[float, float], w: float) -> Tuple[float, float]:
    """A raise's hand on its way up: round the shoulder from where it hangs, the back way (a straight line from the
    hip to above the head crosses the face)."""
    got = arms(ch.rig, aim.hand)
    if not got:
        return target
    u_id, l_id, h_id = got[0]
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    pu = by_id[u_id]
    sx, sy = _pt(ch, fr, pu["parent"], pu["joint"]) if pu["parent"] else _pt(ch, fr, u_id, pu["joint"])
    hx, hy = _hand_tip(ch, fr, l_id, h_id)
    f = fr["face"]
    a0 = math.atan2(f * (hx - sx), sy - hy)
    a1 = math.atan2(f * (target[0] - sx), sy - target[1])
    # 0 up, + ahead, pi down, 3/2 pi behind: the back way round is the angle rising from where it hangs
    a0 %= math.tau
    a1 %= math.tau
    if a1 < a0:
        a1 += math.tau
    r0, r1 = math.dist((hx, hy), (sx, sy)), math.dist(target, (sx, sy))
    e = _ease(w)
    a = a0 + (a1 - a0) * e
    r = r0 + (r1 - r0) * e
    return sx + f * r * math.sin(a), sy - r * math.cos(a)


def holds(ch, chars: Dict[str, Any], hand: str, t: float) -> bool:
    """Something is attached to that arm of ``ch`` at t (a held prop)."""
    ids = {x for chain in arms(ch.rig, hand) for x in chain}
    return any(e["to"] == ch.id and str(e.get("part") or "") in ids and e["t0"] <= t + 1e-6 < e["t1"]
               for c in chars.values() if c is not ch for e in (getattr(c, "attach_events", None) or []))


def _hand_size(ch, hand: str) -> float:
    """Stage px from the palm (grip point) to the hand's farthest drawn point; 0 without a hand."""
    from src.gallery.visuals import attach as AT
    got = arms(ch.rig, hand)
    if not got:
        return 0.0
    h = next(p for p in ch.rig["parts"] if p["id"] == got[0][2])
    hpts = [q for pp, _c in R._all_points(h["drawing"]) for q in pp]
    return (max(math.dist(q, AT.grip_point(ch.rig, h)) for q in hpts) if hpts else 0.0) * ch.k


def _near_head(ch, fr, px: float, py: float, clear: float) -> bool:
    """Stage point inside the character's drawn head outline in frame fr, or within ``clear`` px of it."""
    from src.gallery.visuals import motion_matrix as MM
    from src.gallery.visuals import pose_read as PR
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    for pid in PR.groups(ch.rig)["head"]:
        for pp, closed in R._all_points(by_id[pid]["drawing"]):
            if not closed or len(pp) < 3:
                continue
            poly = [_pt(ch, fr, pid, q) for q in pp]
            if MM._inside(px, py, poly):
                return True
            n = len(poly)
            for k in range(n):
                (ax, ay), (bx, by) = poly[k], poly[(k + 1) % n]
                dx, dy = bx - ax, by - ay
                L = dx * dx + dy * dy
                u = 0.0 if L <= 1e-12 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
                if math.hypot(ax + u * dx - px, ay + u * dy - py) < clear:
                    return True
    return False


def _hand_hidden(ch, fr, hand: str) -> bool:
    """The hand's palm inside the head's drawn outline, or nearer it than CUTOUT_AIM_RAISE_CLEAR of the hand's
    size (a raised hand that reads as nothing)."""
    from src.gallery.visuals import attach as AT
    got = arms(ch.rig, hand)
    if not got:
        return False
    h = next(p for p in ch.rig["parts"] if p["id"] == got[0][2])
    px, py = _pt(ch, fr, h["id"], AT.grip_point(ch.rig, h))
    return _near_head(ch, fr, px, py, _hand_size(ch, hand) * C.CUTOUT_AIM_RAISE_CLEAR)


def _rest_frame(ch, t: float) -> Dict[str, Any]:
    """The character's rest pose where it stands at t (a probe frame)."""
    fr = {"pose": {}, "root": {}, "face": ch.facing_at(t), "xy": ch.pos_at(t), "t": t}
    _recompute(ch, fr)
    return fr


def raise_rel(ch, hand: str, how: str = "up") -> Tuple[float, float]:
    """The rig's stated raise as (ahead, up) shares of its reach: the arm straight (CUTOUT_AIM_RAISE_REACH of its
    reach) at the most upright angle whose hand lands and whose arm covers no eye or mouth (pose_read's face
    rule) and whose palm shows beside the head (not inside its outline), tried outward from straight up
    (``back``: from CUTOUT_AIM_RAISE_BACK_DEG behind it, a wind-up). A big-headed rig's raised hand stays
    beside its head: its arm is shorter than shoulder to crown (the guide says so); nothing is stretched."""
    from src.gallery.visuals import pose_read as PR
    key = (hand, how)
    memo = ch.rig.setdefault("_raise_memo", {})
    if key in memo:
        return memo[key]
    start = -C.CUTOUT_AIM_RAISE_BACK_DEG if how == "back" else 0.0
    steps = [start] + [start + sgn * k * C.CUTOUT_AIM_RAISE_STEP_DEG for k in range(1, 13) for sgn in (-1, 1)]
    if how == "front":  # toward someone ahead (a high five): never behind the head
        steps = [k * C.CUTOUT_AIM_RAISE_STEP_DEG for k in range(0, 13)]
    reach = C.CUTOUT_AIM_RAISE_REACH
    r = reach_px(ch, hand)
    bx, by = _base_rest(ch, hand)
    best = None
    for a in steps:
        u, w = math.sin(math.radians(a)) * reach, math.cos(math.radians(a)) * reach
        x, y = 0.0, 0.0
        target = (x + ch.k * bx + u * r, y + ch.k * by - w * r)
        fr = {"pose": {}, "root": {}, "face": 1, "xy": (x, y), "t": 0.0}
        _recompute(ch, fr)
        probe = Aim("reach", None, target, hand, "still", "", "")
        probe.raise_how = how
        miss = _solve_arm(ch, fr, probe, target, 1.0, {})[0]
        if miss > C.CUTOUT_AIM_MISS_PX * max(1.0, ch.k):
            continue
        if any(f["rule"] == "limb_head" for f in PR.frame_faults(ch.rig, fr["T"], fr["pose"])):
            continue
        if _hand_hidden(ch, fr, hand):
            continue
        best = (u, w)
        break
    memo[key] = best or (math.sin(math.radians(start)) * reach, math.cos(math.radians(start)) * reach)
    ch.rig.setdefault("_raise_ok", {})[key] = best is not None
    return memo[key]


def raise_ok(ch, hand: str, how: str = "up") -> bool:
    """Whether ``raise_rel`` found a raise that reads (hand beside the head, face clear)."""
    raise_rel(ch, hand, how)
    return ch.rig.get("_raise_ok", {}).get((hand, how), False)


def mouth_front(kind: str, ev: Dict[str, Any], ch, target_rig: Dict[str, Any], hand: str, use: str) -> bool:
    """A muzzle / beak giving to a jaw / mouth / beak part with no point: beak to beak, its tip on the other's
    front (``_front``), not the outline point nearest its neck (into the other's face)."""
    from src.gallery.visuals import attach as AT
    tp = AT.find_part(target_rig, ev.get("part") or "") if ev.get("part") else None
    return (kind == "give" and not ev.get("point_given") and tp is not None and not arms(ch.rig, hand, use)
            and str(tp.get("std") or tp["id"]).startswith(("jaw", "mouth", "beak")))


def stand_x(ch, target, raw_to: Any, t: float, d: int, y: float, touch_x: float, hand: str = "near", use: str = "",
            meet: str = "", kind: str = "", grip: bool = False, gap: float = 0.0) -> float:
    """Where a walk with ``gap: "reach"`` stops (x): the next aim beat's point (``raw_to`` {id, part}; the target's
    middle without one) inside CUTOUT_AIM_GAP_SHARE of the reach from the shoulder / neck base, never past touching
    (``touch_x``)."""
    key = (target.id, round(t, 4), d, round(y, 3), round(touch_x, 3), hand, repr(raw_to),
           tuple(round(v, 3) for v in target.pos_at(t)), target.facing_at(t), ch.k, target.k, use, meet, kind, grip,
           round(gap, 3))
    memo = ch.__dict__.setdefault("_stand_memo", {})
    if key not in memo:
        memo[key] = _stand_x(ch, target, raw_to, t, d, y, touch_x, hand, use, meet, kind, grip, gap)
    return memo[key]


def _stand_x(ch, target, raw_to: Any, t: float, d: int, y: float, touch_x: float, hand: str = "near", use: str = "",
             meet: str = "", kind: str = "", grip: bool = False, gap: float = 0.0) -> float:
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import cutout as CU
    if meet == "embrace":
        px, _py = target.pos_at(t)
        return px + target.facing_at(t) * target.k * torso_front(target.rig) - d * ch.k * torso_front(ch.rig)
    ev = None
    if isinstance(raw_to, dict):
        evs, _errs = AT.parse(raw_to, "", None, ch.id, timed=False, point_default="top")
        ev = evs[0] if evs and evs[0]["to"] == target.id else None
        if ev is not None and AT.find_part(target.rig, ev.get("part") or "") is None:
            ev = None
    other_use = "" if arms(target.rig) else ("paw" if arms(target.rig, "near", "paw") else None)
    if ev is not None and "hand" in str(ev.get("part") or "") and other_use is not None \
            and (use in ("", "hand") or (use == "paw" and meet)):
        tx, _ty = target.pos_at(t)
        obx, _oby = _base_rest(target, "near", other_use)
        sx = tx + target.facing_at(t) * target.k * obx
        r2 = handoff_apart(ch, target, hand, meet=meet, use=use, other_use=other_use)
        x = sx - d * (r2 + ch.k * _base_rest(ch, hand, use)[0])
        return min(x, touch_x) if d > 0 else max(x, touch_x)
    if ev is not None and mouth_front(kind, ev, ch, target.rig, hand, use):
        ev["point"] = "_front"
    elif ev is not None and not any(_snake(k) == "point" for k in raw_to):
        bx0, by0 = _base_rest(ch, hand, use)
        probe = Aim("reach", ev, None, hand, "still", "", use)
        nearest(probe, ch, target, t, (touch_x + d * ch.k * bx0, y + ch.k * by0))
    px, py = CU._attach_rest_point(target, ev, t) if ev is not None else target.pos_at(t)
    if ev is None:
        py -= target.height_px() / 2
    elif gap > 0 and mouth_to_mouth(ch, target, ev.get("part") or "", hand, use):
        px, py = _mouth_point(target, None, t)
    px -= d * gap
    grip = grip or gap > 0
    bx, by = _base_rest(ch, hand, use)
    r = reach_px(ch, hand, use) * C.CUTOUT_AIM_GAP_SHARE
    dy = py - (y + ch.k * by)
    if dy > 0:
        dy = max(0.0, dy - C.CUTOUT_AIM_CROUCH_MAX * ch.height_px() * 0.5)
    horiz = math.sqrt(max(0.0, r * r - dy * dy))
    x = px - d * (horiz + ch.k * bx)
    x = min(x, touch_x) if d > 0 else max(x, touch_x)
    # The estimate above is a straight reach; the solver (bend / crouch with the feet planted / a muzzle's
    # chain) may get less: step nearer until it lands there, never past touching
    ok = C.CUTOUT_AIM_STAND_MARGIN * C.CUTOUT_AIM_MISS_PX * max(1.0, ch.k)
    if probe_miss(ch, x, y, d, (px, py), hand, use, grip) > ok:
        far, near = x, touch_x
        if probe_miss(ch, near, y, d, (px, py), hand, use, grip) <= ok:
            for _ in range(C.CUTOUT_AIM_STAND_STEPS):
                mid = (far + near) / 2
                if probe_miss(ch, mid, y, d, (px, py), hand, use, grip) <= ok:
                    near = mid
                else:
                    far = mid
        x = near
        if probe_miss(ch, x, y, d, (px, py), hand, use, grip) > ok:
            step = reach_px(ch, hand, use) * C.CUTOUT_AIM_STAND_BACK / C.CUTOUT_AIM_STAND_STEPS
            last = x
            for j in range(1, C.CUTOUT_AIM_STAND_STEPS + 1):
                cand = x - d * j * step
                if probe_miss(ch, cand, y, d, (px, py), hand, use, grip) <= ok:
                    lo, hi = cand, last
                    for _ in range(C.CUTOUT_AIM_STAND_STEPS):
                        mid = (lo + hi) / 2
                        lo, hi = (mid, hi) if probe_miss(ch, mid, y, d, (px, py), hand, use, grip) <= ok else (lo, mid)
                    x = lo
                    break
                last = cand
    # Beak to beak: its rest tip never starts past the other's front; (morning pass) a muzzle's give: its grip
    # point never past its gapped target (a head curled back over it covers the face)
    if ev is not None and (ev.get("point") == "_front" or (gap > 0 and not arms(ch.rig, hand, use))):
        tid, q = mouth_end(ch.rig, gap > 0)
        tx = R.apply(R.pose_transforms(ch.rig, {})[tid], *q)[0] * ch.k
        back = min(x, px - tx) if d > 0 else max(x, px + tx)
        if gap > 0 and back != x and probe_miss(ch, back, y, d, (px, py), hand, use, grip) > ok \
                and probe_miss(ch, x, y, d, (px, py), hand, use, grip) <= ok:
            lo, hi = x, back
            for _ in range(C.CUTOUT_AIM_STAND_STEPS):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if probe_miss(ch, mid, y, d, (px, py), hand, use, grip) <= ok else (lo, mid)
            back = lo
        x = back
    return x


def torso_front(rig: Dict[str, Any]) -> float:
    """Rig px from the anchor forward to the front of the torso (hips, spine, chest; rest pose, the rig faces
    right): where two embracing bodies touch."""
    T0 = R.pose_transforms(rig, {})
    xs = [R.apply(T0[p["id"]], *q)[0] for p in rig["parts"] if p.get("std") in C.CUTOUT_AIM_TORSO
          for pp, _c in R._all_points(p["drawing"]) for q in pp]
    return max(xs) if xs else 0.0


def probe_miss(ch, x: float, y: float, face: int, target: Tuple[float, float], hand: str = "near",
               use: str = "", grip: bool = False, ground: bool = False) -> float:
    """How far the solver's reach (from the rest pose, standing at x, y facing ``face``) ends from ``target`` (px):
    what a reach beat there would get."""
    fr = {"pose": {}, "root": {}, "face": face, "xy": (x, y), "t": 0.0}
    _recompute(ch, fr)
    probe = Aim("reach", None, target, hand, "still", "", use)
    probe.grip, probe.ground = grip, ground
    if arms(ch.rig, hand, use):
        return _solve_arm(ch, fr, probe, target, 1.0, {})[0]
    return _solve_muzzle(ch, fr, target, 1.0, grip)[0]


def body_front(ch, hand: str = "near") -> float:
    """Stage px from the shoulder (arm base) forward to the front of the body without its arms (head, nose, belly),
    rest pose: what meets first when two stand face to face."""
    rig = ch.rig
    T0 = R.pose_transforms(rig, {})
    skip = {p["id"] for p in rig["parts"] if str(p.get("std") or "").rpartition("_")[0] in ARM}
    xs = [R.apply(T0[p["id"]], *q)[0] for p in rig["parts"] if p["id"] not in skip
          for pp, _c in R._all_points(p["drawing"]) for q in pp]
    return max(0.0, (max(xs) if xs else 0.0) - _base_rest(ch, hand)[0]) * ch.k


def handoff_apart(ch, other, hand: str = "near", other_hand: str = "near", meet: str = "", use: str = "",
                  other_use: str = "") -> float:
    """Shoulder to shoulder distance two stand at for a hand-off: the CUTOUT_AIM_HANDOFF_SHARE of both reaches,
    widened until their bodies (heads) are CUTOUT_AIM_HANDOFF_CLEAR of the shorter one's height apart, but
    never so far that the hands cannot meet at the meeting point (CUTOUT_AIM_MEET_DROP below, inside
    CUTOUT_AIM_HANDOFF_REACH of the shorter reach)."""
    r1, r2 = reach_px(ch, hand, use), reach_px(other, other_hand, other_use)
    if meet == "high":
        got = raise_rel(ch, hand, "front")[0] * r1 + raise_rel(other, other_hand, "front")[0] * r2
        room = (body_front(ch, hand) + body_front(other, other_hand)
                + 2 * C.CUTOUT_AIM_MEET_CLEAR * max(_hand_size(ch, hand), _hand_size(other, other_hand)))
        return max(got, min(room, C.CUTOUT_AIM_MEET_HIGH_REACH * (r1 + r2)))
    want = C.CUTOUT_AIM_HANDOFF_SHARE * (r1 + r2)
    clear = (body_front(ch, hand) + body_front(other, other_hand)
             + C.CUTOUT_AIM_HANDOFF_CLEAR * min(ch.height_px(), other.height_px()))
    rmin = min(r1, r2)
    drop = C.CUTOUT_AIM_MEET_DROP * rmin
    most = sum(math.sqrt(max(0.0, (C.CUTOUT_AIM_HANDOFF_REACH * r) ** 2 - drop * drop)) for r in (r1, r2))
    return max(want, min(clear, most))


def handoff_note(aim: Aim, ch, chars: Dict[str, Any], t: float) -> Optional[str]:
    """A give + take whose bodies (heads) stand closer than the hand-off gap at t: a note naming both, the gap and
    the stand to use (the call placed them; never moved). None when clear, not a hand-off, or the second of
    the pair (one note per pair)."""
    if aim.ev is None or _meeting(aim, ch, t, chars) is None:
        return None
    other = chars[aim.ev["to"]]
    theirs = next((s.aim_beat for s in other.segs if getattr(s, "aim_beat", None) is not None
                   and s.aim_beat.ev is not None and s.aim_beat.ev["to"] == ch.id), None)
    if theirs is None or (aim.kind != "give" and (theirs.kind == "give" or ch.id > other.id)):
        return None
    sx = ch.pos_at(t)[0] + ch.facing_at(t) * ch.k * _base_rest(ch, aim.hand)[0]
    ox = other.pos_at(t)[0] + other.facing_at(t) * other.k * _base_rest(other, theirs.hand)[0]
    apart = abs(ox - sx)
    gap = apart - body_front(ch, aim.hand) - body_front(other, theirs.hand)
    want = C.CUTOUT_AIM_HANDOFF_CLEAR * min(ch.height_px(), other.height_px())
    if gap >= want - 1.0:
        return None
    need = handoff_apart(ch, other, aim.hand, theirs.hand)
    heads = f"heads overlapping by {-gap:.0f}px" if gap < 0 else f"heads {gap:.0f}px apart"
    gap_need = need - body_front(ch, aim.hand) - body_front(other, theirs.hand)
    if gap_need < want - 1.0:
        return (f"{ch.id} and {other.id} hand over with their {heads} at {t:.2f}s: their arms "
                f"are too short for a clear {want:.0f}px gap (the hands could not meet); give them longer reach "
                "(a larger scale on the receiver) or hand over from beside")
    return (f"{ch.id} and {other.id} hand over with their {heads} at {t:.2f}s (a clear gap is "
            f"{want:.0f}px): stand them {abs(other.pos_at(t)[0] - ch.pos_at(t)[0]) + need - apart:.0f}px apart "
            f"(x to x; shoulders {need:.0f}px) "
            f"(a walk with gap \"reach\" stops there)")


def held_gap(ch, thing, t: float, use: str = "", hand: str = "near") -> float:
    """Stage px a give's touching end (palm / mouth grip point) stops short of the receiver: what ``thing`` (held
    by ``ch`` at t) reaches ahead of the point it is held by (a hand: the thing touches the receiver); a
    muzzle / beak stops its own tip the thing's length short (two snouts never meet: the thing's length
    between them). 0 when ``ch`` does not hold it then."""
    from src.gallery.visuals import attach as AT
    e = next((e for e in getattr(thing, "attach_events", None) or [] if e["to"] == ch.id and not e.get("flight")
              and e["t0"] <= t + 1e-6 < e["t1"]), None)
    if e is None:
        return 0.0
    x0, _y0, x1, _y1 = solid_bounds(thing.rig)
    p = AT.self_part(thing.rig, e)
    sx = R.apply(R.pose_transforms(thing.rig, {})[p["id"]], *p["joint"])[0] if p is not None else (x0 + x1) / 2
    gap = max(x1 - sx, sx - x0) * thing.k
    if not arms(ch.rig, hand, use) and "head" in _by_std(ch.rig):
        T0 = R.pose_transforms(ch.rig, {})
        pid, q = muzzle_tip(ch.rig)
        gid, g = mouth_end(ch.rig, True)
        gap = (x1 - x0) * thing.k + max(0.0, R.apply(T0[pid], *q)[0] - R.apply(T0[gid], *g)[0]) * ch.k
    return max(0.0, gap)


def _give_gap(aim: Aim, ch, chars: Dict[str, Any], t: float) -> float:
    """The gap for this beat: a give (not hand to hand) of what it holds; 0 otherwise. Fixed at the beat's start."""
    got = getattr(aim, "give_gap", None)
    if got is not None:
        return got
    gap = 0.0
    if aim.kind == "give" and aim.ev is not None and aim.what in chars and _meeting(aim, ch, t, chars) is None:
        gap = held_gap(ch, chars[aim.what], t, aim.use, "near" if aim.hand == "both" else aim.hand)
    aim.give_gap = gap
    aim.mouths = gap > 0 and mouth_to_mouth(ch, chars[aim.ev["to"]], aim.ev.get("part") or "", aim.hand, aim.use) \
        if aim.ev is not None and aim.ev["to"] in chars else False
    return gap


def mouth_to_mouth(ch, other, part: str, hand: str = "near", use: str = "") -> bool:
    """A muzzle / beak giving to a part of the other's head: the thing passes mouth to mouth (at the other's mouth
    height, its snout tip's x), whichever head part was named."""
    from src.gallery.visuals import attach as AT
    from src.gallery.visuals import pose_read as PR
    if arms(ch.rig, hand, use) or "head" not in _by_std(other.rig):
        return False
    tp = AT.find_part(other.rig, part or "")
    return tp is not None and tp["id"] in PR.groups(other.rig)["head"]


def _mouth_point(other, fr: Optional[Dict[str, Any]], t: float) -> Tuple[float, float]:
    """The other's snout / beak tip x and its mouth's grip point y (as it stands in fr, else at rest at t)."""
    fr = fr or _rest_frame(other, t)
    tip = _pt(other, fr, *muzzle_tip(other.rig))
    grip = _pt(other, fr, *mouth_end(other.rig, True))
    return tip[0], grip[1]


def _gapped(aim: Aim, ch, t: float, xy: Tuple[float, float]) -> Tuple[float, float]:
    """A give's target moved back toward the giver by its gap (the thing between them, touching the receiver)."""
    gap = getattr(aim, "give_gap", None) or 0.0
    return (xy[0] - ch.facing_at(t) * gap, xy[1]) if gap else xy


def near_note(aim: Aim, ch, chars: Dict[str, Any], t: float) -> Optional[str]:
    """A reach that misses because it stands too near (a beak's tip already past a rim under its neck) while
    standing further back lands: a note naming the stand (the call placed it; a walk never backs off). None
    otherwise."""
    if aim.kind == "point" or aim.ev is None or getattr(aim, "raise_how", None) or aim.meet \
            or _meeting(aim, ch, t, chars) is not None:
        return None
    x, y = ch.pos_at(t)
    f = ch.facing_at(t)
    tgt = _gapped(aim, ch, t, target_rest(aim, chars, t))
    ok = C.CUTOUT_AIM_MISS_PX * max(1.0, ch.k) + (aim.ev or {}).get("_inset", 0.0)
    if probe_miss(ch, x, y, f, tgt, aim.hand, aim.use, aim.grips(), aim.ground) <= ok:
        return None
    step = reach_px(ch, aim.hand, aim.use) * C.CUTOUT_AIM_STAND_BACK / C.CUTOUT_AIM_STAND_STEPS
    for j in range(1, C.CUTOUT_AIM_STAND_STEPS + 1):
        cand = x - f * j * step
        if probe_miss(ch, cand, y, f, tgt, aim.hand, aim.use, aim.grips(), aim.ground) <= ok:
            return (f"{aim.kind}: {ch.id} stands too near {aim.ev['to']} at {t:.2f}s to touch it (its "
                    f"{'arm' if arms(ch.rig, aim.hand, aim.use) else 'head'} cannot bend back that close): start it "
                    f"{j * step:.0f}px further back (x about {cand:.0f}); a walk never backs off")
    return None


def _reachable_parts(aim: Aim, chars: Dict[str, Any], t: float, base: Tuple[float, float], reach: float,
                     crouch: float) -> List[str]:
    """The target's parts (AT names) whose rest point this limb reaches from ``base`` (the same straight estimate
    as the check: reach + bend, crouch for a lower one)."""
    from src.gallery.visuals import cutout as CU
    other = chars[aim.ev["to"]]
    from src.gallery.visuals import attach as AT
    out: List[str] = []
    for name in AT.part_names(other.rig):
        try:
            tx, ty = CU._attach_rest_point(other, {**{k: x for k, x in aim.ev.items() if not k.startswith("_")},
                                                   "part": name}, t)
        except Exception:  # noqa: BLE001
            continue
        dy = ty - base[1]
        if math.hypot(tx - base[0], max(0.0, dy - crouch) if dy > 0 else -dy) <= reach:
            out.append(name)
    return out[:10]


def AT_names(rig: Dict[str, Any]) -> List[str]:
    from src.gallery.visuals import attach as AT
    return AT.part_names(rig)[:10]


# ── solving ───────────────────────────────────────────────────────────────


def _ease(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def in_seconds(seg) -> float:
    """Seconds the reach takes to get there: CUTOUT_AIM_IN of the beat, or the clip's own in-time when the beat is
    sized by repeats ."""
    got = getattr(seg.aim_beat, "in_s", None) if getattr(seg, "aim_beat", None) is not None else None
    return got if got is not None else (seg.t1 - seg.t0) * C.CUTOUT_AIM_IN


def _weight(seg, t: float) -> float:
    """0 -> 1 over the reach's in-time; holds after (hold clip), eases out if the next beat is not held."""
    span = max(1e-3, in_seconds(seg))
    return _ease((t - seg.t0) / span)


def _profile(aim: Aim, t: float, t_in: float) -> Tuple[float, float, bool]:
    """(along, lift, on) of the cycle at t: along = share of the span moved from the contact point (-0.5..1), lift
    = share of ``lift`` off the surface (0..1); on False before it starts / after the repeats (resting on
    the contact point)."""
    cyc = aim.cycle
    path = cyc.get("path", "none")
    period = max(0.05, float(cyc.get("period", 1.0)))
    if path == "none" or t <= t_in:
        return 0.0, 0.0, False
    u = (t - t_in) / period
    if aim.repeats is not None and u >= aim.repeats:
        return 0.0, 0.0, False
    f = u % 1.0
    if path == "tap":
        return 0.0, math.sin(math.pi * f), True
    if path in ("circle", "line"):
        return f, 0.0, True
    if cyc.get("mode", "sweep") == "rock":
        return 0.5 * math.sin(math.tau * f), 0.0, True
    k = C.CUTOUT_AIM_SWEEP_SHARE
    if f < k:
        return _ease(f / k), 0.0, True
    g = (f - k) / (1 - k)
    return 1.0 - _ease(g), math.sin(math.pi * g), True


def _outline(aim: Aim, chars) -> Optional[Dict[str, Any]]:
    """The target part's outline as a path (drawing coordinates, evenly resampled, a hair inside), the contact's
    index on it and the way that runs toward the target's back; cached."""
    if "_path" in aim.ev:
        return aim.ev["_path"]
    from src.gallery.visuals import attach as AT
    target = chars[aim.ev["to"]]
    p = AT.find_part(target.rig, aim.ev.get("part") or "")
    seqs = [list(pp) for pp, closed in R._all_points(p["drawing"]) if closed and len(pp) > 2] if p else []
    if not seqs:
        aim.ev["_path"] = None
        return None
    poly = max(seqs, key=lambda q: (max(x for x, _y in q) - min(x for x, _y in q))
               * (max(y for _x, y in q) - min(y for _x, y in q)))
    n = C.CUTOUT_AIM_PATH_POINTS
    per = [math.dist(poly[k], poly[(k + 1) % len(poly)]) for k in range(len(poly))]
    total = sum(per) or 1.0
    pts, k, acc = [], 0, 0.0
    for j in range(n):
        want = total * j / n
        while acc + per[k] < want and k < len(poly) - 1:
            acc += per[k]
            k += 1
        a, b = poly[k], poly[(k + 1) % len(poly)]
        u = (want - acc) / per[k] if per[k] else 0.0
        pts.append((a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u))
    cx = sum(q[0] for q in pts) / n
    cy = sum(q[1] for q in pts) / n
    ins = C.CUTOUT_AIM_INSET
    pts = [(x + (cx - x) * ins, y + (cy - y) * ins) for x, y in pts]
    q0 = aim.ev["_q"][1] if "_q" in aim.ev else AT.part_point(target.rig, p, AT.point_for(p, aim.ev))
    i0 = min(range(n), key=lambda j: math.dist(pts[j], q0))
    dx, dy = q0[0] - pts[i0][0], q0[1] - pts[i0][1]
    pts = [(x + dx, y + dy) for x, y in pts]
    ahead = pts[(i0 + 3) % n][0] - pts[(i0 - 3) % n][0]
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    size = max(max(xs) - min(xs), max(ys) - min(ys))
    aim.ev["_path"] = {"pid": p["id"], "pts": pts, "i0": i0, "dir": -1 if ahead > 0 else 1,
                       "step": total / n, "size": size, "c": (cx + dx, cy + dy)}
    return aim.ev["_path"]


def _part_stage(aim: Aim, i: int, q, chars, carriers) -> Tuple[float, float]:
    """A target part's drawing point ``q`` on stage in frame i (live when its frames exist, else at rest)."""
    from src.gallery.visuals import cutout as CU
    target = chars[aim.ev["to"]]
    pid = aim.ev["_path"]["pid"]
    if aim.ev["to"] in carriers:
        cfr = carriers[aim.ev["to"]][i]
        return CU._stage_pt(target, cfr, *R.apply(cfr["T"][pid], *q))
    T0 = R.pose_transforms(target.rig, {})
    tt = getattr(target, "_aim_now", 0.0)
    x, y = target.pos_at(tt)
    px, py = R.apply(T0[pid], *q)
    return x + target.facing_at(tt) * target.k * px, y + target.k * py


def head_px(ch) -> float:
    """Stage height of the character's head group at rest (what a gesture's size is read against)."""
    from src.gallery.visuals import pose_read as PR
    got = getattr(ch, "_head_px", None)
    if got is not None and got[0] is ch.rig:
        return got[1]
    T0 = R.pose_transforms(ch.rig, {})
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    ys = [R.apply(T0[pid], *q)[1] for pid in PR.groups(ch.rig)["head"] if pid in by_id
          for pp, _c in R._all_points(by_id[pid]["drawing"]) for q in pp]
    h = (max(ys) - min(ys)) * ch.k if ys else C.CUTOUT_AIM_CYCLE_HEAD_SHARE * ch.height_px()
    ch._head_px = (ch.rig, h)
    return h


def cycle_min_px(ch) -> float:
    """The least a contact cycle's end must travel to read (like a nod: a share of the actor's head height)."""
    return C.CUTOUT_AIM_CYCLE_MIN_TRAVEL * head_px(ch)


def _planned_px(aim: Aim, ch, chars) -> float:
    """How far the cycle as set moves the end from the contact (px): before any lift to the minimum."""
    cyc = aim.cycle
    path = cyc.get("path")
    r = reach_px(ch, aim.hand, aim.use)
    lift = float(cyc.get("lift", 0.0)) * r
    if path == "tap":
        return lift
    if path == "circle":
        return 2.0 * float(cyc.get("size", 0.05)) * r
    if path == "line":
        return float(cyc.get("size", 0.06)) * r
    info = _outline(aim, chars) if aim.ev is not None and path == "outline" else None
    if info is None:
        share = 0.5 if cyc.get("mode") == "rock" else 1.0
        return max(float(cyc.get("span", 0.5)) * r * 0.5 * share, lift)
    return max(_chord(aim, info, 1.0) * chars[aim.ev["to"]].k, lift)


def planned_travel(aim: Aim, ch, seg) -> Optional[float]:
    """How far the beat's cycle asks its end to move (px, after the engine's lift to the minimum); None before the
    beat is solved."""
    g = getattr(aim, "_gain", None)
    if g is None:
        return None
    chars = getattr(seg, "_aim_chars", None) or {}
    try:
        return _planned_px(aim, ch, chars) * (g if not aim.cycle.get("_own") else 1.0)
    except KeyError:
        return None


def _chord(aim: Aim, info: Dict[str, Any], gain: float) -> float:
    """Farthest the outline path's point gets from the contact (drawing units) over one stroke at ``gain``:
    a chord, not the path's length (a curved head makes a long stroke a short move)."""
    pts, n = info["pts"], len(info["pts"])
    span = float(aim.cycle.get("span", 0.5)) * info["size"] * gain
    lo, hi = (-0.5, 0.5) if aim.cycle.get("mode") == "rock" else (0.0, 1.0)
    q0 = pts[info["i0"]]
    best = 0.0
    for k in range(21):
        along = lo + (hi - lo) * k / 20
        pos = info["i0"] + info["dir"] * along * span / max(1e-6, info["step"])
        best = max(best, math.dist(pts[math.floor(pos) % n], q0))
    return best


def _gain(aim: Aim, ch, chars) -> float:
    """Engine-default cycle amplitudes lifted so the end travels at least ``cycle_min_px`` (the call's own amp
    keys are kept as given); capped at CUTOUT_AIM_CYCLE_MAX_GAIN."""
    got = getattr(aim, "_gain", None)
    if got is not None:
        return got
    g = 1.0
    if not aim.cycle.get("_own"):
        need = cycle_min_px(ch)
        info = _outline(aim, chars) if aim.ev is not None and aim.cycle.get("path") == "outline" else None
        if info is not None:
            k = chars[aim.ev["to"]].k
            while g < C.CUTOUT_AIM_CYCLE_MAX_GAIN and _chord(aim, info, g) * k < need:
                g = min(C.CUTOUT_AIM_CYCLE_MAX_GAIN, g * 1.1)
        else:
            planned = _planned_px(aim, ch, chars)
            if planned > 1e-6:
                g = min(C.CUTOUT_AIM_CYCLE_MAX_GAIN, max(1.0, need / planned))
    aim._gain = g
    return g


def _end_at(ch, fr, aim: Aim) -> Optional[Tuple[float, float]]:
    """Stage point of the end that touches (hand tip / palm for a grip, or the muzzle / beak tip)."""
    got = arms(ch.rig, aim.hand, aim.use)
    if got:
        return _hand_tip(ch, fr, got[0][1], got[0][2], aim.grips())
    if "head" not in _by_std(ch.rig):
        return None
    pid, q = mouth_end(ch.rig, aim.grips())
    return _pt(ch, fr, pid, q)


def _cycle_target(aim: Aim, ch, i: int, t: float, t_in: float, target: Tuple[float, float], chars,
                  carriers) -> Tuple[float, float]:
    """Where the hand / mouth goes at t once there: the contact moved along the target part's outline (stroke,
    scratch, nuzzle), lifted off it (pat, tap, peck), round a small circle (rub) or along an axis (shake);
    the contact itself between repeats and after them."""
    along, lift, on = _profile(aim, t, t_in)
    if not on:
        return target
    cyc = aim.cycle
    path = cyc.get("path")
    r = reach_px(ch, aim.hand, aim.use) * _gain(aim, ch, chars)
    face = ch.facing_at(t)
    if path == "tap":
        return _lifted(aim, ch, t, target, float(cyc.get("lift", 0.0)) * r * lift)
    if path == "circle":
        a = math.tau * along
        rr = float(cyc.get("size", 0.05)) * r
        return target[0] + face * rr * (math.cos(a) - 1.0), target[1] + rr * math.sin(a)
    if path == "line":
        d = float(cyc.get("size", 0.06)) * r * math.sin(math.tau * along)
        return (target[0] + d, target[1]) if cyc.get("axis", "y") == "x" else (target[0], target[1] + d)
    info = _outline(aim, chars) if aim.ev is not None and path == "outline" and \
        _meeting(aim, ch, t, chars) is None else None
    if info is None:
        span = float(cyc.get("span", 0.5)) * r * 0.5
        lx = float(cyc.get("lift", 0.0)) * r * lift
        return _lifted(aim, ch, t, (target[0] - face * span * along, target[1]), lx)
    chars[aim.ev["to"]]._aim_now = t
    pts, n = info["pts"], len(info["pts"])
    span = float(cyc.get("span", 0.5)) * info["size"] * _gain(aim, ch, chars)
    pos = info["i0"] + info["dir"] * along * span / max(1e-6, info["step"])
    j = math.floor(pos)
    u = pos - j
    a, b = pts[j % n], pts[(j + 1) % n]
    q = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)
    q0 = pts[info["i0"]]
    sx, sy = _part_stage(aim, i, q, chars, carriers)
    bx, by = _part_stage(aim, i, q0, chars, carriers)
    x, y = target[0] + sx - bx, target[1] + sy - by
    lx = float(cyc.get("lift", 0.0)) * r * lift
    if lx:
        cx, cy = _part_stage(aim, i, info["c"], chars, carriers)
        d = max(1e-6, math.dist((x, y), (cx, cy)))
        x, y = x + (x - cx) / d * lx, y + (y - cy) / d * lx
    return x, y


def _lifted(aim: Aim, ch, t: float, target: Tuple[float, float], lx: float) -> Tuple[float, float]:
    """A tap's lift: off the target toward the reacher's shoulder / neck base (up and back: a pat, a peck, a
    nuzzle), never through the target."""
    if getattr(aim, "own", None):
        return target[0] + ch.facing_at(t) * lx, target[1]
    x, y = ch.pos_at(t)
    bx, by = _base_rest(ch, aim.hand, aim.use)
    sx, sy = x + ch.facing_at(t) * ch.k * bx, y + ch.k * by
    d = max(1e-6, math.dist((sx, sy), target))
    ux, uy = (sx - target[0]) / d, (sy - target[1]) / d
    if not arms(ch.rig, aim.hand, aim.use):
        # a muzzle / beak cannot shorten toward its neck (a rigid head): it lifts by turning up about it,
        # along the tangent that rises
        ux, uy = (uy, -ux) if -ux < 0 else (-uy, ux)
        if uy > 0:
            ux, uy = -ux, -uy
    return target[0] + ux * lx, target[1] + uy * lx


def _target_at(aim: Aim, ch, i: int, chars, carriers) -> Optional[Tuple[float, float]]:
    if getattr(aim, "own", None):
        frs = getattr(ch, "_aim_frames", None)
        return _own_point(aim, ch, chars, carriers_t(ch, i), frs[i] if frs is not None else None)
    if aim.xy is not None:
        return aim.xy
    from src.gallery.visuals import cutout as CU
    t = carriers_t(ch, i)
    meet = _meeting(aim, ch, t, chars)
    if meet is not None:
        return meet
    if getattr(aim, "mouths", False):
        frs = carriers.get(aim.ev["to"])
        return _gapped(aim, ch, t, _mouth_point(chars[aim.ev["to"]], frs[i] if frs else None, t))
    if aim.ev["to"] not in carriers:
        return _gapped(aim, ch, t, CU._attach_rest_point(chars[aim.ev["to"]], aim.ev, t))
    x, y, _a, _s = CU._attach_point(aim.ev, i, chars, carriers)
    return _gapped(aim, ch, t, (x, y))


def _meeting(aim: Aim, ch, t: float, chars) -> Optional[Tuple[float, float]]:
    """Two reaching for each other's hands at t (a give and a take): both hands go to one hand-off point, between
    their shoulders at CUTOUT_AIM_MEET_DROP of the shorter reach below them (rest positions: steady)."""
    other = chars.get(aim.ev["to"])
    if other is None or "hand" not in str(aim.ev.get("part") or ""):
        return None
    mine = next((s for s in ch.segs if getattr(s, "aim_beat", None) is aim), None)
    a0, a1 = (mine.t0, mine.t1) if mine is not None else (t, t)
    theirs = next((s.aim_beat for s in other.segs if getattr(s, "aim_beat", None) is not None
                   and s.aim_beat.ev is not None and s.aim_beat.ev["to"] == ch.id
                   and "hand" in str(s.aim_beat.ev.get("part") or "") and s.t0 < a1 and s.t1 > a0), None)
    if theirs is None:
        return None
    pts = []
    for c, a in ((ch, aim), (other, theirs)):
        x, y = c.pos_at(t)
        bx, by = _base_rest(c, a.hand, a.use)
        pts.append((x + c.facing_at(t) * c.k * bx, y + c.k * by))
    meet = aim.meet or theirs.meet or "low"
    if meet == "embrace":
        return None
    reach = min(reach_px(ch, aim.hand, aim.use), reach_px(other, theirs.hand, theirs.use))
    mx, my = (pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2
    if meet != "high":
        my = max(pts[0][1], pts[1][1])
    if meet == "high":
        ys = [p[1] - raise_rel(c, a.hand if a.hand != "both" else "near", "front")[1] * reach_px(c, a.hand)
              for p, (c, a) in zip(pts, ((ch, aim), (other, theirs)))]
        aim.raise_reads = raise_ok(ch, aim.hand if aim.hand != "both" else "near", "front")
        dx = abs(pts[0][0] - pts[1][0]) / 2
        up = math.sqrt(max(0.0, (reach * C.CUTOUT_AIM_MEET_HIGH_REACH) ** 2 - dx * dx))
        hy = max(max(ys), my - up)
        pair = ((ch, aim), (other, theirs))
        clear = max(_hand_size(c, a.hand if a.hand != "both" else "near") for c, a in pair) * C.CUTOUT_AIM_MEET_CLEAR
        if not any(_near_head(c, _rest_frame(c, t), mx, hy, clear) for c, _a in pair):
            return mx, hy
        # the meeting hands would sit on a face (heads too close for these arms): the engine's height lowered
        aim.meet_fixed = (f"meet high: the hands would meet over {ch.id}'s / {other.id}'s face (heads too close "
                          f"for their arms to meet above or beside them): met at chest height instead (meet: chest); "
                          f"stand them further apart for a high five")
        meet = "chest"
    return _in_reach((mx, my + C.CUTOUT_AIM_MEETS[meet] * reach),
                     [(pts[0], reach_px(ch, aim.hand, aim.use)), (pts[1], reach_px(other, theirs.hand, theirs.use))])


def _in_reach(pt: Tuple[float, float], arms_: Sequence[Tuple[Tuple[float, float], float]]) -> Tuple[float, float]:
    """The meet point brought within CUTOUT_AIM_MEET_IN_REACH of every limb's reach (from its shoulder), so the
    pre-check and the solver aim at a point both can touch (unequal bodies)."""
    x, y = pt
    for _ in range(4):
        for (sx, sy), r in sorted(arms_, key=lambda a: -a[1]):
            d, most = math.hypot(x - sx, y - sy), r * C.CUTOUT_AIM_MEET_IN_REACH
            if r > 0 and d > most:
                x, y = sx + (x - sx) * most / d, sy + (y - sy) * most / d
    return x, y


def carriers_t(ch, i: int) -> float:
    return ch._aim_times[i]


def _recompute(ch, fr) -> None:
    R.limit_pose(ch.rig, fr["pose"])
    fr["T"] = R.pose_transforms(ch.rig, {**fr["pose"], "__root__": fr["root"]})


def _pt(ch, fr, pid: str, q) -> Tuple[float, float]:
    from src.gallery.visuals import cutout as CU
    return CU._stage_pt(ch, fr, *R.apply(fr["T"][pid], *q))


def _turn_toward(ch, fr, pid: str, pivot_q, end_fn, target, w: float, cap: float) -> None:
    """Rotate part ``pid`` (about its joint) so ``end_fn()`` swings toward the target: share w, at most cap deg."""
    px, py = _pt(ch, fr, ch_parent(ch, pid), pivot_q) if ch_parent(ch, pid) else _pt(ch, fr, pid, pivot_q)
    ex, ey = end_fn()
    a_now = math.atan2(ey - py, ex - px)
    a_want = math.atan2(target[1] - py, target[0] - px)
    d = math.degrees((a_want - a_now + math.pi) % math.tau - math.pi) * fr["face"]
    d = max(-cap, min(cap, d * w))
    pr = fr["pose"].setdefault(pid, {})
    pr["rotate"] = pr.get("rotate", 0.0) + d
    _recompute(ch, fr)


def ch_parent(ch, pid: str) -> str:
    return next((p["parent"] for p in ch.rig["parts"] if p["id"] == pid), "") or ""


def _end_q(ch, lower: str, hand: str, grip: bool = False) -> Tuple[float, float]:
    """The hand's point that touches (rig px): its tip, or for a grip beat its grip point (the palm: what holds
    the thing after, so the thing is in the hand, not at the fingertips)."""
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    h, lo = by_id[hand], by_id[lower]
    if grip:
        from src.gallery.visuals import attach as AT
        return AT.grip_point(ch.rig, h)
    return _tip(ch.rig, h, (h["joint"][0] - lo["joint"][0], h["joint"][1] - lo["joint"][1]))


def _hand_tip(ch, fr, lower: str, hand: str, grip: bool = False) -> Tuple[float, float]:
    return _pt(ch, fr, hand, _end_q(ch, lower, hand, grip))


def _planted(ch, fr) -> Dict[str, Tuple[float, float]]:
    """Stage points of the ground ends (feet / paws) in frame fr: where they stand."""
    from src.gallery.visuals import cutout as CU
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    free = getattr(ch, "_aim_free", ())
    held = getattr(ch, "_aim_hold", None) or {}
    return {end: held.get(end) or _pt(ch, fr, lower, by_id[end]["joint"])
            for end, lower, upper, _o, _p in CU.ground_ends(ch.rig)
            if upper and lower and end in by_id and end not in free}


def _grounded(ch, fr) -> Dict[str, Tuple[float, float]]:
    """Stage points of the ground ends on the ground in frame fr (a lifted paw, a step in the air: not)."""
    from src.gallery.visuals import cutout as CU
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    tol = max(0.75, 0.6 * ch.k)
    T0 = R.pose_transforms(ch.rig, {})
    out = {}
    for end, lower, upper, _low, pts in CU.ground_ends(ch.rig):
        if not (lower and upper and end in by_id and pts):
            continue
        rest = max(R.apply(T0[end], *q)[1] for q in pts)
        low = max(_pt(ch, fr, end, q)[1] for q in pts)
        if low >= fr["xy"][1] + rest * ch.k - tol:
            out[end] = _pt(ch, fr, lower, by_id[end]["joint"])
    return out


def _hold_ends(ch, fr, prev, hold: Dict[str, Tuple[float, float]]) -> None:
    """Through a run of aim beats (and the holds after them) every end on the ground stays where it stood as the
    run began (the frame before it: the clip's blend into the reach pose slid a snake's tail, a bird's
    feet); an end in the air joins where it first touches down."""
    if not hold and prev is not None and prev["face"] == fr["face"]:
        hold.update(_grounded(ch, prev))
    for end, xy in _grounded(ch, fr).items():
        hold.setdefault(end, xy)


def _replant(ch, fr, at: Dict[str, Tuple[float, float]]) -> None:
    """Legs re-solved so each end is back on its planted point (a chest bend swung the front legs with it: the paws
    slid / sank)."""
    from src.gallery.visuals import cutout as CU
    for end, lower, upper, _o, _p in CU.ground_ends(ch.rig):
        if end in at:
            CU._reach_to(ch, fr, end, lower, upper, at[end])
    _recompute(ch, fr)


def _below_knee(ch, fr, y: float) -> bool:
    """Stage y lies below the reacher's knees (as it stands in fr): a low part (a dog's paw, a thing on the ground)
    is reached down on a knee, not by folding over it."""
    from src.gallery.visuals import cutout as CU
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    knees = [_pt(ch, fr, upper, by_id[lower]["joint"])[1] for _e, lower, upper, _o, _p in CU.ground_ends(ch.rig)
             if upper and lower and lower in by_id]
    return bool(knees) and y > min(knees)


def _crouch(ch, fr, drop_px: float, at: Optional[Dict[str, Tuple[float, float]]] = None,
            kneel: bool = False) -> None:
    """Lower the hips by drop_px with the feet where they are (``at``: the planted points; default where they
    are now) (legs re-solved two-bone); a drop the legs cannot fold to (a foot would slide) is cut to the deepest
    that keeps them planted. ``kneel``: a knee may come down to the ground (a reach to the ground)."""
    from src.gallery.visuals import cutout as CU
    if drop_px <= 0.5:
        return
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    at = at if at is not None else _planted(ch, fr)
    legs = []
    for end, lower, upper, _off, _pts in CU.ground_ends(ch.rig):
        if upper and lower and end in at:
            legs.append((end, lower, upper, at[end]))
    per = 1.0 / (max(1e-6, ch.k) * float(ch.rig.get("unit") or 1.0))
    keep = ({pid: dict(p) for pid, p in fr["pose"].items()}, dict(fr["root"]))
    lims = R.joint_limits(ch.rig)
    fold = {lower: CU.fold_cos(ch.rig, lower) for _e, lower, _u, _at in legs if not lims.get(lower)}

    def attempt(d: float) -> float:
        fr["pose"] = {pid: dict(p) for pid, p in keep[0].items()}
        fr["root"] = {**keep[1], "y": keep[1].get("y", 0.0) + d * per}
        _recompute(ch, fr)
        for end, lower, upper, at in legs:
            CU._reach_to(ch, fr, end, lower, upper, at)
        bad = 0.0
        for end, lower, upper, at in legs:
            bad = max(bad, math.dist(_pt(ch, fr, lower, by_id[end]["joint"]), at))
            kx, ky = _pt(ch, fr, upper, by_id[lower]["joint"])
            shin = math.dist(by_id[lower]["joint"], by_id[end]["joint"]) * ch.k
            if ky > at[1] - (0.0 if kneel else C.CUTOUT_AIM_KNEE_SHIN * shin):
                bad = max(bad, C.CUTOUT_AIM_FOOT_SLIP_PX * 2)
            if lower in fold:
                hx, hy = _pt(ch, fr, by_id[upper]["parent"] or upper, by_id[upper]["joint"])
                fx, fy = _pt(ch, fr, lower, by_id[end]["joint"])
                l1, l2 = math.dist((hx, hy), (kx, ky)), math.dist((kx, ky), (fx, fy))
                if l1 > 1e-6 and l2 > 1e-6 and \
                        ((kx - hx) * (fx - kx) + (ky - hy) * (fy - ky)) / (l1 * l2) < fold[lower]:
                    bad = max(bad, C.CUTOUT_AIM_FOOT_SLIP_PX * 2)
        return bad
    if attempt(drop_px) <= C.CUTOUT_AIM_FOOT_SLIP_PX:
        return
    lo, hi = 0.0, drop_px
    for _ in range(8):
        mid = (lo + hi) / 2
        if attempt(mid) <= C.CUTOUT_AIM_FOOT_SLIP_PX:
            lo = mid
        else:
            hi = mid
    attempt(lo)


def _solve_arm(ch, fr, aim: Aim, target, w: float, chars: Dict[str, Any]) -> float:
    """Bend / crouch as needed, then two-bone each arm. Returns (miss px, target below the tip px) of the first
    hand."""
    from src.gallery.visuals import cutout as CU
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    sides = arms(ch.rig, aim.hand, aim.use)
    up, lo, hd = sides[0]
    pu = by_id[up]
    r = reach_px(ch, aim.hand, aim.use)
    std = _by_std(ch.rig)

    def shoulder():
        return _pt(ch, fr, pu["parent"], pu["joint"]) if pu["parent"] else _pt(ch, fr, up, pu["joint"])
    at = _planted(ch, fr)
    sx, sy = shoulder()
    far = math.dist((sx, sy), target)
    chest = std.get("chest")
    meet = aim.ev is not None and _meeting(aim, ch, fr["t"], chars) is not None
    if chest is not None and far > r * 0.92 and aim.kind != "point" and not meet and aim.use != "foot" \
            and not getattr(aim, "raise_how", None) and aim.meet != "embrace":
        _turn_toward(ch, fr, chest["id"], chest["joint"], shoulder, target, w * 0.5, C.CUTOUT_AIM_BEND_MAX_DEG * w)
        _replant(ch, fr, at)
        sx, sy = shoulder()
        far = math.dist((sx, sy), target)
    if far > r * 0.92 and target[1] > sy and aim.kind != "point" and aim.use != "foot" \
            and not getattr(aim, "raise_how", None):
        kneel = aim.ground or _below_knee(ch, fr, target[1])
        room = C.CUTOUT_AIM_KNEEL_MAX if kneel else C.CUTOUT_AIM_CROUCH_MAX
        dy = min(room * ch.height_px(), target[1] - sy - math.sqrt(max(0.0, (r * 0.85) ** 2
                                                                    - (target[0] - sx) ** 2)))
        _crouch(ch, fr, max(0.0, dy) * w, at, kneel=kneel)
    miss = (0.0, 0.0)
    for k, (u_id, l_id, h_id) in enumerate(sides):
        ph, pl = by_id[h_id], by_id[l_id]
        grip = aim.grips() and k == 0
        hand_len = math.dist(ph["joint"], _end_q(ch, l_id, h_id, grip)) * ch.k
        pu_ = by_id[u_id]
        bx, by = _pt(ch, fr, pu_["parent"], pu_["joint"]) if pu_["parent"] else _pt(ch, fr, u_id, pu_["joint"])
        tx, ty = target
        if k == 1:
            tx -= fr["face"] * hand_len * 0.6
        d = math.dist((bx, by), (tx, ty))
        if aim.kind == "point":
            tx, ty = bx + (tx - bx) / max(d, 1e-6) * r * 2, by + (ty - by) / max(d, 1e-6) * r * 2
            d = math.dist((bx, by), (tx, ty))
        hx, hy = _pt(ch, fr, l_id, ph["joint"])
        ex, ey = bx, by
        for _ in range(3):
            dd = max(1e-6, math.dist((ex, ey), (tx, ty)))
            wx, wy = tx - (tx - ex) / dd * hand_len, ty - (ty - ey) / dd * hand_len
            CU._reach_to(ch, fr, h_id, l_id, u_id, (hx + (wx - hx) * w, hy + (wy - hy) * w))
            ex, ey = _pt(ch, fr, u_id, pl["joint"])
        fr["pose"].setdefault(h_id, {})["rotate"] = fr["pose"].get(h_id, {}).get("rotate", 0.0) * (1 - w)
        _recompute(ch, fr)
        if aim.kind != "point" and w >= 0.999:
            gx, gy = _pt(ch, fr, l_id, ph["joint"])
            for _ in range(C.CUTOUT_AIM_TIP_PASSES):
                px_, py_ = _hand_tip(ch, fr, l_id, h_id, grip)
                if math.dist((px_, py_), (tx, ty)) <= 0.5:
                    break
                gx, gy = gx + tx - px_, gy + ty - py_
                CU._reach_to(ch, fr, h_id, l_id, u_id, (gx, gy))
                _recompute(ch, fr)
        if k == 0:
            if aim.kind != "point":
                hx, hy = _hand_tip(ch, fr, l_id, h_id, grip)
                miss = (math.dist((hx, hy), target), target[1] - hy)
    return miss


def _reaching_ends(ch, aim: Aim) -> set:
    """Ground ends on the limb that reaches (its hand, a cane in it): never held."""
    from src.gallery.visuals import cutout as CU
    ids = {x for chain in arms(ch.rig, aim.hand, aim.use) for x in chain}
    return {e for e, lower, upper, _o, _p in CU.ground_ends(ch.rig) if e in ids or lower in ids or upper in ids}


def _legs_hold(ch, fr, at: Dict[str, Tuple[float, float]]) -> bool:
    """Every leg standing on ``at`` still reaches its spot from its hip as fr stands (no further than its length,
    folded no tighter than its limit: cutout.leg_spans)."""
    from src.gallery.visuals import cutout as CU
    by_id = {p["id"]: p for p in ch.rig["parts"]}
    span = CU.leg_spans(ch.rig)
    for end, _lower, upper, _o, _p in CU.ground_ends(ch.rig):
        if end not in at or end not in span:
            continue
        pu = by_id[upper]
        hip = _pt(ch, fr, pu["parent"], pu["joint"]) if pu["parent"] else _pt(ch, fr, upper, pu["joint"])
        d = math.dist(hip, at[end])
        least, most = span[end]
        if d > most * ch.k + 0.5 or d < least * ch.k - 0.5:
            return False
    return True


def _bend_within_legs(ch, fr, pid: str, was: float, at: Dict[str, Tuple[float, float]]) -> None:
    """A chest bend toward the target goes only as far as the legs standing on ``at`` still reach their spots (a
    cat's give leaned past its front paws: they slid)."""
    pr = fr["pose"].setdefault(pid, {})
    now = float(pr.get("rotate", 0.0))
    if abs(now - was) < 1e-6 or _legs_hold(ch, fr, at):
        return
    pr["rotate"] = was
    _recompute(ch, fr)
    if not _legs_hold(ch, fr, at):
        pr["rotate"] = now  # they did not hold before it either: the bend is not what loses them
        _recompute(ch, fr)
        return
    lo, hi = 0.0, 1.0
    for _ in range(8):
        mid = (lo + hi) / 2
        pr["rotate"] = was + (now - was) * mid
        _recompute(ch, fr)
        lo, hi = (mid, hi) if _legs_hold(ch, fr, at) else (lo, mid)
    pr["rotate"] = was + (now - was) * lo
    _recompute(ch, fr)


def _solve_muzzle(ch, fr, target, w: float, grip: bool = False) -> Tuple[float, float]:
    """CCD over chest, neck, head so the head's tip (a grip: its grip point) reaches the target: (miss px, target
    below the tip px)."""
    chain = _muzzle(ch.rig)
    if not chain:
        return 0.0, 0.0
    tid, q = mouth_end(ch.rig, grip)

    def tip():
        return _pt(ch, fr, tid, q)
    at = _planted(ch, fr)
    chest0 = float((fr["pose"].get(chain[0]["id"]) or {}).get("rotate", 0.0)) if chain[0]["std"] == "chest" else 0.0

    def ccd():
        for _ in range(C.CUTOUT_AIM_CCD_PASSES):
            if math.dist(tip(), target) <= 0.5:
                break
            for p in reversed(chain):
                cap = 60.0
                if p["std"] == "chest":
                    now = float((fr["pose"].get(p["id"]) or {}).get("rotate", 0.0)) - chest0
                    cap = max(0.0, C.CUTOUT_AIM_BEND_MAX_DEG - abs(now))
                was = float((fr["pose"].get(p["id"]) or {}).get("rotate", 0.0))
                _turn_toward(ch, fr, p["id"], p["joint"], tip, target, w, cap)
                if p["std"] == "chest":
                    _bend_within_legs(ch, fr, p["id"], was, at)
            _replant(ch, fr, at)
    ccd()
    base = chain[1] if len(chain) > 1 else chain[0]
    length = reach_px(ch)
    dropped = 0.0
    for _ in range(2):
        if math.dist(tip(), target) <= 1.0:
            break
        bx, by = _pt(ch, fr, ch_parent(ch, base["id"]) or base["id"], base["joint"])
        if target[1] <= by:
            break
        need = (target[1] - by) - math.sqrt(max(0.0, (length * 0.95) ** 2 - (target[0] - bx) ** 2))
        room = C.CUTOUT_AIM_CROUCH_MAX * ch.height_px() - dropped
        drop = min(room, max(need, math.dist(tip(), target))) * w
        if drop <= 0.5:
            break
        y0 = fr["root"].get("y", 0.0)
        _crouch(ch, fr, drop, at)
        got = (fr["root"].get("y", 0.0) - y0) * max(1e-6, ch.k) * float(ch.rig.get("unit") or 1.0)
        dropped += got
        ccd()
        if got < 0.5:
            break
    tx, ty = tip()
    return math.dist((tx, ty), target), target[1] - ty


def _look(ch, fr, target, w: float) -> None:
    std = _by_std(ch.rig)
    head = std.get("head")
    if head is None:
        return
    tid, q = muzzle_tip(ch.rig)
    for name, share in (("neck", 0.4), ("head", 0.6)):
        p = std.get(name)
        if p is not None:
            _turn_toward(ch, fr, p["id"], p["joint"], lambda: _pt(ch, fr, tid, q), target,
                         w * share * C.CUTOUT_AIM_LOOK_SHARE, C.CUTOUT_AIM_LOOK_MAX_DEG)


def _pick_hand(ch, seg, frames: List[Dict[str, Any]], times: List[float], chars, carriers) -> None:
    """The hand the call left to the engine (no ``hand``): the near arm, unless its pose at the beat's end covers
    the face (pose_read) and the far arm's does not (drawn behind the head)."""
    aim = seg.aim_beat
    if getattr(aim, "hand_given", True) or aim.hand != "near" or aim.use not in ("", "hand") or getattr(aim, "own", None) \
            or not arms(ch.rig, "far") or not arms(ch.rig):
        return
    from src.gallery.visuals import pose_read as PR
    i = max((n for n, t in enumerate(times) if seg.t0 <= t <= seg.t1 + 1e-9), default=None)
    if i is None:
        return
    target = _target_at(aim, ch, i, chars, carriers)
    if target is None:
        return

    ok = C.CUTOUT_AIM_MISS_PX * max(1.0, ch.k)
    if holds(ch, chars, "near", seg.t0):
        return  # The near hand holds something: the far one cannot throw / give it

    def covers(hand: str) -> Tuple[bool, float]:
        fr = {**frames[i], "pose": {k: dict(v) for k, v in frames[i]["pose"].items()},
              "root": dict(frames[i]["root"])}
        _recompute(ch, fr)
        aim.hand = hand
        miss = _solve_arm(ch, fr, aim, target, 1.0, chars)[0]
        if not getattr(aim, "raise_how", None) and (aim.ev is None or _meeting(aim, ch, fr["t"], chars) is None):
            _look(ch, fr, target, 1.0)
        side = "_r" if hand == "near" else "_l"
        return any(f["rule"] == "limb_head" and f["limb"].endswith(side)
                   for f in PR.frame_faults(ch.rig, fr["T"], fr["pose"])), miss
    near, near_miss = covers("near")
    far, far_miss = covers("far") if near else (True, 0.0)
    aim.hand = "far" if near and not far and (aim.kind == "point" or far_miss <= max(ok, near_miss)) else "near"
    if aim.hand == "far":
        seg.hand_note = "far"


def _shoulder_at(ch, fr, aim: "Aim") -> Optional[Tuple[float, float]]:
    got = arms(ch.rig, "near" if aim.hand == "both" else aim.hand, aim.use)
    if not got:
        return None
    u = next(p for p in ch.rig["parts"] if p["id"] == got[0][0])
    return _pt(ch, fr, u["parent"], u["joint"]) if u["parent"] else _pt(ch, fr, u["id"], u["joint"])


def _note_hold(ch, fr, aim: "Aim", kept: Dict[str, Any]) -> None:
    """Remember where a reaching hand ended relative to its shoulder (for _keep_holding)."""
    base = _shoulder_at(ch, fr, aim)
    end = _end_at(ch, fr, aim) if base is not None else None
    if end is not None:
        kept[aim.hand] = ((end[0] - base[0]) * fr["face"], end[1] - base[1], aim)


def _keep_holding(ch, fr, t: float, chars: Dict[str, Any], kept: Dict[str, Any]) -> None:
    """Through a move (walk) after its reaches, a hand that still holds what it gripped stays where it held it
    relative to its shoulder (no arm swing: a carried box, a pushed cart)."""
    for hand, (dx, dy, aim) in list(kept.items()):
        if _held_by(aim, ch, chars, t) is None:
            continue
        base = _shoulder_at(ch, fr, aim)
        if base is None:
            continue
        probe = Aim("point", None, None, aim.hand, "still", "", aim.use)
        probe.grip, probe.held_end = aim.grip, aim.held_end
        target = (base[0] + dx * fr["face"], base[1] + dy)
        probe.xy = target
        _solve_arm(ch, fr, probe, target, 1.0, chars)


def _chained(ch, seg, segs) -> Optional[Any]:
    """The aim beat that ends as ``seg`` starts with the same limb (hand / mouth), so ``seg`` eases from where that
    one ended (a hand on a handle stays on it; a lift goes on from the grip)."""
    a = seg.aim_beat
    if getattr(a, "raise_how", None):
        return None
    return next((s for s in segs if s is not seg and abs(s.t1 - seg.t0) < 1e-6
                 and s.aim_beat.hand == a.hand and s.aim_beat.use == a.use
                 and not getattr(s.aim_beat, "raise_how", None)), None)


def solve(ch, frames: List[Dict[str, Any]], times: List[float], chars: Dict[str, Any],
          carriers: Dict[str, List[Dict[str, Any]]]) -> None:
    """Every aim beat of ``ch``, frame by frame (after planting). Sets seg.aim_miss = the worst miss (px) once
    the hand is there."""
    segs = [s for s in ch.segs if getattr(s, "aim_beat", None) is not None]
    if not segs:
        return
    for s in segs:
        s._aim_chars = chars
        s.aim_miss, s.aim_below = 0.0, 0.0
        s.aim_hold_miss, s.aim_hold_at = 0.0, None
        s.cycle_travel = None
        s.aim_beat._gain = None
    ch._aim_times = times
    ch._aim_frames = frames
    for s in segs:
        s.aim_own = [x for chain in arms(ch.rig, s.aim_beat.hand, s.aim_beat.use) for x in chain] \
            if getattr(s.aim_beat, "own", None) else []
    kept: Dict[str, Any] = {}
    hold: Dict[str, Tuple[float, float]] = {}
    for s in segs:
        _pick_hand(ch, s, frames, times, chars, carriers)
        if getattr(s.aim_beat, "raise_far", False):
            s.hand_note = "far"
    for i, (fr, t) in enumerate(zip(frames, times)):
        seg = next((s for s in segs if s.t0 - 1e-9 <= t < s.t1 + 1e-9), None)
        held = None
        if seg is None:
            later = [s for s in ch.segs if not s.additive and s.t0 <= t + 1e-9]
            last = max(later, key=lambda s: s.t0) if later else None
            if last is not None and getattr(last, "aim_beat", None) is not None:
                seg = held = last
        if seg is None or seg.moves:
            hold = {}
        if seg is None:
            _keep_holding(ch, fr, t, chars, kept)
            continue
        aim = seg.aim_beat
        target = _target_at(aim, ch, i, chars, carriers)
        if target is None:
            continue
        if not seg.moves:
            _hold_ends(ch, fr, frames[i - 1] if i else None, hold)
        w = 1.0 if held is not None else _weight(seg, t)
        t_in = seg.t0 + in_seconds(seg)
        contact = target
        _al, cyc_lift, cyc_on = _profile(aim, t, t_in)
        target = _cycle_target(aim, ch, i, t, t_in, target, chars, carriers)
        ch._aim_free = free_ends(ch, aim) | _reaching_ends(ch, aim)
        ch._aim_hold = {e: xy for e, xy in hold.items() if e not in ch._aim_free}
        if getattr(aim, "raise_how", None) and w < 0.999:
            target, w = _raise_arc(ch, fr, aim, target, w), 1.0
        ws = w
        prev = _chained(ch, seg, segs) if w < 0.999 and held is None else None
        p0 = _target_at(prev.aim_beat, ch, i, chars, carriers) if prev is not None else None
        if prev is None and w < 0.999 and held is None:
            if not hasattr(seg, "_from_hold"):
                k = kept.get(aim.hand)
                seg._from_hold = k if k is not None and _held_by(k[2], ch, chars, seg.t0) is not None else None
            k = seg._from_hold
            base = _shoulder_at(ch, fr, k[2]) if k is not None else None
            if base is not None:
                p0 = (base[0] + k[0] * fr["face"], base[1] + k[1])
        if p0 is not None:
            target, ws = (p0[0] + (target[0] - p0[0]) * w, p0[1] + (target[1] - p0[1]) * w), 1.0
        if arms(ch.rig, aim.hand, aim.use):
            miss = _solve_arm(ch, fr, aim, target, ws, chars)
        else:
            miss = _solve_muzzle(ch, fr, target, ws, aim.grips())
        if ch._aim_hold:
            _replant(ch, fr, _planted(ch, fr))
        ch._aim_free, ch._aim_hold = (), None
        _note_hold(ch, fr, aim, kept)
        if getattr(aim, "raise_how", None):
            pass
        elif aim.meet == "embrace" or getattr(aim, "own", None):
            pass
        elif not arms(ch.rig, aim.hand, aim.use):
            pass
        elif aim.ev is None or _meeting(aim, ch, t, chars) is None:
            _look(ch, fr, target, w)
        if cyc_on and held is None:
            end = _end_at(ch, fr, aim)
            if end is not None:
                seg.cycle_travel = max(seg.cycle_travel or 0.0, math.dist(end, contact))
        if aim.ev is not None and aim.ev.get("_inset"):
            miss = (max(0.0, miss[0] - aim.ev["_inset"]), miss[1])
        if cyc_on and cyc_lift > C.CUTOUT_AIM_LIFTED_SHARE:
            pass
        elif w >= 0.999 and held is None:
            if miss[0] > seg.aim_miss:
                seg.aim_miss, seg.aim_below = miss
        elif held is not None and aim.kind != "point" and miss[0] > seg.aim_hold_miss:
            seg.aim_hold_miss, seg.aim_hold_at = miss[0], t
    ch._aim_frames = None

