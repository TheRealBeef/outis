"""Template list JSON for Gallery Create tab."""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

from src import constants as C
from src.gallery.visuals.schema import COMMON, TEMPLATES, Field, Template, resolve_template
from src.gallery.visuals.theme import DEFAULT_STYLE, PALETTES, STYLES

GROUP_LABELS = {"card": "Cards", "diagram": "Diagrams", "chart": "Charts", "animation": "Animations",
                "video": "Video blocks"}

LABELS = {
    "flowchart": "Flowchart", "sequence": "Sequence diagram", "mindmap": "Mind map", "tree": "Org chart / tree",
    "network": "Network graph", "bar": "Bar chart", "line": "Line chart", "pie": "Pie / donut", "scatter": "Scatter plot",
    "table": "Table", "code": "QR / barcode",
    "scene": "Drawing", "svg": "SVG drawing",
    "mermaid": "Mermaid diagram", "recipe": "Animation", "transfer": "Animation", "cycle": "Animation",
    "before_after": "Animation", "counter": "Animation", "progress": "Animation", "field": "Animation",
    "particles": "Animation", "annotate": "Animation", "cutout": "Cutout animation",
    "title_card": "Title card", "lower_third": "Name strap", "end_card": "End card", "bumper": "Bumper",
    "frames": "Workspace image",
}

EDIT_LABELS = {"upscale": "Upscaled", "rembg": "Background removed"}
SOURCE_LABELS = {"imported": "Imported", "chat-upload": "Chat upload"}


def source_label(model: Any, animated: Optional[bool] = None) -> str:
    """``make_visual:bar`` -> Bar chart, ``make_visual:scene`` -> Drawing / Animation, ``edit_image:upscale`` ->
    Upscaled, an image model id -> its last path part; "" when none."""
    model = str(model or "").strip()
    if not model:
        return ""
    if model in SOURCE_LABELS:
        return SOURCE_LABELS[model]
    head, _, kind = model.partition(":")
    if head == "make_visual" and kind:
        if kind in ("scene", "svg", "frames") and animated:
            return "Animation"
        return LABELS.get(kind) or kind.replace("_", " ").capitalize()
    if head == "edit_image" and kind:
        return EDIT_LABELS.get(kind, "Edited")
    return model.rsplit("/", 1)[-1]


EXAMPLES: Dict[str, Dict[str, Any]] = {
    "flowchart": {"title": "Login flow", "edges": ["Start -> Has session?", "Has session? -> Home: yes",
                                                   "Has session? -> Sign in: no", "Sign in -> Home"]},
    "sequence": {"title": "API call", "messages": ["Browser -> Server: GET /data", "Server -> DB: query",
                                                   "DB --> Server: rows", "Server --> Browser: JSON"]},
    "mindmap": {"title": "Trip planning", "root": {"label": "Trip", "children": [
        {"label": "Travel", "children": ["Train", "Car"]}, {"label": "Stay", "children": ["Hotel", "Camping"]},
        "Budget", {"label": "Food", "children": ["Markets"]}]}},
    "tree": {"title": "Team", "root": {"label": "Lead", "detail": "Ana", "children": [
        {"label": "Backend", "children": ["API", "Data"]}, {"label": "Frontend", "children": ["Web"]}, "Design"]}},
    "network": {"title": "Services", "edges": ["web - api", "api - db", "api - cache", "worker - db", "worker - queue",
                                               "api - queue"]},
    "bar": {"title": "Sales by quarter", "categories": ["Q1", "Q2", "Q3", "Q4"],
            "series": [{"name": "2025", "values": [12, 18, 15, 22]}, {"name": "2026", "values": [14, 21, 19, 27]}],
            "y_label": "Units (k)"},
    "line": {"title": "Visitors", "x": ["Jan", "Feb", "Mar", "Apr", "May", "Jun"],
             "series": [{"name": "Web", "values": [120, 132, 150, 148, 171, 190]},
                        {"name": "App", "values": [80, 95, 101, 120, 133, 151]}]},
    "pie": {"title": "Where the time goes", "slices": {"Chat": 40, "Research": 25, "Documents": 20, "Other": 15},
            "suffix": "%"},
    "scatter": {"title": "Price vs rating", "points": [[12, 3.9], [18, 4.2], [25, 4.4], [9, 3.1], [30, 4.8],
                                                     [21, 3.6, "outlier"]],
                "x_label": "Price ($)", "y_label": "Rating"},
    "table": {"title": "Top regions", "columns": ["Region", "Orders", "Revenue"],
              "rows": [["North", "1,204", "$48,200"], ["South", "986", "$39,100"], ["West", "1,532", "$61,900"]]},
    "code": {"title": "Project site", "format": "qr", "kind": "url", "data": "https://example.org/project"},
}

VARIANTS: Dict[str, List[Dict[str, Any]]] = {
    "flowchart": [{"id": "default", "label": "Top down"}, {"id": "lr", "label": "Left to right",
                                                          "fields": {"direction": "LR"}}],
    "sequence": [{"id": "default", "label": "Plain"}, {"id": "numbered", "label": "Numbered",
                                                      "fields": {"numbered": True}}],
    "mindmap": [{"id": "default", "label": "Mind map"}],
    "tree": [{"id": "default", "label": "Org chart"}],
    "network": [{"id": "default", "label": "Undirected"}, {"id": "directed", "label": "Directed",
                                                          "fields": {"directed": True}}],
    "bar": [{"id": "default", "label": "Grouped"},
            {"id": "stacked", "label": "Stacked", "fields": {"stacked": True}},
            {"id": "horizontal", "label": "Horizontal", "fields": {"orientation": "horizontal"}}],
    "line": [{"id": "default", "label": "Lines"}, {"id": "area", "label": "Area", "fields": {"area": True}}],
    "pie": [{"id": "default", "label": "Donut"}, {"id": "pie", "label": "Pie", "fields": {"donut": False}}],
    "scatter": [{"id": "default", "label": "Points"}],
    "table": [{"id": "default", "label": "Plain"}, {"id": "zebra", "label": "Striped", "fields": {"zebra": True}}],
    "code": [{"id": "default", "label": "QR link"},
           {"id": "wifi", "label": "Wi-Fi", "fields": {"title": "Guest Wi-Fi", "kind": "wifi", "data": "",
                                                       "ssid": "Guests", "password": "change-me"}},
           {"id": "vcard", "label": "Contact", "fields": {"title": "Contact", "kind": "vcard", "data": "",
                                                          "name": "Ana Example", "phones": ["+48 600 000 000"],
                                                          "emails": ["ana@example.org"]}},
             {"id": "datamatrix", "label": "Data Matrix", "fields": {"title": "Part", "format": "datamatrix",
                                                                     "kind": "text", "data": "ERP-4711-0042"}},
             {"id": "ean13", "label": "EAN-13", "fields": {"title": "Product", "format": "ean13", "kind": "text",
                                                           "data": "590123412345"}},
             {"id": "code128", "label": "Code 128", "fields": {"title": "Asset", "format": "code128",
                                                               "kind": "text", "data": "ASSET-00981"}}],
}

from src.gallery.visuals import cards as _CARDS  # noqa: E402
LABELS.update(_CARDS.labels())
EXAMPLES.update(_CARDS.examples())
VARIANTS.update(_CARDS.variant_forms())

_LINES_FIELDS = {("flowchart", "edges"), ("flowchart", "nodes"), ("network", "edges"), ("network", "nodes"),
                 ("sequence", "messages"), ("table", "rows")}
_LINES_HELP = {
    ("flowchart", "edges"): 'One arrow per line: "A -> B" or "A -> B: label" (--> dashed).',
    ("flowchart", "nodes"): "Optional, one node id per line; nodes are taken from the arrows anyway.",
    ("network", "edges"): 'One link per line: "A - B" or "A -> B" when directed.',
    ("network", "nodes"): "Optional, one node id per line.",
    ("sequence", "messages"): 'One message per line: "A -> B: text" (--> reply, ->> async); other lines are notes.',
    ("table", "rows"): 'One row per line, cells split by " | ".',
}


def _editor(tpl: str, f: Field) -> str:
    if (tpl, f.name) in _LINES_FIELDS:
        return "lines"
    if f.kind == "tree":
        return "outline"
    if f.kind == "data":
        return "textarea"
    if f.kind == "scale":
        return "json"
    if f.kind == "list":
        return "rows" if isinstance(f.item, dict) else "lines"
    if f.kind == "numbers":
        return "numbers"
    if f.kind == "object" and isinstance(f.item, dict):
        return "rows"
    if f.kind == "text":
        return "textarea" if f.max_len > 200 else "text"
    return f.kind


def field_json(f: Field, tpl: str = "") -> Dict[str, Any]:
    out: Dict[str, Any] = {"name": f.name, "kind": f.kind, "required": f.required, "help": f.desc}
    if tpl:
        out["editor"] = _editor(tpl, f)
        if (tpl, f.name) in _LINES_HELP:
            out["help"] = _LINES_HELP[(tpl, f.name)]
    if f.kind in ("text", "any", "data"):
        out["max_len"] = f.max_len
    if f.choices:
        out["choices"] = list(f.choices)
    if f.default is not None:
        out["default"] = f.default
    if f.min_items:
        out["min_items"] = f.min_items
    if f.max_items:
        out["max_items"] = f.max_items
    if f.minimum is not None:
        out["minimum"] = f.minimum
    if f.shorthand:
        out["shorthand"] = f.shorthand
    if f.name == "canvas" and f.kind == "choice":
        out["default_label"] = f"Default (setting: {_setting_canvas()})"
    if isinstance(f.item, dict):
        out["item"] = [field_json(sub) for sub in f.item.values()]
        if f.kind == "object":
            out["single"], out["max_items"] = True, 1
    elif isinstance(f.item, Field):
        out["item_kind"] = f.item.kind
    return out


_N = lambda name, desc="", req=False, minimum=None: Field(name, "number", req, desc, minimum=minimum)  # noqa: E731
_J = lambda name, desc="", req=False: Field(name, "any", req, desc, max_len=8000)  # noqa: E731
_T = lambda name, desc="", req=False, n=200: Field(name, "text", req, desc, max_len=n)  # noqa: E731
_B = lambda name, desc="", default=None: Field(name, "bool", desc=desc, default=default)  # noqa: E731
_C = lambda name, choices, desc="", default=None: Field(name, "choice", desc=desc, choices=choices,  # noqa: E731
                                                       default=default)
_S = lambda name, choices, desc="", n=60: Field(name, "text", desc=desc, choices=choices, max_len=n)  # noqa: E731
_RECIPE_COMMON = [_T("title", "heading", n=160), _N("width", "px (default 1920)", minimum=64),
                  _N("height", "px (default 1080)", minimum=64), _N("duration", "seconds (default: what it needs)"),
                  _N("fps", "frames per second")]
EXTRA_FORMS: Dict[str, Dict[str, Any]] = {
    "mermaid": {"label": "Mermaid diagram", "group": "diagram", "width": 1200,
                "summary": "Mermaid source drawn as a flowchart, sequence, timeline, mind map or pie",
                "fields": [_T("source", "flowchart / graph, stateDiagram, sequenceDiagram, timeline, mindmap or pie",
                              True, 8000),
                           _C("canvas", ("fit", "template", "fixed"), "fit (shrink to the drawing) or template width")],
                "example": {"title": "Ship it", "source": "flowchart LR\n  A[Start] --> B{Ready?}\n  B -->|yes| C[Ship]\n"
                                                          "  B -->|no| D[Fix]\n  D --> A"}},
    "transfer": {"label": "Transfer", "summary": "things move from A to B",
                 "fields": [_T("from", "where things start", True, 40), _T("to", "where they arrive", True, 40),
                            _J("items", "a count (6) or a JSON list of short labels"), _T("label", "on the arrow"),
                            _T("icon", "app icon for each thing, e.g. file-text"), _N("step", "s between things"),
                            _N("travel", "s per trip"), _N("arc", "px the path bows up (0 = on the line)"),
                            _B("counter", "count arrivals at B", True)],
                 "example": {"title": "Uploads", "from": "Phone", "to": "Server", "items": 5, "label": "uploads",
                             "icon": "file-text"}},
    "cycle": {"label": "Cycle", "summary": "stages in a loop, each lights up in turn",
              "fields": [Field("stages", "list", True, "one stage per line (2-10)", item=_T("stage", n=32),
                               min_items=2, max_items=10),
                         _T("centre", "label in the middle", n=40), _N("step", "s per stage")],
              "example": {"title": "Release cycle", "stages": ["Plan", "Build", "Test", "Ship"], "centre": "Release"}},
    "before_after": {"label": "Before and after", "summary": "two states side by side or cross-faded",
                     "fields": [_J("before", 'text, a JSON list of lines or {"value": ..., "items": [...]}', True),
                                _J("after", "same shape as before", True),
                                _C("mode", ("side", "swap"), "side by side or swap in place", "side"),
                                _N("step", "s per line")],
                     "example": {"title": "Caching", "before": {"value": "12 s", "items": ["3 servers"]},
                                 "after": {"value": "2 s", "items": ["1 server", "cache"]}}},
    "counter": {"label": "Counter", "summary": "numbers count up",
                "fields": [_N("to", "the number to reach"), _N("from", "start (0)"), _T("label", n=40),
                           _T("prefix", n=6), _T("suffix", n=8), _N("decimals"),
                           _J("items", 'up to 4 counters: [{"label": "Users", "to": 1200}]'), _N("count", "s counting")],
                "example": {"title": "This year", "items": [{"label": "Users", "to": 12840},
                                                            {"label": "Uptime", "to": 99.9, "suffix": "%"}]}},
    "progress": {"label": "Progress bar", "summary": "a bar fills with its number",
                 "fields": [_N("to", "value reached", True), _N("max", "full bar (100)"), _T("label", n=40),
                            _T("suffix", "default %", n=8), _N("from", "start (0)"), _N("count", "s filling")],
                 "example": {"title": "Upload", "label": "Upload", "to": 72}},
    "field": {"label": "Field / heat map", "summary": "a row or grid of values over time, coloured by a scale",
              "fields": [_T("formula", "maths of x, y (0-1 across), t (s), i, j, n, m, dur, e.g. sin(6.28*(x - t/dur))",
                            n=400),
                         _N("cols", "cells across (formula)", minimum=2), _N("rows", "rows: makes a formula 2-D",
                                                                            minimum=2),
                         _J("values", "or your own frames: a JSON list of rows / grids"),
                         _T("source", "or a workspace .csv / .json of frames", n=400),
                         _J("scale", 'palette name or {"palette": "coolwarm", "range": "symmetric"}'),
                         _C("range", ("auto", "fixed", "frame", "log", "symmetric", "percentile"), "colour range",
                            "auto"),
                         _N("min"), _N("max"),
                         _C("interpolate", ("value", "colour", "step"), "between frames", "value"),
                         _C("show", ("both", "cells", "bars"), "1-D look", "both"),
                         _C("grid", ("auto", "lines", "none"), "gaps between cells (auto: big cells only)", "auto"),
                         _T("unit", n=12), _B("legend", "colour bar", True)],
              "example": {"title": "Travelling wave", "formula": "sin(6.28*(2*x - t/dur))", "cols": 60,
                          "scale": {"palette": "coolwarm", "range": "symmetric"}, "duration": 4}},
    "particles": {"label": "Particles", "summary": "dots stream along a path",
                  "fields": [_T("path", "line, arc, wave, circle or SVG path data", n=4000), _N("n", "dots (24)"),
                             _N("travel", "s per trip"), _N("spread", "px"), _N("r", "dot radius"),
                             _T("from_label", n=30), _T("to_label", n=30), _B("show_path", "draw the path", True)],
                  "example": {"title": "Flow", "path": "arc", "n": 30, "from_label": "Source", "to_label": "Sink"}},
}


def _block_form(kind: str, label: str, summary: str, extra: List[Field], example: Dict[str, Any]) -> Dict[str, Any]:
    from src.gallery.visuals.blocks import STYLES, _OUT
    strap = kind == "lower_third"
    fields = [_C("look", STYLES, "minimal, kinetic, cinematic, glitch, editorial or grunge", "minimal"),
              _T("title", "the name" if strap else "main line", True, 120),
              _T("subtitle", "role" if strap else "line under the title", n=160)]
    if not strap:
        fields.append(_T("kicker", "small line above", n=60))
    fields += extra + [
        Field("logo", "text", desc="Gallery image (Choose) or wiki path", max_len=400),
        _C("logo_shape", ("auto", "circle"), "as it is, or cropped round", "auto"),
        _J("palette", 'theme (app colours) or {"accent": "#ff2a6d", "text": "#ffffff", "bg": "#05060a"}'),
        Field("background", "text", desc="colour, or a Gallery image (Choose); empty = the look's own", max_len=400),
        _B("transparent", "transparent background (for a video layer)", strap),
        _N("hold", "seconds the built card stays (empty: the look's length)"),
        _B("out", "animate out at the end", _OUT[kind])]
    return {"label": label, "group": "video", "width": C.VISUAL_FRAME_DEFAULT[0], "summary": summary, "fields": fields,
            "example": example, "common": [_N("width", f"px (default {C.VISUAL_FRAME_DEFAULT[0]})", minimum=64),
                                           _N("height", f"px (default {C.VISUAL_FRAME_DEFAULT[1]})", minimum=64), _N("fps", "default 30")]}


EXTRA_FORMS.update({
    "title_card": _block_form("title_card", "Title card", "intro card: title, subtitle, logo in one of six looks", [],
                              {"title": "Signal and Noise", "subtitle": "A field guide to listening",
                               "kicker": "Episode 03", "look": "cinematic"}),
    "lower_third": _block_form("lower_third", "Name strap", "lower third: name and role for a video layer",
                               [_C("side", ("left", "right"), "which corner", "left")],
                               {"title": "Ada Lovelace", "subtitle": "Analyst", "look": "kinetic"}),
    "end_card": _block_form("end_card", "End card", "outro: thanks, links, handles",
                            [_T("next", "call to action, e.g. Next: part 2 (accent, larger)", n=80),
                             Field("items", "list", desc="links, handles", item=_T("line", n=80), max_items=5),
                             Field("credits", "list", desc="small, dim lines", item=_T("line", n=80), max_items=5)],
                            {"title": "Thanks for watching", "items": ["outis.example", "@outis"], "look": "editorial"}),
    "bumper": _block_form("bumper", "Section bumper", "chapter / section card with a number",
                          [_T("number", '"02", "Part 2"', n=24)],
                          {"number": "02", "title": "Results", "kicker": "Chapter", "look": "glitch"}),
})


def effects_field(kinds, desc: str) -> Field:
    """An effect stack as rows: kind + its settings ("strength=0.6, radius=12")."""
    return Field("effects", "list", desc=desc, item={"kind": _C("kind", tuple(kinds), "effect"),
                                                     "settings": _T("settings", "name=value, ... (empty: defaults)",
                                                                    n=400)}, max_items=8)


def _effect_hints() -> Dict[str, Any]:
    """kind -> (placeholder "radius=6, strength=0.5", title listing every setting and its range)."""
    from src.gallery.visuals import effects as FX
    out: Dict[str, Any] = {}
    for k, e in FX.CATALOGUE.items():
        ps = {n: p for n, p in e["params"].items() if p["type"] in ("number", "int", "choice", "colour", "pos", "len")}
        ph = ", ".join(f"{n}={p['default']}" for n, p in list(ps.items())[:3])
        tip = "; ".join(f"{n}" + ("" if p["type"] in ("pos", "len")
                                  else " " + (f"{p['min']:g}-{p['max']:g}" if "min" in p and "max" in p
                                              else "/".join(map(str, p.get("choices") or [])) or p["type"]))
                        + (f" ({p['hint']})" if p.get("hint") else "") for n, p in ps.items())
        out[k] = [ph, f"{e['label']}: {e['help']}. " + (tip or "no settings")]
    return out


_SUB_FORM = {("effects", "settings"): {"spread": True, "hints_by": "kind"},
             ("camera_moves", "t"): {"numeric": True}, ("camera_moves", "zoom"): {"numeric": True},
             ("camera_moves", "length"): {"numeric": True}, ("beats", "temporary"): {"numeric": True},
             ("camera_moves", "x"): {"numeric": True}, ("camera_moves", "y"): {"numeric": True},
             ("camera", "lag"): {"numeric": True}, ("camera", "zoom"): {"numeric": True},
             ("camera", "shake"): {"numeric": True}, ("markers", "t"): {"numeric": True},
             ("sounds", "t"): {"numeric": True}, ("sounds", "volume"): {"numeric": True},
             ("characters", "effects"): {"effect_list": True}}
_FIELD_FORM = {"camera_moves": {"nest": "camera.keys"}}


def form_hints(out: Dict[str, Any]) -> Dict[str, Any]:
    """Field JSON + the form-only hints above (effect rows get per-kind placeholders)."""
    out.update(_FIELD_FORM.get(out["name"], {}))
    for sub in out.get("item") or []:
        sub.update(_SUB_FORM.get((out["name"], sub["name"]), {}))
        if sub.get("hints_by") == "kind":
            sub["hints"] = "effects"
    return out


def _cutout_form() -> Dict[str, Any]:
    """Level L2 in Gallery Create: characters (rig + place) and beats (motion, target, timing, speed) as rows;
    words or numbers; the same spec the agent writes (``cutout.describe``)."""
    from src import constants as K
    from src.gallery.visuals import motions as MO, assets as AS
    from src.gallery.visuals import effects as FX, rig_face as RF
    from src.gallery import sfx as SFX
    from src.gallery.visuals import soundsync as SS
    places = "place: " + ", ".join(tuple(K.CUTOUT_PLACES) + K.CUTOUT_OFFSCREEN) + ", or x px"
    faces = tuple(RF.EXPRESSIONS)
    own_fx = tuple(k for k, e in FX.CATALOGUE.items() if "group" in e["scopes"])
    frame_fx = tuple(k for k, e in FX.CATALOGUE.items() if "frame" in e["scopes"])
    beat_ref = 'music: {"beat": 4} / {"marker": "x"}'
    cam = {"framing": _C("framing", tuple(K.CAMERA_SHOTS), "shot size"),
           "subject": _T("subject", "character id it frames", n=30),
           "follow": _T("follow", "character id it follows (pans with)", n=30),
           "other": _T("other", "second character (two_shot, over_the_shoulder)", n=30),
           "lag": _T("lag", "follow lag, s", n=10), "zoom": _T("zoom", "extra zoom (1 = none)", n=10),
           "shake": _T("shake", "hand-held shake, px (0 = none)", n=10)}
    from src.gallery.visuals.scene import EASINGS
    moves = {"t": _T("t", 'start: seconds or {"beat": 4}', True, 40),
             "length": _T("length", f"seconds to arrive (default {K.CAMERA_KEY_LENGTH_SECONDS:g})", n=10),
             "framing": _C("framing", tuple(K.CAMERA_SHOTS), "shot size"),
             "subject": _T("subject", "character id it frames", n=30), "follow": _T("follow", "character id", n=30),
             "other": _T("other", "second character (two_shot)", n=30),
             "zoom": _T("zoom", "zoom (1 = none)", n=10), "x": _T("x", "centre x, px", n=10),
             "y": _T("y", "centre y, px", n=10), "ease": _C("ease", tuple(EASINGS), "into this move"),
             "cut": _B("cut", "cut, no move")}
    char = {"id": _T("id", "name used in beats", True, 30),
            "rig": _C("rig", tuple(AS.item_ids()), "drawn character (asset library)"),
            "style": _C("style", tuple(K.ASSET_STYLES), "art style (blank: the default art style setting)"),
            "at": _T("at", places, n=40), "facing": _C("facing", ("right", "left"), "", "right"),
            "scale": _S("scale", tuple(K.CUTOUT_SIZES), "a word or a multiplier (1 = real size)", 20),
            "face": _C("face", faces, "draws a face with this expression (say / expression need one)"),
            "shadow": _C("shadow", ("auto",) + tuple(K.ASSET_SHADOW_KINDS), "ground shadow (auto: the scene's, "
                         "the item's or the style's)", "auto"),
            "effects": Field("effects", "list", desc="effects on this character, split by ; settings in brackets: "
                             "glow(strength=0.8); " + "; ".join(own_fx), choices=own_fx, max_len=200)}
    from src.gallery.visuals import verbs as VB
    beat = {"who": _T("who", "a character id", True, 30),
            "do": _C("do", tuple(dict.fromkeys(MO.names() + ("pose",) + tuple(VB.step_verbs()))), "motion or verb"),
            "to": _T("to", places + " or a character id (chase); reach / point / give: {id, part} or [x, y]", n=40),
            "start": _S("start", K.CUTOUT_STARTS, "then = after its last beat; seconds; " + beat_ref, 60),
            "wait": _S("wait", tuple(K.CUTOUT_TIMINGS), "or seconds; " + beat_ref, 60),
            "length": _S("length", tuple(K.CUTOUT_TIMINGS), "or seconds; " + beat_ref, 60),
            "speed": _S("speed", tuple(K.CUTOUT_SPEEDS), "or a multiplier", 20),
            "gap": _C("gap", tuple(K.CUTOUT_GAPS) + ("reach",), "how close a chase stops (reach: arm's length "
                      "from the next reach / give target)"),
            "hand": _C("hand", ("near", "far", "both"), "reach / point / give: which arm", "near"),
            "then": _C("then", tuple(K.CUTOUT_AIM_CYCLES), "reach: what the hand does once there", "still"),
            "what": _T("what", "give: the prop's id (attached to the giver's hand)", n=40),
            "with": _C("with", tuple(K.CUTOUT_AIM_USES),
                       "reach: the end that touches (a quadruped's paw, a foot, the mouth / beak)", "hand"),
            "repeats": _T("repeats", "reach then: how many strokes / pats / pecks (sets the length)", n=4),
            "pace": _C("pace", tuple(K.CUTOUT_AIM_PACES), "reach then: speed of the cycle", "normal"),
            "grip": _B("grip", "reach: take hold of the target at the end (pick up)"),
            "release": _T("release", "reach: let go of what it holds: place | drop | {to, height, spin} (a throw)", n=60),
            "meet": _C("meet", tuple(K.CUTOUT_AIM_MEETS), "two reaching to each other: where hands meet", "low"),
            "flee": _C("flee", ("no", "true"), "chase: the chased one runs off", "no"),
            "say": _T("say", "a line: mouth moves, shown as a caption", n=200),
            "expression": _C("expression", faces, "face changes to; stays until another beat sets one"),
            "temporary": _T("temporary", "expression only for a while: true = this beat, or seconds", n=10),
            "look_at": _T("look_at", "a character id or place the face turns to", n=40),
            "jump": _C("jump", tuple(K.CUTOUT_JUMP_HEIGHTS), "jump during the beat"),
            "land": _B("land", "squash + dust on landing")}
    return {"label": "Cutout animation", "summary": "characters (fox, rabbit, dog, cat, person, bird ...) act out "
                                                    "beats: walk, gallop, hop, pounce, wave ...",
            "width": C.VISUAL_FRAME_DEFAULT[0],
            "fields": [_C("scenery", K.CUTOUT_SCENERY, "backdrop (meadow / park sway in the wind)", "meadow"),
                       _C("shadow", ("auto",) + tuple(K.ASSET_SHADOW_KINDS), "ground shadow under everyone (auto: "
                          "each item's / style's own; the Visuals setting Ground shadow sets the app default)", "auto"),
                       Field("characters", "list", True, "one row per character", item=char, min_items=1,
                             max_items=8),
                       Field("beats", "list", True, "what happens, in order", item=beat, max_items=40),
                       Field("camera", "object", desc="optional: a framing on a character, or a follow camera "
                             "(a flee chase follows by itself)", item=cam),
                       Field("camera_moves", "list", desc="keyed camera moves (L3): each starts at its time, "
                             "arrives at the framing / zoom / centre after its length, then holds", item=moves,
                             max_items=K.CAMERA_KEYS_MAX),
                       _T("fit", "seconds: the whole clip lasts this long (beat timings scale to fit)", n=10),
                       _T("end_hold", "seconds the end holds after the beats (with fit: inside its length)", n=10),
                       _N("perspective", "0-1: how much size changes with depth (0 flat stage, the default; 1 full: "
                          "smaller further back)", minimum=0),
                       effects_field(frame_fx, "whole-frame effects, in order"),
                       _B("captions", "say lines as subtitles", True),
                       _T("audio", "music file in the workspace (.wav): its beats become start / wait / length "
                          'refs like {"beat": 4}', n=200),
                       Field("markers", "list", desc='own cue times (refs {"marker": "pounce"}); beat rows stand '
                             "in for music", item={"t": _T("t", "seconds", True, 20),
                                                   "kind": _C("kind", tuple(SS.KINDS), "", "cue"),
                                                   "label": _T("label", "name a beat refers to", n=60)},
                             max_items=200),
                       Field("sounds", "list", desc="sound effects (Studio > Animation library sounds); heard when "
                             "the visual is an edit_video clip", item={
                                 "t": _T("t", 'seconds or {"beat": 4} / {"marker": "x"}', True, 60),
                                 "sfx": _S("sfx", tuple(SFX.bundled()), "a sound name", 60),
                                 "volume": _T("volume", "0-2 (1 = as recorded)", n=10)}, max_items=200)],
            "common": [_T("title", "heading", n=160), _N("width", f"px (default {C.VISUAL_FRAME_DEFAULT[0]})", minimum=64),
                       _N("height", f"px (default {C.VISUAL_FRAME_DEFAULT[1]})", minimum=64), _N("fps", "frames per second")],
            "example": {"scenery": "meadow",
                        "characters": [{"id": "rabbit", "rig": "rabbit", "at": "centre"},
                                       {"id": "fox", "rig": "fox", "at": "left_edge"}],
                        "beats": [{"who": "fox", "do": "look_around"},
                                  {"who": "fox", "do": "gallop", "to": "rabbit", "gap": "close", "flee": True},
                                  {"who": "fox", "do": "crouch_pounce", "to": "rabbit", "gap": "touch"}]}}


EXTRA_FORMS["cutout"] = _cutout_form()
_IMAGE_FIELDS = {(k, f) for k in ("title_card", "lower_third", "end_card", "bumper") for f in ("logo", "background")}
_JSON_FIELDS = {("transfer", "items"), ("before_after", "before"), ("before_after", "after"), ("counter", "items"),
                ("field", "values"), ("field", "scale"),
                *{(k, "palette") for k in ("title_card", "lower_third", "end_card", "bumper")}}
_CODE_FIELDS = {("mermaid", "source"), ("particles", "path")}


def _extra_json(name: str) -> Dict[str, Any]:
    e = EXTRA_FORMS[name]
    fields = []
    for f in e["fields"]:
        out = field_json(f, name)
        if (name, f.name) in _IMAGE_FIELDS:
            out["editor"] = "image"
        elif (name, f.name) in _JSON_FIELDS:
            out["editor"] = "json"
        elif (name, f.name) in _CODE_FIELDS:
            out["editor"] = "code"
        fields.append(form_hints(out))
    if name == "mermaid":
        common = [field_json(f, name) for k, f in COMMON.items() if k not in ("theme", "style")]
        modes = ["build", "flow", "highlight", "grow"]
    else:
        common = [field_json(f, name) for f in e.get("common", _RECIPE_COMMON)]
        modes = []
    return {"name": name, "label": e["label"], "group": e.get("group", "animation"), "summary": e["summary"],
            "width": e.get("width", 800), "fields": fields, "common": common, "example": copy.deepcopy(e["example"]),
            "variants": [{"id": "default", "label": "Default", "fields": {}}], "animate_modes": modes,
            "animated": name != "mermaid"}


def _setting_canvas() -> str:
    from src.gallery.visuals.fit import mode
    return mode({})


def _template_json(t: Template) -> Dict[str, Any]:
    example = copy.deepcopy(EXAMPLES.get(t.name, {}))
    variants = []
    for v in VARIANTS.get(t.name) or [{"id": "default", "label": "Default"}]:
        variants.append({"id": v["id"], "label": v["label"], "fields": copy.deepcopy(v.get("fields") or {})})
    common = [field_json(f, t.name) for k, f in COMMON.items() if k not in t.own_header
              and k not in ("theme", "style")]
    out = {
        "name": t.name, "label": LABELS.get(t.name, t.name), "group": t.group, "summary": t.summary,
        "width": t.width, "fields": [field_json(f, t.name) for f in t.fields.values()], "common": common,
        "example": example, "variants": variants,
        "animate_modes": _animate_modes(t.name),
    }
    if _CARDS.is_method(t.name):
        _card_form(out)
    return out


def _card_form(out: Dict[str, Any]) -> None:
    """A card method's form at agent levels: method picker (``methods``), the variant chips own ``variant`` (field
    hidden) plus an "All variants" sheet chip, only the params this method uses, and frame effects rows with
    settings."""
    from src.gallery.visuals import effects as FX
    m = _CARDS.METHODS[out["name"]]
    keep = set(m.params) | {"variant"}
    out["fields"] = [f for f in out["fields"] if f["name"] not in _CARDS._PARAM_KEYS or f["name"] in keep]
    for f in out["fields"]:
        if f["name"] == "variant":
            f["hidden"] = True
    frame_fx = tuple(k for k, e in FX.CATALOGUE.items() if "frame" in e["scopes"])
    out["fields"].append(form_hints(field_json(effects_field(frame_fx, "effects over the whole card, in order "
                                                                       "(glow and drop shadow stay vector)"),
                                               out["name"])))
    auto = out["variants"][:1]
    out["variants"] = auto + [{"id": "all", "label": "All variants", "fields": {"variant": "all"}, "sheet": True}] \
        + out["variants"][1:]
    out["card"] = True
    out["param_keys"] = ["variant", "placement", *_CARDS._PARAM_KEYS]
    out["methods"] = [{"name": k, "label": v.label} for k, v in _CARDS.METHODS.items()]


def _animate_modes(name: str) -> List[str]:
    from src.gallery.visuals.animate import modes_for
    return modes_for(name)


def variant_fields(template: str, variant: str = "") -> Dict[str, Any]:
    """Example fields with variant overrides."""
    t = resolve_template(template)
    fields = copy.deepcopy(EXAMPLES.get(t.name, {}))
    for v in VARIANTS.get(t.name) or []:
        if v["id"] == variant:
            fields.update(copy.deepcopy(v.get("fields") or {}))
    return {k: v for k, v in fields.items() if v not in ("", [], None)}


def catalog(template: Optional[str] = None) -> Dict[str, Any]:
    """Every template (or one) as browser JSON."""
    if template and str(template) in EXTRA_FORMS:
        names, extras = [], [str(template)]
    else:
        names = [resolve_template(template).name] if template else list(TEMPLATES)
        extras = [] if template else list(EXTRA_FORMS)
    return {
        "groups": [{"id": g, "label": label} for g, label in GROUP_LABELS.items()],
        "templates": [_template_json(TEMPLATES[n]) for n in names] + [_extra_json(n) for n in extras],
        "themes": list(PALETTES),
        "styles": [{"id": s.name, "label": s.label, "help": s.desc} for s in STYLES.values()],
        "default_style": DEFAULT_STYLE,
        "hints": {"effects": _effect_hints()},
    }


def with_saved_rigs(cat: Dict[str, Any], owner: Optional[str]) -> Dict[str, Any]:
    """The cutout form's rig / motion choices plus the owner's saved ones."""
    form = next((t for t in cat.get("templates") or [] if t.get("name") == "cutout"), None)
    if form is None:
        return cat
    try:
        from src.gallery import visual_library as VL
        from src.gallery import asset_packs as AP
        from src.gallery.visuals import assets as AS
        off = AP.state(owner)
        rigs = AS.item_ids(off=off) + [r["name"] for r in VL.list_items(owner, "rig")]
        motions = [m["name"] for m in VL.list_items(owner, "motion")]
    except Exception:
        return cat
    try:
        from src.gallery import sfx as SFX
        sounds = [r["name"] for r in SFX.list_sounds(owner) if r.get("name") not in SFX.bundled()]
    except Exception:
        sounds = []
    for f in form["fields"]:
        for sub in f.get("item") or []:
            if sub.get("name") == "rig" and rigs:
                sub["choices"] = list(dict.fromkeys(rigs))
            if sub.get("name") == "style" and f.get("name") == "characters":
                sub["choices"] = AS.enabled_styles(off)
            if sub.get("name") == "do" and motions:
                sub["choices"] = list(sub.get("choices") or []) + motions
            if f.get("name") == "sounds" and sub.get("name") == "sfx" and sounds:
                sub["choices"] = list(sub.get("choices") or []) + sounds
    return cat
