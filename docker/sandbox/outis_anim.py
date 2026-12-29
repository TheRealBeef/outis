"""outis_anim: animation helpers in the Outis sandbox (draw_custom python route).

    from outis_anim import Frames, SpriteSheet, ease, lerp, colour_scale
    sheet = SpriteSheet("hero.png", cols=8, rows=1)
    with Frames("walk", fps=12) as out:          # -> ./walk.frames/ (PNG frames + frames.json)
        for i in range(24):
            img = new_canvas(320, 160, "#101820")
            img.alpha_composite(sheet[i % len(sheet)], (int(lerp(0, 256, ease(i / 23))), 48))
            out.add(img)
    # then: draw_custom {"from_workspace": "walk.frames"}

Frames copies the running script into the folder (script.py), so the visual keeps the code that made it.
Preview before the full run: Frames("walk", fps=12, count=24, preview=[0, 1.0, 23]) draws only those frames
(ints = frame indices, floats = seconds; True = 6 spread out) when the loop asks out.indices() / out.wants(i) or
uses out.render(draw), and writes walk.preview.png (one contact sheet for one inspect_media look) instead of the
frames. contact_sheet(images | "walk.frames", pick=..., cols=...) builds the same grid from anything.
Needs Pillow; numpy arrays and matplotlib figures are accepted by Frames.add when installed.
Values over time: rec = simulate(state, step_fn, steps, every) records copies of any state; rec.export("name")
(or export_field) writes name.field.json for make_graphic {"from_workspace": "name.field.json"} (a field recipe).
manim_render(script, scene, quality, fps, transparent, out): ManimCE scene -> <out>.frames/ + <out>.mov / .mp4.
Cutout rigs / motions (L4): Motion("swish", kind="cycle", length=0.8) .expr / .key / .keys / .follow, then
.save() -> swish.motion.json; Rig("Blob", kind="object") .part(...) .ellipse / .capsule / .poly, .save() ->
blob.rig.json; then animate_puppets {"action": "save_motion", "from_workspace": "swish.motion.json"} (save_rig alike)
and any cutout call uses the name. wave(amp, turns, phase) -> loop-safe expression; keys_from(fn, n) samples
any python function of the phase into keys.
Motion from video: pose_track("clip.mp4", subject="biped" | "quadruped") -> clip.pose.json (joint positions per
frame; MoveNet in the image, no download), then animate_puppets {"action": "motion_from_video", "pose": ...}.
help() prints the whole API (signatures + one line each).
"""
from __future__ import annotations

import copy
import inspect
import json
import math
import os
import re
import shutil
import time
import warnings

from PIL import Image

__all__ = ["Frames", "SpriteSheet", "ease", "lerp", "in_px", "tween", "colour_scale", "colour", "new_canvas",
           "to_image", "contact_sheet", "EASINGS", "PALETTES", "scale_bounds", "colourise", "simulate", "Record",
           "export_field", "manim_render", "Motion", "Rig", "wave", "keys_from", "pose_track", "crescent", "chord_split",
           "spline", "soft", "shade_split", "bounds", "split_pieces", "convex", "half_turn", "help"]

MANIFEST = "frames.json"
SCRIPT_COPY = "script.py"
MAX_FPS = 60
MAX_FRAMES = 3000
PREVIEW_SPREAD = 6
SHEET_MAX_WIDTH = 1600
SHEET_MAX_CELLS = 24


# ── easing ────────────────────────────────────────────────────────────────

def _bounce(t):
    n, d = 7.5625, 2.75
    if t < 1 / d:
        return n * t * t
    if t < 2 / d:
        t -= 1.5 / d
        return n * t * t + 0.75
    if t < 2.5 / d:
        t -= 2.25 / d
        return n * t * t + 0.9375
    t -= 2.625 / d
    return n * t * t + 0.984375


EASINGS = {
    "linear": lambda t: t,
    "in": lambda t: t * t * t,
    "out": lambda t: 1 - (1 - t) ** 3,
    "in_out": lambda t: 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2,
    "sine": lambda t: -(math.cos(math.pi * t) - 1) / 2,
    "step": lambda t: 0.0 if t < 1 else 1.0,
    "back": lambda t: 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2,
    "bounce": _bounce,
    "expo": lambda t: 1.0 if t >= 1 else 1 - 2 ** (-10 * t),
}


def ease(t, kind="in_out"):
    """0..1 -> eased 0..1 (linear, in, out, in_out, sine, step, back, bounce, expo)."""
    t = min(1.0, max(0.0, float(t)))
    if kind not in EASINGS:
        raise ValueError(f"ease kind must be one of {', '.join(EASINGS)}")
    return EASINGS[kind](t)


def in_px(v):
    """A rig-space offset in drawing px ("12.5px") for Rig.state / view x, y (plain numbers there are rig units).
    one placement convention."""
    return f"{round(float(v), 4):g}px"


def lerp(a, b, t):
    """a + (b - a) * t; tuples (colours, points) element-wise."""
    if isinstance(a, (tuple, list)):
        return type(a)(lerp(x, y, t) for x, y in zip(a, b))
    return a + (b - a) * t


def tween(a, b, t, kind="in_out"):
    return lerp(a, b, ease(t, kind))


# ── colour scales ─────────────────────────────────────────────────────────

PALETTES = {
    "viridis": ["#440154", "#482878", "#3e4989", "#31688e", "#26828e", "#1f9e89", "#35b779", "#6ece58", "#b5de2b", "#fde725"],
    "magma": ["#000004", "#180f3d", "#440f76", "#721f81", "#9e2f7f", "#cd4071", "#f1605d", "#fd9668", "#feca8d", "#fcfdbf"],
    "inferno": ["#000004", "#1b0c41", "#4a0c6b", "#781c6d", "#a52c60", "#cf4446", "#ed6925", "#fb9b06", "#f7d13d", "#fcffa4"],
    "plasma": ["#0d0887", "#46039f", "#7201a8", "#9c179e", "#bd3786", "#d8576b", "#ed7953", "#fb9f3a", "#fdca26", "#f0f921"],
    "cividis": ["#00224e", "#123570", "#3b496c", "#575d6d", "#707173", "#8a8779", "#a69d75", "#c4b56c", "#e4cf5b", "#fee838"],
    "turbo": ["#30123b", "#4662d7", "#36aaf9", "#1ae4b6", "#72fe5e", "#c8ef34", "#faba39", "#f66b19", "#ca2a04", "#7a0403"],
    "blues": ["#0b1d3a", "#1f5f8b", "#3fa7d6", "#a6e1fa"],
    "greens": ["#00261a", "#0b6e4f", "#2fb380", "#b7f0d3"],
    "greys": ["#141414", "#f2f2f2"],
    "coolwarm": ["#3b4cc0", "#6f92f3", "#aac7fd", "#dddddd", "#f7b89c", "#e7745b", "#b40426"],
    "rdbu": ["#2166ac", "#67a9cf", "#d1e5f0", "#f7f7f7", "#fddbc7", "#ef8a62", "#b2182b"],
    "brbg": ["#8c510a", "#d8b365", "#f6e8c3", "#f5f5f5", "#c7eae5", "#5ab4ac", "#01665e"],
    "piyg": ["#c51b7d", "#e9a3c9", "#fde0ef", "#f7f7f7", "#e6f5d0", "#a1d76a", "#4d9221"],
    "spectral": ["#9e0142", "#f46d43", "#fee08b", "#ffffbf", "#e6f598", "#66c2a5", "#5e4fa2"],
}
DIVERGING = ("coolwarm", "rdbu", "brbg", "piyg", "spectral")
SCALE_MODES = ("fixed", "frame", "log", "symmetric", "percentile")


def colour(value):
    """'#rrggbb' / '#rgb' / (r, g, b[, a]) -> (r, g, b, a)."""
    if isinstance(value, (tuple, list)):
        r, g, b, *a = [int(round(v)) for v in value]
        return (r, g, b, a[0] if a else 255)
    text = str(value).lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16), int(text[6:8], 16) if len(text) == 8 else 255)


def scale_bounds(values, mode="fixed", lo=None, hi=None, centre=0.0, percentile=2.0):
    """(lo, hi) for ``values`` (any nested numbers / numpy array) under a range mode, like the app's field:
    fixed / frame = min..max (call per frame for frame), log = smallest positive..max, symmetric = centre +- the
    largest distance, percentile = p..100-p. Given lo / hi win."""
    flat = sorted(_flat(values))
    if not flat:
        flat = [0.0, 1.0]
    if mode == "log":
        pos = [v for v in flat if v > 0]
        if not pos and (lo is None or lo <= 0):
            raise ValueError("log needs values above 0")
        lo = lo if lo is not None and lo > 0 else pos[0]
        hi = hi if hi is not None else (pos[-1] if pos else lo * 10)
        return lo, hi if hi > lo else lo * 10
    if mode == "symmetric":
        m = max(abs(flat[-1] - centre), abs(centre - flat[0])) if lo is None and hi is None else max(
            abs(hi - centre) if hi is not None else 0.0, abs(centre - lo) if lo is not None else 0.0)
        m = m or 1.0
        return centre - m, centre + m
    if mode == "percentile":
        def pick(q):
            k = (len(flat) - 1) * q / 100.0
            a, b = int(math.floor(k)), int(math.ceil(k))
            return flat[a] + (flat[b] - flat[a]) * (k - a)
        lo = pick(percentile) if lo is None else lo
        hi = pick(100 - percentile) if hi is None else hi
    else:
        lo = flat[0] if lo is None else lo
        hi = flat[-1] if hi is None else hi
    return lo, hi if hi > lo else lo + 1.0


def _flat(values):
    if hasattr(values, "ravel"):
        return [float(v) for v in values.ravel()]
    if isinstance(values, (list, tuple)):
        out = []
        for v in values:
            out += _flat(v)
        return out
    return [float(values)]


def colour_scale(name="viridis", lo=0.0, hi=1.0, mode="fixed", centre=0.0, reverse=False):
    """Callable value -> (r, g, b, a) along a palette (PALETTES name or a list of colours) between lo and hi;
    mode log scales log10 (values <= 0 -> the low end); symmetric centres the range on ``centre``."""
    stops = [colour(c) for c in (PALETTES[name] if isinstance(name, str) else name)]
    if reverse:
        stops = stops[::-1]
    if mode == "symmetric":
        m = max(abs(hi - centre), abs(centre - lo)) or 1.0
        lo, hi = centre - m, centre + m
    if mode == "log":
        if lo <= 0 or hi <= lo:
            raise ValueError("log needs 0 < lo < hi")
        llo, span = math.log10(lo), (math.log10(hi) - math.log10(lo)) or 1.0
        norm = lambda v: 0.0 if v <= 0 else (math.log10(v) - llo) / span  # noqa: E731
    else:
        span = (hi - lo) or 1.0
        norm = lambda v: (v - lo) / span  # noqa: E731

    def pick(value):
        t = min(1.0, max(0.0, norm(float(value)))) * (len(stops) - 1)
        i = min(int(t), len(stops) - 2)
        return tuple(int(round(v)) for v in lerp(stops[i], stops[i + 1], t - i))
    return pick


def colourise(array, name="viridis", lo=None, hi=None, mode="fixed", centre=0.0):
    """2-D numpy array -> RGBA uint8 image array (for Frames.add / to_image); 1-D -> one row."""
    import numpy as np
    a = np.atleast_2d(np.asarray(array, dtype=float))
    lo, hi = scale_bounds(a, "fixed" if mode == "frame" else mode, lo, hi, centre)
    pick = colour_scale(name, lo, hi, "fixed" if mode in ("frame", "percentile") else mode, centre)
    lut = np.array([pick(lo + (hi - lo) * k / 255) if mode != "log" else
                    pick(10 ** (math.log10(lo) + (math.log10(hi) - math.log10(lo)) * k / 255))
                    for k in range(256)], dtype=np.uint8)
    if mode == "log":
        u = (np.log10(np.clip(a, lo, None)) - math.log10(lo)) / ((math.log10(hi) - math.log10(lo)) or 1.0)
    else:
        u = (a - lo) / ((hi - lo) or 1.0)
    idx = np.clip(np.nan_to_num(u) * 255, 0, 255).astype(int)
    return lut[idx]


# ── simulate + field export ───────────────────────────────────────────────
FIELD_SUFFIX = ".field.json"
MAX_RECORDS = 241
MAX_CELLS = 65536
MAX_ROW = 400


class Record:
    """Recorded states: ``frames`` (copies), ``steps`` (step index of each), ``values`` (each as plain lists)."""

    def __init__(self):
        self.frames, self.steps = [], []

    def __len__(self):
        return len(self.frames)

    def add(self, state, step):
        self.frames.append(_copy(state))
        self.steps.append(int(step))

    @property
    def values(self):
        return [_plain(f) for f in self.frames]

    def export(self, name, dt=None, **options):
        """Write ``<name>.field.json`` for make_graphic's field recipe (see export_field). Labels: "t = k*dt s" when
        ``dt`` (simulation time per step) is given, else "step k"."""
        if dt is not None and "times" not in options and "frame_labels" not in options:
            options["times"] = [s * float(dt) for s in self.steps]
        elif "times" not in options:
            options.setdefault("frame_labels", [f"step {s}" for s in self.steps])
        return export_field(name, self.frames, **options)


def _copy(state):
    if hasattr(state, "copy") and hasattr(state, "shape"):
        return state.copy()
    import copy
    return copy.deepcopy(state)


def _plain(v):
    if hasattr(v, "tolist"):
        v = v.tolist()
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    x = float(v)
    return round(x, 6) if math.isfinite(x) else 0.0


def simulate(state, step_fn, steps, every=1, record=None):
    """Run ``state = step_fn(state, k)`` for k = 1..steps (a step_fn that returns None changed state in place);
    record a copy of the start, every ``every``-th step and the last -> Record. ``record`` = optional
    callable(state) -> what to keep (default the state itself)."""
    steps, every = int(steps), max(1, int(every))
    if steps < 0:
        raise ValueError("steps must be >= 0")
    if (steps // every) + 2 > MAX_RECORDS:
        print(f"outis_anim: {steps // every + 1} records; the field takes {MAX_RECORDS} frames - raise every "
              f"to about {max(1, steps // (MAX_RECORDS - 2))}")
    keep = record or (lambda s: s)
    rec = Record()
    rec.add(keep(state), 0)
    for k in range(1, steps + 1):
        out = step_fn(state, k)
        if out is not None:
            state = out
        if k % every == 0 or k == steps:
            rec.add(keep(state), k)
    rec.state = state
    return rec


def _num_label(t):
    return f"{t:.3g}" if abs(t) < 1e4 else f"{t:.2e}"


def export_field(name, frames, times=None, frame_labels=None, time_unit="s", **options):
    """Write <name>.field.json for make_graphic {"from_workspace": "<name>.field.json"}; frames = 1-D rows / 2-D
    grids (lists or numpy); times = simulation time per frame -> labels "t = 0.012 s" (playback spreads frames over
    duration, default 6 s); options: title, unit, scale, range, min, max, show, duration.

    ``frame_labels`` (one per frame) replace the time labels; the JSON never holds playback ``times``."""
    path = name if str(name).endswith(FIELD_SUFFIX) else f"{name}{FIELD_SUFFIX}"
    if hasattr(frames, "shape") and len(frames.shape) in (1, 2):
        frames = [frames]
    values = [_plain(f) for f in frames]
    if len(values) > MAX_RECORDS:
        raise ValueError(f"{len(values)} frames; the field takes at most {MAX_RECORDS} (record fewer)")
    first = values[0] if values else []
    cells = len(first) * len(first[0]) if first and isinstance(first[0], list) else len(first)
    limit = MAX_CELLS if first and isinstance(first[0], list) else MAX_ROW
    if cells > limit:
        raise ValueError(f"{cells} cells per frame; the field takes at most {limit} "
                         f"({'256 x 256 grid' if limit == MAX_CELLS else 'a row'}): downsample, e.g. a[::2, ::2]")
    doc = {"recipe": "field", "values": values}
    if frame_labels is None and times is not None:
        times = [float(t) for t in times]
        if len(times) != len(values):
            raise ValueError(f"{len(times)} times for {len(values)} frames")
        frame_labels = [f"t = {_num_label(t)} {time_unit}".rstrip() for t in times]
    if frame_labels is not None:
        doc["frame_labels"] = [str(x) for x in frame_labels]
    options.pop("times", None)
    doc.update(options)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    print(f"outis_anim: {len(values)} field frames in {os.path.abspath(path)}; "
          f'next: make_graphic {{"from_workspace": "{os.path.abspath(path)}"}}')
    return path


def help():  # noqa: A001
    """Print this module's API: one line per public name (signature + first doc line)."""
    print(api_summary())


def _api_line(label, obj, indent="  "):
    try:
        sig = str(inspect.signature(obj))
    except (TypeError, ValueError):
        sig = "(...)"
    doc = " ".join((inspect.getdoc(obj) or "").split("\n\n")[0].split())
    doc = doc if len(doc) <= 240 else doc[:237] + "..."
    return f"{indent}{label}{sig}" + (f": {doc}" if doc else "")


def api_summary():
    """The text help() prints."""
    lines = ["outis_anim API (python route of draw_custom; then draw_custom {from_workspace: <output>}; a .field.json: make_graphic):"]
    for name in __all__:
        obj = globals().get(name)
        if obj is None or name == "help":
            continue
        if inspect.isclass(obj):
            lines.append(_api_line(name, obj))
            for meth, fn in vars(obj).items():
                if not meth.startswith("_") and callable(fn):
                    lines.append(_api_line(f".{meth}", fn, "      "))
        elif callable(obj):
            lines.append(_api_line(name, obj))
        elif isinstance(obj, dict):
            lines.append(f"  {name}: {', '.join(list(obj)[:16])}")
    lines.append("  Field limits: %d frames, %d cells (2-D) / %d (row) per frame." % (MAX_RECORDS, MAX_CELLS, MAX_ROW))
    return "\n".join(lines)


def wave(amp=10.0, turns=1, phase=0.0, param=None):
    """Loop-safe expression string: amp * sin(tau*(turns*p + phase)); ``param`` multiplies it (e.g. "stride")."""
    amp_s = f"{amp:g}*{param}" if param else f"{amp:g}"
    return f"{amp_s}*sin(tau*({int(turns)}*p + {phase:g}))"


def keys_from(fn, n=16, ease="linear", cycle=True):
    """[[u, value, ease], ...] sampled from fn(u) at n steps (cycle: the last key equals the first)."""
    n = max(2, int(n))
    out = [[round(i / n, 4), round(float(fn(i / n)), 3), ease] for i in range(n)]
    out.append([1.0, out[0][1] if cycle else round(float(fn(1.0)), 3), ease])
    return out


class Motion:
    """A motion clip built in code; ``save()`` writes <name>.motion.json for animate_puppets action=save_motion."""

    def __init__(self, name, kind="cycle", length=1.0, travel=0.0, description="", additive=False):
        self.data = {"name": name, "kind": kind, "length": float(length), "travel": float(travel),
                     "description": description, "additive": bool(additive), "channels": {}}

    def expr(self, joint, prop, expression):
        """Channel as an expression of p, t, dur and params."""
        self.data["channels"].setdefault(joint, {})[prop] = str(expression)
        return self

    def key(self, joint, prop, u, value, ease="in_out"):
        """One key at phase u (0-1)."""
        ch = self.data["channels"].setdefault(joint, {})
        if not isinstance(ch.get(prop), list):
            ch[prop] = []
        ch[prop].append([float(u), value, ease])
        ch[prop].sort(key=lambda k: k[0])
        return self

    def keys(self, joint, prop, keys):
        """A whole key list [[u, value(, ease)], ...] (e.g. from keys_from)."""
        self.data["channels"].setdefault(joint, {})[prop] = [list(k) for k in keys]
        return self

    def follow(self, chain, delay=0.08, gain=1.0):
        """Follow-through: later joints of the chain copy the first one's turn, later and bigger."""
        self.data.setdefault("follow", []).append({"chain": list(chain), "delay": delay, "gain": gain})
        return self

    def param(self, name, default=1.0, lo=0.0, hi=3.0):
        self.data.setdefault("params", {})[name] = {"default": default, "min": lo, "max": hi}
        return self

    def contacts(self, joint, spans):
        self.data.setdefault("contacts", {})[joint] = [list(s) for s in spans]
        return self

    def to_json(self):
        return json.dumps(self.data, indent=1)

    def save(self, path=None):
        path = path or f"{_slug(self.data['name'])}.motion.json"
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(self.to_json())
        return path


class Rig:
    """A cutout rig built in code; ``save()`` writes <name>.rig.json for animate_puppets action=save_rig.
    Coords: facing right, y down, ground y = 0."""

    def __init__(self, name, kind="object", base=None, colours=None, line=None):
        self.data = {"name": name, "kind": kind, "colours": dict(colours or {}), "parts": [], "units": 2}
        if base:
            self.data["base"] = base
        if line:
            self.data["line"] = line
        self._cur = None
        self._glows = {}

    def part(self, pid, joint, parent=None, std=None, z=None, lag=None, emit=None, steady=None, edge=None):
        """Add a part (joint = [x, y] pivot); following shape calls draw on it. emit = "rain" | "snow" | "steam" (or
        {preset, dir, copies, period, distance, drift, grow, fade}): the part's drawing (one row of drops,
        flakes or puffs at the start of their path) spawns copies that fall / rise and loop by themselves .
        steady=True: the part keeps its turn while the spin clip turns the whole drawing (a gear's shade
        crescent and gloss stay lower right / top left).
        edge = 1: its outline also shows where it lies over other parts of the same body (open at its joints);
        2 = all round (loops of a coil)."""
        p = {"id": pid, "joint": list(joint), "shapes": []}
        for k, v in (("parent", parent), ("std", std), ("z", z), ("lag", lag), ("emit", emit), ("steady", steady), ("edge", edge)):
            if v is not None:
                p[k] = v
        self.data["parts"].append(p)
        self._cur = p
        self._into = None
        return self

    def mark(self, pid, still=None, use=None, faces=None):
        """What an existing part is for. still = "place" (keeps its place while the thing moves: rail, column, cable,
        hill; the car over it is the part with std body, or still = "car", or the root) | "level" (goes along, never tilts: a water
        line; a boat's std leaf is one by itself). use = "stand" (a deck) | "astride" (a saddle) | "sit" | "hold" (a
        handlebar: a rider's hands go there) | "feet" (a floor or foot rest for who sits) | "over" (drawn in front of whoever rides: an arm rest, a door edge).
        faces = "front" | "back": which way a rider on this seat looks."""
        p = next((q for q in self.data["parts"] if q["id"] == pid), None)
        if p is None:
            raise ValueError(f"mark({pid!r}): no such part")
        p.update({k: v for k, v in (("still", still), ("use", use), ("faces", faces)) if v is not None})
        return self

    def _shape(self, sh):
        if self._cur is None:
            raise ValueError("call part(...) first")
        if getattr(self, "_into", None):
            self._cur.setdefault("swaps", {}).setdefault(self._into, {"shapes": []})["shapes"].append(sh)
            return self
        self._cur["shapes"].append(sh)
        return self

    def line(self, points, stroke, width, smooth=True, **kw):
        """An open stroke (mouth, whisker, fur tuft): width in rig px."""
        return self._shape({"shape": "line", "points": [list(p) for p in points], "stroke": stroke, "width": width,
                            "smooth": smooth, **kw})

    def path(self, d, fill, **kw):
        """SVG path data in rig coords."""
        return self._shape({"shape": "path", "d": d, "fill": fill, **kw})

    def draw(self, name=None):
        """Following shape calls go to the drawing ``name`` of the current part (a swap: "front", "closed"); None
        = back to its main drawing. A view / state then names the swap: view("front", {"head": "front"})."""
        if self._cur is None:
            raise ValueError("call part(...) first")
        self._into = name or None
        if name:
            self._cur.setdefault("swaps", {}).setdefault(name, {"shapes": []})
        return self

    def on(self, pid, drawing=None):
        """Following shape calls go to the existing part ``pid`` (its main drawing, or the named one: "front",
        "closed"), e.g. a harness drawn over a body another builder made."""
        found = next((p for p in self.data["parts"] if p["id"] == pid), None)
        if found is None:
            raise ValueError(f"no part {pid!r}; parts: {', '.join(p['id'] for p in self.data['parts'])}")
        self._cur = found
        return self.draw(drawing)

    def rrect(self, x, y, w, h, r, fill, holes=None, **kw):
        """Rounded rectangle (top-left x, y; size w, h; corner radius r). ``holes``: see-through holes [[pts], ...] (a
        frame, a window): drawn as a filleted poly."""
        if holes:
            pts = fillet([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], r, 6) if r else \
                [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
            return self.poly(pts, fill, holes=holes, **kw)
        return self._shape({"shape": "rect", "x": x, "y": y, "w": w, "h": h, "r": r, "fill": fill, **kw})

    def rect(self, x, y, w, h, fill, r=0, holes=None, **kw):
        """A rectangle (top-left x, y; size w, h), corner radius r (0 = sharp)."""
        if r or holes:
            return self.rrect(x, y, w, h, r, fill, holes=holes, **kw)
        return self.poly([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], fill, **kw)

    def ring(self, cx, cy, r_out, r_in, fill, ry_out=None, ry_in=None, n=48, rotate=0.0, **kw):
        """A ring / washer / doughnut: an ellipse with an elliptic hole (see-through, one outline round each edge, no
        seam). Other holes: poly(points, fill, holes=[hole_pts, ...])."""
        return self.poly(ellipse_points(cx, cy, r_out, ry_out or r_out, n, rotate), fill,
                         holes=[ellipse_points(cx, cy, r_in, ry_in or r_in, n, rotate)], **kw)

    def ground(self, centre=True):
        """Move the whole drawing (every part, drawing and swap, view pivots) so its lowest point stands on y 0 and,
        with ``centre``, its box is centred on x 0. Returns (dx, dy). Call once the main drawings are done
        (a long thin object leaning at an angle, a cluster grown in place)."""
        pts = [q for p in self.data["parts"] if not _is_glow(p.get("id"))
               for q in _shape_pts(p.get("shapes") or [])]
        if not pts:
            return 0.0, 0.0
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        dx = -(min(xs) + max(xs)) / 2.0 if centre else 0.0
        dy = -max(ys)
        for p in self.data["parts"]:
            p["joint"] = [round(p["joint"][0] + dx, 3), round(p["joint"][1] + dy, 3)]
            p["shapes"] = [_moved(sh, dx, dy) for sh in p.get("shapes") or []]
            for d in (p.get("swaps") or {}).values():
                d["shapes"] = [_moved(sh, dx, dy) for sh in d.get("shapes") or []]
        for pose in (self.data.get("views") or {}).values():
            for v in pose.values():
                if isinstance(v, dict):
                    if "joint_x" in v:
                        v["joint_x"] = round(v["joint_x"] + dx, 3)
                    if "joint_y" in v:
                        v["joint_y"] = round(v["joint_y"] + dy, 3)
        return round(dx, 3), round(dy, 3)

    def shapes(self, swaps=False):
        out = [sh for p in self.data["parts"] for sh in p.get("shapes") or []]
        if swaps:
            out += [sh for p in self.data["parts"] for d in (p.get("swaps") or {}).values()
                    for sh in d.get("shapes") or []]
        return out

    def ellipse(self, cx, cy, rx, ry, fill, rotate=0, **kw):
        return self._shape({"shape": "ellipse", "cx": cx, "cy": cy, "rx": rx, "ry": ry, "rotate": rotate,
                            "fill": fill, **kw})

    def circle(self, cx, cy, r, fill, **kw):
        return self._shape({"shape": "circle", "cx": cx, "cy": cy, "r": r, "fill": fill, **kw})

    def capsule(self, a, b, r, r2=None, fill="$body", **kw):
        return self._shape({"shape": "capsule", "a": list(a), "b": list(b), "r": r, "r2": r if r2 is None else r2,
                            "fill": fill, **kw})

    def poly(self, points, fill, smooth=False, **kw):
        return self._shape({"shape": "poly", "points": [list(p) for p in points], "fill": fill, "smooth": smooth,
                            **kw})

    def swap(self, name, shapes):
        """Another drawing of the current part (eyes closed, a mouth shape)."""
        self._cur.setdefault("swaps", {})[name] = {"shapes": list(shapes)}
        return self

    def glow(self, at, r, colour="#ffe27a", states=("on",), rays=8, parent=None, z=None, ray_width=0.0,
             rest=False, pid="glow", view=None):
        """A light's glow: a part "glow" (empty main drawing) whose "on" drawing is soft halo discs plus ``rays`` short
        rays round ``at`` (radius ``r`` = the lit glass), all stroke none; shown in ``states`` (other states
        keep it hidden). Before or after the light's own states; flicker wavers it. ``pid`` = "glow_2",
        "glow_3" ... for more lights in one rig (each candle on a cake). ``z``: -5 (behind the body: only what stands
        out past it shows) unless given; with ``view`` it is that view's own order (a lamp in the front face: 3)."""
        from_cur = self._cur
        if not view:
            self._glows[pid] = (tuple(states), bool(rest))
        cx, cy = at
        if view:
            if z is not None:
                self.data.setdefault("views", {}).setdefault(view, {}).setdefault(pid, {})["z"] = z
            return self._glow_view(pid, view, cx, cy, _glow_shapes(cx, cy, r, colour, rays, ray_width), states,
                                   rest, from_cur)
        self.part(pid, [cx, cy], parent=parent, z=-5 if z is None else z)
        shapes = _glow_shapes(cx, cy, r, colour, rays, ray_width)
        self._cur["swaps"] = {"on": {"shapes": shapes}}
        sts = self.data.setdefault("states", {})
        if rest:
            self._cur["shapes"] = [dict(sh) for sh in shapes]
            self._cur["swaps"]["off"] = {"shapes": []}
            for name, pose in sts.items():
                if name not in states and "@" not in name:
                    pose[pid] = {"swap": "off"}
        for name in states:
            sts.setdefault(name, {})[pid] = {"swap": "on"}
        if not sts:
            self.data.pop("states")
        self._cur = from_cur
        self._into = None
        return self

    def beam(self, at, reach, colour="#ffe27a", width=(5, 17), angle=0.0, pid="glow", drawing="on"):
        """A lamp's cone of light in an existing part's drawing (call glow(...) first): from ``at``, ``reach`` long,
        half widths ``width`` at the lamp and at the far end, ``angle`` degrees (0 = right, 90 = down). It thins out
        to nothing, with no edge at its far end."""
        from_cur, into = self._cur, getattr(self, "_into", None)
        self.on(pid, drawing)
        a = math.radians(angle)
        (x, y), (w0, w1) = at, width
        n, lit = 9, 0.0  # few layers: faint ones add up to a flat cone in 8 bits
        for i in range(n):
            k = 1.0 - 0.85 * i / n
            want = 0.03 + 0.55 * (i / (n - 1)) ** 1.5
            alpha, lit = round((want - lit) / (1.0 - lit), 4), want
            far, w = reach * k, w0 + (w1 - w0) * k
            cap = [(far - w * 0.6 + w * 0.6 * math.cos(t), w * math.sin(t))
                   for t in (math.pi * (i / 10 - 0.5) for i in range(11))]
            pts = [(0.0, w0), (0.0, -w0), *cap]
            self.poly([[round(x + u * math.cos(a) - v * math.sin(a), 2), round(y + u * math.sin(a) + v * math.cos(a), 2)]
                       for u, v in pts], colour, stroke="none", opacity=alpha)
        self._cur, self._into = from_cur, into
        return self

    def _glow_view(self, pid, view, cx, cy, shapes, states, rest, from_cur):
        p = next((q for q in self.data["parts"] if q["id"] == pid), None)
        if p is None:
            raise ValueError(f"glow(view={view!r}): call glow(..., pid={pid!r}) for the drawn view first")
        p.setdefault("swaps", {})[f"on@{view}"] = {"shapes": shapes}
        sts = self.data.setdefault("states", {})
        for name in states:
            sts.setdefault(f"{name}@{view}", {})[pid] = {"swap": f"on@{view}"}
        vp = self.data.setdefault("views", {}).setdefault(view, {}).setdefault(pid, {})
        if rest:
            vp["swap"] = f"on@{view}"
        vp["joint_x"], vp["joint_y"] = round(cx, 3), round(cy, 3)
        self._cur = from_cur
        self._into = None
        return self

    def asset(self, **meta):
        """Asset metadata: id, name (CLDR), emoji, group, subgroup, tags, style, kind, template, size_cm, ground,
        drawn, aliases, main, motion, no_motion (clips it must not be offered: ["float"]). Later calls add to it."""
        self.data.setdefault("asset", {}).update(meta)
        return self

    def wear(self, part, point="top", fit=None, fit_to=None, behind=False, spot=None, pid=None, pair=None,
             pair_state=None):
        """Call last."""
        hint = {"part": part, "point": point}
        if pair:
            hint["pair"] = [str(x) for x in pair]
            if pair_state:
                hint["pair_state"] = pair_state
        if fit == "held":
            fit_to = None
        for k, v in (("fit", fit), ("fit_to", fit_to)):
            if v is not None:
                hint[k] = round(v, 3) if isinstance(v, float) else v
        if behind:
            hint["behind"] = True
        pid = pid or ("grip" if str(part).startswith("hand") else "wear")
        if spot is not None:
            root = self.data["parts"][0]["id"]
            have = next((q for q in self.data["parts"] if q["id"] == pid), None)
            if have is None:
                have = {"id": pid, "shapes": [], "parent": root, "z": 1}
                self.data["parts"].append(have)
            have["joint"] = [round(float(spot[0]), 3), round(float(spot[1]), 3)]
        if any(q["id"] == pid for q in self.data["parts"]):
            hint["self"] = pid
        self.data.setdefault("asset", {})["wear"] = hint
        return self

    def wear_text(self):
        h = (self.data.get("asset") or {}).get("wear") or {}
        if not h:
            return ""
        held = str(h.get("part", "")).startswith("hand")
        own = h.get("self")
        pt = {"top": "top", "centre": "centre", "bottom": "bottom", "joint": "joint"}.get(h.get("point"), "top")
        bits = [f"its drawing-less {own} part on the {h['part']} {pt}" if own else f"its base on the {h['part']} {pt}"]
        if h.get("fit") == "held":
            bits.append("fit held (its real size against the holder's)")
        elif h.get("fit"):
            bits.append(f"{h['fit']:g} x the {h.get('fit_to') or h['part']} width")
        if h.get("behind"):
            bits.append("drawn behind the wearer")
        if h.get("pair"):
            bits.append(f"a pair: one copy{' in state ' + repr(h['pair_state']) if h.get('pair_state') else ''} "
                        f"on each of {' and '.join(h['pair'])}")
        return (("Holdable" if held else "Wearable") + ': attach {"to": "<person>"} ' + ("puts it in the hand"
                if held else "puts it on") + " (asset.wear: " + ", ".join(bits) + "; attach keys given override it: "
                "part hand_l, fit, behind ...); front view on a front-facing person. Standalone it keeps its own "
                "drawing.")

    def state(self, name, pose):
        """A named state {joint: degrees | drawing name | {rotate, x, y, scale, scale_x, scale_y, swap, z}} (lid open,
        screen on); beats use it as do "<name>". x, y are rig units (1 = the rig's unit, its hip height, as
        in motions); in_px(v) writes a drawing-px offset ("-40px"), turned into units when the pack is
        saved. States are absolute: what one state sets, every state sets (missing ones are filled with the
        rest value). A hinge seen from the front folds with scale_y about the hinge joint . Setting a state again
        replaces it, but what glow() wrote stays unless ``pose`` names that glow. How a part gets there: delay (0-0.9:
        the share of the change it waits, a spill once the opening is low), arc (units or in_px: how high it goes over
        on its way, a lid), fade true (a changed drawing fades). Going back runs in reverse."""
        sts = self.data.setdefault("states", {})
        kept = {k: v for k, v in (sts.get(name) or {}).items() if _is_glow(k)}
        for pid, (lit, rest) in self._glows.items():
            if rest and name not in lit and "@" not in name:
                kept.setdefault(pid, {"swap": "off"})
        sts[name] = {**kept, **pose}
        return self

    def view(self, name, pose):
        """Another view (three_quarter / front) as a pose set like state(); characters pick it with view. A view may
        also move a joint's pivot to where that view draws it: {"arm_upper_r": {"swap": "front", "joint_x":
        21}} ."""
        self.data.setdefault("views", {})[name] = dict(pose)
        return self

    def variant(self, param, value, colours=None, swaps=None):
        """One value of a variant param (skin_tone, hair, build, colour): colour slots and / or part drawings."""
        spec = {}
        if colours:
            spec["colours"] = dict(colours)
        if swaps:
            spec["swaps"] = dict(swaps)
        self.data.setdefault("variants", {}).setdefault(param, {})[value] = spec
        return self

    def render(self, **opts):
        """How it is drawn: outline silhouette | parts | none, shade tone | light | none, mode fill | line_icon |
        pixel, light, shade_amount, highlight, ground_shadow ellipse | long | none, paper_shadow, grain, edge, ...
        A library asset leaves these to its style sheet.
        Fills "$slot.shade" / "$slot.light" mark shadow / highlight regions. Later calls add to it."""
        self.data.setdefault("render", {}).update(opts)
        return self

    def to_json(self):
        return json.dumps(self.data, indent=1)

    def save(self, path=None):
        path = path or f"{_slug(self.data['name'])}.rig.json"
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(self.to_json())
        return path


def _glow_shapes(cx, cy, r, colour, rays=8, ray_width=0.0):
    """Halo discs + rays (stroke none); same numbers as the app's prop_motion.glow_shapes ."""
    out = [{"shape": "circle", "cx": cx, "cy": cy, "r": round(r * k, 2), "fill": colour, "opacity": a,
            "stroke": "none"} for k, a in ((1.7, 0.12), (1.4, 0.18), (1.15, 0.26))]
    r0, r1, a = 1.3, 1.75, 0.55
    w = ray_width or max(1.5, r * 0.07)
    for i in range(max(0, int(rays))):
        t = 2 * math.pi * i / max(1, rays) - math.pi / 2
        out.append({"shape": "capsule", "a": [round(cx + r * r0 * math.cos(t), 2), round(cy + r * r0 * math.sin(t), 2)],
                    "b": [round(cx + r * r1 * math.cos(t), 2), round(cy + r * r1 * math.sin(t), 2)],
                    "r": round(w, 2), "r2": round(w * 0.6, 2), "fill": colour, "opacity": a, "stroke": "none"})
    return out


def crescent(cx, cy, rx, ry, a0, a1, depth, n=18, rotate=0.0):
    """A shade crescent hugging an ellipse rim (centre cx, cy, radii rx, ry) from angle a0 to a1 (degrees, 0 =
    right, 90 = down), ``depth`` px thick at its middle and tapering to nothing at both ends (pulled in towards the
    centre: light from the top left). Points for Rig.poly(..., "$x.shade", smooth=True, stroke="none"); keep rx /
    ry an outline width or two inside the shape so the crescent never pokes past its edge."""
    c, s = math.cos(math.radians(rotate)), math.sin(math.radians(rotate))

    def at(a, k):
        ex, ey = rx * k * math.cos(math.radians(a)), ry * k * math.sin(math.radians(a))
        return (round(cx + ex * c - ey * s, 2), round(cy + ex * s + ey * c, 2))
    rim, inner = [], []
    for j in range(n + 1):
        a = a0 + (a1 - a0) * j / n
        rim.append(at(a, 1.0))
        t = math.sin(math.pi * j / n)
        x, y = at(a, 1.0)
        d = math.hypot(cx - x, cy - y) or 1.0
        inner.append((round(x + (cx - x) / d * depth * t, 2), round(y + (cy - y) / d * depth * t, 2)))
    return rim + list(reversed(inner[1:-1]))


def chord_split(points, a, b, least=0.0):
    """A polygon cut by the straight line a -> b: (left, right) point lists (left = the side where the cross
    product is < 0, y down; with a line from lower left to upper right, right is the lower-right side: the
    simple style's shade cut). A piece narrower or shorter than ``least`` px (a sliver that would vanish or read as
    a hairline) comes back []. Usual use: lit, dark = chord_split(face, a, b, least=6) -> poly(lit, "$x"),
    poly(dark, "$x.shade", stroke="none")."""
    def side(p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

    def cut(p, q):
        sp, sq = side(p), side(q)
        t = sp / (sp - sq) if sp != sq else 0.0
        return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)

    def keep(sign):
        out = []
        pts = [tuple(p) for p in points]
        for i, q in enumerate(pts):
            p = pts[i - 1]
            inq, inp = side(q) * sign >= 0, side(p) * sign >= 0
            if inq:
                if not inp:
                    out.append(cut(p, q))
                out.append(q)
            elif inp:
                out.append(cut(p, q))
        out = [(round(x, 2), round(y, 2)) for x, y in out]
        if len(out) < 3:
            return []
        if least and min(max(p[k] for p in out) - min(p[k] for p in out) for k in (0, 1)) < least:
            return []
        return out
    return keep(-1), keep(1)


def shade_split(points, a, b, least=0.0):
    """A sliver under ``least`` comes back []."""
    one, two = chord_split(points, a, b, least)
    if not one or not two:
        whole = one or two or [(round(p[0], 2), round(p[1], 2)) for p in points]
        return whole, []

    def key(pc):
        return sum(x + y for x, y in pc) / len(pc) if pc else None
    k1, k2 = key(one), key(two)
    if k1 is not None and (k2 is None or k1 > k2):
        return two, one
    return one, two


def bounds(shapes):
    """None when there are none."""
    pts = _shape_pts(shapes or [])
    if not pts:
        return None
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    return min(xs), min(ys), max(xs), max(ys)


def ellipse_points(cx, cy, rx, ry, n=48, rotate=0.0):
    """n points round an ellipse (degrees ``rotate``), clockwise on screen (y down) from the right."""
    c, s = math.cos(math.radians(rotate)), math.sin(math.radians(rotate))
    out = []
    for i in range(n):
        t = math.tau * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((round(cx + x * c - y * s, 2), round(cy + x * s + y * c, 2)))
    return out


def even(points, step, closed=True):
    """The outline resampled at even ``step`` px spacing (smooth=True polys need evenly spaced points: uneven
    spacing overshoots into knobs)."""
    pts = [tuple(p) for p in points] + ([tuple(points[0])] if closed else [])
    out = [pts[0]]
    left = step
    for a, b in zip(pts, pts[1:]):
        d = math.dist(a, b)
        t = 0.0
        while d - t >= left:
            t += left
            k = t / d
            out.append((round(a[0] + (b[0] - a[0]) * k, 2), round(a[1] + (b[1] - a[1]) * k, 2)))
            left = step
        left -= d - t
    if closed and len(out) > 1 and math.dist(out[-1], out[0]) < step * 0.5:
        out.pop()
    elif not closed and out[-1] != pts[-1]:
        out.append(pts[-1])
    return out


def fillet(points, rad, n=4):
    """Each corner of a closed outline rounded by a quadratic curve about ``rad`` px (capped at 45% of the
    shorter edge; a list = one radius per corner, 0 keeps a corner sharp where a lid meets its base). Rounded
    wants its outlined polys smooth: poly(even(fillet(pts, 6), 3), fill, smooth=True); simple keeps rad small."""
    pts = [tuple(p) for p in points]
    rads = list(rad) if isinstance(rad, (list, tuple)) else [rad] * len(pts)
    out = []
    for i, p in enumerate(pts):
        rad = rads[i % len(rads)]
        if not rad:
            out.append((round(p[0], 2), round(p[1], 2)))
            continue
        a, b = pts[i - 1], pts[(i + 1) % len(pts)]
        da, db = math.dist(a, p) or 1.0, math.dist(b, p) or 1.0
        ka, kb = min(rad, da * 0.45) / da, min(rad, db * 0.45) / db
        p0 = (p[0] + (a[0] - p[0]) * ka, p[1] + (a[1] - p[1]) * ka)
        p1 = (p[0] + (b[0] - p[0]) * kb, p[1] + (b[1] - p[1]) * kb)
        for j in range(n + 1):
            t = j / n
            out.append((round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p[0] + t * t * p1[0], 2),
                        round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p[1] + t * t * p1[1], 2)))
    return out


def spline(points, per=6, closed=None):
    """A Catmull-Rom curve through the given corner points, ``per`` samples per span (a smooth contour from a few
    control points; draw it smooth=False, nothing overshoots). Say closed=True (a ring: the last point joins the
    first) or closed=False (an open curve: a stem, one edge of a shape); left out it closes, with a warning."""
    if closed is None:
        warnings.warn("spline(): closed not given, drawn as a ring (last point joined to the first); say closed=True, "
                      "or closed=False for an open curve", stacklevel=2)
        closed = True
    pts = [tuple(p) for p in points]
    n = len(pts)
    if n < 3:
        return [(round(p[0], 2), round(p[1], 2)) for p in pts]
    out = []
    spans = n if closed else n - 1
    for i in range(spans):
        p0 = pts[i - 1] if (closed or i > 0) else pts[0]
        p1, p2 = pts[i], pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if (closed or i + 2 < n) else pts[-1]
        for k in range(per):
            t = k / per
            t2, t3 = t * t, t * t * t
            out.append(tuple(round(0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j])
                                          * t2 + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3), 2) for j in (0, 1)))
    if not closed:
        out.append((round(pts[-1][0], 2), round(pts[-1][1], 2)))
    return out


def soft(points, rad, count=24):
    """A smooth closed outline from rough corner points: each corner filleted by ``rad`` px (one or one per corner,
    0 keeps it sharp), then resampled evenly at about ``count`` points round (rounded wants 20-30); draw it
    with poly(..., smooth=True)."""
    f = fillet(points, rad, 6)
    per = sum(math.dist(f[i - 1], f[i]) for i in range(len(f)))
    return even(f, max(0.5, per / max(8, int(count))))


def _normals(points):
    pts = [tuple(p) for p in points]
    out = []
    for i, p in enumerate(pts):
        a = pts[max(0, i - 1)]
        b = pts[min(len(pts) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        out.append((-dy / d, dx / d))
    return out


def ribbon(centre, w0, w1=None, tip=0.0):
    """``tip`` > 0 closes the end in a point that long. One closed outline for poly(...); a smooth centre line
    wants smooth=True and even spacing (even(centre, 4, False))."""
    pts = [tuple(p) for p in centre]
    w1 = w0 / 2.0 if w1 is None else w1
    ns = _normals(pts)
    n = max(1, len(pts) - 1)
    left, right = [], []
    for i, (p, nv) in enumerate(zip(pts, ns)):
        w = (w0 + (w1 - w0) * i / n) / 2.0
        left.append((round(p[0] + nv[0] * w, 2), round(p[1] + nv[1] * w, 2)))
        right.append((round(p[0] - nv[0] * w, 2), round(p[1] - nv[1] * w, 2)))
    end = []
    if tip:
        a, b = pts[-2] if len(pts) > 1 else pts[-1], pts[-1]
        d = math.dist(a, b) or 1.0
        end = [(round(b[0] + (b[0] - a[0]) / d * tip, 2), round(b[1] + (b[1] - a[1]) / d * tip, 2))]
    return left + end + list(reversed(right))


def band(profile, cx=0.0):
    """A body of revolution seen from the side (a cup, vase, bottle, bucket, banana's thickness): ``profile`` =
    [(y, half_width), ...] top to bottom; returns the closed outline, symmetric about x ``cx``."""
    right = [(round(cx + w, 2), round(y, 2)) for y, w in profile]
    left = [(round(cx - w, 2), round(y, 2)) for y, w in reversed(profile)]
    return right + left


def thick(points, width, join="round", cap="round", arrow=None, n=6):
    """A thick polyline as one closed outline (a chart line, a glyph stroke, a wire): ``join`` round | mitre,
    ``cap`` round | butt; ``arrow`` = (length, half_width) puts an arrow head at the end. For poly(...)."""
    pts = [tuple(p) for p in points]
    h = width / 2.0
    head = []
    if arrow:
        L, aw = arrow
        a, b = pts[-2], pts[-1]
        d = math.dist(a, b) or 1.0
        ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d
        base = (b[0] - ux * L, b[1] - uy * L)
        pts = pts[:-1] + [base]
        head = [(base[0] - uy * aw, base[1] + ux * aw), b, (base[0] + uy * aw, base[1] - ux * aw)]
        cap = "butt"

    def side(seq, sign):
        out = []
        for i, p in enumerate(seq):
            segs = []
            if i > 0:
                segs.append((seq[i - 1], p))
            if i < len(seq) - 1:
                segs.append((p, seq[i + 1]))
            offs = []
            for a, b in segs:
                d = math.dist(a, b) or 1.0
                offs.append((-(b[1] - a[1]) / d * h * sign, (b[0] - a[0]) / d * h * sign))
            if len(offs) == 2 and join == "mitre":
                mx, my = offs[0][0] + offs[1][0], offs[0][1] + offs[1][1]
                m = math.hypot(mx, my) or 1.0
                cos = max(0.25, (offs[0][0] * mx + offs[0][1] * my) / (h * m))
                out.append((p[0] + mx / m * h / cos, p[1] + my / m * h / cos))
            elif len(offs) == 2:
                a0 = math.atan2(offs[0][1], offs[0][0])
                a1 = math.atan2(offs[1][1], offs[1][0])
                da = (a1 - a0 + math.pi) % math.tau - math.pi
                k = max(1, int(abs(da) / (math.pi / n)))
                out += [(p[0] + h * math.cos(a0 + da * j / k), p[1] + h * math.sin(a0 + da * j / k))
                        for j in range(k + 1)]
            else:
                out.append((p[0] + offs[0][0], p[1] + offs[0][1]))
        return out

    def end_cap(p, q):
        d = math.dist(p, q) or 1.0
        a = math.atan2(p[1] - q[1], p[0] - q[0])
        return [(p[0] + h * math.cos(a + math.pi / 2 - math.pi * j / n), p[1] + h * math.sin(a + math.pi / 2 - math.pi * j / n))
                for j in range(1, n)] if cap == "round" else []
    fwd, back = side(pts, 1), side(list(reversed(pts)), 1)
    out = fwd + (head if head else end_cap(pts[-1], pts[-2])) + back + end_cap(pts[0], pts[1])
    return [(round(x, 2), round(y, 2)) for x, y in out]


def clip(points, window):
    """``points`` (any simple polygon) clipped to a CONVEX ``window`` polygon (a label on a box face, stripes on a
    ball, a marking kept inside its panel). [] when nothing is left. A concave ``points`` cut into several
    pieces comes back joined by zero-width bridges: split_pieces() parts them."""
    out = [tuple(p) for p in points]
    win = [tuple(p) for p in window]
    turns = [(win[i - 1][0] - win[i - 2][0]) * (win[i][1] - win[i - 1][1])
             - (win[i - 1][1] - win[i - 2][1]) * (win[i][0] - win[i - 1][0]) for i in range(len(win))]
    if min(turns) < -1e-9 and max(turns) > 1e-9:
        hull = convex(win)
        if abs(_ring_area(hull)) > abs(_ring_area(win)) * 1.01:
            raise ValueError("clip(): the window must be convex (cut a concave panel into convex pieces, or pass "
                             "convex(window) for its hull)")
        win = hull
    sign = 1.0 if sum(win[i - 1][0] * win[i][1] - win[i][0] * win[i - 1][1] for i in range(len(win))) > 0 else -1.0
    for i in range(len(win)):
        a, b = win[i - 1], win[i]

        def inside(p):
            return ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) * sign >= 0

        def cut(p, q):
            d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
            d2 = (b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0])
            t = d1 / (d1 - d2) if d1 != d2 else 0.0
            return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
        src, out = out, []
        for j, q in enumerate(src):
            p = src[j - 1]
            if inside(q):
                if not inside(p):
                    out.append(cut(p, q))
                out.append(q)
            elif inside(p):
                out.append(cut(p, q))
        if not out:
            return []
    return [(round(x, 2), round(y, 2)) for x, y in out] if len(out) >= 3 else []


def convex(points):
    pts = sorted({(float(p[0]), float(p[1])) for p in points})
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return [(round(x, 2), round(y, 2)) for x, y in lower[:-1] + upper[:-1]]


def half_turn(shapes, c):
    """Poly / line / capsule / ellipse / circle / rect."""
    cx, cy = c

    def p(q):
        return [round(2 * cx - q[0], 2), round(2 * cy - q[1], 2)]
    out = []
    for sh in shapes:
        sh = copy.deepcopy(sh)
        k = sh.get("shape")
        if k in ("poly", "line"):
            sh["points"] = [p(q) for q in sh["points"]]
            if sh.get("holes"):
                sh["holes"] = [[p(q) for q in h] for h in sh["holes"]]
        elif k == "capsule":
            sh["a"], sh["b"] = p(sh["a"]), p(sh["b"])
        elif k in ("ellipse", "circle"):
            sh["cx"], sh["cy"] = p((sh["cx"], sh["cy"]))
        elif k == "rect":
            sh["x"], sh["y"] = round(2 * cx - sh["x"] - sh["w"], 2), round(2 * cy - sh["y"] - sh["h"], 2)
        else:
            raise ValueError(f"half_turn(): shape {k!r} (poly, line, capsule, ellipse, circle, rect)")
        out.append(sh)
    return out


def _ring_area(pts):
    return sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1] for i in range(len(pts))) / 2.0


def split_pieces(points, eps=0.05, least_area=0.5):
    """A ring without bridges comes back as [it]. Use: for pc in split_pieces(clip(hull, window)): r.poly(pc,
    "$x.shade", stroke="none")."""
    ring = []
    for p in points or []:
        q = (float(p[0]), float(p[1]))
        if not ring or abs(q[0] - ring[-1][0]) > 1e-9 or abs(q[1] - ring[-1][1]) > 1e-9:
            ring.append(q)
    while len(ring) > 1 and ring[0] == ring[-1]:
        ring.pop()
    n = len(ring)
    if n < 3:
        return []

    def on_line(a, b, p):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        return L > 1e-9 and abs(dx * (p[1] - a[1]) - dy * (p[0] - a[0])) / L <= eps

    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        da = (b[0] - a[0], b[1] - a[1])
        if math.hypot(*da) <= 1e-9:
            continue
        for j in range(i + 2, n):
            if (j + 1) % n == i:
                continue
            c, d = ring[j], ring[(j + 1) % n]
            dc = (d[0] - c[0], d[1] - c[1])
            if da[0] * dc[0] + da[1] * dc[1] >= 0 or not (on_line(a, b, c) and on_line(a, b, d)):
                continue
            L2 = da[0] ** 2 + da[1] ** 2
            t = sorted(((q[0] - a[0]) * da[0] + (q[1] - a[1]) * da[1]) / L2 for q in (c, d))
            if t[1] <= 1e-6 or t[0] >= 1 - 1e-6:
                continue
            one = ring[i + 1:j + 1]
            two = ring[j + 1:] + ring[:i + 1]
            return split_pieces(one, eps, least_area) + split_pieces(two, eps, least_area)
    return [[(round(x, 2), round(y, 2)) for x, y in ring]] if abs(_ring_area(ring)) >= least_area else []


def hinge_fold(points, hinge_y, k):
    """A three-quarter lid's CLOSED drawing for a fold about a horizontal hinge line at ``hinge_y``: the closed
    points mirrored about the hinge and stretched by 1 / k, so the closed state's scale_y -k lays them back where
    they belong, while the open drawing (state scale_y 1) stands up behind the hinge; the blend sweeps the lid
    through edge-on. k = (closed lid's drawn depth below the hinge) / (open lid's height). Fold kinds: back hinge
    (toolbox, laptop, briefcase: open lid behind the body, z below; closed above), front / bottom hinge (a
    mailbox door: scale_y about its lower edge), lift only (a padlock shackle: state y, no fold), flaps (a box:
    each flap its own part and hinge)."""
    return [(x, round(hinge_y - (y - hinge_y) / k, 2)) for x, y in points]


def _is_glow(pid):
    return isinstance(pid, str) and (pid == "glow" or pid.startswith("glow_"))


_PATH_TOK = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_PATH_ARGS = {"M": 2, "L": 2, "T": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "A": 7, "Z": 0}


def _path_walk(d, dx=0.0, dy=0.0):
    toks = _PATH_TOK.findall(d or "")
    out, pts = [], []
    cmd, cur, start, i, first = "", [0.0, 0.0], [0.0, 0.0], 0, True
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            out.append(t)
            i += 1
            if cmd in "Zz":
                cur = list(start)
            continue
        n = _PATH_ARGS.get(cmd.upper(), 0)
        if not n or i + n > len(toks):
            break
        vals = [float(x) for x in toks[i:i + n]]
        i += n
        up = cmd.upper()
        rel = cmd.islower() and not (first and cmd == "m")
        if up in ("H", "V"):
            k = 0 if up == "H" else 1
            cur[k] = vals[0] + (cur[k] if rel else 0.0)
            new = vals if rel else [vals[0] + (dx if up == "H" else dy)]
            pts.append(tuple(cur))
        else:
            xy = vals[5:7] if up == "A" else vals
            ctrl = [(xy[k] + (cur[0] if rel else 0.0), xy[k + 1] + (cur[1] if rel else 0.0))
                    for k in range(0, len(xy), 2)]
            pts += ctrl
            if rel and not (first and cmd == "m"):
                new = vals
            elif up == "A":
                new = vals[:5] + [vals[5] + dx, vals[6] + dy]
            else:
                new = [v + (dx if k % 2 == 0 else dy) for k, v in enumerate(vals)]
            cur = list(ctrl[-1])
            if up == "M":
                start = list(cur)
        if first and cmd == "m" and not rel:
            new = [vals[0] + dx, vals[1] + dy]
        first = False
        out += [f"{round(v, 3):g}" for v in new]
        if up == "M":
            cmd = "l" if cmd == "m" else "L"
    return " ".join(out), pts


def _shape_pts(shapes):
    out = []
    for sh in shapes:
        k = sh.get("shape")
        if k in ("ellipse", "circle"):
            rx, ry = sh.get("rx", sh.get("r", 0)), sh.get("ry", sh.get("r", 0))
            out += ellipse_points(sh["cx"], sh["cy"], rx, ry, 24, sh.get("rotate", 0))
        elif k == "capsule":
            for c, r in ((sh["a"], sh["r"]), (sh["b"], sh.get("r2", sh["r"]))):
                out += ellipse_points(c[0], c[1], r, r, 12)
        elif k in ("poly", "line"):
            out += [tuple(p) for p in sh["points"]]
        elif k == "rect":
            out += [(sh["x"], sh["y"]), (sh["x"] + sh["w"], sh["y"] + sh["h"])]
        elif k == "path":
            out += _path_walk(sh.get("d") or "")[1]
    return out


def _moved(sh, dx, dy):
    q = dict(sh)
    k = sh.get("shape")
    if k in ("ellipse", "circle"):
        q["cx"], q["cy"] = sh["cx"] + dx, sh["cy"] + dy
    elif k == "capsule":
        q["a"] = [sh["a"][0] + dx, sh["a"][1] + dy]
        q["b"] = [sh["b"][0] + dx, sh["b"][1] + dy]
    elif k in ("poly", "line"):
        q["points"] = [[round(x + dx, 3), round(y + dy, 3)] for x, y in sh["points"]]
        if sh.get("holes"):
            q["holes"] = [[[round(x + dx, 3), round(y + dy, 3)] for x, y in h] for h in sh["holes"]]
    elif k == "rect":
        q["x"], q["y"] = sh["x"] + dx, sh["y"] + dy
    elif k == "path":
        q["d"] = _path_walk(sh.get("d") or "", dx, dy)[0]
    return q


def _slug(name):
    out = "".join(c.lower() if c.isalnum() else "_" for c in str(name)).strip("_")
    return out or "untitled"


# ── images ────────────────────────────────────────────────────────────────

def new_canvas(width, height, background="#00000000"):
    return Image.new("RGBA", (int(width), int(height)), colour(background))


def to_image(obj):
    """PIL image, numpy array (HxW, HxWx3/4; floats 0..1 or uint8) or matplotlib figure -> RGBA image."""
    if isinstance(obj, Image.Image):
        return obj.convert("RGBA")
    if hasattr(obj, "canvas") and hasattr(obj, "savefig"):
        canvas = obj.canvas
        if not hasattr(canvas, "buffer_rgba"):
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            canvas = FigureCanvasAgg(obj)
        canvas.draw()
        img = Image.frombuffer("RGBA", canvas.get_width_height(), bytes(canvas.buffer_rgba())).copy()
        import sys
        plt = sys.modules.get("matplotlib.pyplot")
        if plt is not None:
            plt.close(obj)
        return img
    if hasattr(obj, "shape") and hasattr(obj, "dtype"):
        import numpy as np
        arr = np.asarray(obj)
        if arr.dtype.kind == "f":
            arr = (np.clip(arr, 0, 1) * 255).round().astype("uint8")
        return Image.fromarray(arr.astype("uint8")).convert("RGBA")
    raise TypeError("add() takes a PIL image, a numpy array or a matplotlib figure")


class SpriteSheet:
    """Frames cut from a sprite sheet: a grid (cols / rows) or fixed frame size (frame_w / frame_h)."""

    def __init__(self, path, cols=None, rows=None, frame_w=None, frame_h=None, count=None, scale=1):
        with Image.open(path) as im:
            sheet = im.convert("RGBA")
        if frame_w and frame_h:
            fw, fh = int(frame_w), int(frame_h)
            cols, rows = sheet.width // fw, sheet.height // fh
        elif cols or rows:
            cols, rows = int(cols or 1), int(rows or 1)
            fw, fh = sheet.width // cols, sheet.height // rows
        else:
            raise ValueError("SpriteSheet needs cols/rows or frame_w/frame_h")
        self.frames = []
        for r in range(rows):
            for c in range(cols):
                cell = sheet.crop((c * fw, r * fh, (c + 1) * fw, (r + 1) * fh))
                if scale != 1:
                    cell = cell.resize((max(1, int(fw * scale)), max(1, int(fh * scale))), Image.NEAREST)
                self.frames.append(cell)
        if count:
            self.frames = self.frames[:int(count)]
        self.size = self.frames[0].size if self.frames else (0, 0)

    def __len__(self):
        return len(self.frames)

    def __getitem__(self, i):
        return self.frames[i]

    def frame(self, i):
        """Frame i, wrapping (for looping walk cycles)."""
        return self.frames[int(i) % len(self.frames)]

    def strip(self, start=0, stop=None):
        return self.frames[start:stop]


def _caller_script():
    """Path of the script that created Frames (first frame outside this module), or None."""
    here = os.path.abspath(__file__)
    for info in inspect.stack()[1:]:
        name = info.filename
        if name and os.path.abspath(name) != here and os.path.isfile(name):
            return os.path.abspath(name)
    return None


def _spread(count, k=PREVIEW_SPREAD):
    """k indices spread over 0..count-1 (first and last included)."""
    count = int(count)
    if count <= k:
        return list(range(count))
    return sorted({round(j * (count - 1) / (k - 1)) for j in range(k)})


def _pick(pick, count, fps, starts=None):
    """Indices from ints (frame indices), floats (seconds), True (spread) or None (spread). ``starts``: each
    frame's start in ms (frames with holds); seconds then pick the frame showing at that time."""
    if pick is None or pick is True:
        if count is None:
            raise ValueError("preview=True needs the frame count: Frames(..., count=N), out.indices(N) or "
                             "out.render(draw, count=N); or give preview=[indices or seconds]")
        return _spread(count)
    if isinstance(pick, (int, float)) and not isinstance(pick, bool):
        pick = [pick]
    out = []
    for v in pick:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("preview / pick take frame indices (int) or times in seconds (float), e.g. [0, 2.5, 299]")
        if isinstance(v, int):
            i = v
        elif starts:
            import bisect
            i = max(0, bisect.bisect_right(starts, float(v) * 1000.0 + 0.5) - 1)
        else:
            i = int(round(float(v) * fps))
        if i < 0 and count is not None:
            i += int(count)
        if count is not None:
            i = min(max(0, i), int(count) - 1)
        out.append(max(0, i))
    return sorted(set(out))


def _label_font(size):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def contact_sheet(items, pick=None, cols=None, out="contact_sheet.png", labels=None, fps=None,
                  max_width=SHEET_MAX_WIDTH, background="#101418"):
    """One grid image of several frames -> its path (look at it with inspect_media once, not frame by frame).
    items: list of images (PIL / numpy / matplotlib) or paths, or a frames folder ("walk.frames"); pick: frame
    indices (int) / seconds (float) out of the folder or list (default every frame up to 24, else 6 spread out);
    labels: one text per cell (default "#index  t s" from fps / the folder's frames.json)."""
    from PIL import ImageDraw
    folder_fps, starts = None, None
    if isinstance(items, (str, os.PathLike)) and os.path.isdir(items):
        folder = str(items)
        man = {}
        try:
            with open(os.path.join(folder, MANIFEST), encoding="utf-8") as fh:
                man = json.load(fh)
        except (OSError, ValueError):
            pass
        names = man.get("files") or sorted(n for n in os.listdir(folder)
                                           if n.lower().endswith((".png", ".webp", ".jpg", ".jpeg")))
        items = [os.path.join(folder, n) for n in names]
        folder_fps = man.get("fps")
        ms = man.get("durations_ms")
        if isinstance(ms, list) and len(ms) == len(names) and not fps:
            starts, t = [], 0
            for d in ms:
                starts.append(t)
                t += float(d)
    items = list(items)
    if not items:
        raise ValueError("contact_sheet: no frames")
    rate = float(fps or folder_fps or 0) or None
    idx = _pick(pick, len(items), rate or 1.0, starts) if (pick is not None or len(items) > SHEET_MAX_CELLS) else \
        list(range(len(items)))
    idx = idx[:SHEET_MAX_CELLS]
    pics = []
    for i in idx:
        it = items[i]
        if isinstance(it, (str, os.PathLike)):
            with Image.open(it) as im:
                pics.append(im.convert("RGBA"))
        else:
            pics.append(to_image(it))
    n = len(pics)
    cols = int(cols or (1 if n == 1 else 2 if n in (2, 4) else 3 if n <= 9 else 4))
    rows = -(-n // cols)
    w0, h0 = pics[0].size
    cell_w = max(80, min(w0, (int(max_width) - 8 * (cols + 1)) // cols))
    cell_h = max(1, round(h0 * cell_w / w0))
    strip = max(18, cell_w // 18)
    sheet = Image.new("RGBA", (cols * cell_w + 8 * (cols + 1), rows * (cell_h + strip) + 8 * (rows + 1)),
                      colour(background))
    draw = ImageDraw.Draw(sheet)
    font = _label_font(max(11, strip - 6))
    for k, (i, pic) in enumerate(zip(idx, pics)):
        r, c = divmod(k, cols)
        x, y = 8 + c * (cell_w + 8), 8 + r * (cell_h + strip + 8)
        if pic.size != (cell_w, cell_h):
            pic = pic.resize((cell_w, cell_h), Image.LANCZOS)
        checker = Image.new("RGBA", pic.size, (40, 44, 52, 255))
        sheet.alpha_composite(Image.alpha_composite(checker, pic), (x, y))
        text = labels[k] if labels and k < len(labels) else (
            f"#{i}  {starts[i] / 1000.0:.2f} s" if starts else f"#{i}  {i / rate:.2f} s" if rate else f"#{i}")
        draw.text((x + 2, y + cell_h + 2), str(text), fill=(220, 224, 230, 255), font=font)
    path = str(out)
    sheet.convert("RGB").save(path)
    print(f"outis_anim: contact sheet of {n} frame(s) in {os.path.abspath(path)}; next: inspect_media "
          f"{os.path.abspath(path)} (one look)")
    return path


class Frames:
    """Writes PNG frames + frames.json (fps, loop, title, alt, script) into ``<name>.frames/``.

    ``preview`` = frame indices (int) / seconds (float) / True (6 spread out; needs ``count``): only those frames
    are drawn (loop over ``out.indices(count)``, check ``out.wants(i)``, or ``out.render(draw)``) and saved as
    ``<name>.preview.png`` (contact sheet) + ``<name>.preview/``; the ``.frames`` folder is left as it was."""

    def __init__(self, name="frames", fps=12, loop=True, title="", alt="", clear=True, preview=None, count=None):
        fps = float(fps)
        if not 0 < fps <= MAX_FPS:
            raise ValueError(f"fps must be above 0 and at most {MAX_FPS}")
        base = str(name)[:-len(".frames")] if str(name).endswith(".frames") else str(name)
        self.dir = f"{base}.frames"
        self.fps, self.loop, self.title, self.alt = fps, loop, title, alt
        self.files, self.holds, self.size = [], [], None
        self.count = int(count) if count is not None else None
        self.preview = None if preview is None or preview is False else preview
        self.sheet = f"{base}.preview.png"
        self._picked = None
        self._seen = 0
        self._shots = []
        self._script = _caller_script()
        if self.preview is not None:
            self.dir = f"{base}.preview"
            clear = True
        if clear and os.path.isdir(self.dir):
            shutil.rmtree(self.dir)
        os.makedirs(self.dir, exist_ok=True)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.save()
        return False

    def __len__(self):
        return len(self.files)

    def _wanted(self):
        if self._picked is None:
            self._picked = set(_pick(self.preview, self.count, self.fps))
        return self._picked

    def wants(self, i):
        """True when frame ``i`` is drawn in this run (always without preview)."""
        return self.preview is None or int(i) in self._wanted()

    def indices(self, count=None):
        """Frame indices to draw: 0..count-1, or only the previewed ones. Pass each to add(img, index=i)."""
        if count is not None:
            self.count = int(count)
        if self.preview is None:
            if self.count is None:
                raise ValueError("indices() needs the frame count")
            return range(self.count)
        return sorted(self._wanted())

    def render(self, draw, count=None, duration=None):
        """Call draw(t, i) -> image for every frame (or only the previewed ones); count or duration (s) sets
        the run length. Returns the save() result."""
        if count is None and duration is not None:
            count = max(1, int(round(float(duration) * self.fps)))
        for i in self.indices(count):
            self.add(draw(i / self.fps, i), index=i)
        return self.save()

    def add(self, img, hold=1, index=None):
        """Append a frame; ``hold`` = show it for that many frame times. In preview mode a frame that is not
        previewed is skipped (draw only what wants(i) / indices() ask for to save the time)."""
        i = self._seen if index is None else int(index)
        self._seen = i + max(1, int(hold))
        if self.preview is not None:
            if i in self._wanted():
                self._shots.append((i, to_image(img)))
            return None
        if len(self.files) >= MAX_FRAMES:
            raise ValueError(f"at most {MAX_FRAMES} frames")
        img = to_image(img)
        if self.size is None:
            self.size = img.size
        elif img.size != self.size:
            img = img.resize(self.size)
        name = f"f_{len(self.files):05d}.png"
        img.save(os.path.join(self.dir, name))
        self.files.append(name)
        self.holds.append(max(1, int(hold)))
        return name

    def _save_preview(self):
        if not self._shots:
            raise ValueError("preview: none of the previewed frames was added (loop over out.indices(count) "
                             "and pass index=i, or use out.render(draw, count=N))")
        self._shots.sort(key=lambda s: s[0])
        for i, img in self._shots:
            img.save(os.path.join(self.dir, f"f_{i:05d}.png"))
        path = contact_sheet([img for _i, img in self._shots], out=self.sheet,
                             labels=[f"#{i}  {i / self.fps:.2f} s" for i, _img in self._shots])
        print(f"outis_anim: preview only ({len(self._shots)} frames); drop preview= for the full run")
        return path

    def save(self):
        """Write frames.json (or the preview sheet); a second call returns the first result."""
        if getattr(self, "_saved", None):
            return self._saved
        self._saved = self._save_preview() if self.preview is not None else self._save_frames()
        return self._saved

    def _save_frames(self):
        if not self.files:
            raise ValueError("no frames added")
        script = None
        if self._script:
            with open(os.path.join(self.dir, SCRIPT_COPY), "w", encoding="utf-8") as fh:
                fh.write(_script_source(self._script))
            script = os.path.relpath(self._script, os.path.abspath(self.dir))
        frame_ms = 1000.0 / self.fps
        manifest = {"version": 1, "fps": self.fps, "loop": self.loop, "title": self.title, "alt": self.alt,
                    "width": self.size[0], "height": self.size[1], "files": self.files,
                    "durations_ms": [int(round(h * frame_ms)) for h in self.holds],
                    "script": script, "written_at": time.time()}
        with open(os.path.join(self.dir, MANIFEST), "w", encoding="utf-8") as fh:
            json.dump(manifest, fh)
        print(f"outis_anim: {len(self.files)} frames at {self.fps:g} fps in {os.path.abspath(self.dir)}; "
              f'next: draw_custom {{"from_workspace": "{os.path.abspath(self.dir)}"}}')
        return self.dir


# ── Manim (ManimCE) ───────────────────────────────────────────────────────

MANIM_QUALITY = {"draft": ("l", 8), "final": ("h", 60)}
MANIM_DRAFT_SIZE = (640, 360)
MANIM_FINAL_SIZE = (1920, 1080)
MANIM_TEX_DIR_ENV = "OUTIS_ANIM_MANIM_TEX_DIR"
MANIM_QUALITY_ENV = "OUTIS_ANIM_QUALITY"
MANIM_CHILD_ENV = "OUTIS_ANIM_MANIM_CHILD"
MANIM_REPORT_ENV = "OUTIS_ANIM_MANIM_REPORT"
MANIM_SCENE_FILE_ENV = "OUTIS_ANIM_MANIM_SCENE"
MANIM_LOG_TAIL = 2000
MANIM_ERROR_FRAMES = 4
MANIM_TEX_ERRORS = 3
IMPORT_MANIM_MAX_FPS = 30
TOOLS_BRIDGE_HEAD = "import sys as _ody_s, types as _ody_t; _ody_m = _ody_t.ModuleType('outis_tools'); "
TOOLS_BRIDGE_TAIL = "del _ody_s, _ody_t, _ody_m"
TOOLS_MODULES = ("outis_tools", "odysseus_tools")


def _run(argv, cwd, env, timeout):
    """Default runner: (exit code, combined output); 124 = cut off at ``timeout``."""
    import subprocess
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, timeout=timeout, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except subprocess.TimeoutExpired as exc:
        out = exc.output or ""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        return 124, f"timed out after {timeout}s\n{out}"
    return proc.returncode, proc.stdout or ""


def _scene_classes(source):
    """Class names in ``source`` whose base names end in Scene (Scene, ThreeDScene, MovingCameraScene, ...)."""
    import ast
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef):
            for base in node.bases:
                label = base.attr if isinstance(base, ast.Attribute) else getattr(base, "id", "")
                if str(label).endswith("Scene"):
                    names.append(node.name)
                    break
    return names


def _script_source(path):
    """Text of ``path`` without the python tool's bridge line (the outis_tools client it puts first), so a saved
    copy is the script as written and its line numbers match."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    head, sep, rest = text.partition("\n")
    if sep and head.startswith(TOOLS_BRIDGE_HEAD) and head.rstrip().endswith(TOOLS_BRIDGE_TAIL):
        return rest
    return text


def _manim_script(script, out):
    """(path of the scene file, its source). ``script``: a .py path, Manim source text, or None (the caller)."""
    if script is None:
        path = _caller_script()
        if not path:
            raise ValueError("manim_render: give script (a .py path or the scene source)")
        if path.endswith(".py"):
            return path, _script_source(path)
        script = _script_source(path) + "\n"
    if "\n" not in str(script) and os.path.isfile(str(script)):
        path = os.path.abspath(str(script))
    elif "\n" in str(script):
        path = os.path.abspath((out or "manim_scene") + ".py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(str(script))
    else:
        raise ValueError(f"manim_render: no such script {script!r}")
    with open(path, encoding="utf-8") as fh:
        return path, fh.read()


def _manim_tex_cfg(work):
    """A manim.cfg in ``work`` pointing tex_dir at a cache that outlives the render (env MANIM_TEX_DIR_ENV, else
    ~/.cache/outis-manim/Tex): LaTeX is most of a draft's time, and draft -> final repeats every formula."""
    import tempfile
    tries = [os.environ.get(MANIM_TEX_DIR_ENV) or os.path.join(os.path.expanduser("~"), ".cache", "outis-manim", "Tex"),
             os.path.join(tempfile.gettempdir(), "outis-manim-tex")]
    for tex in tries:
        try:
            os.makedirs(tex, exist_ok=True)
            if not os.access(tex, os.W_OK):
                continue
            os.makedirs(work, exist_ok=True)
            path = os.path.join(work, "manim.cfg")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(f"[CLI]\ntex_dir = {tex}\n")
            return path
        except OSError:
            continue
    return None


def _scene_doc(source, scene):
    """The Scene class's docstring (first paragraph), used as the alt text when none is given."""
    import ast
    try:
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ClassDef) and node.name == scene:
                doc = ast.get_docstring(node) or ""
                return " ".join(doc.split("\n\n")[0].split())[:300]
    except SyntaxError:
        pass
    return ""


def _hold_first_drawing(stage, files):
    """Leading frames of one flat colour (a scene that starts by drawing from nothing) become copies of the first
    drawn frame, so the .mp4 / frames never open on an empty frame. Returns how many."""
    lead = 0
    for name in files[:-1]:
        with Image.open(os.path.join(stage, name)) as im:
            ex = im.getextrema()
            flat = (im.mode == "RGBA" and ex[3][1] == 0) or all(hi - lo <= 2 for lo, hi in ex[:3])
        if not flat:
            break
        lead += 1
    if lead:
        src = os.path.join(stage, files[lead])
        for name in files[:lead]:
            shutil.copyfile(src, os.path.join(stage, name))
    return lead


def _no_tools(name):
    if name.startswith("__"):
        raise AttributeError(name)

    def unavailable(*_args, **_kwargs):
        raise RuntimeError("outis_tools does not run inside the Manim render: call tools in the script's own run "
                           "(before manim_render), not in construct()")
    return unavailable


def _error_report(exc, scene_file):
    """The exception as data: type, message, the traceback frames in the scene file (chained causes too) and the
    innermost frame."""
    import traceback
    real = os.path.realpath(scene_file) if scene_file else ""
    frames, seen, last = [], set(), None
    err = exc
    while err is not None and id(err) not in seen:
        seen.add(id(err))
        tb = traceback.extract_tb(err.__traceback__)
        if tb and last is None:
            last = {"file": os.path.basename(tb[-1].filename), "line": tb[-1].lineno, "name": tb[-1].name}
        for fr in tb:
            if real and os.path.realpath(fr.filename) == real:
                frames.append({"line": fr.lineno, "name": fr.name, "code": (fr.line or "").strip()})
        if isinstance(err, SyntaxError) and real and err.filename and os.path.realpath(err.filename) == real:
            frames.append({"line": err.lineno, "name": "(syntax)", "code": (err.text or "").strip()})
        err = err.__cause__ or err.__context__
    unique = []
    for fr in frames:
        if fr not in unique:
            unique.append(fr)
    return {"type": type(exc).__name__, "message": str(exc)[:600], "frames": unique[-MANIM_ERROR_FRAMES:],
            "last": last}


def _tex_errors(tex_file):
    """LaTeX's own error blocks from the .log beside ``tex_file``: each "! message" line, the lines after it up to
    its "l.<n>" line, and line n of the .tex source (the formula as typeset)."""
    try:
        with open(os.path.splitext(tex_file)[0] + ".log", encoding="utf-8", errors="replace") as fh:
            log = fh.read().splitlines()
    except OSError:
        return []
    try:
        with open(tex_file, encoding="utf-8", errors="replace") as fh:
            source = fh.read().splitlines()
    except OSError:
        source = []
    out = []
    for i, line in enumerate(log):
        if not line.startswith("!"):
            continue
        item, context = {"message": line[1:].strip()}, []
        for after in log[i + 1:i + 12]:
            if after.startswith("!"):
                break
            if after.strip():
                context.append(after.rstrip())
            if after.startswith("l."):
                num = after[2:].split(" ", 1)[0]
                if num.isdigit() and 0 < int(num) <= len(source):
                    item["line"], item["source"] = int(num), source[int(num) - 1].strip()
                break
        item["context"] = context[-3:]
        out.append(item)
        if len(out) >= MANIM_TEX_ERRORS:
            break
    return out


def _manim_child():
    """Entry of the manim process (python -c; argv = manim's own). Writes {repeats, error, tex} as JSON to the file
    named by MANIM_REPORT_ENV when it ends."""
    import atexit
    import sys
    import traceback
    import types
    report_path = os.environ.get(MANIM_REPORT_ENV, "")
    scene_file = os.environ.get(MANIM_SCENE_FILE_ENV, "")
    state = {"repeats": [], "error": None, "tex": []}

    def dump():
        if report_path:
            try:
                with open(report_path, "w", encoding="utf-8") as fh:
                    json.dump(state, fh)
            except OSError:
                pass
    atexit.register(dump)
    for mod in TOOLS_MODULES:
        if mod not in sys.modules:
            stub = types.ModuleType(mod)
            stub.__getattr__ = _no_tools
            sys.modules[mod] = stub
    from manim.cli.render import commands
    from manim.scene.scene_file_writer import SceneFileWriter
    from manim.utils import tex_file_writing
    write_frame, output_image = SceneFileWriter.write_frame, SceneFileWriter.output_image

    def write_frame_(self, pixels, *args, **kwargs):
        self._outis_repeat = max(1, int(kwargs.get("repeat", args[0] if args else 1)))
        try:
            return write_frame(self, pixels, *args, **kwargs)
        finally:
            self._outis_repeat = 1

    def output_image_(self, image, *args, **kwargs):
        state["repeats"].append(getattr(self, "_outis_repeat", 1))
        return output_image(self, image, *args, **kwargs)

    SceneFileWriter.write_frame, SceneFileWriter.output_image = write_frame_, output_image_
    compile_tex = tex_file_writing.compile_tex

    def compile_tex_(tex_file, *args, **kwargs):
        try:
            return compile_tex(tex_file, *args, **kwargs)
        except Exception:
            state["tex"] = _tex_errors(str(tex_file))
            raise

    tex_file_writing.compile_tex = compile_tex_

    def print_exception(*_args, **_kwargs):
        exc = sys.exc_info()[1]
        if exc is not None:
            state["error"] = _error_report(exc, scene_file)
            traceback.print_exception(exc, file=sys.stderr)

    commands.error_console.print_exception = print_exception
    from manim.__main__ import main
    try:
        main(args=sys.argv[1:], prog_name="manim")
    except SystemExit:
        raise
    except BaseException as exc:
        state["error"] = _error_report(exc, scene_file)
        raise


def _read_report(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _manim_failure(code, log, report, path, timeout):
    """The message for a failed render: the exception, the scene file's lines in its traceback, LaTeX's error."""
    if not report or not report.get("error"):
        if code == 124 and timeout:
            return (f"manim_render: cut off at timeout={timeout:g} s; render a draft, shorten the scene or give a "
                    "bigger timeout")
        return f"manim exited {code}: {str(log)[-MANIM_LOG_TAIL:]}"
    err, name = report["error"], os.path.basename(path)
    lines = [f"manim exited {code}: {err.get('type')}: {err.get('message')}"]
    for fr in err.get("frames") or []:
        lines.append(f"  {name} line {fr.get('line')}, in {fr.get('name')}: {fr.get('code')}")
    if not err.get("frames") and err.get("last"):
        last = err["last"]
        lines.append(f"  (no line of {name} in the traceback; raised in {last.get('file')} line {last.get('line')}, "
                     f"in {last.get('name')})")
    for tex in report.get("tex") or []:
        where = f" at line {tex['line']} of the LaTeX file: {tex.get('source')}" if tex.get("line") else ""
        lines.append(f"  LaTeX: {tex.get('message')}{where}")
        lines += [f"    {c}" for c in tex.get("context") or []]
    return "\n".join(lines)


def _durations_ms(repeats, rate):
    """Per file ms from frame repeats, rounded on the running total (60 fps reads back as 60)."""
    out, done = [], 0
    for r in repeats:
        out.append(int(round((done + r) * 1000.0 / rate)) - int(round(done * 1000.0 / rate)))
        done += r
    return out


def _thin_count(durations, max_fps):
    """Frames draw_custom keeps when it samples ``durations`` (ms) at ``max_fps`` (its Manim import)."""
    starts, t = [], 0
    for d in durations:
        starts.append(t)
        t += d
    step, kept, k, i, last = 1000.0 / max_fps, 0, 0, 0, -1
    late = step / 4  # a quarter slot in: rounded ms starts never decide the pick
    while k * step + late < t:
        at = k * step + late
        while i + 1 < len(starts) and starts[i + 1] <= at:
            i += 1
        if i != last:
            kept, last = kept + 1, i
        k += 1
    return kept


def manim_render(script=None, scene=None, quality=None, fps=None, transparent=False, out=None,
                 frames=True, video=True, title="", alt="", loop=True, timeout=None, runner=None):
    """Render a ManimCE scene. script: .py path, source text or None (the calling script); scene: class name
    (default: the only Scene class); quality draft (640x360, 8 fps) | final (1080p, 60 fps), default the Visuals
    setting; fps overrides; transparent = alpha (the .mov keeps it); out = base path (default the scene name);
    timeout = seconds before the render is cut off. Returns {frames, video, fps, count, duration, width, height,
    quality}; count = distinct frames (a self.wait() hold is one frame shown longer); prints the next draw_custom /
    make_video step."""
    if os.environ.get(MANIM_CHILD_ENV):
        return None
    q = str(quality or os.environ.get(MANIM_QUALITY_ENV) or "draft").strip().lower()
    if q not in MANIM_QUALITY:
        raise ValueError(f"quality must be one of {', '.join(MANIM_QUALITY)}")
    if fps is not None and not 0 < float(fps) <= MAX_FPS:
        raise ValueError(f"fps must be above 0 and at most {MAX_FPS}")
    if not (frames or video):
        raise ValueError("manim_render: frames and video are both off")
    if runner is None:
        import importlib.util
        if importlib.util.find_spec("manim") is None:
            raise RuntimeError("manim_render: ManimCE is not installed in this Python. It ships in the sandbox "
                               "image (bash / python over SSH); here use make_graphic's template / recipe or "
                               "draw_custom's scene routes or outis_anim.Frames instead.")
    path, source = _manim_script(script, out)
    found = _scene_classes(source)
    if scene is None:
        if len(found) != 1:
            raise ValueError("manim_render: name the scene (" + (", ".join(found) or "no Scene class found") + ")")
        scene = found[0]
    scene = getattr(scene, "__name__", scene)
    base = os.path.abspath(out or scene)
    if base.endswith(".frames"):
        base = base[:-len(".frames")]
    folder, name = os.path.dirname(base), os.path.basename(base)
    rate = float(fps) if fps else float(MANIM_QUALITY[q][1])
    work = os.path.join(folder, f".{name}.manim-{os.getpid()}-{int(time.time() * 1000) % 100000}")
    run = runner or _run
    report_path = os.path.join(work, "report.json")
    env = dict(os.environ, **{MANIM_CHILD_ENV: "1", MANIM_REPORT_ENV: report_path, MANIM_SCENE_FILE_ENV: path,
                              "PYTHONDONTWRITEBYTECODE": "1"})
    import sys
    child = (f"import sys; sys.path.append({os.path.dirname(os.path.abspath(__file__))!r}); "
             "import outis_anim; outis_anim._manim_child()")
    argv = [sys.executable, "-c", child, "render", f"-q{MANIM_QUALITY[q][0]}", "--format", "png-sequence",
            "--media_dir", os.path.join(work, "media"), "--disable_caching", "--progress_bar", "none",
            "--silent", "-v", "WARNING"]
    cfg = _manim_tex_cfg(work)
    if cfg:
        argv += ["--config_file", cfg]
    if transparent:
        argv.append("-t")
    argv += ["--fps", f"{rate:g}"]
    if q == "draft":
        argv += ["-r", f"{MANIM_DRAFT_SIZE[0]},{MANIM_DRAFT_SIZE[1]}"]
    argv += [path, scene]
    os.makedirs(work, exist_ok=True)
    notes = []
    try:
        code, log = run(argv, os.path.dirname(path), env, timeout)
        report = _read_report(report_path)
        if code != 0:
            raise RuntimeError(_manim_failure(code, log, report, path, timeout))
        import glob
        pngs = sorted(glob.glob(os.path.join(work, "media", "images", "**", "*.png"), recursive=True))
        if not pngs:
            raise RuntimeError(f"manim wrote no frames (does {scene}.construct play or wait anything?)")
        repeats = [max(1, int(r)) for r in (report or {}).get("repeats") or []]
        if len(repeats) != len(pngs):
            repeats = [1] * len(pngs)
            notes.append("hold lengths unknown (manim's report missing): every frame shown once")
        stage = os.path.join(work, "seq")
        os.makedirs(stage)
        files = []
        for i, src in enumerate(pngs):
            files.append(f"f_{i:05d}.png")
            os.replace(src, os.path.join(stage, files[-1]))
        held = _hold_first_drawing(stage, files)
        with Image.open(os.path.join(stage, files[0])) as im:
            size = im.size
        durations = _durations_ms(repeats, rate)
        duration = sum(repeats) / rate
        movie = None
        if video:
            movie = base + (".mov" if transparent else ".mp4")
            seq = stage
            if any(r > 1 for r in repeats):
                seq = os.path.join(work, "timeline")
                os.makedirs(seq)
                n = 0
                for f, r in zip(files, repeats):
                    for _ in range(r):
                        dst = os.path.join(seq, f"f_{n:05d}.png")
                        try:
                            os.link(os.path.join(stage, f), dst)
                        except OSError:
                            shutil.copyfile(os.path.join(stage, f), dst)
                        n += 1
            codec = (["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le"] if transparent else
                     ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart",
                      "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2"])
            code, log = run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                             "-framerate", f"{rate:g}", "-i", os.path.join(seq, "f_%05d.png"), *codec, movie],
                            folder, env, timeout)
            if code != 0 or not os.path.isfile(movie):
                raise RuntimeError(f"ffmpeg could not write {movie}: {str(log)[-MANIM_LOG_TAIL:]}")
        dest = None
        if frames:
            dest = base + ".frames"
            if os.path.isdir(dest):
                shutil.rmtree(dest)
            os.replace(stage, dest)
            with open(os.path.join(dest, SCRIPT_COPY), "w", encoding="utf-8") as fh:
                fh.write(source)
            manifest = {"version": 1, "fps": rate, "loop": loop, "title": title, "alt": alt or _scene_doc(source, scene),
                        "width": size[0], "height": size[1], "files": files,
                        "durations_ms": durations,
                        "script": os.path.relpath(path, dest), "written_at": time.time(),
                        "made_with": "manim", "scene": scene, "quality": q, "transparent": bool(transparent)}
            with open(os.path.join(dest, MANIFEST), "w", encoding="utf-8") as fh:
                json.dump(manifest, fh)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    steps = []
    if dest:
        kept = _thin_count(durations, IMPORT_MANIM_MAX_FPS) if rate > IMPORT_MANIM_MAX_FPS else len(files)
        more = (f" (draw_custom takes {MAX_FRAMES} frames and this keeps {kept}: fps=30, a shorter scene, or the "
                "video)") if kept > MAX_FRAMES else ""
        steps.append(f'draw_custom {{"from_workspace": "{dest}"}}{more}')
    if movie:
        steps.append(f'make_video video clip {{"src": "{movie}"}}')
    if held:
        steps.insert(0, f"(the first {held} empty frame(s) hold the first drawing)")
    if len(files) == 1:
        steps.insert(0, f"(one frame: nothing moves, so draw_custom saves a still; the video holds it {duration:g} s)")
    steps[:0] = [f"({n})" for n in notes]
    if dest and not (alt or _scene_doc(source, scene)):
        steps.append("pass alt= (what happens) to manim_render or draw_custom")
    print(f"outis_anim: manim {scene} ({q}) {len(files)} frames, {duration:g} s at {rate:g} fps, {size[0]}x{size[1]}"
          f"{', transparent' if transparent else ''}; next: " + "; ".join(steps))
    return {"frames": dest, "video": movie, "fps": rate, "count": len(files), "duration": round(duration, 3),
            "width": size[0], "height": size[1], "quality": q}


# ── pose tracking for motion from video ───────────────────────────────────

POSE_MODEL = os.environ.get("OUTIS_POSE_MODEL", "/opt/outis-pose/movenet-singlepose-lightning.onnx")
POSE_NAMES = ("nose", "eye_l", "eye_r", "ear_l", "ear_r", "shoulder_l", "shoulder_r", "elbow_l", "elbow_r",
              "wrist_l", "wrist_r", "hip_l", "hip_r", "knee_l", "knee_r", "ankle_l", "ankle_r")
POSE_SIDE = 192
POSE_MAX_SIDE = 640
POSE_MAX_FRAMES = 1800
FFMPEG_SAFE_INPUT = ["-protocol_whitelist", "file,pipe", "-format_whitelist",
                     "wav,mp3,ogg,flac,aac,mov,matroska,avi,mpegts,gif,flv,asf"]
POSE_SILHOUETTE_SIDE = 240


def _probe_size(video):
    import subprocess
    out = subprocess.run(["ffprobe", "-v", "error", *FFMPEG_SAFE_INPUT, "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "json", video], capture_output=True, text=True, timeout=60)
    s = (json.loads(out.stdout or "{}").get("streams") or [{}])[0]
    if not s.get("width"):
        raise RuntimeError(f"ffprobe found no video stream in {video}: {out.stderr[-300:]}")
    return int(s["width"]), int(s["height"])


def _video_frames(video, fps, side, start=None, end=None, gray=False, max_frames=POSE_MAX_FRAMES):
    """Yield frames (PIL) decoded by ffmpeg at ``fps``, scaled to at most ``side`` px."""
    import subprocess
    w, h = _probe_size(video)
    k = min(1.0, side / float(max(w, h)))
    W, H = max(2, int(w * k) // 2 * 2), max(2, int(h * k) // 2 * 2)
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error"]
    if start:
        cmd += ["-ss", f"{float(start):g}"]
    cmd += [*FFMPEG_SAFE_INPUT, "-i", video]
    if end:
        cmd += ["-t", f"{max(0.04, float(end) - float(start or 0)):g}"]
    cmd += ["-vf", f"fps={fps:g},scale={W}:{H}", "-frames:v", str(int(max_frames)), "-f", "rawvideo",
            "-pix_fmt", "gray" if gray else "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    size = W * H * (1 if gray else 3)
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield Image.frombytes("L" if gray else "RGB", (W, H), buf)
    finally:
        proc.stdout.close()
        proc.wait(timeout=30)
        if proc.returncode not in (0, None, -13):
            err = proc.stderr.read().decode("utf-8", "replace")[-300:]
            if err.strip():
                raise RuntimeError(f"ffmpeg could not read {video}: {err}")


def _crop_for(points, W, H):
    """MoveNet-style crop: square round the confident joints (torso first), else the padded whole frame."""
    good = [(x, y) for x, y, s in points if s > 0.25] if points else []
    if len(good) < 5:
        side = max(W, H)
        return ((W - side) / 2, (H - side) / 2, (W + side) / 2, (H + side) / 2)
    xs, ys = [p[0] for p in good], [p[1] for p in good]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    half = max(max(xs) - min(xs), max(ys) - min(ys)) / 2 * 1.45 + 0.04 * max(W, H)
    half = max(half, 0.18 * min(W, H))
    return (cx - half, cy - half, cx + half, cy + half)


def _silhouettes(frames):
    """Quadruped / any-subject best effort: per frame box, centroid, top, leg spread, body tilt from the moving
    silhouette against the median background."""
    import numpy as np
    arrs = [np.asarray(f, dtype=np.int16) for f in frames]
    if not arrs:
        return []
    step = max(1, len(arrs) // 60)
    bg = np.median(np.stack(arrs[::step]), axis=0)
    out = []
    for a in arrs:
        m = np.abs(a - bg) > 24
        rows, cols = np.where(m.any(axis=1))[0], np.where(m.any(axis=0))[0]
        if len(rows) < 3 or len(cols) < 3 or m.mean() < 0.002:
            out.append(None)
            continue
        y0, y1, x0, x1 = int(rows[0]), int(rows[-1]), int(cols[0]), int(cols[-1])
        ys, xs = np.nonzero(m)
        band = m[y0 + int((y1 - y0) * 0.7):y1 + 1, x0:x1 + 1]
        occ = np.nonzero(band.any(axis=0))[0]
        upper = m[y0:y0 + int((y1 - y0) * 0.6) + 1]
        uy, ux = np.nonzero(upper)
        tilt = 0.0
        if len(ux) > 10:
            cov = np.cov(np.vstack([ux - ux.mean(), uy - uy.mean()]))
            vals, vecs = np.linalg.eigh(cov)
            v = vecs[:, int(np.argmax(vals))]
            tilt = math.degrees(math.atan2(v[1], v[0]))
            tilt = tilt - 180 if tilt > 90 else tilt + 180 if tilt < -90 else tilt
        out.append({"box": [x0, y0, x1, y1], "centre": [float(xs.mean()), float(ys.mean())], "top": y0,
                    "spread": float(occ.std()) if len(occ) else 0.0, "tilt": round(tilt, 2)})
    return out


def pose_track(video, out=None, fps=24, start=None, end=None, subject="biped", model=None, max_frames=None,
               runner=None):
    """Joint positions over time from a reference clip -> ``<out or video>.pose.json``.

    subject biped: MoveNet keypoints per frame ([x, y, score] in frame px, 17 COCO joints, ``names``).
    subject quadruped (best effort, no animal model): the moving silhouette per frame (box, centre, top, leg spread,
    tilt); animate_puppets turns its gait period, bounce and lean into a clip built on a library cycle.
    Then: animate_puppets {"action": "motion_from_video", "pose": "<that file>", "name": "..."}."""
    subject = str(subject or "biped").strip().lower()
    if subject not in ("biped", "quadruped"):
        raise ValueError("subject: biped or quadruped")
    fps = max(1.0, min(60.0, float(fps or 24)))
    limit = int(max_frames or POSE_MAX_FRAMES)
    base = os.path.splitext(out or video)[0]
    dest = base + ".pose.json"
    w, h = _probe_size(video)
    doc = {"version": 1, "subject": subject, "fps": fps, "source": os.path.basename(video), "start": start or 0,
           "width": w, "height": h}
    if subject == "quadruped":
        frames = list(_video_frames(video, fps, POSE_SILHOUETTE_SIDE, start, end, gray=True, max_frames=limit))
        k = w / float(frames[0].width) if frames else 1.0
        sil = _silhouettes(frames)
        for s in sil:
            if s:
                s["box"] = [round(v * k, 1) for v in s["box"]]
                s["centre"] = [round(v * k, 1) for v in s["centre"]]
                s["top"] = round(s["top"] * k, 1)
                s["spread"] = round(s["spread"] * k, 2)
        doc.update(method="silhouette", frames=sil)
    else:
        import numpy as np
        if runner is None:
            if not os.path.isfile(model or POSE_MODEL):
                raise FileNotFoundError(f"pose model missing: {model or POSE_MODEL} (the sandbox image bakes it in; "
                                        "OUTIS_POSE_MODEL names another copy)")
            os.environ["ORT_DISABLE_TELEMETRY"] = "1"  # before the import: telemetry calls Microsoft otherwise
            import onnxruntime as ort
            ort.disable_telemetry_events()
            sess = ort.InferenceSession(model or POSE_MODEL, providers=["CPUExecutionProvider"])
            name = sess.get_inputs()[0].name

            def runner(arr):
                return sess.run(None, {name: arr})[0][0, 0]
        rows, prev = [], None
        scale = None
        for img in _video_frames(video, fps, POSE_MAX_SIDE, start, end, max_frames=limit):
            W, H = img.size
            scale = w / float(W)
            x0, y0, x1, y1 = _crop_for(prev, W, H)
            crop = img.crop((int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1)))).resize(
                (POSE_SIDE, POSE_SIDE), Image.BILINEAR)
            kp = runner(np.asarray(crop, dtype=np.int32)[None])
            pts = [(x0 + float(kx) * (x1 - x0), y0 + float(ky) * (y1 - y0), float(sc)) for ky, kx, sc in kp]
            prev = pts
            rows.append([[round(x * scale, 1), round(y * scale, 1), round(s, 3)] for x, y, s in pts])
        doc.update(method="movenet-singlepose-lightning", licence="Apache-2.0", names=list(POSE_NAMES), frames=rows)
    with open(dest + ".part", "w", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    os.replace(dest + ".part", dest)
    n = len(doc["frames"])
    dest = _ws_name(dest)
    print(f"outis_anim: pose_track {subject} {n} frames at {fps:g} fps -> {dest}; next: animate_puppets "
          f'{{"action": "motion_from_video", "pose": "{dest}", "name": "<clip name>"}}')
    return {"path": dest, "frames": n, "fps": fps, "subject": subject}


def _ws_name(path):
    """``path`` relative to the working directory (the workspace) when it lies inside it."""
    full, here = os.path.abspath(path), os.path.abspath(os.getcwd())
    if full == here or not full.startswith(here.rstrip(os.sep) + os.sep):
        return path
    return os.path.relpath(full, here)
