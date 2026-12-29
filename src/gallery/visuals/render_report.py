"""The render report: what a scene render realised, from engine state (not the spec).

While ``collecting()`` is open (visual-tool's render), the cutout builder (``record_cutout``: characters with
their realised beat segments, scenery plants, captions), the camera pass (``record_camera``: keys, the per-frame
track, bounds clamps) and the scene renderer (``record_scene``: the validated, staged scene) hand over their
facts. ``build`` walks the staged scene (camera groups included, so boxes are on-screen px) and returns one
JSON-able dict:

- ``beats``: realised beat table (who, what, t0-t1, applied / shortened / lengthened / cut / ignored, key moment)
- ``actors``: per character (and scenery plant at key times) samples at each beat start / mid / end and the
  last frame: feet x / y (px and %), box, on-screen share, layer + draw rank, facing, expression, clip
- ``captions``: on-screen windows (shown, fully shown); ``camera``: asked keys, realised moves (start, 90 %,
  settle), drift after the last key, bounds clamps
- ``end``: end state per character vs the last beat that set it; ``notes``: contradictions (kind, times, text)
- ``picks`` / ``closeups``: frame times (beat key moments, camera changes, start, end) and actor crops

``text(report)`` is the compact model-facing form; the dict is stored with the Gallery spec
(``render_report``). Extension point: ``register_check(fn)``; ``fn(facts)`` returns note dicts (kind, text,
t, class?) added to ``notes``; class ``not_met`` leads the text and marks the result (visual-tool outcome,
acceptance ticks refused)
``fix`` = the engine corrected its own default (info)
(other passes add depth / semantics checks without touching this module). ``evidence(owner, image_id)`` = the
stored report + frames of the delivered file (plan checks).
"""
from __future__ import annotations

import math
import re
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Dict, List, Optional, Tuple

from src import constants as C

REPORT: ContextVar[Optional["Collector"]] = ContextVar("visual_render_report", default=None)
CHECKS: List[Callable[["Facts"], List[Dict[str, Any]]]] = []


def register_check(fn: Callable[["Facts"], List[Dict[str, Any]]]):
    """Add a report check: ``fn(facts) -> [{"kind", "text", "t": [t0, t1]?}]`` (usable as a decorator)."""
    if fn not in CHECKS:
        CHECKS.append(fn)
    return fn


def _load_checks() -> None:
    """The modules that register checks, imported before any report is built, so a report never depends on what
    else this process happened to import (a render process running a plain scene had no cover check; the
    app, with the cutout loaded, did: the reports differed)."""
    import importlib
    for name in C.RENDER_REPORT_CHECK_MODULES:
        importlib.import_module(name)


class Collector:
    def __init__(self):
        self.cutout: Optional[Dict[str, Any]] = None
        self.camera: Optional[Dict[str, Any]] = None
        self.report: Optional[Dict[str, Any]] = None
        self.d_id: Optional[int] = None


@contextmanager
def collecting():
    """Collect engine facts of the renders inside; the collector's ``report`` is the last scene's."""
    col = Collector()
    tok = REPORT.set(col)
    try:
        yield col
    finally:
        REPORT.reset(tok)


def record_cutout(**facts: Any) -> None:
    col = REPORT.get()
    if col is not None:
        col.cutout, col.report, col.d_id = facts, None, None


def record_camera(**facts: Any) -> None:
    col = REPORT.get()
    if col is not None:
        col.camera, col.report, col.d_id = facts, None, None


def record_scene(d: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The report of validated scene ``d`` (built once per scene while collecting); None when not collecting or
    the report cannot be built (a report never fails a render)."""
    col = REPORT.get()
    if col is None or not isinstance(d, dict) or "nodes" not in d:
        return None
    if col.report is not None and col.d_id == id(d):
        return col.report
    try:
        col.report = build(d, col.cutout, col.camera)
    except Exception:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).warning("render report failed", exc_info=True)
        col.report = None
    col.d_id = id(d)
    return col.report


def realised_alt(d: Dict[str, Any], alt: str) -> str:
    """Alt text with the realised end state appended (cutout renders while collecting); else ``alt``."""
    rep = record_scene(d)
    tail = end_sentence(rep) if rep else ""
    if not tail:
        return alt
    base = str(alt or "").rstrip()
    room = 400 - len(tail) - 1
    if len(base) > room:
        base = base[:room].rsplit(" ", 1)[0].rstrip(",;.") + "..."
    return f"{base} {tail}".strip()


# ── facts ─────────────────────────────────────────────────────────────────

def _snake(v: Any) -> str:
    from src.gallery.visuals.words import snake
    return snake(v) if isinstance(v, str) else ""


class Facts:
    """What checks see: the scene ``d``, the cutout facts, the camera facts, the report so far and per-owner
    samples ``boxes[owner][t] =`` (screen px)."""

    def __init__(self, d, cut, cam, rep):
        self.d, self.cut, self.cam, self.rep = d, cut or {}, cam or {}, rep
        self.W, self.H = float(d["width"]), float(d["height"])
        self.boxes: Dict[str, Dict[float, Tuple[float, float, float, float, int, str]]] = {}
        self.mats: Dict[str, Dict[float, Any]] = {}
        self.times: List[float] = []

    @property
    def chars(self) -> Dict[str, Any]:
        return self.cut.get("chars") or {}

    def box(self, owner: str, t: float):
        got = self.boxes.get(owner) or {}
        if not got:
            return None
        k = min(got, key=lambda x: abs(x - t))
        return got[k]

    def screen_y(self, owner: str, t: float, x: float, y: float) -> Optional[float]:
        """Screen y of scene point (x, y) drawn with ``owner`` at t (camera and layer depth included)."""
        got = self.mats.get(owner) or {}
        if not got:
            return None
        from src.gallery.visuals import scene as SC
        m = got.get(t)
        if m is None:
            m = got[min(got, key=lambda k: abs(k - t))]
        return SC._ap(m, x, y)[1]

    def on_share(self, b) -> float:
        if b is None:
            return 0.0
        x0, y0, x1, y1 = b[:4]
        area = max(1e-6, (x1 - x0) * (y1 - y0))
        seen = max(0.0, min(x1, self.W) - max(x0, 0.0)) * max(0.0, min(y1, self.H) - max(y0, 0.0))
        return max(0.0, min(1.0, seen / area))


def _owners(d: Dict[str, Any], ids: List[str]) -> Dict[str, str]:
    """node id -> owner (character / plant id) for every node whose id starts with "<owner>-"; a landing's dust
    puffs ("<owner>-dust<n>-<i>") are not the owner's body (they spread past its feet)."""
    from src.gallery.visuals.scene import _walk
    order = sorted(ids, key=len, reverse=True)
    out = {}
    for n in _walk(d["nodes"]):
        if not n.id:
            continue
        for o in order:
            if n.id == o or n.id.startswith(o + "-"):
                if not re.fullmatch(r"dust\d+-\d+", n.id[len(o) + 1:]):
                    out[n.id] = o
                break
    return out


def _layer_name(nid: str) -> str:
    if nid == "front":
        return "front rows"
    if nid.startswith("_cam_"):
        name = nid[5:].lstrip("_")
        return "" if re.fullmatch(r"els\d+", name) else name
    if nid.startswith("_layer_") or nid.startswith("layer_"):
        return nid.split("_", 2)[-1]
    return ""


def _sample(d, prep, t: float, owner_of: Dict[str, str], want: set,
            mats: Optional[Dict[str, Any]] = None) -> Dict[str, list]:
    """``mats`` gets each owner's outer matrix (its world / scene px -> screen px, before its own jump offset)."""
    from src.gallery.visuals import scene as SC
    dd, r, inside = prep
    out: Dict[str, list] = {}
    idx = [0]
    parts = {k for k, o in owner_of.items() if o in want}

    def add(own, box, layer):
        cur = out.get(own)
        if cur is None:
            out[own] = [box[0], box[1], box[2], box[3], idx[0], layer]
        else:
            cur[0], cur[1] = min(cur[0], box[0]), min(cur[1], box[1])
            cur[2], cur[3] = max(cur[2], box[2]), max(cur[3], box[3])

    def walk(nodes, tt, m, op, layer):
        for n in nodes:
            idx[0] += 1
            if n.type == "group" and not (n.id in parts or inside.get(id(n), set()) & parts):
                continue
            if n.type != "group" and n.id not in parts:
                continue
            nt = tt - n.tshift
            pr = SC._props(n, nt, r)
            o = op * float(pr.get("opacity", 1.0) if pr.get("opacity") is not None else 1.0)
            if o < 0.05:
                continue
            own = owner_of.get(n.id) if n.id else None
            if own is not None and mats is not None and own not in mats:
                mats[own] = m
            if own is not None and n.id != own and not inside.get(id(n), set()) & parts:
                try:
                    add(own, SC._px_bounds(m, SC._node_bbox(n, r, nt, False)), layer)
                except Exception:  # noqa: BLE001  # a part the box code cannot size
                    pass
                continue
            if n.type == "group":
                loc = SC._local(n, pr, r, nt)
                mn = m if loc is None else SC._mul(m, loc)
                walk(SC._ordered(n.children, nt, r), nt, SC._move(mn, pr.get("x", 0.0), pr.get("y", 0.0)), o,
                     _layer_name(n.id or "") or layer)
    walk(SC._ordered(dd["nodes"], float(t), r), float(t), SC._ID, 1.0, "main")
    return out


def _expr_at(ch, t: float) -> str:
    face = getattr(ch, "face", None)
    if not isinstance(face, dict):
        return ""
    from src.gallery.visuals import face_rig as FR
    cur = ""
    for t0, name in FR.timeline(face):
        if t0 <= t + 1e-9:
            cur = name if isinstance(name, str) else "own"
    return cur or "neutral"


def _clip_at(ch, t: float) -> str:
    live = [s for s in ch.segs if not s.additive and s.t0 <= t + 1e-9 and t < s.t1 - 1e-9]
    if live:
        s = max(live, key=lambda s: s.t0)
        return str(getattr(s, "label", None) or (s.clip or {}).get("name") or "")
    done = [s for s in ch.segs if not s.additive and s.t1 <= t + 1e-9]
    if done:
        s = max(done, key=lambda s: s.t1)
        return f"held {(s.clip or {}).get('name') or ''}".strip()
    return str(getattr(ch, "rest", "") or "")


def _face_word(f: int) -> str:
    return "right" if f >= 0 else "left"


def _r(v: float, nd: int = 2) -> float:
    return round(float(v), nd)


def _beat_rows(cut: Dict[str, Any], dur: float) -> List[Dict[str, Any]]:
    from src.gallery.visuals.cutout import _BEAT_ALIASES
    chars = cut.get("chars") or {}
    narration = list(cut.get("narration") or [])
    rows = []
    if dur <= 1e-9:
        dur = float("inf")
    for i, b in enumerate(cut.get("beats") or []):
        if not isinstance(b, dict):
            continue
        bl = {_BEAT_ALIASES.get(_snake(k), _snake(k)): x for k, x in b.items()}
        who = _snake(bl.get("who"))
        ch = chars.get(who)
        do = bl.get("do")
        if isinstance(do, dict):
            do = str(do.get("name") or "own motion")
        do = do if isinstance(do, str) else ("pose" if bl.get("pose") or bl.get("keys") else str(do or ""))
        row: Dict[str, Any] = {"i": i, "who": who, "do": str(do)}
        line = next((ln for ln in narration if ln.where == f"beats[{i}]"), None)
        if ch is None and line is not None:
            row.update(who=C.CUTOUT_NARRATION_ID, do="say", say=line.text, t0=_r(line.t0), t1=_r(min(line.t1, dur)),
                       status="cut" if line.t0 >= dur - 1e-6 else "applied", moves=False,
                       key=_r((line.t0 + min(line.t1, dur)) / 2))
            rows.append(row)
            continue
        segs = [s for s in (ch.segs if ch is not None else []) if getattr(s, "where", None) == f"beats[{i}]"]
        main = [s for s in segs if not s.additive] or segs
        if not main and (getattr(ch, "replaced", None) or {}).get(f"beats[{i}]"):
            by = ch.replaced[f"beats[{i}]"]
            row.update(status="replaced", why=f"{by} starts at the same time (one main motion at a time; "
                                              f"layer \"add\" on {by} plays it over this one)")
            rows.append(row)
            continue
        if not main:
            row.update(status="ignored", why="no character or motion")
            rows.append(row)
            continue
        m0 = main[0]
        t0 = m0.t0
        t1 = max(s.t1 for s in main)
        asked = float(getattr(m0, "asked_t1", None) or t1)
        clip = str(getattr(m0, "label", None) or (m0.clip or {}).get("name") or do)
        row.update(clip=clip, t0=_r(t0), t1=_r(min(t1, dur)), asked=[_r(t0), _r(asked)])
        if t0 >= dur - 1e-6:
            row.update(status="cut", why=f"starts at {t0:.2f}s, after the clip ends ({dur:.2f}s)")
        elif t1 > dur + 1e-3:
            row.update(status="cut", why=f"the clip ends at {dur:.2f}s, {t1 - dur:.2f}s before the beat would end")
        elif t1 < asked - 0.05:
            row.update(status="shortened", why=f"asked {asked - t0:.2f}s, ran {t1 - t0:.2f}s")
            cut = next((getattr(s, "cut") for s in main if getattr(s, "cut", None)), None)
            if cut:
                row["why"] += f"; cut by {cut[0]} starting at {cut[1]:.2f}s"
        elif t1 > asked + 0.05:
            row.update(status="lengthened", why=f"asked {asked - t0:.2f}s, ran {t1 - t0:.2f}s")
        else:
            row["status"] = "applied"
        row["moves"] = bool(m0.moves)
        if getattr(m0, "turn", None):
            row["turn"] = [_r(m0.turn[0]), _r(m0.turn[1])]
        if getattr(m0, "target", None):
            row["to"] = m0.target
            if getattr(m0, "gap_w", None) is not None:
                row["gap"] = float(m0.gap_w)
        for k in ("expression", "temporary", "facing", "say", "jump"):
            if bl.get(k) not in (None, "", False):
                row[k] = bl[k] if isinstance(bl[k], (str, int, float, bool)) else True
        jumps = [j for j in ((ch.fx or {}).get("jump") or []) if isinstance(j, dict)
                 and t0 - 1e-6 <= float(j.get("at") or 0.0) <= max(t1, t0 + 0.1)]
        if jumps:
            row["jump_at"] = _r(float(jumps[0].get("at") or t0))
        row["key"] = _r(t1 if m0.moves else (t0 + min(t1, dur)) / 2)
        rows.append(row)
    return rows


def _runs(times: List[float], flags: List[bool], step: float) -> List[Tuple[float, float]]:
    out, start, last = [], None, None
    for t, f in zip(times, flags):
        if f:
            if start is None or t - last > step * 1.5:
                if start is not None:
                    out.append((start, last))
                start = t
            last = t
    if start is not None:
        out.append((start, last))
    return out


def _channel_runs(times: List[float], speed: List[float], fps: float, cuts: List[float]
                  ) -> List[Tuple[int, int]]:
    """(first, last) track indexes of moving runs of one camera channel, split at key starts / arrivals."""
    flags = [x > C.RENDER_REPORT_CAMERA_STILL_PX for x in speed]
    gap = max(1, int(round(C.RENDER_REPORT_CAMERA_GAP_SECONDS * fps)))
    runs: List[List[int]] = []
    for i, f in enumerate(flags):
        if not f:
            continue
        if runs and i - runs[-1][1] <= gap and not any(times[runs[-1][1]] < c <= times[i] for c in cuts):
            runs[-1][1] = i
        else:
            runs.append([i, i])
    out = []
    for ia, ib in runs:
        marks = [ia] + [min(range(ia, ib + 1), key=lambda j: abs(times[j] - c)) for c in cuts
                        if times[ia] < c < times[ib]] + [ib + 1]
        for x, y in zip(marks, marks[1:]):
            if y - 1 >= x and sum(speed[x:y]) >= C.RENDER_REPORT_CAMERA_MOVE_PX:
                out.append((x, y - 1))
    return out


def _camera(cam: Dict[str, Any], dur: float) -> Optional[Dict[str, Any]]:
    """The realised camera, measured from its per-frame track: zoom and pan as separate channels (a follow pan at a
    close zoom never hides when the zoom arrived), runs split at key starts / arrivals; each key gets the
    time its zoom was reached."""
    track = cam.get("track") or []
    if len(track) < 2:
        return None
    W = float(cam.get("W") or 1)
    fps = float(cam.get("fps") or 15)
    times = [row[0] for row in track]

    def near(t: float) -> int:
        return min(range(len(times)), key=lambda i: abs(times[i] - t))
    keys = []
    raw_keys = cam.get("keys") or []
    for q, k in enumerate(raw_keys):
        st = k.get("state") or {}
        what = " ".join(str(st[x]) for x in ("framing", "follow", "subject", "other") if st.get(x))
        if st.get("zoom") is not None:
            what += f" zoom {float(st['zoom']):g}"
        if st.get("x") is not None or st.get("y") is not None:
            what += f" at {st.get('x', '-')},{st.get('y', '-')}"
        ln = float(k.get("length") or 0.0)
        row = {"t": _r(k["t"]), "arrive": _r(k["t"] + (0.0 if k.get("cut") else ln)),
               "what": what.strip() or "-", "cut": bool(k.get("cut"))}
        nxt = raw_keys[q + 1]["t"] if q + 1 < len(raw_keys) else times[-1]
        ia, ib = near(k["t"]), near(min(nxt, times[-1]))
        if ib > ia and q > 0:
            z_end = track[near(min(row["arrive"], nxt))][3]
            z0 = track[ia][3]
            if abs(math.log(max(1e-6, z_end) / max(1e-6, z0))) > C.RENDER_REPORT_ZOOM_DRIFT:
                got = next((times[i] for i in range(ia, ib + 1) if abs(math.log(max(1e-6, track[i][3])
                                                                                / max(1e-6, z_end)))
                            <= C.RENDER_REPORT_ZOOM_DRIFT / 2), None)
                if got is not None:
                    row["zoom_reached"] = [_r(got), _r(z_end)]
        keys.append(row)
    cuts = [] if cam.get("auto") else sorted({k["t"] for k in keys if k["t"] > 0} |
                                             {k["arrive"] for k in keys if k["arrive"] > 0})
    channels = {
        "zoom": [0.0] + [W / 2 * abs(math.log(max(1e-6, b[3]) / max(1e-6, a[3]))) for a, b in zip(track, track[1:])],
        "pan": [0.0] + [math.hypot(b[1] - a[1], b[2] - a[2]) * max(1e-6, b[3]) for a, b in zip(track, track[1:])],
        "roll": [0.0] + [abs(b[4] - a[4]) * W / 120 for a, b in zip(track, track[1:])]}
    follow_of = []
    for t in times:
        live = [k for k in raw_keys if k["t"] <= t + 1e-9]
        st = (live[-1] if live else raw_keys[0] if raw_keys else {}).get("state") or {}
        follow_of.append(st.get("follow") or (st.get("subject") if st.get("framing") else None))
    moves = []
    for what, speed in channels.items():
        for ia, ib in _channel_runs(times, speed, fps, cuts):
            seg = speed[ia:ib + 1]
            total = sum(seg) or 1.0
            acc, t90 = 0.0, times[ib]
            for t, x in zip(times[ia:ib + 1], seg):
                acc += x
                if acc >= total * C.RENDER_REPORT_CAMERA_SETTLED_SHARE:
                    t90 = t
                    break
            start = times[max(0, ia - 1)]
            mv = {"what": what, "t0": _r(start), "t90": _r(t90), "t1": _r(times[ib]),
                  "zoom": [_r(track[max(0, ia - 1)][3]), _r(track[ib][3])], "max_px": _r(max(seg), 1)}
            who = {f for f in follow_of[ia:ib + 1] if f}
            if what == "pan" and len(who) == 1:
                mv["follows"] = who.pop()
            moves.append(mv)
    moves.sort(key=lambda m: (m["t0"], m["what"]))
    out: Dict[str, Any] = {"keys": keys, "moves": moves, "auto": bool(cam.get("auto"))}
    last_key = max([k["arrive"] for k in keys] or [0.0])
    windows = [tuple(w) for w in cam.get("breathe") or []]
    if keys and last_key > 0 and not out["auto"]:
        at = near(last_key)
        z0 = track[at][3]
        drift = [row[0] for row in track[at:] if abs(math.log(max(1e-6, row[3]) / max(1e-6, z0)))
                 > C.RENDER_REPORT_ZOOM_DRIFT and not any(a <= row[0] <= b for a, b in windows)]
        if drift:
            out["zoom_after_last_key"] = {"t": [_r(drift[0]), _r(drift[-1])], "zoom": [_r(z0), _r(track[-1][3])]}
    if windows:
        out["breathe"] = [[_r(a), _r(b)] for a, b in windows]
    clamps = cam.get("clamps") or []
    if clamps:
        worst = max(clamps, key=lambda c: math.hypot(c[1], c[2]))
        out["clamp"] = {"t": [_r(clamps[0][0]), _r(clamps[-1][0])], "px": _r(math.hypot(worst[1], worst[2]), 0),
                        "dx": _r(worst[1], 0), "dy": _r(worst[2], 0)}
    if cam.get("raised"):
        out["zoom_raised"] = True
    return out


def build(d: Dict[str, Any], cut: Optional[Dict[str, Any]], cam: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The report dict of validated, staged scene ``d`` (see the module doc)."""
    from src.gallery.visuals.staging import _world_prep
    W, H = float(d["width"]), float(d["height"])
    fps = float(d.get("fps") or 15)
    frames = int(d.get("frames") or 1)
    dur = round(frames / fps, 4) if frames > 1 else 0.0
    t_end = max(0.0, (frames - 1) / fps) if frames > 1 else 0.0
    rep: Dict[str, Any] = {"version": 1, "size": [int(W), int(H)], "duration": _r(dur), "fps": fps,
                           "frames": frames, "last_frame": _r(t_end), "beats": [], "actors": {}, "captions": [],
                           "camera": None, "end": {}, "notes": [], "picks": [], "closeups": []}
    facts = Facts(d, cut, cam, rep)
    cut = cut or {}
    chars = cut.get("chars") or {}
    plants = {pc.id: layer for layer, pc in (cut.get("plants") or [])}
    names = cut.get("names") or {}
    rep["beats"] = _beat_rows(cut, dur) if chars else []
    for b in rep["beats"]:
        if "t1" in b:
            b["end_at"] = _r(max(b["t0"], b["t1"] - 0.5 / fps), 4)
            if b.get("moves"):
                b["key"] = b["end_at"]
    if cam:
        rep["camera"] = _camera(cam, dur)
    for cap in cut.get("captions") or []:
        try:
            op = cap["animate"]["opacity"]
            text = next(c["text"] for c in cap["children"] if c.get("type") == "text").replace("\n", " ")
        except (KeyError, IndexError, TypeError, StopIteration):
            continue
        info = cap.get("_subtitle") or cap.get("_bubble") or {}
        band = info.get("band")
        who, style = (list(cap.get("_says") or []) + [None, None])[:2]
        rep["captions"].append({"id": cap.get("id"), "text": str(text), "shown": [_r(op[1][0]), _r(op[4][0])],
                                "full": [_r(op[2][0]), _r(op[3][0])], **({"band": band} if band else {}),
                                **({"who": who, "style": style} if who else {}),
                                **({"named": bool(info.get("named"))} if style == "subtitle" else {})})
    if chars or plants:
        prep = _world_prep(d)
        owner_of = _owners(d, list(chars) + list(plants))
        facts.prep, facts.owner_of = prep, owner_of
        step = max(1, math.ceil(frames / C.RENDER_REPORT_MAX_SAMPLES))
        dense = [round(min(t_end, i / fps), 4) for i in range(0, frames, step)] or [0.0]
        if dense[-1] < t_end - 1e-6:
            dense.append(round(t_end, 4))
        key = {0.0, round(t_end, 4)}
        for b in rep["beats"]:
            if "t0" in b:
                key |= {round(b["t0"], 4), round((b["t0"] + b["t1"]) / 2, 4), round(b["end_at"], 4),
                        round(b["key"], 4)}
        key = {k for k in key if 0 <= k <= round(t_end, 4)}
        jumps = []
        for cid, ch in chars.items():
            for j in (ch.fx or {}).get("jump") or []:
                if isinstance(j, dict) and j.get("at") is not None:
                    a = float(j["at"])
                    jumps.append((cid, a, _air(ch, j, float(d["height"]))))
                    dense += [round(min(t_end, a + k * 0.5 / fps), 4) for k in range(int(1.6 * fps) * 2)]
        times = sorted(set(dense) | key)
        facts.times = times
        cast = set(chars)
        for t in times:
            want = cast | (set(plants) if t in key else set())
            mats: Dict[str, Any] = {}
            got = _sample(d, prep, t, owner_of, want, mats)
            for own, b in got.items():
                facts.boxes.setdefault(own, {})[t] = tuple(b)
            for own, m in mats.items():
                facts.mats.setdefault(own, {})[t] = m
        _actors(facts, rep, chars, plants, names, sorted(key), t_end)
        _notes(facts, rep, chars, plants, names, times, jumps, t_end, fps)
    _load_checks()
    for fn in CHECKS:
        try:
            rep["notes"] += [n for n in (fn(facts) or []) if isinstance(n, dict) and n.get("text")]
        except Exception:  # noqa: BLE001  # one check failing never hides the rest
            import logging
            logging.getLogger(__name__).warning("render report check %s failed", fn, exc_info=True)
    rep["picks"] = picks(rep)
    rep["closeups"] = closeups(facts, rep)
    return rep


def _actor_row(facts: Facts, own: str, t: float, ch=None, label: str = "") -> Optional[Dict[str, Any]]:
    b = facts.boxes.get(own, {}).get(t)
    if b is None:
        return None
    x0, y0, x1, y1, idx, layer = b
    fx, fy = (x0 + x1) / 2, y1
    row = {"t": _r(t), "at": label, "feet": [_r(fx, 0), _r(fy, 0)],
           "feet_pct": [_r(100 * fx / facts.W, 1), _r(100 * fy / facts.H, 1)],
           "box": [_r(x0, 0), _r(y0, 0), _r(x1, 0), _r(y1, 0)], "on": _r(100 * facts.on_share(b), 0),
           "layer": layer, "draw": int(idx)}
    if ch is not None:
        row.update(facing=_face_word(ch.facing_at(t)), face=_expr_at(ch, t), clip=_clip_at(ch, t))
    return row


def _actors(facts: Facts, rep, chars, plants, names, key: List[float], t_end: float) -> None:
    for t in key:
        here = sorted((b[4], own) for own, bt in facts.boxes.items() for tt, b in bt.items() if tt == t)
        facts.rank = getattr(facts, "rank", {})
        for i, (_ix, own) in enumerate(here):
            facts.rank[(own, t)] = (i + 1, len(here))
    for cid, ch in chars.items():
        own_beats = [b for b in rep["beats"] if b.get("who") == cid and "t0" in b]
        samples = []
        marks: List[Tuple[float, str]] = [(0.0, "start")]
        for b in own_beats:
            marks += [(b["t0"], f"b{b['i']} start"), ((b["t0"] + b["t1"]) / 2, f"b{b['i']} mid"),
                      (b.get("end_at", b["t1"]), f"b{b['i']} end")]
        marks.append((t_end, "last frame"))
        seen = set()
        for t, label in marks:
            t = round(min(t_end, max(0.0, t)), 4)
            if t in seen or t not in facts.boxes.get(cid, {}):
                if t not in facts.boxes.get(cid, {}):
                    samples.append({"t": _r(t), "at": label, "on": 0, "hidden": True,
                                    "facing": _face_word(ch.facing_at(t)), "face": _expr_at(ch, t),
                                    "clip": _clip_at(ch, t)})
                    seen.add(t)
                continue
            seen.add(t)
            row = _actor_row(facts, cid, t, ch, label)
            if row:
                rk = getattr(facts, "rank", {}).get((cid, t))
                if rk:
                    row["draw"] = f"{rk[0]}/{rk[1]}"
                samples.append(row)
        rep["actors"][cid] = {"name": names.get(cid, cid), "kind": "character", "samples": samples}
    for pid, layer in plants.items():
        bt = facts.boxes.get(pid) or {}
        if not bt:
            continue
        t0 = min(bt)
        row = _actor_row(facts, pid, t0)
        rep["actors"][pid] = {"name": pid, "kind": "scenery", "layer": "front rows" if layer == "front" else layer,
                              "samples": [row] if row else []}


def _note(rep, kind: str, text: str, t: Optional[Tuple[float, float]] = None) -> None:
    n = {"kind": kind, "text": text}
    if t is not None:
        n["t"] = [_r(t[0]), _r(t[1])]
    rep["notes"].append(n)


def _span(a: float, b: float) -> str:
    return f"{a:.2f}s" if abs(b - a) < 1e-6 else f"{a:.2f}-{b:.2f}s"


def _air(ch, opt: Dict[str, Any], scene_h: float) -> float:
    """A jump's time in the air (its own air, else from its rise and the scene gravity)."""
    if isinstance(opt.get("air"), (int, float)):
        return float(opt["air"])
    from src.gallery.visuals import physics as PH
    h = opt.get("height")
    if not isinstance(h, (int, float)):
        name = _snake(opt.get("preset") or opt.get("size") or "jump")
        h = C.CUTOUT_JUMP_HEIGHTS.get(name, C.CUTOUT_JUMP_HEIGHTS["jump"]) * ch.height_px()
    try:
        return float(PH.arc((0.0, 0.0), (0.0, 0.0), 0.0, height=float(h), gravity=PH.gravity_for(scene_h))["air"])
    except Exception:  # noqa: BLE001  # a jump the physics cannot time: the old window
        return 1.6


def _entrance_end(ch) -> float:
    """When a character placed offscreen_left / _right (``enters``) ends its first move, else 0."""
    if not getattr(ch, "enters", False):
        return 0.0
    moves = [s for s in getattr(ch, "segs", []) if not s.additive and getattr(s, "moves", False)]
    return min(moves, key=lambda s: s.t0).t1 if moves else 0.0


def _notes(facts: Facts, rep, chars, plants, names, times, jumps, t_end: float, fps: float) -> None:
    W, H = facts.W, facts.H
    step = 1.0 / fps
    for cid in chars:
        bt = facts.boxes.get(cid, {})
        ts = [t for t in times]
        shares = [facts.on_share(bt.get(t)) for t in ts]
        enter = _entrance_end(chars[cid])
        if enter > 0:
            shares = [1.0 if t < enter - 1e-6 else s for t, s in zip(ts, shares)]
        noted_end = False
        for a, b in _runs(ts, [s <= 1e-3 for s in shares], step):
            if b - a >= C.RENDER_REPORT_HIDDEN_SECONDS:
                _note(rep, "hidden", f"{cid} is not on screen {_span(a, b)}", (a, b))
                noted_end = noted_end or b >= ts[-1] - 1e-6
        ch = chars[cid]
        main = [s for s in getattr(ch, "segs", []) if not s.additive and not s.idle]
        exits = bool(main) and getattr(max(main, key=lambda s: s.t1), "exits", False)
        if shares and shares[-1] <= 1e-3 and not noted_end and not exits:
            _note(rep, "hidden", f"{cid} is off screen in the last frame ({ts[-1]:.2f}s)", (ts[-1], ts[-1]))
        for a, b in _runs(ts, [1e-3 < s < 1 - C.RENDER_REPORT_OFF_FRAME_SHARE for s in shares], step):
            if a <= 1e-6 or b - a >= C.RENDER_REPORT_OFF_FRAME_SECONDS:
                box = bt.get(a)
                side = ""
                if box:
                    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                    side = (" (left edge)" if cx < W * 0.25 else " (right edge)" if cx > W * 0.75 else
                            " (top edge)" if cy < H * 0.5 else " (bottom edge)")
                worst = min(s for t, s in zip(ts, shares) if a <= t <= b)
                first = "from the first frame, " if a <= 1e-6 else ""
                _note(rep, "off_frame", f"{cid} is more than half out of frame {first}{_span(a, b)}{side}, at worst "
                                        f"{100 * (1 - worst):.0f}% outside", (a, b))
    for row in rep["beats"]:
        if "t0" not in row or row.get("status") == "cut" or row["who"] not in chars:
            continue
        span = [t for t in times if row["t0"] - 1e-6 <= t <= row["t1"] + 1e-6]
        bt = facts.boxes.get(row["who"], {})
        if len(span) >= 2 and all(facts.on_share(bt.get(t)) <= 1e-3 for t in span):
            _note(rep, "unseen", f"beats[{row['i']}] ({row['who']} {row['do']} {_span(row['t0'], row['t1'])}) plays "
                                 f"while {row['who']} is off screen; start it when the camera shows it, or frame it",
                  (row["t0"], row["t1"]))
    for cid, at, air in jumps:
        bt = facts.boxes.get(cid, {})
        win = [(t, b) for t, b in bt.items() if at <= t <= at + air + 0.5 / fps]
        if not win:
            continue
        t_ap, b_ap = min(win, key=lambda tb: tb[1][1])
        for row in rep["beats"]:
            if row.get("who") == cid and row.get("jump_at") is not None and abs(row["jump_at"] - at) < 0.5:
                row["apex"] = {"t": _r(t_ap), "top_px": _r(b_ap[1], 0)}
                row["key"] = _r(t_ap)
        land = [(t, b) for t, b in bt.items() if at + air - 0.5 / fps <= t <= at + air + 0.3]
        low = max(land, key=lambda tb: tb[1][3]) if land else None
        before = facts.box(cid, max(0.0, at - 0.3))
        if low is not None and low[1][3] > H + 1.0 and facts.on_share(low[1]) > 0 and before is not None \
                and before[3] <= H + 1.0:
            _note(rep, "jump_off_frame", f"{cid} lands with its feet {low[1][3] - H:.0f} px below the frame at "
                                         f"{low[0]:.2f}s (the camera frame then); frame it wider at the landing",
                  (low[0], low[0]))
        kept = any(j.get("who") == cid for j in (facts.cam or {}).get("jump_kept") or [])
        if b_ap[1] < -1.0 and not kept:
            _note(rep, "jump_off_frame", f"{cid}'s jump apex at {t_ap:.2f}s reaches {-b_ap[1]:.0f} px above the "
                                         "frame top (the camera frame at that time)", (t_ap, t_ap))
    # Two characters standing in one another (place words too close for their sizes), never asked
    linked = {frozenset((r["who"], r["to"])) for r in rep["beats"] if r.get("to")}
    from src.gallery.visuals.verb_check import hiding
    linked |= {frozenset((a, b)) for a, b, _s in hiding(chars)}  # hides on purpose: verb_check measures it
    cast_ids = [c for c, ch in chars.items() if (getattr(ch, "rig", None) or {}).get("kind") not in ("plant", "object")
                and not getattr(ch, "attach_events", None)]
    for i, a in enumerate(cast_ids):
        for b in cast_ids[i + 1:]:
            if frozenset((a, b)) in linked:
                continue
            ba_t, bb_t = facts.boxes.get(a, {}), facts.boxes.get(b, {})
            flags, worst = [], 0.0
            for t in times:
                ba, bb = ba_t.get(t), bb_t.get(t)
                share = 0.0
                if ba is not None and bb is not None and min(ba[3], bb[3]) > max(ba[1], bb[1]) \
                        and abs(ba[3] - bb[3]) < C.RENDER_REPORT_SAME_GROUND_SHARE * H:
                    ix = min(ba[2], bb[2]) - max(ba[0], bb[0])
                    share = max(0.0, ix) / max(1e-6, min(ba[2] - ba[0], bb[2] - bb[0]))
                flags.append(share > C.RENDER_REPORT_CAST_OVERLAP_SHARE)
                worst = max(worst, share)
            for t0, t1 in _runs(times, flags, step):
                if t1 - t0 >= C.RENDER_REPORT_OFF_FRAME_SECONDS or (t0 <= 1e-6 and t1 >= times[-1] - 1e-6):
                    _note(rep, "overlap", f"{a} and {b} stand in one another {_span(t0, t1)} (up to {100 * worst:.0f}% "
                                          "of the narrower outline); place them further apart (at / to: px or "
                                          "\"NN%\"), or give z to say who is in front", (t0, t1))
                    break
    for row in rep["beats"]:
        tgt, gap = row.get("to"), row.get("gap")
        if not tgt or gap is None or gap <= 0 or "t1" not in row:
            continue
        t = min((x for x in times if x >= row.get("end_at", row["t1"]) - 1e-6), default=None)
        ba, bb = facts.boxes.get(row["who"], {}).get(t), facts.boxes.get(tgt, {}).get(t)
        if t is None or ba is None or bb is None:
            continue
        ix = min(ba[2], bb[2]) - max(ba[0], bb[0])
        narrow = min(ba[2] - ba[0], bb[2] - bb[0])
        if ix > C.RENDER_REPORT_OVERLAP_SHARE * narrow:
            _note(rep, "overlap", f"beats[{row['i']}] asked a gap between {row['who']} and {tgt}; at {t:.2f}s "
                                  f"their outlines overlap by {ix:.0f} px", (t, t))
    for cid, ch in chars.items():
        end = {"facing": _face_word(ch.facing_at(t_end)), "face": _expr_at(ch, t_end), "clip": _clip_at(ch, t_end)}
        last = facts.boxes.get(cid, {}).get(round(t_end, 4))
        if last is not None:
            end["feet_pct"] = [_r(100 * (last[0] + last[2]) / 2 / W, 1), _r(100 * last[3] / H, 1)]
            end["on"] = _r(100 * facts.on_share(last), 0)
        own = [b for b in rep["beats"] if b.get("who") == cid and "t0" in b
               and not (b.get("status") == "cut" and b["t0"] >= b["t1"])]
        asked_face = [b for b in own if isinstance(b.get("expression"), str)
                      and b.get("temporary") in (None, False)]
        if asked_face:
            b = max(asked_face, key=lambda x: x["t0"])
            end["face_asked"] = {"beat": b["i"], "t": b["t0"], "value": b["expression"]}
            if ch.face is not None and _snake(b["expression"]) != _snake(end["face"]):
                _note(rep, "end_state", f"{cid} ends with expression {end['face']}; the last beat that set one "
                                        f"(beats[{b['i']}] at {b['t0']:.2f}s) asked {b['expression']}",
                      (t_end, t_end))
        asked_dir = [b for b in own if _snake(b.get("facing") or "") in ("left", "right", "turn")
                     or _snake(b.get("facing") or "") in chars]
        if asked_dir:
            b = max(asked_dir, key=lambda x: x["t0"])
            seg = next((s for s in ch.segs if getattr(s, "where", None) == f"beats[{b['i']}]" and not s.additive),
                       None)
            if seg is not None:
                end["facing_asked"] = {"beat": b["i"], "value": _face_word(seg.facing)}
                if _face_word(seg.facing) != end["facing"]:
                    _note(rep, "end_state", f"{cid} ends facing {end['facing']}; the last beat that set a facing "
                                            f"(beats[{b['i']}]) turned it {_face_word(seg.facing)}", (t_end, t_end))
        rep["end"][cid] = end
    asked = (facts.cut or {}).get("asked_duration")
    if asked and rep["duration"] > float(asked) + C.CUTOUT_DURATION_SLACK:
        _note(rep, "duration", f"the clip runs {rep['duration']:g}s; the call asked duration {float(asked):g}s (the "
                               f"beats needed longer); fit: {float(asked):g} scales the beats to {float(asked):g}s",
              (float(asked), rep["duration"]))
    for cap in rep["captions"]:
        full = cap["full"][1] - cap["full"][0]
        if full < C.RENDER_REPORT_CAPTION_READ_SECONDS:
            _note(rep, "caption", f'caption "{cap["text"][:40]}" is fully visible only {max(0.0, full):.2f}s '
                                  f"({_span(*cap['full'])})", tuple(cap["full"]))
    cam = rep.get("camera") or {}
    if cam.get("zoom_after_last_key"):
        z = cam["zoom_after_last_key"]
        last = max(k["arrive"] for k in cam["keys"])
        _note(rep, "camera", f"the camera zoom keeps changing after its last key arrived ({last:g}s): "
                             f"{_span(*z['t'])}, zoom {z['zoom'][0]:g} then, {z['zoom'][1]:g} at the end", tuple(z["t"]))
    if cam.get("clamp"):
        c = cam["clamp"]
        _note(rep, "camera", f"the camera was held inside the drawing's bounds {_span(*c['t'])}, up to {c['px']:.0f} "
                             f"px from where it was aimed (dx {c['dx']:.0f}, dy {c['dy']:.0f})", tuple(c["t"]))


def _list(items: List[str], n: int = 3) -> str:
    return ", ".join(items[:n]) + (f" +{len(items) - n}" if len(items) > n else "")


# ── frame picks / close-ups ───────────────────────────────────────────────

def picks(rep: Dict[str, Any], cap: int = 0) -> List[Dict[str, Any]]:
    """Frame times worth looking at, by priority: start, last frame, each beat's key moment, camera moves (start,
    90 %), beat ends; merged when closer than RENDER_REPORT_MIN_PICK_GAP; at most ``cap`` (VISUAL_PREVIEW_MAX_FRAMES)."""
    cap = cap or C.VISUAL_PREVIEW_MAX_FRAMES
    end = float(rep.get("last_frame") or 0.0)
    if int(rep.get("frames") or 1) <= 1:
        return [{"t": 0.0, "label": "still"}]
    cands: List[Tuple[int, float, str]] = [(0, 0.0, "start"), (0, end, "end")]
    for b in rep.get("beats") or []:
        if "key" in b and b.get("status") != "ignored":
            what = "apex" if b.get("apex") else "arrives" if b.get("moves") else "mid"
            cands.append((1, float(b["key"]), f"b{b['i']} {b['who']} {b.get('do')} {what}"))
    cam = rep.get("camera") or {}
    for m in cam.get("moves") or []:
        cands.append((2, float(m["t0"]), f"camera {m.get('what', '')} starts".replace("  ", " ")))
        cands.append((2, float(m["t90"]), f"camera {m.get('what', '')} 90%".replace("  ", " ")))
    for c in rep.get("captions") or []:
        cands.append((2, (c["full"][0] + c["full"][1]) / 2, f'caption "{c["text"][:20]}"'))
    for b in rep.get("beats") or []:
        if "t1" in b:
            cands.append((3, float(b.get("end_at", b["t1"])), f"b{b['i']} ends"))
    from src.gallery.visuals.preview import pick_count
    n = pick_count(float(rep.get("duration") or end))
    cands += [(4, k * end / max(1, n - 1), "") for k in range(1, n - 1)]
    out: List[Tuple[float, str]] = []
    for _p, t, label in sorted(cands, key=lambda c: (c[0], c[1])):
        t = max(0.0, min(end, t))
        if len(out) >= cap:
            break
        if all(abs(t - o[0]) >= C.RENDER_REPORT_MIN_PICK_GAP for o in out):
            out.append((t, label))
    return [{"t": _r(t, 3), "label": label} for t, label in sorted(out)]


def closeups(facts: Facts, rep: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Crops round each acting character at its beats' key moments (screen px, padded), at most VISUAL_CLOSEUP_MAX."""
    out = []
    seen = set()
    for b in rep.get("beats") or []:
        who, t = b.get("who"), b.get("key")
        if t is None or who not in facts.boxes or (who, b["i"]) in seen:
            continue
        box = facts.box(who, float(t))
        if box is None or facts.on_share(box) <= 0.05:
            continue
        seen.add((who, b["i"]))
        out.append({"who": who, "t": _r(float(t), 3), "label": f"{who} b{b['i']} {b.get('do')}",
                    "box": [_r(v, 0) for v in _pad(box[:4], facts.W, facts.H)]})
        if len(out) >= C.VISUAL_CLOSEUP_MAX:
            break
    return out


def _pad(box, W: float, H: float) -> Tuple[float, float, float, float]:
    x0, y0, x1, y1 = box
    p = C.VISUAL_CLOSEUP_PAD * max(x1 - x0, y1 - y0)
    return max(0.0, x0 - p), max(0.0, y0 - p), min(W, x1 + p), min(H, y1 + p)


# ── text ──────────────────────────────────────────────────────────────────

def end_sentence(rep: Optional[Dict[str, Any]]) -> str:
    """One sentence: each character's realised end state (alt text / <desc>)."""
    if not rep or not rep.get("end"):
        return ""
    bits = []
    for cid, e in rep["end"].items():
        name = (rep.get("actors", {}).get(cid) or {}).get("name") or cid
        where = ""
        if e.get("on", 100) <= 0:
            where = "out of frame"
        elif e.get("feet_pct"):
            x = e["feet_pct"][0]
            where = "at the left" if x < 33 else "at the right" if x > 67 else "in the middle"
        face = e.get("face")
        parts = [p for p in (where, f"facing {e['facing']}", face if face and face != "neutral" else "") if p]
        bits.append(f"{name} " + ", ".join(parts))
    return "Ends with " + "; ".join(bits) + "."


def _sample_text(s: Dict[str, Any]) -> str:
    if s.get("hidden"):
        return f"{s['t']:.2f}s not drawn"
    bits = [f"{s['t']:.2f}s feet {s['feet_pct'][0]:g}%,{s['feet_pct'][1]:g}% ({s['feet'][0]:.0f},{s['feet'][1]:.0f}px)",
            f"on {s['on']:.0f}%", f"draw {s['draw']}" + (f" {s['layer']}" if s.get("layer") not in (None, "main") else "")]
    if s.get("facing"):
        bits += [s["facing"], s.get("face") or "", s.get("clip") or ""]
    return " ".join(b for b in bits if b)


def _move_text(m: Dict[str, Any]) -> str:
    what = m.get("what") or "moves"
    if what == "zoom":
        return f"zoom {m['zoom'][0]:g}->{m['zoom'][1]:g} {_span(m['t0'], m['t1'])} (90% by {m['t90']:.2f}s)"
    if what == "pan" and m.get("follows"):
        return f"pan {_span(m['t0'], m['t1'])} following {m['follows']}"
    return f"{what} {_span(m['t0'], m['t1'])} (90% by {m['t90']:.2f}s)"


def text(rep: Optional[Dict[str, Any]], limit: int = 0) -> str:
    """Compact, model-facing report: Measured facts first, then notes. ``limit`` lines (RENDER_REPORT_TEXT_LINES)."""
    if not rep:
        return ""
    limit = limit or C.RENDER_REPORT_TEXT_LINES
    W, H = rep["size"]
    head = f"Measured (from the render engine): {W}x{H}"
    if int(rep.get("frames") or 1) > 1:
        head += f", {rep['duration']:g}s, {rep['fps']:g} fps, last frame {rep['last_frame']:.2f}s"
    out = rep.get("output") or {}
    if out.get("kind"):
        head += f"; output {out['kind']}" + (f" because {out['cause']}" if out.get("cause") else "")
    lines = [head + "."]
    if rep.get("beats"):
        rows = []
        for b in rep["beats"]:
            if "t0" not in b:
                rows.append(f"b{b['i']} {b['who']} {b['do']}: ignored ({b.get('why', '')})")
                continue
            extra = f" ({b['why']})" if b.get("why") else ""
            if b.get("apex"):
                extra += f", apex {b['apex']['t']:.2f}s top {b['apex']['top_px']:.0f}px"
            if b.get("turn"):
                extra += f", turns first {_span(*b['turn'])}"
            span = "" if b["status"] == "cut" and b["t0"] >= b["t1"] else f" {b['t0']:.2f}-{b['t1']:.2f}s"
            rows.append(f"b{b['i']} {b['who']} {b['do']}{span} {b['status']}{extra}")
        lines.append("Beats: " + " | ".join(rows))
    for cid, a in (rep.get("actors") or {}).items():
        if a.get("kind") != "character":
            continue
        lines.append(f"{cid}: " + " | ".join(f"{s['at']} {_sample_text(s)}" for s in a["samples"]))
    if rep.get("captions"):
        lines.append("Captions: " + " | ".join(f'"{c["text"][:40]}" {_said_by(c)}shown {_span(*c["shown"])}, fully '
                                               f'{_span(*c["full"])}'
                                               + (f', {c["band"]}' if c.get("band") else "")
                                               for c in rep["captions"]))
    cam = rep.get("camera")
    if cam:
        kk = cam.get("keys") or []
        ks = ", ".join(f"{k['t']:g}s{'' if k['arrive'] <= k['t'] else '->' + format(k['arrive'], 'g') + 's'} "
                       f"{k['what']}" + (f" (zoom {k['zoom_reached'][1]:g} reached {k['zoom_reached'][0]:.2f}s)"
                                         if k.get("zoom_reached") else "") for k in kk[:C.CAMERA_REPORT_KEYS])
        if len(kk) > C.CAMERA_REPORT_KEYS:
            ks += f" +{len(kk) - C.CAMERA_REPORT_KEYS} more"
        mv = "; ".join(_move_text(m) for m in cam.get("moves") or []) or "still"
        head = "auto pan" if cam.get("auto") else f"keys {ks or '-'}"
        lines.append(f"Camera: {head}; {mv}")
    covered = _covered_text(rep)
    if covered:
        lines.append(covered)
    ends = []
    for cid, e in (rep.get("end") or {}).items():
        bit = f"{cid} facing {e['facing']}, {e['face'] or '-'}, {e['clip'] or '-'}"
        if e.get("feet_pct"):
            bit += f", feet {e['feet_pct'][0]:g}%,{e['feet_pct'][1]:g}%, on {e.get('on', 0):.0f}%"
        ends.append(bit)
    if ends:
        lines.append("End: " + " | ".join(ends))
    bad = not_met(rep)
    if bad:
        lines.insert(1, "NOT MET (the plan cannot tick a point on this render while these stand; change what each "
                        "names, then render again):\n" + "\n".join(f"- {t}" for t in bad))
    rest = [n for n in rep.get("notes") or [] if n.get("class") != NOT_MET_CLASS]
    if rest:
        lines.append("Report notes (engine facts; fix the input, then render again):")
        lines += [f"- {'engine fix: ' if n.get('class') == 'fix' else ''}{n['text']}" for n in rest]
    if len(lines) > limit:
        lines = lines[:limit - 1] + [f"... {len(lines) - limit + 1} more lines in the stored report"]
    return "\n".join(lines)


def _said_by(c: Dict[str, Any]) -> str:
    who, style = c.get("who"), c.get("style")
    if not who:
        return ""
    if style == "bubble":
        return f"bubble on {who} "
    if who == C.CUTOUT_NARRATION_ID:
        return "subtitle (narration) "
    return f"subtitle ({who}:) " if c.get("named") else f"subtitle ({who}, unnamed: one character in frame) "


def _covered_text(rep: Dict[str, Any]) -> str:
    bits = []
    for r in rep.get("cover") or []:
        if r.get("asked") is not None:
            m = r.get("measured")
            got = f"{m[0] * 100:.0f}-{m[1] * 100:.0f}%" if m else "not on screen"
            bits.append(f"{r['who']} {got} by {r['by']} {_span(*r['t'])} (asked {r['asked'] * 100:.0f}%, "
                        f"{'met' if r['met'] else 'NOT MET'})")
        elif r.get("worst", 0) > 0.005:
            bits.append(f"{r['who']} up to {r['worst'] * 100:.0f}% ({r['t'][0]:.2f}s)")
    return "Covered (painted share hidden): " + " | ".join(bits) if bits else ""


NOT_MET_CLASS = "not_met"


def not_met(rep: Optional[Dict[str, Any]]) -> List[str]:
    """Texts of the report's ``not met`` notes (found after the render: the file is saved, the ask is not met)."""
    return [str(n["text"]) for n in (rep or {}).get("notes") or []
            if isinstance(n, dict) and n.get("class") == NOT_MET_CLASS and n.get("text")]


def intended(fields: Any) -> str:
    """"Intended (the call): ..." of a cutout request: asked length / fps / camera keys and each beat as asked."""
    if not isinstance(fields, dict):
        return ""
    low = {_snake(k): v for k, v in fields.items()}
    bits = [f"{k} {low[k]}" for k in ("duration", "fps") if low.get(k) not in (None, "")]
    beats = low.get("beats") if isinstance(low.get("beats"), list) else []
    rows = []
    for i, b in enumerate(beats[:16]):
        if not isinstance(b, dict):
            continue
        bl = {_snake(k): x for k, x in b.items()}
        do = bl.get("do", "pose")
        do = str(do.get("name") or "own motion") if isinstance(do, dict) else do
        row = f"b{i} {bl.get('who', '?')} {do}"
        for k in ("to", "start", "length", "speed", "expression", "facing", "jump", "say"):
            if bl.get(k) not in (None, "", False):
                v = bl[k]
                row += f' {k} "{v}"' if k == "say" else f" {k} {v if isinstance(v, (str, int, float)) else '...'}"
        rows.append(row)
    cam = low.get("camera")
    if isinstance(cam, dict) and isinstance(cam.get("keys"), list):
        bits.append("camera keys at " + ", ".join(f"{k.get('t')}s" for k in cam["keys"] if isinstance(k, dict)))
    if not rows:
        return ""
    return "Intended (the call): " + "; ".join(bits + rows) + "."


def set_output(rep: Optional[Dict[str, Any]], kind: str, cause: str = "") -> None:
    """Output kind as one fact: vector | raster-in-SVG | raster, with the input that caused raster."""
    if rep is not None:
        rep["output"] = {"kind": kind, **({"cause": cause} if cause else {})}


# ── evidence (plan checks) ────────────────────────────────────────────────

def evidence(owner: Optional[str], image_id: str, *, times: Optional[List[float]] = None,
             images: bool = True) -> Dict[str, Any]:
    """The stored report of Gallery visual ``image_id`` + frames of the DELIVERED file at the report's picks (or
    ``times``): {"image_id", "file_hash", "report", "text", "frames": [{"t", "label"}], "sheet": JPEG bytes,
    "closeups": JPEG bytes or None, "drawn_from"}. LookupError when it is not the owner's visual."""
    from src.gallery.visuals import preview as P
    from src.tools.impl.media_refs import _gallery_row
    from src.vault import gallery as vault_gallery
    row = _gallery_row(owner, image_id=str(image_id).removeprefix("gallery:"))
    if row is None or not row.vault_path:
        raise LookupError(f"No Gallery image {image_id}")
    spec = vault_gallery.read_spec(row) or {}
    rep = spec.get("render_report") if isinstance(spec, dict) else None
    out: Dict[str, Any] = {"image_id": row.id, "file_hash": row.file_hash or "", "report": rep,
                           "text": text(rep) if rep else ""}
    if not images:
        return out
    from src.tools.impl.media_refs import _wiki_file
    path, _rel = _wiki_file(owner, row.vault_path)
    data = path.read_bytes()
    fmt = path.suffix.lower().lstrip(".")
    chosen = [{"t": float(t), "label": ""} for t in times] if times else (rep or {}).get("picks") or \
        [{"t": 0.0, "label": "start"}]
    look = P.delivered_look(data, fmt, chosen, (rep or {}).get("closeups") or [])
    out.update(frames=look["frames"], sheet=look["sheet"], closeups=look["closeups"], drawn_from=look["drawn_from"])
    return out
