"""Data colour scales shared by the field recipe, charts (bar / scatter ``scale``), scene fills (``{"scale":
..., "value": ...}``) and the sandbox twin ``docker/sandbox/outis_anim.py`` (same ``PALETTES``).

A scale = palette (name or custom stops) + range mode:
  fixed (one range: min / max or the data range), frame (each frame its own min..max; given ends stay pinned),
  log (log10 between the smallest positive value and the max), symmetric (centre +- the largest distance; a
  diverging palette by default), percentile (p .. 100-p of all values; outliers clamp), auto (fixed, or frame
  when some frame's spread is under a quarter of the whole range).

``clean(raw, **flat)`` -> spec dict (validated, tokens kept); ``fit(spec, frames, palette)`` -> ``Fitted`` with
``colour(x, k)`` / ``colours(arr, k)`` / ``bounds[k]`` / ``labels(k)``; ``legend_elements`` (scene) and
``legend_canvas`` (charts) draw the bar with labels that step per frame when the range moves.
"""
from __future__ import annotations

import math
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.gallery.visuals.schema import VisualError
from src.gallery.visuals import units as U
from src.gallery.visuals.words import snake as _snake

PALETTES: Dict[str, Tuple[str, ...]] = {
    "viridis": ("#440154", "#482878", "#3e4989", "#31688e", "#26828e", "#1f9e89", "#35b779", "#6ece58",
                "#b5de2b", "#fde725"),
    "magma": ("#000004", "#180f3d", "#440f76", "#721f81", "#9e2f7f", "#cd4071", "#f1605d", "#fd9668",
              "#feca8d", "#fcfdbf"),
    "inferno": ("#000004", "#1b0c41", "#4a0c6b", "#781c6d", "#a52c60", "#cf4446", "#ed6925", "#fb9b06",
                "#f7d13d", "#fcffa4"),
    "plasma": ("#0d0887", "#46039f", "#7201a8", "#9c179e", "#bd3786", "#d8576b", "#ed7953", "#fb9f3a",
               "#fdca26", "#f0f921"),
    "cividis": ("#00224e", "#123570", "#3b496c", "#575d6d", "#707173", "#8a8779", "#a69d75", "#c4b56c",
                "#e4cf5b", "#fee838"),
    "turbo": ("#30123b", "#4662d7", "#36aaf9", "#1ae4b6", "#72fe5e", "#c8ef34", "#faba39", "#f66b19",
              "#ca2a04", "#7a0403"),
    "blues": ("#0b1d3a", "#1f5f8b", "#3fa7d6", "#a6e1fa"),
    "greens": ("#00261a", "#0b6e4f", "#2fb380", "#b7f0d3"),
    "greys": ("#141414", "#f2f2f2"),
    "coolwarm": ("#3b4cc0", "#6f92f3", "#aac7fd", "#dddddd", "#f7b89c", "#e7745b", "#b40426"),
    "rdbu": ("#2166ac", "#67a9cf", "#d1e5f0", "#f7f7f7", "#fddbc7", "#ef8a62", "#b2182b"),
    "brbg": ("#8c510a", "#d8b365", "#f6e8c3", "#f5f5f5", "#c7eae5", "#5ab4ac", "#01665e"),
    "piyg": ("#c51b7d", "#e9a3c9", "#fde0ef", "#f7f7f7", "#e6f5d0", "#a1d76a", "#4d9221"),
    "spectral": ("#9e0142", "#f46d43", "#fee08b", "#ffffbf", "#e6f598", "#66c2a5", "#5e4fa2"),
}
DIVERGING = ("coolwarm", "rdbu", "brbg", "piyg", "spectral")
DEFAULT = "viridis"
DEFAULT_DIVERGING = "coolwarm"
_PAL_ALIASES = {"grey": "greys", "gray": "greys", "grays": "greys", "blue": "blues", "green": "greens",
                "rd_bu": "rdbu", "br_bg": "brbg", "pi_yg": "piyg"}
_HEX = re.compile(r"^#[0-9a-f]{6}$")


def describe() -> str:
    from src import constants as c
    return ("scale: palette name (" + ", ".join(PALETTES) + "; diverging " + ", ".join(DIVERGING)
            + ") or {palette | stops: [colours] or [[0-1, colour], ...] (#rrggbb / theme tokens), range "
            + "|".join(c.VISUAL_SCALE_MODES) + " (auto: fixed, or per frame once a frame's spread is under a quarter "
            "of the range), min, max, centre (symmetric, default 0), percentile (default "
            f"{c.VISUAL_SCALE_PERCENTILE:g}: p..100-p), reverse}}")


# ── validation ────────────────────────────────────────────────────────────

def _stop_colour(errs: List[str], path: str, col: Any) -> str:
    from src.gallery.visuals.scene import TOKENS
    s = str(col or "").strip().lower()
    if re.match(r"^#[0-9a-f]{3}$", s):
        s = "#" + "".join(ch * 2 for ch in s[1:])
    if _HEX.match(s) or s in TOKENS:
        return s
    errs.append(f"{path}: a #rrggbb colour or a theme token ({', '.join(TOKENS)}), got {str(col)[:30]!r}")
    return "#808080"


def _num(errs: List[str], path: str, v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        errs.append(f"{path}: expected a number")
        return None
    try:
        x = float(str(v).replace(",", "").strip()) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        errs.append(f"{path}: expected a number, got {str(v)[:30]!r}")
        return None
    if not math.isfinite(x):
        errs.append(f"{path}: expected a finite number")
        return None
    return x


def clean(raw: Any = None, path: str = "scale", errs: Optional[List[str]] = None, **flat) -> Dict[str, Any]:
    """Validated spec {palette | stops, mode, min, max, centre, percentile, reverse}. ``flat`` = same keys given
    beside the scale (field: min / max / range at top level; they lose to keys inside the scale object).
    Errors go to ``errs`` (path-named), or raise VisualError when ``errs`` is None."""
    from src import constants as c
    own = errs is None
    errs = [] if own else errs
    if isinstance(raw, dict) and raw.get("_clean"):
        return raw
    body: Dict[str, Any] = {_snake(k): v for k, v in flat.items() if v not in (None, "")}
    if isinstance(raw, str) or raw is None:
        if raw not in (None, ""):
            body["palette"] = raw
    elif isinstance(raw, list):
        body["stops"] = raw
    elif isinstance(raw, dict):
        body.update({_snake(k): v for k, v in raw.items() if v not in (None, "")})
    else:
        errs.append(f"{path}: a palette name, a list of colours or an object {{palette, range, min, max, ...}}")
    if "colours" in body or "colors" in body:
        body.setdefault("stops", body.pop("colours", None) or body.pop("colors", None))
    mode = _snake(body.get("range") or body.get("mode") or "auto")
    if mode == "per_frame":
        mode = "frame"
    if mode not in c.VISUAL_SCALE_MODES:
        errs.append(f"{path}.range: one of {', '.join(c.VISUAL_SCALE_MODES)}, got {mode!r}")
        mode = "auto"
    rev = body.get("reverse")
    out: Dict[str, Any] = {"_clean": True, "mode": mode, "reverse": rev is True or _snake(rev) in ("true", "yes", "1")}
    stops = body.get("stops")
    if stops not in (None, "", []):
        if not isinstance(stops, list) or not 2 <= len(stops) <= 12:
            errs.append(f"{path}.stops: 2-12 colours, or [[position 0-1, colour], ...]")
            stops = []
        pos: List[float] = []
        cols: List[str] = []
        for i, s in enumerate(stops):
            if isinstance(s, (list, tuple)) and len(s) == 2:
                p = _num(errs, f"{path}.stops[{i}][0]", s[0])
                pos.append(min(1.0, max(0.0, p if p is not None else 0.0)))
                cols.append(_stop_colour(errs, f"{path}.stops[{i}][1]", s[1]))
            else:
                pos.append(-1.0)
                cols.append(_stop_colour(errs, f"{path}.stops[{i}]", s))
        if all(p < 0 for p in pos):
            pos = [i / max(1, len(cols) - 1) for i in range(len(cols))]
        elif any(p < 0 for p in pos):
            errs.append(f"{path}.stops: give every stop a position, or none")
        elif any(b < a for a, b in zip(pos, pos[1:])):
            errs.append(f"{path}.stops: positions must not go down")
        out["stops"] = list(zip(pos, cols))
        out["palette"] = ""
    else:
        name = _snake(body.get("palette") or body.get("name") or "")
        name = _PAL_ALIASES.get(name, name)
        if name and name not in PALETTES:
            near = [p for p in PALETTES if name[:3] and p.startswith(name[:3])]
            errs.append(f"{path}: unknown palette {name!r}; one of {', '.join(PALETTES)}"
                        + (f" (did you mean {near[0]}?)" if near else "") + ", or stops [colours]")
            name = ""
        out["palette"] = name or (DEFAULT_DIVERGING if mode == "symmetric" else DEFAULT)
    out["min"] = _num(errs, f"{path}.min", body.get("min"))
    out["max"] = _num(errs, f"{path}.max", body.get("max"))
    out["centre"] = _num(errs, f"{path}.centre", body.get("centre", body.get("center"))) or 0.0
    pct = _num(errs, f"{path}.percentile", body.get("percentile"))
    if pct is not None and not 0 <= pct < 50:
        errs.append(f"{path}.percentile: 0 to 49 (clips that share at each end)")
        pct = None
    out["percentile"] = c.VISUAL_SCALE_PERCENTILE if pct is None else pct
    if out["min"] is not None and out["max"] is not None and out["max"] <= out["min"]:
        errs.append(f"{path}: max must be above min")
    if mode == "log" and out["max"] is not None and out["max"] <= 0:
        errs.append(f"{path}.max: log needs values above 0")
    if own and errs:
        raise VisualError("Invalid colour scale:\n- " + "\n- ".join(errs[:12]) + "\n\n" + describe())
    return out


# ── fitting ───────────────────────────────────────────────────────────────

def _rgb_stops(spec: Dict[str, Any], pal) -> List[Tuple[float, Tuple[int, int, int]]]:
    from src.gallery.visuals.scene import resolve_colour
    from src.gallery.visuals.theme import hex_rgb
    if spec.get("stops"):
        out = [(p, hex_rgb(col if col.startswith("#") else (resolve_colour(pal, col) if pal is not None
                                                             else "#808080"))) for p, col in spec["stops"]]
    else:
        cols = PALETTES[spec.get("palette") or DEFAULT]
        out = [(i / (len(cols) - 1), hex_rgb(col)) for i, col in enumerate(cols)]
    if spec.get("reverse"):
        out = [(1 - p, col) for p, col in reversed(out)]
    return out


def ramp(stops: Sequence[Tuple[float, Tuple[int, int, int]]]) -> Callable[[float], str]:
    """0..1 -> '#rrggbb' along (position, rgb) stops."""
    from src.gallery.visuals.theme import rgb_hex
    pos = [p for p, _c in stops]
    rgb = [c_ for _p, c_ in stops]

    def at(u: float) -> str:
        u = 0.0 if not math.isfinite(u) else max(0.0, min(1.0, u))
        if u <= pos[0]:
            return rgb_hex(rgb[0])
        for k in range(1, len(pos)):
            if u <= pos[k]:
                span = pos[k] - pos[k - 1]
                f = (u - pos[k - 1]) / span if span > 0 else 1.0
                a, b = rgb[k - 1], rgb[k]
                return rgb_hex(tuple(a[j] + (b[j] - a[j]) * f for j in range(3)))
        return rgb_hex(rgb[-1])
    return at


class Fitted:
    """A scale fitted to data: ``bounds[k]`` (lo, hi) per frame, ``mode`` (resolved: auto -> fixed | frame)."""

    def __init__(self, spec: Dict[str, Any], bounds: List[Tuple[float, float]], mode: str, pal=None):
        self.spec, self.bounds, self.mode = spec, bounds, mode
        self.stops = _rgb_stops(spec, pal)
        self.at = ramp(self.stops)
        self.log = mode == "log"

    @property
    def moves(self) -> bool:
        """Range changes between frames (legend labels step)."""
        return len({(round(a, 9), round(b, 9)) for a, b in self.bounds}) > 1

    def norm(self, x: float, k: int = 0) -> float:
        lo, hi = self.bounds[min(k, len(self.bounds) - 1)]
        if self.log:
            if x <= 0:
                return 0.0
            return (math.log10(x) - math.log10(lo)) / ((math.log10(hi) - math.log10(lo)) or 1.0)
        return (float(x) - lo) / ((hi - lo) or 1.0)

    def colour(self, x: float, k: int = 0) -> str:
        return self.at(self.norm(x, k))

    def value_at(self, u: float, k: int = 0) -> float:
        """Inverse of norm: the value at scale position ``u``."""
        lo, hi = self.bounds[min(k, len(self.bounds) - 1)]
        if self.log:
            return 10 ** (math.log10(lo) + (math.log10(hi) - math.log10(lo)) * u)
        return lo + (hi - lo) * u

    def labels(self, k: int = 0, unit: str = "") -> List[str]:
        """Low / middle / high labels for frame ``k``."""
        u = f" {unit}" if unit else ""
        lo, hi = self.bounds[min(k, len(self.bounds) - 1)]
        tiny = 0.0 if self.log else abs(hi - lo) * 1e-3
        out = []
        for p in (0.0, 0.5, 1.0):
            x = self.value_at(p, k)
            out.append(fmt_value(0.0 if abs(x) < tiny else x) + u)
        return out


def fmt_value(x: float) -> str:
    if x == 0 or not math.isfinite(x):
        return "0"
    a = abs(x)
    if a >= 1000:
        return f"{x:,.0f}"
    if a >= 0.01:
        s = f"{x:.3g}"
        return s if "e" not in s else f"{x:.2f}"
    return f"{x:.1e}"


def fit(spec: Any, frames: Sequence[Any], pal=None) -> Fitted:
    """``frames`` = per-frame value arrays / lists (one frame = all values for a still); VisualError when the
    mode cannot apply (log with no positive value)."""
    import numpy as np
    from src import constants as c
    spec = clean(spec) if not (isinstance(spec, dict) and spec.get("_clean")) else spec
    arrs = [np.asarray(f, dtype=float).ravel() for f in frames] or [np.zeros(1)]
    arrs = [a[np.isfinite(a)] if a.size else np.zeros(1) for a in arrs]
    arrs = [a if a.size else np.zeros(1) for a in arrs]
    allv = np.concatenate(arrs)
    gmin, gmax = float(allv.min()), float(allv.max())
    lo_g, hi_g = spec.get("min"), spec.get("max")
    mode = spec["mode"]
    K = len(arrs)

    def span_fix(lo, hi, ref=1.0):
        if hi <= lo:
            hi = lo + max(abs(ref) * 0.02, 1e-9) if ref else lo + 1.0
        return lo, hi
    if mode == "auto":
        lo, hi = (lo_g if lo_g is not None else gmin), (hi_g if hi_g is not None else gmax)
        whole = (hi - lo) or 1.0
        shrinks = K > 1 and lo_g is None and hi_g is None and min(
            float(a.max() - a.min()) for a in arrs) < c.VISUAL_SCALE_AUTO_FRAME_SHARE * whole
        mode = "frame" if shrinks else "fixed"
    if mode == "fixed":
        lo, hi = span_fix(lo_g if lo_g is not None else gmin, hi_g if hi_g is not None else gmax, gmax - gmin or 1)
        bounds = [(lo, hi)] * K
    elif mode == "frame":
        whole = (gmax - gmin) or 1.0
        bounds = []
        for a in arrs:
            lo = lo_g if lo_g is not None else float(a.min())
            hi = hi_g if hi_g is not None else float(a.max())
            bounds.append((lo, max(hi, lo + whole * 0.02)))
    elif mode == "log":
        pos = allv[allv > 0]
        if not pos.size and (lo_g is None or lo_g <= 0):
            raise VisualError("scale range log needs values above 0 (all values are <= 0); use fixed or "
                              "symmetric")
        lo = lo_g if lo_g is not None and lo_g > 0 else float(pos.min())
        hi = hi_g if hi_g is not None else float(pos.max() if pos.size else lo * 10)
        if hi <= lo:
            hi = lo * 10
        bounds = [(lo, hi)] * K
    elif mode == "symmetric":
        ctr = float(spec.get("centre") or 0.0)
        if hi_g is not None or lo_g is not None:
            m = max(abs(hi_g - ctr) if hi_g is not None else 0.0, abs(ctr - lo_g) if lo_g is not None else 0.0)
        else:
            m = max(abs(gmax - ctr), abs(ctr - gmin))
        m = m or 1.0
        bounds = [(ctr - m, ctr + m)] * K
    else:
        p = float(spec.get("percentile") or 0.0)
        lo = lo_g if lo_g is not None else float(np.percentile(allv, p))
        hi = hi_g if hi_g is not None else float(np.percentile(allv, 100 - p))
        lo, hi = span_fix(lo, hi, gmax - gmin or 1)
        bounds = [(lo, hi)] * K
    return Fitted(spec, bounds, mode, pal)


def colours(fitted: Fitted, arr, k: int = 0) -> List[str]:
    """Flat list of '#rrggbb' for every value of ``arr`` at frame ``k`` (vectorised ramp)."""
    return ["#%02x%02x%02x" % tuple(row) for row in rgb_array(fitted, arr, k).tolist()]


def rgb_array(fitted: Fitted, arr, k: int = 0):
    """(n, 3) uint8 RGB for every value of ``arr`` (flattened) at frame ``k``."""
    import numpy as np
    a = np.asarray(arr, dtype=float).ravel()
    lo, hi = fitted.bounds[min(k, len(fitted.bounds) - 1)]
    if fitted.log:
        with np.errstate(all="ignore"):
            u = (np.log10(np.where(a > 0, a, lo)) - math.log10(lo)) / ((math.log10(hi) - math.log10(lo)) or 1.0)
        u = np.where(a > 0, u, 0.0)
    else:
        u = (a - lo) / ((hi - lo) or 1.0)
    u = np.clip(np.nan_to_num(u), 0.0, 1.0)
    pos = np.array([p for p, _c in fitted.stops])
    rgb = np.array([c_ for _p, c_ in fitted.stops], dtype=float)
    out = np.stack([np.interp(u, pos, rgb[:, j]) for j in range(3)], axis=1)
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


# ── legends ───────────────────────────────────────────────────────────────

def stepped_text(texts: Sequence[str], times: Sequence[float], base: Dict[str, Any],
                 first_shown: int = 0) -> List[Dict[str, Any]]:
    """Scene text elements, one per value, each shown from its time to the next (step opacity keys); before
    ``times[0]`` the ``first_shown`` value shows. Runs of equal texts merge."""
    out = []
    n = len(texts)
    for i, s in enumerate(texts):
        if i and s == texts[i - 1]:
            continue
        j = i + 1
        while j < n and texts[j] == s:
            j += 1
        pairs = [(0.0, 1 if (i <= first_shown < j) else 0), (times[0], 1 if i == 0 else 0), (times[i], 1)]
        if j < n:
            pairs.append((times[j], 0))
        by_t: Dict[float, int] = {}
        for t, val in pairs:
            by_t[round(max(0.0, t), 3)] = val
        keys: List[List[Any]] = []
        for t in sorted(by_t):
            if not keys or keys[-1][1] != by_t[t]:
                keys.append([t, by_t[t], "step"])
        el = {**base, "text": s}
        if len(keys) > 1:
            el["animate"] = {"opacity": keys}
        elif keys[0][1] == 0:
            continue
        out.append(el)
    return out


def legend_elements(fitted: Fitted, x: float, y: float, w: float, times: Optional[Sequence[float]] = None,
                    unit: str = "", h: float = 10.0, steps: int = 32) -> List[Dict[str, Any]]:
    """Scene elements: a gradient bar at (x, y) w wide, low / middle / high labels under it; labels step with
    the frame when the range moves (``times`` = one per frame)."""
    els: List[Dict[str, Any]] = []
    for j in range(steps):
        els.append({"type": "rect", "x": round(x + w * j / steps, 2), "y": round(y, 2),
                    "w": round(w / steps + 0.6, 2), "h": h, "fill": fitted.at(j / (steps - 1))})
    ty = round(y + h + 14, 2)
    spots = ((x, "start"), (x + w / 2, "middle"), (x + w, "end"))
    K = len(fitted.bounds)
    for idx, (lx, anchor) in enumerate(spots):
        base = {"type": "text", "x": round(lx, 2), "y": ty, "size": 12, "anchor": U.word_for_text(anchor, "baseline"), "colour": "muted"}
        if fitted.moves and times is not None and len(times) == K:
            els += stepped_text([fitted.labels(k, unit)[idx] for k in range(K)], times, base)
        else:
            els.append({**base, "text": fitted.labels(0, unit)[idx]})
    return els


def legend_canvas(ctx, fitted: Fitted, x: float, y: float, w: float, unit: str = "") -> float:
    """Charts: gradient bar + labels on a template canvas; returns the bottom."""
    from src.gallery.visuals.theme import TYPE
    c, p = ctx.canvas, ctx.p
    size = TYPE["caption"]
    steps = 32
    for j in range(steps):
        c.rect(x + w * j / steps, y, w / steps + 0.6, 8, fill=fitted.at(j / (steps - 1)))
    labels = fitted.labels(0, unit)
    ty = y + 8 + size + 4
    for (lx, anchor), s in zip(((x, "start"), (x + w / 2, "middle"), (x + w, "end")), labels):
        c.text(lx, ty, s, size, p.muted, 400, anchor)
    return ty + 4
