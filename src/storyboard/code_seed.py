"""Seed storyboard panels from code the agent wrote.

* Manim (ManimCE) scripts: a static pass over the Scene class's ``construct``: mobjects made (Text / MathTex /
  shapes / images / groups with their arguments and colours), where they are put (move_to / shift / to_edge /
  to_corner / next_to / scale where the values are constants) and the timeline of ``self.add`` / ``self.play`` /
  ``self.wait``: one panel per ``play`` (its run_time + the wait after it), blocks for the mobjects on screen then
  (add order = z-order), enter / exit picks from the animation (Write, FadeIn, Create, GrowFromCenter, FadeOut ...),
  ``.animate`` moves as the same block in the next panel (a keyframe).
* outis_anim / frame scripts: ``Frames("name", preview=[...])`` with a ``<name>.preview/`` folder of drawn frames
  -> one panel per preview frame, the frame as a full-panel picture.
* What the static pass cannot follow (loops, helper functions, unknown classes) goes to the utility model with
  the script (structured JSON in the storyboard schema, validated; its blocks are marked ``guessed``).
* Draft preview (positions the static read cannot know): ``write_runner`` puts a small script next to the board
  (``storyboards/.previews/<id>.py``) that runs the scene with Manim's dry run (nothing rendered) and writes where
  every mobject sits after each play(). It runs only as an ordinary python tool call (the agent's, through the
  chat's gate: reviewer, chat grant, clean-run rules); ``apply_preview`` folds the result into the board when its
  script hash matches. ``preview_status``: fresh | pending (asked, not landed) | stale (script changed) | none.
"""
from __future__ import annotations

import ast
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.storyboard.doc import StoryboardError, validate

FRAME_W, FRAME_H = 14.222, 8.0

_DIRS = {"ORIGIN": (0, 0), "UP": (0, 1), "DOWN": (0, -1), "LEFT": (-1, 0), "RIGHT": (1, 0), "UL": (-1, 1),
         "UR": (1, 1), "DL": (-1, -1), "DR": (1, -1), "IN": (0, 0), "OUT": (0, 0)}
_TEXT = {"Text", "MarkupText", "Paragraph", "Title"}
_MATH = {"MathTex", "Tex", "Integer", "DecimalNumber", "Variable"}
_SHAPES = {"Circle": (2.0, 2.0, "ellipse"), "Dot": (0.16, 0.16, "ellipse"), "Square": (2.0, 2.0, "rect"),
           "Rectangle": (4.0, 2.0, "rect"), "RoundedRectangle": (4.0, 2.0, "rect"), "Triangle": (2.0, 1.7, "rect"),
           "Ellipse": (2.0, 1.0, "ellipse"), "Annulus": (2.0, 2.0, "ellipse"), "Star": (2.0, 2.0, "rect"),
           "RegularPolygon": (2.0, 2.0, "rect"), "Polygon": (2.0, 2.0, "rect"), "NumberPlane": (FRAME_W, FRAME_H, "rect"),
           "Axes": (10.0, 6.0, "rect"), "ThreeDAxes": (10.0, 6.0, "rect"), "BarChart": (10.0, 6.0, "rect"),
           "NumberLine": (10.0, 0.4, "rect"), "SurroundingRectangle": (3.0, 1.2, "rect")}
_LINES = {"Arrow": "arrow", "Vector": "arrow", "DoubleArrow": "arrow", "CurvedArrow": "arrow", "Line": "line",
          "DashedLine": "line", "Brace": "line"}
_IMAGES = {"ImageMobject", "SVGMobject"}
_ON_AXES = {"plot": "graph", "plot_line_graph": "graph", "get_graph": "graph", "plot_parametric_curve": "graph",
            "plot_implicit_curve": "graph", "plot_polar_graph": "graph", "plot_surface": "graph",
            "get_area": "area", "get_riemann_rectangles": "area", "get_axis_labels": "axis labels",
            "get_x_axis_label": "axis labels", "get_y_axis_label": "axis labels"}
_AXES = {"Axes", "NumberPlane", "ThreeDAxes", "BarChart"}
_GROUPS = {"VGroup", "Group"}
_ENTER = {"Write": "typewriter", "AddTextLetterByLetter": "typewriter", "FadeIn": "fade", "Create": "wipe_right",
          "DrawBorderThenFill": "wipe_right", "GrowFromCenter": "scale", "GrowFromPoint": "scale",
          "GrowArrow": "wipe_right", "SpinInFromNothing": "rotate", "DrawBorderThenFillIn": "wipe_right",
          "FadeInFromLarge": "scale", "Unwrite": None}
_EXIT = {"FadeOut": "fade", "Uncreate": "wipe_left", "Unwrite": "typewriter", "ShrinkToCenter": "scale"}
_EMPHASIS = {"Indicate", "Circumscribe", "Flash", "Wiggle", "FocusOn", "ApplyWave"}
_COLOURS = {"RED": "bad", "GREEN": "good", "YELLOW": "warn", "BLUE": "s5", "TEAL": "s5", "PURPLE": "s6",
            "ORANGE": "s3", "GOLD": "s2", "WHITE": "text", "GREY": "muted", "GRAY": "muted", "BLACK": "bg"}


class _Mob:
    def __init__(self, name: str, cls: str, label: str, w: float, h: float, kind: str, shape: Optional[str]):
        self.name, self.cls, self.label, self.kind, self.shape = name, cls, label, kind, shape
        self.w, self.h = w, h
        self.cx, self.cy = 0.0, 0.0
        self.colour: Optional[str] = None
        self.role = ""
        self.resolved = True
        self.children: List["_Mob"] = []


def _const(node) -> Optional[float]:
    try:
        v = ast.literal_eval(node)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    except Exception:
        return None


def _vec(node) -> Optional[Tuple[float, float]]:
    """UP, 2*UP, UP*2 + LEFT, [x, y, 0], np.array([...]) -> (x, y) in frame units; None when not constant."""
    if isinstance(node, ast.Name) and node.id in _DIRS:
        return _DIRS[node.id]
    if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) >= 2:
        x, y = _const(node.elts[0]), _const(node.elts[1])
        return (x, y) if x is not None and y is not None else None
    if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "array" and node.args:
        return _vec(node.args[0])
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _vec(node.operand)
        return (-v[0], -v[1]) if v else None
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, (ast.Add, ast.Sub)):
            a, b = _vec(node.left), _vec(node.right)
            if a and b:
                s = 1 if isinstance(node.op, ast.Add) else -1
                return a[0] + s * b[0], a[1] + s * b[1]
        if isinstance(node.op, ast.Mult):
            for v, k in ((_vec(node.left), _const(node.right)), (_vec(node.right), _const(node.left))):
                if v and k is not None:
                    return v[0] * k, v[1] * k
    return None


def _kw(call: ast.Call, name: str):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _colour(call: ast.Call) -> Optional[str]:
    node = _kw(call, "color") or _kw(call, "colour") or _kw(call, "fill_color")
    if isinstance(node, ast.Name):
        base = node.id.split("_")[0]
        return _COLOURS.get(base)
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.match(r"^#[0-9a-fA-F]{6}$", node.value):
        return node.value
    return None


_DECOR = ("Underline", "SurroundingRectangle", "BackgroundRectangle", "Brace")


def _cls(call) -> str:
    f = call.func
    return f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")


def _make(name: str, call: ast.Call, mobs: Dict[str, _Mob]) -> Optional[_Mob]:
    cls = _cls(call)
    f = call.func
    if isinstance(f, ast.Attribute) and f.attr in _ON_AXES and isinstance(f.value, ast.Name) \
            and f.value.id in mobs and mobs[f.value.id].cls in _AXES:
        ax = mobs[f.value.id]
        m = _Mob(name, f.attr, f"{_ON_AXES[f.attr]} on {ax.name}", ax.w, ax.h, "shape", "rect")
        m.cx, m.cy = ax.cx, ax.cy
        m.role = _ON_AXES[f.attr]
        m.colour = _colour(call) or next((_COLOURS.get(k.value.id) for k in call.keywords
                                          if k.arg in ("line_color", "color") and isinstance(k.value, ast.Name)
                                          and k.value.id in _COLOURS), None)
        return m
    first = call.args[0] if call.args else None
    text = first.value if isinstance(first, ast.Constant) and isinstance(first.value, str) else ""
    fs = _const(_kw(call, "font_size")) if _kw(call, "font_size") is not None else 48.0
    if cls in _TEXT or cls in _MATH:
        chars = max(1, len(re.sub(r"\\[a-z]+|[{}^_$]", "", text)) if text else 6)
        w = min(FRAME_W * 0.95, chars * 0.32 * (fs or 48) / 48)
        h = 0.6 * (fs or 48) / 48
        m = _Mob(name, cls, text or cls, w, h, "text", None)
        m.role = "equation" if cls in _MATH else "text"
        m.resolved = bool(text)
    elif cls in _DECOR and first is not None and isinstance(first, ast.Name) and first.id in mobs:
        t = mobs[first.id]
        buff = _const(_kw(call, "buff"))
        buff = 0.1 if buff is None else buff
        if cls == "SurroundingRectangle" or cls == "BackgroundRectangle":
            m = _Mob(name, cls, f"box round {t.label}"[:80], t.w + 2 * buff, t.h + 2 * buff, "shape", "rect")
            m.cx, m.cy = t.cx, t.cy
            m.role = "shape"
        else:
            h = 0.05 if cls == "Underline" else 0.3
            m = _Mob(name, cls, f"{cls.lower()} of {t.label}"[:80], t.w, h, "line" if cls == "Underline" else "shape",
                     None if cls == "Underline" else "rect")
            m.cx, m.cy = t.cx, t.cy - t.h / 2 - buff - h / 2
            m.role = "line" if cls == "Underline" else "shape"
    elif cls in _SHAPES:
        w, h, shape = _SHAPES[cls]
        r = _const(_kw(call, "radius"))
        if r is not None:
            w = h = 2 * r
        side = _const(_kw(call, "side_length"))
        if side is not None:
            w = h = side
        for k, attr in (("width", 0), ("height", 1)):
            v = _const(_kw(call, k))
            if v is not None:
                if attr == 0:
                    w = v
                else:
                    h = v
        m = _Mob(name, cls, cls, w, h, "shape", shape)
        m.role = "shape"
    elif cls in _LINES:
        a = _vec(call.args[0]) if call.args else (_vec(_kw(call, "start")) if _kw(call, "start") is not None else None)
        b = _vec(call.args[1]) if len(call.args) > 1 else (_vec(_kw(call, "end")) if _kw(call, "end") is not None else None)
        a, b = a or (-1.0, 0.0), b or (1.0, 0.0)
        m = _Mob(name, cls, cls, max(0.3, abs(b[0] - a[0])), max(0.25, abs(b[1] - a[1])), _LINES[cls], None)
        m.cx, m.cy = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        m.role = "arrow" if _LINES[cls] == "arrow" else "line"
    elif cls in _IMAGES:
        m = _Mob(name, cls, os.path.basename(text) or cls, 4.0, 3.0, "image", None)
        m.role = "picture"
    elif cls in _GROUPS:
        kids = [mobs[a.id] for a in call.args if isinstance(a, ast.Name) and a.id in mobs]
        if not kids:
            return None
        x0 = min(k.cx - k.w / 2 for k in kids)
        x1 = max(k.cx + k.w / 2 for k in kids)
        y0 = min(k.cy - k.h / 2 for k in kids)
        y1 = max(k.cy + k.h / 2 for k in kids)
        m = _Mob(name, cls, " + ".join(k.label for k in kids)[:80], x1 - x0, y1 - y0, "group", None)
        m.cx, m.cy = (x0 + x1) / 2, (y0 + y1) / 2
        m.children = kids
        m.role = "group"
    else:
        return None
    m.colour = _colour(call)
    return m


def _shift(m: _Mob, dx: float, dy: float) -> None:
    m.cx += dx
    m.cy += dy
    for k in m.children:
        _shift(k, dx, dy)


def _apply(m: _Mob, method: str, call: ast.Call, mobs: Dict[str, _Mob]) -> bool:
    """One placing method on ``m``; False when its arguments are not constant."""
    a0 = call.args[0] if call.args else None
    if method in ("move_to", "set_x", "set_y"):
        if method == "move_to":
            if isinstance(a0, ast.Name) and a0.id in mobs:
                _shift(m, mobs[a0.id].cx - m.cx, mobs[a0.id].cy - m.cy)
                return True
            v = _vec(a0) if a0 is not None else None
            if not v:
                return False
            _shift(m, v[0] - m.cx, v[1] - m.cy)
        else:
            v = _const(a0) if a0 is not None else None
            if v is None:
                return False
            _shift(m, v - m.cx if method == "set_x" else 0, v - m.cy if method == "set_y" else 0)
        return True
    if method == "shift":
        v = _vec(a0) if a0 is not None else None
        if not v:
            return False
        _shift(m, v[0], v[1])
        return True
    if method in ("to_edge", "to_corner"):
        v = _vec(a0) if a0 is not None else (0, -1) if method == "to_edge" else (-1, -1)
        if not v:
            return False
        buff = 0.5
        tx = m.cx if v[0] == 0 else (FRAME_W / 2 - buff - m.w / 2) * (1 if v[0] > 0 else -1)
        ty = m.cy if v[1] == 0 else (FRAME_H / 2 - buff - m.h / 2) * (1 if v[1] > 0 else -1)
        _shift(m, tx - m.cx, ty - m.cy)
        if not m.role or m.role == "text":
            m.role = "title" if v == (0, 1) else m.role
        return True
    if method == "next_to":
        if not (isinstance(a0, ast.Name) and a0.id in mobs):
            return False
        o = mobs[a0.id]
        d = _vec(call.args[1]) if len(call.args) > 1 else (1, 0)
        if not d:
            return False
        buff = _const(_kw(call, "buff")) if _kw(call, "buff") is not None else 0.25
        tx = o.cx + d[0] * (o.w / 2 + m.w / 2 + buff) if d[0] else o.cx
        ty = o.cy + d[1] * (o.h / 2 + m.h / 2 + buff) if d[1] else o.cy
        _shift(m, tx - m.cx, ty - m.cy)
        return True
    if method in ("scale", "scale_to_fit_width", "set_width", "scale_to_fit_height", "set_height"):
        v = _const(a0) if a0 is not None else None
        if v is None:
            return False
        if method == "scale":
            m.w, m.h = m.w * v, m.h * v
        elif "width" in method:
            m.h, m.w = m.h * v / max(m.w, 1e-6), v
        else:
            m.w, m.h = m.w * v / max(m.h, 1e-6), v
        return True
    if method in ("set_color", "set_fill", "set_stroke"):
        node = a0
        if isinstance(node, ast.Name):
            m.colour = _COLOURS.get(node.id.split("_")[0], m.colour)
        return True
    return method in ("add_updater", "set_opacity", "rotate", "flip", "set_z_index", "copy", "arrange")


def _chain(node) -> Tuple[Optional[ast.AST], List[Tuple[str, ast.Call]]]:
    """``X(...).a(...).b(...)`` -> (base, [(a, call), (b, call)])."""
    calls: List[Tuple[str, ast.Call]] = []
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        calls.append((node.func.attr, node))
        node = node.func.value
    return node, list(reversed(calls))


class _Pass:
    def __init__(self, W: int, H: int):
        self.W, self.H = W, H
        self.mobs: Dict[str, _Mob] = {}
        self.order: List[str] = []
        self.panels: List[Dict[str, Any]] = []
        self.unknown: List[str] = []
        self.entered: Dict[str, Dict[str, Any]] = {}
        self.leaving: Dict[str, Dict[str, Any]] = {}
        self.emph: Dict[str, Dict[str, Any]] = {}
        self.anon = 0

    def box(self, m: _Mob) -> List[float]:
        k = self.W / FRAME_W
        w, h = m.w * k, m.h * self.H / FRAME_H
        x = (m.cx + FRAME_W / 2) * k - w / 2
        y = (FRAME_H / 2 - m.cy) * self.H / FRAME_H - h / 2
        return [round(x, 1), round(y, 1), round(max(w, 4), 1), round(max(h, 4), 1)]

    def show(self, name: str) -> None:
        if name in self.order:
            return
        self.order.append(name)

    def hide(self, name: str) -> None:
        if name in self.order:
            self.order.remove(name)

    def name_of(self, node) -> Optional[str]:
        if isinstance(node, ast.Name) and node.id in self.mobs:
            return node.id
        if isinstance(node, ast.Call):
            base, calls = _chain(node)
            call, calls = (base, calls) if calls and isinstance(base, ast.Call) else (node, [])
            m = _make(f"_m{self.anon + 1}", call, self.mobs)
            if m:
                self.anon += 1
                self.mobs[m.name] = m
                for meth, c in calls:
                    m.resolved &= _apply(m, meth, c, self.mobs)
                return m.name
        return None

    def snapshot(self, seconds: float, title: str, beat: bool = False) -> None:
        blocks = []
        for name in self.order:
            m = self.mobs[name]
            x, y, w, h = self.box(m)
            b: Dict[str, Any] = {"id": re.sub(r"[^A-Za-z0-9_-]", "_", name)[:40], "kind": m.kind,
                                 "label": m.label[:C.STORYBOARD_LABEL_MAX], "x": x, "y": y, "w": w, "h": h,
                                 "description": m.role if m.role not in ("text", "shape", "") else "",
                                 "link": f"mob:{name}", "style": {}}
            if m.shape:
                b["style"]["shape"] = m.shape
            if m.colour:
                b["style"]["colour"] = m.colour
            if m.role == "title":
                b["style"]["emphasis"] = "high"
            if not m.resolved:
                b["guessed"] = True
            mo = {}
            if name in self.entered:
                mo["enter"] = self.entered[name]
            if name in self.emph:
                mo["emphasis"] = self.emph[name]
            if mo:
                b["motion"] = mo
            blocks.append(b)
        for name, pick in self.leaving.items():
            m = self.mobs[name]
            x, y, w, h = self.box(m)
            blocks.append({"id": re.sub(r"[^A-Za-z0-9_-]", "_", name)[:40], "kind": m.kind, "label": m.label,
                           "x": x, "y": y, "w": w, "h": h, "link": f"mob:{name}", "motion": {"exit": pick}})
        self.panels.append({"title": title[:C.STORYBOARD_LABEL_MAX], "duration": round(max(seconds, 0.1), 2),
                            "blocks": blocks[:C.STORYBOARD_MAX_BLOCKS], "_beat": beat})
        self.entered, self.leaving, self.emph = {}, {}, {}

    def play(self, call: ast.Call, wait_after: float) -> None:
        rt = _const(_kw(call, "run_time"))
        run = rt if rt is not None else 1.0
        names = []
        for a in call.args:
            if isinstance(a, ast.Call):
                cls = _cls(a)
                target = self.name_of(a.args[0]) if a.args else None
                if isinstance(a.func, ast.Attribute) and not cls[:1].isupper():
                    base, calls = _chain(a)
                    if isinstance(base, ast.Attribute) and base.attr == "animate" and isinstance(base.value, ast.Name) \
                            and base.value.id in self.mobs:
                        m = self.mobs[base.value.id]
                        for meth, c in calls:
                            m.resolved &= _apply(m, meth, c, self.mobs)
                        names.append(f"{base.value.id} moves")
                        continue
                    self.unknown.append(ast.unparse(a)[:80])
                    continue
                if cls in ("Transform", "ReplacementTransform", "TransformMatchingTex", "TransformMatchingShapes"):
                    src = self.name_of(a.args[0]) if a.args else None
                    dst = self.name_of(a.args[1]) if len(a.args) > 1 else None
                    if src and dst:
                        m, d = self.mobs[src], self.mobs[dst]
                        m.label, m.w, m.h, m.cx, m.cy = d.label, d.w, d.h, d.cx, d.cy
                        if cls == "ReplacementTransform":
                            self.hide(src)
                            self.show(dst)
                        names.append(f"{src} -> {dst}")
                    continue
                if target is None:
                    if cls in _ENTER or cls in _EXIT or cls in _EMPHASIS:
                        self.unknown.append(ast.unparse(a)[:80])
                    continue
                if cls in _EXIT:
                    self.hide(target)
                    self.leaving[target] = {"effect": _EXIT[cls], "duration": round(run, 3)}
                elif cls in _EMPHASIS:
                    self.emph[target] = {"effect": "jitter" if cls == "Wiggle" else "scale"}
                else:
                    self.show(target)
                    self.entered[target] = {"effect": _ENTER.get(cls) or "fade", "duration": round(run, 3)}
                names.append(f"{cls}({target})")
        self.snapshot(run + wait_after, ", ".join(names) or "play", beat=True)


def _scene_classes(tree: ast.Module) -> List[ast.ClassDef]:
    return [n for n in tree.body if isinstance(n, ast.ClassDef)
            and any((getattr(b, "id", "") or getattr(b, "attr", "")).endswith("Scene") for b in n.bases)]


def manim_panels(source: str, *, scene: str = "", width: int, height: int) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
    """(panels, notes, what the pass could not follow) from a Manim script."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise StoryboardError(f"script: not valid Python ({exc.msg}, line {exc.lineno})")
    classes = _scene_classes(tree)
    if scene:
        classes = [c for c in classes if c.name == scene] or classes
    if not classes:
        return [], [], ["no Scene class"]
    cls = classes[0]
    fn = next((f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name == "construct"), None)
    if fn is None:
        return [], [], [f"{cls.name} has no construct()"]
    p = _Pass(width, height)
    body = list(fn.body)
    pending: Optional[ast.Call] = None
    wait = 0.0

    def flush():
        nonlocal pending, wait
        if pending is not None:
            p.play(pending, wait)
        elif wait > 0 and p.panels:
            p.panels[-1]["duration"] = round(p.panels[-1]["duration"] + wait, 2)
        elif wait > 0:
            p.snapshot(wait, "wait")
        pending, wait = None, 0.0

    for st in body:
        if isinstance(st, (ast.For, ast.While, ast.If, ast.With)):
            p.unknown.append(f"{type(st).__name__.lower()} at line {st.lineno}")
            continue
        if isinstance(st, ast.Assign) and len(st.targets) == 1:
            tgt = st.targets[0]
            if isinstance(tgt, ast.Name) and isinstance(st.value, ast.Call):
                base, calls = _chain(st.value)
                call = base if calls and isinstance(base, ast.Call) else st.value
                if isinstance(call, ast.Call):
                    m = _make(tgt.id, call, p.mobs)
                    if m:
                        for meth, c in (calls if call is not st.value else []):
                            m.resolved &= _apply(m, meth, c, p.mobs)
                        p.mobs[tgt.id] = m
                        continue
                p.unknown.append(f"{tgt.id} = {ast.unparse(st.value)[:60]}")
            continue
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
            c = st.value
            f = c.func
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "self":
                if f.attr == "play":
                    flush()
                    pending = c
                elif f.attr == "wait":
                    wait += _const(c.args[0]) if c.args and _const(c.args[0]) is not None else 1.0
                elif f.attr in ("add", "bring_to_front"):
                    for a in c.args:
                        n = p.name_of(a)
                        if n:
                            if f.attr == "bring_to_front":
                                p.hide(n)
                            p.show(n)
                elif f.attr == "remove":
                    for a in c.args:
                        if isinstance(a, ast.Name):
                            p.hide(a.id)
                elif f.attr == "bring_to_back":
                    for a in c.args:
                        if isinstance(a, ast.Name) and a.id in p.order:
                            p.order.remove(a.id)
                            p.order.insert(0, a.id)
                else:
                    p.unknown.append(f"self.{f.attr}()")
                continue
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in p.mobs:
                p.mobs[f.value.id].resolved &= _apply(p.mobs[f.value.id], f.attr, c, p.mobs)
                continue
            p.unknown.append(ast.unparse(c)[:80])
    flush()
    if not p.panels and p.order:
        p.snapshot(C.STORYBOARD_DEFAULT_SECONDS, cls.name)
    notes = [f"from Manim scene {cls.name}: {len(p.panels)} beat(s)"]
    return p.panels[:C.STORYBOARD_MAX_PANELS], notes, p.unknown


def script_hash(path: str) -> str:
    import hashlib
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except OSError:
        return ""


_RUNNER = """# Outis storyboard draft preview (generated): runs the scene with Manim's dry run (nothing is rendered) and
# writes where each mobject sits after every play(). Run it with the python tool; the storyboard picks it up.
import hashlib, importlib.util, inspect, json
SCRIPT = {script!r}
SCENE = {scene!r}
OUT = {out!r}
from manim import Mobject, Scene, config
config.dry_run = True
config.disable_caching = True
src = open(SCRIPT, "rb").read()
spec = importlib.util.spec_from_file_location("_outis_sb_target", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
cls = getattr(mod, SCENE, None) if SCENE else None
if cls is None:
    cls = next(v for v in vars(mod).values() if isinstance(v, type) and issubclass(v, Scene) and v is not Scene)
beats = []
_play = Scene.play


def _boxes(frame):
    out = {{}}
    for name, v in frame.f_locals.items():
        if isinstance(v, Mobject) and name != "self":
            c = v.get_center()
            out[name] = [round(float(c[0]), 4), round(float(c[1]), 4), round(float(v.width), 4), round(float(v.height), 4)]
    return out


def play(self, *args, **kwargs):
    result = _play(self, *args, **kwargs)
    beats.append(_boxes(inspect.currentframe().f_back))
    return result


Scene.play = play
cls().render()
with open(OUT, "w") as fh:
    json.dump({{"hash": hashlib.sha256(src).hexdigest()[:16], "frame": [config.frame_width, config.frame_height],
               "beats": beats}}, fh)
print("storyboard preview:", len(beats), "beats ->", OUT)
"""


def _preview_paths(scope, bid: str) -> Tuple[str, str]:
    d = os.path.join(scope.folder, C.STORYBOARD_SCOPE_FOLDER, C.STORYBOARD_PREVIEW_FOLDER)
    return os.path.join(d, f"{bid}.py"), os.path.join(d, f"{bid}.json")


def _agent_path(path: str) -> str:
    try:
        from src.workspace.files import agent_path
        return agent_path(path) or path
    except Exception:  # noqa: BLE001
        return path


def write_runner(scope, bid: str, script: str, scene: str = "") -> str:
    """The draft-preview script for board ``bid`` (paths as the sandbox sees them); returns its agent path."""
    script = script_path(scope, script)
    if not script:
        raise StoryboardError("the board's script is not in this chat's / project's folder")
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,80}$|^$", scene or ""):
        raise StoryboardError("scene: a Python class name")
    runner, out = _preview_paths(scope, bid)
    os.makedirs(os.path.dirname(runner), exist_ok=True)
    with open(runner, "w", encoding="utf-8") as fh:
        fh.write(_RUNNER.format(script=_agent_path(script), scene=scene or "", out=_agent_path(out)))
    try:
        from src.workspace.files import default_root_path, share_agent_written
        share_agent_written([os.path.dirname(runner), runner], ws=default_root_path())
    except Exception:  # noqa: BLE001
        pass
    return _agent_path(runner)


def run_line(scope, bid: str) -> str:
    """What the agent runs (python tool) to refresh the preview."""
    runner, _out = _preview_paths(scope, bid)
    return f'exec(open("{_agent_path(runner)}").read())'


def boxes_to_board(beat: Dict[str, Any], frame: List[float], width: int, height: int) -> Dict[str, List[float]]:
    fw, fh = (float(frame[0]) or FRAME_W), (float(frame[1]) or FRAME_H)
    out = {}
    for name, v in (beat or {}).items():
        try:
            cx, cy, w, h = (float(x) for x in v)
        except (TypeError, ValueError):
            continue
        bw, bh = w * width / fw, h * height / fh
        out[name] = [round((cx + fw / 2) * width / fw - bw / 2, 1), round((fh / 2 - cy) * height / fh - bh / 2, 1),
                     round(max(bw, 4), 1), round(max(bh, 4), 1)]
    return out


def script_path(scope, script: Any) -> Optional[str]:
    """The board's script, only when it is inside the chat's / project's folder (or Shared/): a board's ``code``
    comes from the client too, so it never names another file."""
    if not script:
        return None
    try:
        from src.video import sources
        return str(sources.resolve(scope, str(script)))
    except Exception:  # noqa: BLE001
        return None


def preview_status(scope, doc: Dict[str, Any]) -> Dict[str, Any]:
    code = doc.get("code") or {}
    path = script_path(scope, code.get("script"))
    if not path:
        return {"state": "none"}
    now = script_hash(path)
    if not now:
        return {"state": "none", "note": "the script is gone"}
    if code.get("preview_hash") == now:
        return {"state": "fresh", "hash": now}
    return {"state": "pending" if code.get("requested") == now else "stale", "hash": now}


def apply_preview(scope, bid: str, *, who: str = "") -> Optional[Dict[str, Any]]:
    """Fold a landed draft preview (its hash = the script's current hash) into the board: measured boxes for
    blocks linked mob:<name>, beat by beat. Returns the saved read(), None when there is nothing new."""
    from src.storyboard import store
    r = store.read(scope, bid)
    if r is None or r.get("error"):
        return None
    doc = r["doc"]
    code = doc.get("code") or {}
    path = script_path(scope, code.get("script"))
    if not path:
        return None
    now = script_hash(path)
    _runner, out = _preview_paths(scope, store.clean_id(bid))
    try:
        with open(out, "r", encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return None
    if not now or got.get("hash") != now or code.get("preview_hash") == now:
        return None
    beats = got.get("beats") or []
    ids = code.get("beats") or []
    doc = json.loads(json.dumps(doc))
    n = 0
    for i, pid in enumerate(ids[:len(beats)]):
        boxes = boxes_to_board(beats[i], got.get("frame") or [FRAME_W, FRAME_H], doc["width"], doc["height"])
        for p in doc["panels"]:
            if p["id"] != pid:
                continue
            for b in p["blocks"]:
                box = boxes.get(str(b.get("link") or "")[4:]) if str(b.get("link") or "").startswith("mob:") else None
                if box:
                    b["x"], b["y"], b["w"], b["h"] = box
                    b.pop("guessed", None)
                    n += 1
    doc["code"] = {**code, "preview_hash": now}
    saved = store.save(scope, store.clean_id(bid), doc, base=r["hash"], who=who)
    saved["notes"] = [f"draft preview: {n} box(es) measured"]
    return saved


def frames_panels(source: str, folder: str, *, width: int, height: int) -> List[Dict[str, Any]]:
    """outis_anim Frames("name", preview=...) scripts: one panel per drawn preview frame in <name>.preview/."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise StoryboardError(f"script: not valid Python ({exc.msg}, line {exc.lineno})")
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _cls(node) == "Frames" and node.args \
                and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            names.append(node.args[0].value)
    panels = []
    for name in names:
        d = os.path.join(folder, f"{name}.preview")
        if not os.path.isdir(d):
            continue
        frames = sorted(f for f in os.listdir(d) if f.lower().endswith((".png", ".webp", ".jpg")))
        fps = 12.0
        for i, f in enumerate(frames[:C.STORYBOARD_MAX_PANELS]):
            m = re.search(r"(\d+)", f)
            panels.append({"title": f"{name} frame {int(m.group(1)) if m else i}", "duration": 1.0,
                           "blocks": [{"kind": "image", "label": f, "x": 0, "y": 0, "w": width, "h": height,
                                       "link": os.path.join(d, f), "description": "preview frame"}]})
    return panels


_LLM_SYSTEM = ("You turn an animation script into a storyboard. Reply with one JSON object only: "
               '{"panels": [{"title": str, "duration": seconds, "notes": str, "blocks": [{"id": str, "kind": '
               '"text|image|logo|shape|arrow|line|note|group|element", "label": str, "description": str, "x": px, '
               '"y": px, "w": px, "h": px, "motion": {"enter": {"effect": str, "duration": s, "delay": s}}}]}]}. '
               "Panels are the beats in order; blocks are what is on screen then, bottom to top; keep a thing's id the "
               "same across panels. Coordinates in a {w}x{h} frame, top-left origin.")


async def llm_panels(source: str, *, width: int, height: int, owner: Optional[str], hint: str = "",
                     call=None) -> Tuple[List[Dict[str, Any]], str]:
    """(validated panels, note) from the utility model; every block marked guessed. ``call`` = (messages,
    max_tokens) -> text (tests pass a fake; default the Utility role). ([], reason) when it gives nothing usable."""
    from src.models.reply_json import reply_json
    if call is None:
        from src.models.side_call import role_call
        call = role_call("utility", owner, background=False, timeout=C.STORYBOARD_LLM_TIMEOUT_SECONDS, json_reply=True)
    msgs = [{"role": "system", "content": _LLM_SYSTEM.replace("{w}", str(width)).replace("{h}", str(height))},
            {"role": "user", "content": (f"Not followed by a static read: {hint}\n\n" if hint else "")
             + "Script:\n" + source[:C.STORYBOARD_LLM_SCRIPT_CHARS]}]
    try:
        raw = await call(msgs, C.STORYBOARD_LLM_MAX_TOKENS)
    except Exception as exc:  # noqa: BLE001
        return [], f"the utility model could not read it ({str(exc)[:120]})"
    data = reply_json(raw, kind=dict)
    if not isinstance(data, dict) or not isinstance(data.get("panels"), list):
        return [], "the utility model's reply was not a storyboard"
    try:
        doc, _n = validate({"width": width, "height": height, "panels": data["panels"]})
    except StoryboardError as exc:
        return [], "the utility model's storyboard did not validate: " + "; ".join(exc.errors[:3])
    for p in doc["panels"]:
        p.pop("id", None)
        for b in p["blocks"]:
            b["guessed"] = True
    return doc["panels"], f"{len(doc['panels'])} panel(s) guessed by the utility model"


async def seed_from_script(path: str, *, scene: str = "", width: int, height: int, owner: Optional[str],
                           use_model: bool = True, call=None) -> Tuple[List[Dict[str, Any]], List[str]]:
    """(panels, notes) from a .py file: Manim static pass (panels from play() carry ``_beat``), else
    outis_anim preview frames; the utility model fills in when the static pass could not follow the script."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            source = fh.read(C.STORYBOARD_SCRIPT_MAX_BYTES + 1)
    except OSError as exc:
        raise StoryboardError(f"from: cannot read {os.path.basename(path)} ({exc})")
    if len(source) > C.STORYBOARD_SCRIPT_MAX_BYTES:
        raise StoryboardError(f"from: over {C.STORYBOARD_SCRIPT_MAX_BYTES // 1024} KB")
    notes: List[str] = []
    panels: List[Dict[str, Any]] = []
    unknown: List[str] = []
    if re.search(r"^\s*from\s+manim|^\s*import\s+manim", source, re.M):
        panels, notes, unknown = manim_panels(source, scene=scene, width=width, height=height)
        if any(b.get("guessed") for p in panels for b in p["blocks"]):
            notes.append("some positions are estimates (marked guessed) until the draft preview lands")
    else:
        panels = frames_panels(source, os.path.dirname(path), width=width, height=height)
        if panels:
            notes.append(f"{len(panels)} preview frame(s)")
        else:
            unknown.append("no Manim scene and no drawn preview frames (run it with Frames(..., preview=[...]))")
    if (unknown or not panels) and use_model:
        guessed, why = await llm_panels(source, width=width, height=height, owner=owner,
                                        hint="; ".join(unknown[:8]), call=call)
        notes.append(why)
        if guessed:
            if panels:
                notes.append(f"the static read had gaps ({'; '.join(unknown[:4])}): the model's reading is used")
            panels = guessed
        elif unknown:
            notes.append(f"not followed: {'; '.join(unknown[:6])}")
    elif unknown:
        notes.append(f"not followed: {'; '.join(unknown[:6])}")
    if not panels:
        raise StoryboardError("from: nothing to lay out in this script " + (f"({'; '.join(notes)})" if notes else ""))
    return panels, notes
