"""visual-tool route memory per model (ok / validation / render / undone counts), the per-turn error ladder and
the turn's model binding. Errors and help carry one hint per turn from that record."""
from __future__ import annotations

import json
import os
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, Iterator, Optional, Tuple

LADDER = ("animate", "recipe", "storyboard", "scene", "svg", "python")
ROUTES = ("template", "animate", "recipe", "mermaid", "storyboard", "scene", "svg", "python", "frames", "file",
          "cutout_l1", "cutout_l2", "cutout_l3", "cutout_l4",
          "manim")
OUTCOMES = ("ok", "validation", "render", "undone")

_MODEL: ContextVar[Optional[Tuple[str, str]]] = ContextVar("visual_route_model", default=None)
_LOCK = threading.Lock()

EXAMPLES = {
    "template": '{"template": "flowchart", "fields": {"edges": ["Start -> Check", "Check -> Done: ok"]}}',
    "animate": '{"template": "flowchart", "fields": {"edges": ["Request -> Server", "Server -> Reply"]}, '
               '"animate": "flow"}',
    "mermaid": '{"mermaid": "flowchart LR\\n  A[Start] --> B{Ok?}\\n  B -->|yes| C[Done]", "animate": "build"}',
    "recipe": '{"recipe": "field", "title": "Travelling wave", "formula": "sin(6.28*(2*x - t/dur))", "cols": 60}',
    "storyboard": '{"scene": {"width": 640, "height": 360, "states": [{"t": 0, "elements": [{"type": "circle", "anchor": "centre", '
                  '"id": "a", "x": 80, "y": 180, "r": 20}]}, {"t": 2, "elements": [{"type": "circle", "anchor": "centre", "id": "a", '
                  '"x": 560, "y": 180, "r": 40, "fill": "accent2"}]}]}}',
    "scene": '{"scene": {"width": 640, "height": 360, "elements": [{"type": "circle", "anchor": "centre", "x": 80, "y": 180, "r": 20, '
             '"animate": {"x": [[0, 80], [2, 560]]}}]}}',
    "svg": '{"svg": "<svg xmlns=\\"http://www.w3.org/2000/svg\\" viewBox=\\"0 0 200 100\\"><circle cx=\\"50\\" '
           'cy=\\"50\\" r=\\"30\\" fill=\\"#4af\\"/></svg>"}',
    "python": 'python: from outis_anim import Frames ... (writes walk.frames/), then '
              '{"from_workspace": "walk.frames"}',
    "frames": '{"from_workspace": "walk.frames", "fps": 12}',
    "file": '{"from_workspace": "clip.gif"}',
    "manim": 'python: a ManimCE scene file ending if __name__ == "__main__": manim_render(scene="Steps", '
             'out="steps") (about=manim), then {"from_workspace": "steps.frames"}',
}


def _cutout_examples() -> Dict[str, str]:
    from src.gallery.visuals.cutout import LEVEL_EXAMPLES
    return {f"cutout_l{k}": v for k, v in LEVEL_EXAMPLES.items()}


EXAMPLES.update(_cutout_examples())


@contextmanager
def bind_model(model: Any, url: Any = "") -> Iterator[None]:
    """The model (and its endpoint) answering this tool call."""
    token = _MODEL.set((str(model or ""), str(url or "")) if model else None)
    try:
        yield
    finally:
        _MODEL.reset(token)


def current_model() -> str:
    bound = _MODEL.get()
    return bound[0] if bound else ""


def model_sees_images() -> bool:
    """Bound model takes image input (src/chat/helpers.py model_supports_vision, the one check)."""
    bound = _MODEL.get()
    if not bound or not bound[0]:
        return False
    from src.chat.helpers import model_supports_vision
    return bool(model_supports_vision(bound[0], bound[1]))


def _key(model: Any) -> str:
    return " ".join(str(model or "").split()).lower()[:200]


def _load() -> Dict[str, Any]:
    from src import constants as c
    try:
        with open(c.VISUAL_ROUTE_STATS_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: Dict[str, Any]) -> None:
    from src import constants as c
    path = c.VISUAL_ROUTE_STATS_FILE
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, separators=(",", ":"))
        os.replace(tmp, path)
    except OSError:
        pass


def record(model: Any, route: str, outcome: str) -> None:
    """Count one visual-tool outcome for ``model`` on ``route``; unknown names ignored."""
    from src.constants import VISUAL_ROUTE_STATS_MAX_MODELS
    key = _key(model)
    if not key or route not in ROUTES or outcome not in OUTCOMES:
        return
    with _LOCK:
        data = _load()
        entry = data.setdefault(key, {"routes": {}, "at": 0})
        counts = entry.setdefault("routes", {}).setdefault(route, {})
        counts[outcome] = int(counts.get(outcome) or 0) + 1
        entry["at"] = int(time.time())
        if len(data) > VISUAL_ROUTE_STATS_MAX_MODELS:
            for old in sorted(data, key=lambda k: int((data[k] or {}).get("at") or 0))[:len(data) - VISUAL_ROUTE_STATS_MAX_MODELS]:
                data.pop(old, None)
        _save(data)


def stats(model: Any) -> Dict[str, Dict[str, int]]:
    entry = _load().get(_key(model)) or {}
    routes = entry.get("routes") if isinstance(entry, dict) else None
    return {r: {o: int(v.get(o) or 0) for o in OUTCOMES} for r, v in (routes or {}).items()
            if r in ROUTES and isinstance(v, dict)}


def _fails(c: Dict[str, int]) -> int:
    return c["validation"] + c["render"] + c["undone"]


ABOUT = {"storyboard": "scene", "python": "guide_code", "frames": "frames", "file": "frames", "manim": "manim",
         "animate": "animate", "template": "<template>"}


def _label(route: str) -> str:
    return f"cutout L{route[-1]}" if route.startswith("cutout_l") else route


def _once_per_turn() -> bool:
    """True the first time in this turn (always outside a turn)."""
    from src.tools.turn_contract import turn_counters
    counter = turn_counters("visual_hint")
    if counter is None:
        return True
    counter["n"] += 1
    return counter["n"] == 1


def hint(route: str = "", model: Any = None, *, on_guide: bool = False) -> str:
    """'' or one line from this model's past visual-tool calls, shown once per turn. A warning about the asked
    route only, never a recommendation of another route: a render count is no proof the result was kept (the
    route rule of the content / loaded skill decides). ``route`` = the call's route (that route's record);
    none (help overview): routes rejected more often than rendered. ``on_guide``: shown on that route's own
    about= page."""
    from src.constants import VISUAL_ROUTE_FAIL_FLAG
    model = current_model() if model is None else model
    s = stats(model)
    if not s:
        return ""
    if not route:
        bad = [r for r, c in s.items() if _fails(c) >= VISUAL_ROUTE_FAIL_FLAG and c["ok"] < _fails(c)][:3]
        if not bad or not _once_per_turn():
            return ""
        return ("Hint (this model's past visual-tool calls): rejected more often than rendered: " + ", ".join(
            f"{_label(r)} ({_fails(s[r])} of {_fails(s[r]) + s[r]['ok']} calls)" for r in bad)
            + ". Pick the route by the content (the loaded skill's route rule: characters acting = cutout, maths = "
              "Manim), then read its about= page before the first call.")
    c = s.get(route)
    if not c or _fails(c) < VISUAL_ROUTE_FAIL_FLAG or c["ok"] >= _fails(c):
        return ""
    head = (f"Hint (this model's past calls): {_label(route)} was rejected {_fails(c)} times and rendered "
            f"{c['ok']} times")
    if route.startswith("cutout_l") and route != "cutout_l1":
        act = "say the beats in L1 words first, then add one number or pose at a time where the request needs it"
    elif on_guide:
        act = "copy this page's example, then change one thing at a time"
    else:
        act = f"read about={ABOUT.get(route, 'cutout' if route.startswith('cutout_l') else route)} once and copy its example"
    if not _once_per_turn():
        return ""
    return f"{head}; {act}."


def next_route(route: str) -> str:
    """The next simpler route for the ladder, '' at the bottom."""
    if route.startswith("cutout_l"):
        return "cutout_l1" if route != "cutout_l1" else ""
    if route in ("svg", "python", "frames", "file"):
        return "scene"
    if route == "mermaid":
        return "template"
    if route in LADDER:
        i = LADDER.index(route)
        return LADDER[i - 1] if i > 0 else "template"
    return ""


def note_failure(route: str) -> str:
    """Count a validation failure on ``route`` this turn; at the threshold, the ladder line."""
    from src.constants import VISUAL_ROUTE_LADDER_AFTER
    from src.tools.turn_contract import turn_counters
    counter = turn_counters(f"visual_fail:{route}")
    if counter is None:
        return ""
    counter["n"] += 1
    if counter["n"] < VISUAL_ROUTE_LADDER_AFTER:
        return ""
    simpler = next_route(route)
    tries = f"Tip: {route} input rejected {counter['n']}x this turn (no limit: fix the listed fields and call again)"
    if not simpler:
        if route == "manim":
            return f"{tries}; about=manim has working scenes to copy."
        return f"{tries}; template=help about=<template> lists its fields."
    return f"{tries}, or try the simpler {simpler} route, e.g. {EXAMPLES[simpler]}"


def record_escalation(model: Any, needs: Dict[str, int]) -> None:
    """A cutout call that worked above L1: count what it needed ({feature: level}), so help can say which tasks
    this model takes past L1 (it still starts at L1)."""
    key = _key(model)
    if not key or not needs:
        return
    with _LOCK:
        data = _load()
        entry = data.setdefault(key, {"routes": {}, "at": 0})
        esc = entry.setdefault("cutout", {})
        for feat, level in needs.items():
            row = esc.setdefault(feat, {"n": 0, "level": int(level)})
            row["n"] = int(row.get("n") or 0) + 1
            row["level"] = int(level)
        entry["at"] = int(time.time())
        _save(data)


def undone_from_spec(spec: Any) -> None:
    """A user deleted an agent-made visual soon after it was made: count it as undone for its model and route."""
    from src.constants import VISUAL_ROUTE_UNDONE_WINDOW_SECONDS
    made = spec.get("made_by") if isinstance(spec, dict) else None
    if not isinstance(made, dict) or not made.get("model") or not made.get("route"):
        return
    if time.time() - float(made.get("at") or 0) > VISUAL_ROUTE_UNDONE_WINDOW_SECONDS:
        return
    record(made["model"], str(made["route"]), "undone")
