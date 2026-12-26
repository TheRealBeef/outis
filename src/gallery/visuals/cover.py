"""Partial cover as an intent, placed and measured.

A character's ``cover`` ({by, share | part, from, until}, or a list) says how much of it the scenery hides from
the feet up while it is there. The cutout places world-fixed pieces (grass by default) along the strip of ground
the character covers then, each on the character's ground line + CUTOUT_FRONT_ROW_GAP (just nearer than it, so the
ground-line order draws them over it and anyone nearer over them), sized from the character's drawn height at that
depth. One placement pass; the render report then measures the painted share (``painted``: the character's own
paint against everything drawn after it, masks at CUTOUT_COVER_SCALE) at CUTOUT_COVER_SAMPLES times and says met or
not met (outside CUTOUT_COVER_TOLERANCE: a "not_met" note). Every other character gets its measured share at its
beat moments (a row, and a note at RENDER_REPORT_COVERED_SHARE or more), so the call can decide.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals import render_report as RR

_KEYS = ("by", "share", "part", "from", "until", "vary", "seed")


def _snake(x: Any) -> str:
    from src.gallery.visuals.words import snake
    return snake(x) if isinstance(x, str) else ""


def _num(x: Any) -> Optional[float]:
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    try:
        return float(str(x).strip())
    except (TypeError, ValueError):
        return None


def part_share(rig: Dict[str, Any], part: str) -> Optional[float]:
    """Share of the rig's drawn height from its feet up to ``part`` (CUTOUT_COVER_PARTS: a share or a joint)."""
    from src.gallery.visuals import rigs as R
    got = C.CUTOUT_COVER_PARTS.get(part)
    if isinstance(got, (int, float)):
        return float(got)
    _x0, y0, _x1, y1 = R.bounds(rig)
    joint = next((p for p in R.skeleton(rig) if p.get("std") == got), None)
    if joint is None or y1 - y0 <= 1e-6:
        return None
    return max(0.05, min(1.0, (y1 - float(joint["y"])) / (y1 - y0)))


def parse(v: Any, where: str, raw: Any, ch: Any, lib: Any, vary_of=None) -> List[Dict[str, Any]]:
    """The character's cover asks: [{by, rig, share, part, t0, t1, vary, seed}] (t1 None = to the end); errors on
    ``v``. ``vary_of(path, low) -> (vary, seed)``: the scenery scatter's own vary / seed parser."""
    if raw in (None, "", False, []):
        return []
    items = raw if isinstance(raw, list) else [raw]
    out = []
    for i, it in enumerate(items):
        w = f"{where}[{i}]" if isinstance(raw, list) else where
        if not isinstance(it, dict):
            v.err(w, '{"by": "grass", "share": 0.5, "from": 0, "until": {"beat": 1}} (share 0-1 of its height '
                     "from the feet up, or part " + " | ".join(C.CUTOUT_COVER_PARTS) + ")")
            continue
        low = {_snake(k): x for k, x in it.items()}
        for k in low:
            if k not in _KEYS:
                v.err(f"{w}.{k}", "keys: " + ", ".join(_KEYS))
        by = _snake(low.get("by") or "grass")
        rig = C.CUTOUT_COVER_BY.get(by) or by
        if lib.rig(rig, None)[0] is None:
            v.err(f"{w}.by", " | ".join(C.CUTOUT_COVER_BY) + " or a plant / prop rig name (herb, potted_plant ...), "
                             f"got {low.get('by')!r}")
            continue
        if (low.get("share") is None) == (low.get("part") is None):
            v.err(w, "share (0-1 of its drawn height, from the feet up) or part (" + " | ".join(C.CUTOUT_COVER_PARTS)
                     + ": up to it), one of them")
            continue
        part = _snake(low.get("part")) if low.get("part") is not None else ""
        share = _num(low.get("share")) if not part else part_share(ch.rig, part)
        if part and part not in C.CUTOUT_COVER_PARTS:
            v.err(f"{w}.part", " | ".join(C.CUTOUT_COVER_PARTS) + f", got {low.get('part')!r}")
            continue
        if share is None or not 0.0 < share <= 1.0:
            v.err(f"{w}.share" if not part else f"{w}.part",
                  "a share above 0 up to 1 (0.5 = half its height from the feet up)" if not part else
                  f"{ch.id}'s rig has no {C.CUTOUT_COVER_PARTS.get(part)} joint; give share instead")
            continue
        t0 = _num(low.get("from")) if low.get("from") is not None else 0.0
        t1 = _num(low.get("until")) if low.get("until") is not None else None
        if t0 is None or t0 < 0 or (low.get("until") is not None and (t1 is None or t1 <= t0)):
            v.err(w, "from / until: seconds or {\"beat\": n} (until after from)")
            continue
        vary, seed = vary_of(w, low) if vary_of is not None else (None, "")
        out.append({"by": by, "rig": rig, "share": round(float(share), 3), "part": part, "t0": t0, "t1": t1,
                    "vary": vary, "seed": seed})
    return out


def place(ch: Any, covers: List[Dict[str, Any]], stage: Any, lib: Any, end: float, wind: float,
          depth_factor, scatter_xs, jitter) -> List[Dict[str, Any]]:  # noqa: C901
    """Scenery plant dicts (cutout ``_scenery`` form) for ``ch``'s covers, placed by the scenery scatter itself
    (``scatter_xs`` uneven seeded gaps, ``jitter`` size / depth / flip, CUTOUT_GRASS_VARY; seeded per character
    and cover): across the strip it covers in each span, CUTOUT_COVER_SPACING x a piece's width apart on average,
    each a little nearer than its ground line there (CUTOUT_FRONT_ROW_GAP + up to CUTOUT_COVER_DEPTH_SPREAD of
    it), sized around the height that hides ``share`` of its drawn height. Whether that is met is measured
    (``check``), never tuned here."""
    from src.gallery.visuals import rigs as R
    out: List[Dict[str, Any]] = []
    u = stage.unit
    gap = C.CUTOUT_FRONT_ROW_GAP * u
    f0 = getattr(ch, "depth_f0", 1.0) or 1.0
    for j, cv in enumerate(covers):
        t1 = cv["t1"] if cv["t1"] is not None else end
        n = max(2, int((t1 - cv["t0"]) / C.CUTOUT_GROUND_SAMPLE_SECONDS) + 1)
        path = [ch.pos_at(cv["t0"] + (t1 - cv["t0"]) * i / (n - 1)) for i in range(n)]
        rig, _e = lib.rig(cv["rig"], None)
        bx0, by0, bx1, by1 = R.bounds(rig)
        px = C.CUTOUT_SCENERY_PLANT_PX.get(cv["rig"], by1 - by0)
        aspect = (bx1 - bx0) / max(1e-6, by1 - by0)
        half = 0.5 * ch.body

        def need(x: float) -> Tuple[float, float]:
            yc = min(path, key=lambda p: abs(p[0] - x))[1]
            drawn = ch.height_px() / f0 * depth_factor(stage, yc)
            return yc, (cv["share"] * drawn + gap) / C.CUTOUT_COVER_FILL
        x0, x1 = min(x for x, _y in path) - half, max(x for x, _y in path) + half
        width = max(1.0, x1 - x0)
        mean_h = sum(need(x0 + width * k / 4)[1] for k in range(5)) / 5
        piece_w = max(2.0, mean_h * aspect)
        count = max(3, int(math.ceil(width / (C.CUTOUT_COVER_SPACING * piece_w))))
        spec = {"vary": cv.get("vary") or {**C.CUTOUT_GRASS_VARY, "y": C.CUTOUT_COVER_DEPTH_SPREAD * gap},
                "seed": f"cover|{ch.id}|{j}|{cv.get('seed') or ''}"}
        for _try in range(64):
            xs = scatter_xs(spec, "cover", count, x0, width, 0.0)
            edges = [x0] + xs + [x0 + width]
            if max(b - a for a, b in zip(edges, edges[1:])) <= C.CUTOUT_COVER_MAX_GAP * piece_w:
                break
            count += max(1, count // 8)
        for i, x in enumerate(xs):
            jt = jitter(spec, "cover", i, width / count)
            yc, h = need(x)
            out.append({"rig": cv["rig"], "x": x, "y": yc + gap + jt["dy"], "layer": "cover",
                        "size": h * jt["size"] / (px * u), "amp": wind, "lean": 4.0 + jt["lean"] / 0.4,
                        "facing": -1 if jt["flip"] else 1, "piece": "cover", "covers": ch.id})
    return out


# ── painted coverage (render report) ──────────────────────────────────────

def painted(facts: RR.Facts, own: str, t: float) -> Optional[float]:
    """Share of ``own``'s painted height on screen at t that something drawn after it paints over (each painted
    row: its hidden share; captions and the other characters left out: scenery and elements only); None when it
    shows nothing then."""
    import numpy as np
    from PIL import Image
    from src.gallery.visuals import scene as SC
    prep, owner_of = getattr(facts, "prep", None), getattr(facts, "owner_of", None)
    if prep is None or owner_of is None:
        return None
    dd, r, inside = prep
    q = C.CUTOUT_COVER_SCALE
    size = (max(1, int(math.ceil(facts.W * q))), max(1, int(math.ceil(facts.H * q))))
    A = Image.new("RGBA", size, (0, 0, 0, 0))
    B = Image.new("RGBA", size, (0, 0, 0, 0))
    parts = {k for k, o in owner_of.items() if o == own}
    others = {k for k, o in owner_of.items() if o != own and o in facts.chars}
    seen = [False]

    def caption(nid: str) -> bool:
        return str(nid or "").startswith("caption-")

    def walk(nodes, tt, m):
        for n in nodes:
            sub = inside.get(id(n), set())
            if n.id in parts:
                SC._draw_node(A, n, tt, m, r)
                seen[0] = True
                continue
            mine, caps = bool(sub & parts), any(caption(x) for x in sub)
            if caption(n.id) or n.id in others or (not seen[0] and not mine) or (sub and sub <= others):
                continue
            if n.type == "group" and (mine or caps or sub & others):
                nt = tt - n.tshift
                pr = SC._props(n, nt, r)
                if float(pr.get("opacity", 1.0) if pr.get("opacity") is not None else 1.0) < 0.05:
                    continue
                loc = SC._local(n, pr, r, nt)
                mn = m if loc is None else SC._mul(m, loc)
                walk(SC._ordered(n.children, nt, r), nt, SC._move(mn, pr.get("x", 0.0), pr.get("y", 0.0)))
                continue
            if seen[0]:
                SC._draw_node(B, n, tt, m, r)
    walk(SC._ordered(dd["nodes"], float(t), r), float(t), (q, 0.0, 0.0, q, 0.0, 0.0))
    a = np.asarray(A.getchannel("A")) > 127
    rows = a.sum(axis=1)
    if int(rows.sum()) == 0:
        return None
    b = np.asarray(B.getchannel("A")) > 127
    hid = (a & b).sum(axis=1)
    on = rows > 0
    return float((hid[on] / rows[on]).mean())


def _times(a: float, b: float, n: int) -> List[float]:
    return [round(a + (b - a) * i / max(1, n - 1), 4) for i in range(n)]


def check(facts: RR.Facts) -> List[Dict[str, Any]]:
    """Covers asked: measured share range vs the ask (not met = a "not_met" note); every other character: its
    measured share at its beat moments (a note when RENDER_REPORT_COVERED_SHARE or more)."""
    rows, out = [], []
    t_end = float(facts.rep.get("last_frame") or 0.0)
    tol = C.CUTOUT_COVER_TOLERANCE
    for cid, ch in facts.chars.items():
        covers = getattr(ch, "cover", None) or []
        for cv in covers:
            a, b = max(0.0, cv["t0"]), min(t_end, cv["t1"] if cv["t1"] is not None else t_end)
            if b < a:
                continue
            got = [(t, s) for t in _times(a, b, C.CUTOUT_COVER_SAMPLES) for s in [painted(facts, cid, t)]
                   if s is not None]
            what = cv["part"] and f"up to its {cv['part']} ({cv['share'] * 100:.0f}%)" or f"{cv['share'] * 100:.0f}%"
            row = {"who": cid, "by": cv["by"], "asked": cv["share"], "part": cv["part"], "t": [a, b],
                   "measured": [round(min(s for _t, s in got), 3), round(max(s for _t, s in got), 3)] if got else None}
            row["met"] = bool(got) and all(abs(s - cv["share"]) <= tol for _t, s in got)
            rows.append(row)
            if not row["met"]:
                seen = (f"measured {row['measured'][0] * 100:.0f}-{row['measured'][1] * 100:.0f}% (painted, the "
                        "part on screen)" if got else f"{cid} is not on screen then")
                out.append({"kind": "cover", "class": RR.NOT_MET_CLASS, "t": [round(a, 2), round(b, 2)],
                            "text": f"{cid} covered {what} by {cv['by']} {RR._span(a, b)} was asked; {seen}"})
        if covers:
            continue
        keys = sorted({b_.get("key") for b_ in facts.rep.get("beats") or [] if b_.get("who") == cid
                       and b_.get("key") is not None})[:C.CUTOUT_COVER_KEY_SAMPLES] or [0.0]
        got = [(t, s) for t in keys if t <= t_end + 1e-6 for s in [painted(facts, cid, t)] if s is not None]
        if not got:
            continue
        t_w, worst = max(got, key=lambda ts: ts[1])
        rows.append({"who": cid, "asked": None, "worst": round(worst, 3), "t": [t_w, t_w]})
        if worst >= C.RENDER_REPORT_COVERED_SHARE:
            out.append({"kind": "covered", "t": [round(t_w, 2), round(t_w, 2)],
                        "text": f"{cid} is {worst * 100:.0f}% hidden at {t_w:.2f}s by scenery drawn over it (painted; "
                                "no cover asked): keep it, say it with cover {share}, or change the scenery near it"})
    facts.rep["cover"] = rows
    return out


RR.register_check(check)
