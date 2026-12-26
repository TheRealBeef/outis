"""Physics touches for cutout animation, as plain animate keys.

Pure maths, no rendering. Every function returns raw scene keys (``[[t, value, ease], ...]`` per prop) that
``motion_fx`` merges into an element's ``animate`` block, so the scene engine draws them like any other track.

    arc(p0, p1, t0, *, height, air=None, hang=0, gravity, fps) -> {"x": keys, "y": keys, "t1": landing time}
        Gravity parabola from p0 to p1 (screen px, y down). ``height`` = apex above the higher end; ``air``
        seconds (default from gravity: sqrt(2h/g) up + down); ``hang`` 0-0.9 slows the apex (float).
    squash_keys(t_off, t_land, *, squash, stretch, air) -> {"scale_x": keys, "scale_y": keys}
        Anticipation before take-off, stretch in flight, squash on landing, rebound, rest (volume kept).
    bounce(p0, floor_y, t0, *, times, decay, gravity, fps, dx=0) -> {"x", "y", "t1", "contacts": [t, ...]}
        Fall to the floor, then ``times`` hops each ``decay`` of the last height.
    settle(keys, *, amount, seconds, fps) -> keys
        Spring overshoot after every key that changes the value (damped cosine into the target).
    dust(x, y, t, *, count, size, seconds, seed, colour) -> [elements]
        Puffs that spread sideways from a landing point, grow and fade.
    landings(y_keys) -> [t, ...]
        Times a y track comes down and stops (end of a downward segment followed by a hold or a rise).
"""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

Key = List[Any]


def _r(v: float, nd: int = 3) -> float:
    return round(float(v), nd)


def gravity_for(height: float) -> float:
    """Default gravity scaled to the scene height (CUTOUT_GRAVITY is per 450 px)."""
    from src.constants import CUTOUT_GRAVITY
    return CUTOUT_GRAVITY * max(64.0, float(height)) / 450.0


def _parabola_k(y0: float, y1: float, height: float) -> float:
    d = y1 - y0
    top = min(y0, y1) - max(0.0, height)
    big_h = y0 - top
    if big_h <= 1e-9:
        return 0.0
    s = d + 2 * big_h
    return s + math.sqrt(max(0.0, s * s - d * d))


def _warp(s: float, hang: float) -> float:
    """Time warp: slower near the middle (apex), faster at the ends; monotonic for hang < 1."""
    return s + hang / (2 * math.pi) * math.sin(2 * math.pi * s)


def arc(p0: Sequence[float], p1: Sequence[float], t0: float, *, height: float, air: Optional[float] = None,
        hang: float = 0.0, gravity: float = 2600.0, fps: float = 30.0) -> Dict[str, Any]:
    from src.constants import CUTOUT_FX_MAX_SAMPLES
    x0, y0 = float(p0[0]), float(p0[1])
    x1, y1 = float(p1[0]), float(p1[1])
    height = max(0.0, float(height))
    top = min(y0, y1) - height
    if air is None or air <= 0:
        g = max(1.0, float(gravity))
        air = math.sqrt(2 * max(0.0, y0 - top) / g) + math.sqrt(2 * max(0.0, y1 - top) / g)
        air = max(air, 0.12)
    air = float(air)
    hang = max(0.0, min(0.9, float(hang)))
    k = _parabola_k(y0, y1, height)
    n = int(min(CUTOUT_FX_MAX_SAMPLES, max(8, math.ceil(air * max(fps, 12.0)))))
    xs: List[Key] = []
    ys: List[Key] = []
    for i in range(n + 1):
        s = i / n
        u = _warp(s, hang)
        t = t0 + s * air
        xs.append([_r(t), _r(x0 + (x1 - x0) * u, 2), "linear"])
        ys.append([_r(t), _r(y0 + (y1 - y0) * u - k * u * (1 - u), 2), "linear"])
    return {"x": xs, "y": ys, "t1": t0 + air, "air": air, "apex": top}


def squash_keys(t_off: float, t_land: float, *, squash: float, stretch: float,
                anticipate: bool = True, land: bool = True) -> Dict[str, List[Key]]:
    """scale_y / scale_x keys around one jump; scale_x = 1 / scale_y (area kept)."""
    squash = max(0.0, min(0.6, float(squash)))
    stretch = max(0.0, min(0.6, float(stretch)))
    air = max(0.05, t_land - t_off)
    sy: List[Tuple[float, float, str]] = []
    if anticipate:
        sy += [(t_off - 0.14, 1.0, "out"), (t_off - 0.05, 1 - squash * 0.6, "out")]
    else:
        sy += [(t_off, 1.0, "out")]
    sy += [(t_off + min(0.06, air * 0.2), 1 + stretch, "in_out"), (t_off + air * 0.45, 1.0, "in_out"),
           (t_land - min(0.05, air * 0.15), 1 + stretch * 0.8, "out")]
    if land:
        sy += [(t_land, 1.0, "out"), (t_land + 0.06, 1 - squash, "out"), (t_land + 0.18, 1 + squash * 0.25, "in_out"),
               (t_land + 0.32, 1.0, "in_out")]
    else:
        sy += [(t_land, 1.0, "in_out")]
    sy = [(max(0.0, t), v, e) for t, v, e in sy]
    out_y = [[_r(t), _r(v), e] for t, v, e in sy]
    out_x = [[_r(t), _r(1.0 / max(0.2, v)), e] for t, v, e in sy]
    return {"scale_y": out_y, "scale_x": out_x}


def bounce(p0: Sequence[float], floor_y: float, t0: float, *, times: int = 3, decay: float = 0.5,
           gravity: float = 2600.0, fps: float = 30.0, dx: float = 0.0, height: Optional[float] = None
           ) -> Dict[str, Any]:
    """Drop from p0 to the floor, then decaying hops. dx = sideways travel per hop (rolling ball).

    Every contact falls on the frame grid (k / fps) and the body stays on the floor for ``dwell`` (whole
    frames, at least 2) so a squash there is seen touching the floor (was: contacts between frames, the
    squash drawn up to 66 px in the air). ``contacts`` = when each touch starts; ``dwell`` returned."""
    x, y = float(p0[0]), float(p0[1])
    g = max(1.0, float(gravity))
    fps = max(1.0, float(fps))
    dwell = max(2, int(math.ceil(0.06 * fps))) / fps

    def on_grid(tt: float) -> float:
        return math.ceil(tt * fps - 1e-6) / fps

    xs: List[Key] = []
    ys: List[Key] = []
    contacts: List[float] = []
    t = float(t0)
    drop = max(0.0, floor_y - y)
    if drop > 0.5:
        fall = max(1.0 / fps, on_grid(t + math.sqrt(2 * drop / g)) - t)
        n = max(4, int(math.ceil(fall * fps)))
        for i in range(n + 1):
            s = i / n
            xs.append([_r(t + s * fall), _r(x + dx * 0.5 * s, 2), "linear"])
            ys.append([_r(t + s * fall), _r(y + drop * s * s, 2), "linear"])
        t += fall
        x += dx * 0.5
    contacts.append(t)
    h = drop if height is None else float(height)
    h = h * decay if drop > 0.5 or height is None else h
    for _ in range(max(0, int(times))):
        if h < 1.0:
            break
        if not xs:
            xs.append([_r(t), _r(x, 2), "linear"])
            ys.append([_r(t), _r(floor_y, 2), "linear"])
        t += dwell
        xs.append([_r(t), _r(x, 2), "linear"])
        ys.append([_r(t), _r(floor_y, 2), "linear"])
        air = math.sqrt(2 * h / g) * 2
        air = max(1, int(round(air * fps))) / fps
        a = arc((x, floor_y), (x + dx, floor_y), t, height=h, air=air, gravity=g, fps=fps)
        xs += a["x"][1:]
        ys += a["y"][1:]
        t = a["t1"]
        x += dx
        contacts.append(t)
        h *= decay
    if not ys:
        ys = [[_r(t0), _r(floor_y, 2), "linear"]]
        xs = [[_r(t0), _r(x, 2), "linear"]]
    return {"x": xs, "y": ys, "t1": t, "contacts": contacts, "dwell": dwell}


def settle(keys: Sequence[Sequence[Any]], *, amount: float = 0.15, seconds: float = 0.45, fps: float = 30.0,
           wobbles: float = 1.5) -> List[Key]:
    """Overshoot then settle at each key that changes the value (numbers only; others returned as they are)."""
    ks = [list(k) for k in keys]
    if len(ks) < 2 or not all(isinstance(k[1], (int, float)) for k in ks):
        return ks
    amount = max(0.0, min(1.0, float(amount)))
    out: List[Key] = [ks[0]]
    for i in range(1, len(ks)):
        prev, cur = ks[i - 1], ks[i]
        nxt_t = ks[i + 1][0] if i + 1 < len(ks) else None
        delta = float(cur[1]) - float(prev[1])
        out.append([cur[0], cur[1], "linear" if abs(delta) > 1e-9 and amount > 0 else (cur[2] if len(cur) > 2 else "")])
        if abs(delta) <= 1e-9 or amount <= 0:
            continue
        span = float(seconds) if nxt_t is None else min(float(seconds), (float(nxt_t) - float(cur[0])) * 0.9)
        if span <= 0.04:
            continue
        n = max(4, int(math.ceil(span * max(fps, 15.0))))
        for j in range(1, n + 1):
            s = j / n
            off = delta * amount * math.exp(-4.0 * s) * math.sin(math.pi * wobbles * 2 * s)
            off *= (1 - s)
            out.append([_r(float(cur[0]) + s * span), _r(float(cur[1]) + off, 3), "linear"])
    return out


def dust(x: float, y: float, t: float, *, count: int = 7, size: float = 14.0, seconds: float = 0.55,
         seed: int = 0, colour: str = "muted", spread: float = 3.0, id_prefix: str = "dust") -> List[Dict[str, Any]]:
    """Dust puff circles at a landing point (scene elements, hidden before ``t``)."""
    rnd = random.Random(int(seed) * 7919 + int(round(t * 1000)))
    out: List[Dict[str, Any]] = []
    count = max(1, min(40, int(count)))
    for i in range(count):
        side = -1 if i % 2 == 0 else 1
        reach = size * spread * (0.5 + rnd.random())
        rise = size * (0.3 + 0.9 * rnd.random())
        r0 = size * (0.25 + 0.2 * rnd.random())
        r1 = size * (0.7 + 0.6 * rnd.random())
        life = seconds * (0.7 + 0.5 * rnd.random())
        t0 = max(0.0, t + 0.02 * rnd.random())
        from src import constants as C
        tm = t0 + life * (1.0 - C.CUTOUT_DUST_SHRINK)
        out.append({
            "type": "circle", "anchor": "centre", "id": f"{id_prefix}-{i}", "x": _r(x, 1), "y": _r(y, 1), "r": _r(r0, 1),
            "fill": colour, "opacity": 0, "blur": _r(max(0.5, r1 * C.CUTOUT_DUST_BLUR), 1),
            "animate": {
                "x": [[_r(t0), _r(x, 1)], [_r(t0 + life), _r(x + side * reach, 1), "out"]],
                "y": [[_r(t0), _r(y - r0 * 0.4, 1)], [_r(t0 + life), _r(y - rise, 1), "out"]],
                "r": [[_r(t0), _r(r0, 1)], [_r(tm), _r(r1, 1), "out"],
                      [_r(t0 + life), _r(r1 * C.CUTOUT_DUST_SHRINK_TO, 1), "in"]],
                "opacity": [[0, 0, "step"], [_r(t0), 0.75, "linear"], [_r(tm), 0.5, "linear"],
                            [_r(t0 + life), 0.0, "out"]],
            },
        })
    return out


def landings(y_keys: Sequence[Sequence[Any]], *, min_drop: float = 4.0) -> List[float]:
    """Times where a y track (screen y, down = bigger) arrives from above and then holds or rises."""
    ks = [k for k in y_keys if isinstance(k[1], (int, float))]
    out: List[float] = []
    run = 0.0
    for i in range(1, len(ks)):
        step = float(ks[i][1]) - float(ks[i - 1][1])
        run = run + step if step > 1e-6 else 0.0
        if step <= 1e-6:
            continue
        nxt = float(ks[i + 1][1]) - float(ks[i][1]) if i + 1 < len(ks) else 0.0
        if nxt <= 1e-6 and run >= min_drop:
            out.append(float(ks[i][0]))
            run = 0.0
    return out
