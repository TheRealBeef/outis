"""per-template typed fields and validation. Strict on shape, forgiving on small-model spelling (aliases,
string shorthands, "1,200" / "45%").
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.constants import VISUAL_CARD_MIN_HEIGHT, VISUAL_FONT_SETTING_CHOICES
from src.gallery.visuals.theme import DEFAULT_STYLE, STYLES


class VisualError(ValueError):
    """Invalid template or fields; message meant for model."""


@dataclass
class Field:
    name: str
    kind: str
    required: bool = False
    desc: str = ""
    max_len: int = 200
    choices: Tuple[str, ...] = ()
    item: Any = None
    min_items: int = 0
    max_items: int = 0
    shorthand: str = ""
    default: Any = None
    aliases: Tuple[str, ...] = ()
    minimum: Optional[float] = None


def _obj(*fields: Field) -> Dict[str, Field]:
    return {f.name: f for f in fields}


T_ = lambda name, req=False, desc="", n=200, aliases=(), default=None: Field(  # noqa: E731
    name, "text", req, desc, n, aliases=aliases, default=default)


COMMON = _obj(
    T_("title", desc="heading", n=160),
    T_("subtitle", desc="one-line context under the title", n=300),
    T_("kicker", desc="small label above the title", n=60),
    T_("note", desc="footnote: source, date, caveat", n=400, aliases=("source", "footnote", "caption_note")),
    Field("theme", "choice", desc="dark or light (default: the Visuals setting, normally the app theme's)",
          choices=("dark", "light"), default=None),
    Field("width", "number", desc="px, 600-2000 (default per template)", minimum=600),
    Field("font", "choice", desc="text face (default: the Visuals setting, normally the app theme font; titles use "
          "its heading face): theme, worksans, figtree, sans (Inter), opendyslexic, serif, mono (Fira Code)",
          choices=VISUAL_FONT_SETTING_CHOICES, default=None),
    Field("style", "choice", desc="look: " + ", ".join(f"{s.name} ({s.desc})" for s in STYLES.values()),
          choices=tuple(STYLES), default=DEFAULT_STYLE, aliases=("look", "variant_style")),
)

_NODE = _obj(T_("id", True, "unique id used by edges", 60, ("key", "name")), T_("label", desc="shown text (default: id)", n=120,
             aliases=("text", "title")),
             Field("shape", "choice", choices=("box", "round", "diamond", "circle", "start", "end", "note"), default="box"),
             T_("detail", n=140, aliases=("description",)), T_("group", desc="colour group", n=40, aliases=("category",)))
_EDGE = _obj(T_("from", True, "node id", 60, ("source", "src")), T_("to", True, "node id", 60, ("target", "dst")),
             T_("label", n=80, aliases=("text",)),
             Field("style", "choice", choices=("solid", "dashed"), default="solid"),
             Field("weight", "number", minimum=0))
_MSG = _obj(T_("from", desc="participant", n=60, aliases=("source",)), T_("to", desc="participant", n=60, aliases=("target",)),
            T_("text", desc="message label", n=160, aliases=("label", "message")),
            Field("style", "choice", choices=("sync", "reply", "async"), default="sync"),
            T_("note", desc="a note instead of a message", n=300),
            Field("over", "list", desc="participants the note spans", item=T_("p", n=60), max_items=12))
_SERIES = _obj(T_("name", True, "series name", 60, ("label",)), Field("values", "numbers", True, "one number (or null) per x",
               max_items=200, aliases=("data",)))
_NUMFMT = (T_("prefix", desc="value prefix, e.g. $", n=4), T_("suffix", desc="value suffix, e.g. %", n=6))
_SLICE = _obj(T_("label", True, n=60, aliases=("name",)), Field("value", "number", True, minimum=0))
_POINT = _obj(Field("x", "number", True), Field("y", "number", True), T_("label", n=60, aliases=("name",)),
              T_("group", n=40, aliases=("series",)),
              Field("value", "number", desc="colour value with scale (default y)", aliases=("v", "z")))
_SCALE = Field("scale", "scale", desc="colour by value: palette name (viridis, magma, coolwarm, ...), stops "
               "[colours] or {palette, range fixed|log|symmetric|percentile, min, max, centre, reverse}; adds a "
               "legend", max_len=2000, aliases=("colour_scale", "color_scale"))
_DATA = Field("data", "data", desc="read a CSV/XLSX/document table server-side instead of typing numbers: "
              "{source: workspace path | document_id, sheet?, x: column, y: column or [columns], series?: column, "
              "agg?: sum|mean|count, filter?: {column: value | [values] | {\">\": n}}, top?: n}", max_len=2000,
              aliases=("data_source", "from_data"))


@dataclass
class Template:
    name: str
    group: str
    summary: str
    fields: Dict[str, Field]
    render: str
    width: int = 1200
    own_header: Tuple[str, ...] = ()
    aliases: Tuple[str, ...] = ()
    defaults: Dict[str, Any] = field(default_factory=dict)


TEMPLATES: Dict[str, Template] = {}


def _t(t: Template) -> None:
    TEMPLATES[t.name] = t


_GOOD = Field("good", "choice", desc="which delta direction is good", choices=("up", "down", "neutral"), default="up",
              aliases=("good_direction",))

def _did_you_mean(word: str, options) -> str:
    """"; did you mean 'x'?" for an unknown field near a known one."""
    from src.gallery.visuals.words import close
    return close(word, [o for o in options if not o.startswith("_")], 0.72)


# ── card methods: ways to present information; layout = variant, looks = style / look ───
from src.constants import (VISUAL_CARD_DENSITY as _DENS, VISUAL_CARD_METHODS as _CM,  # noqa: E402
                           VISUAL_CARD_ORDERS as _ORDERS, VISUAL_CARD_PICKS as _PICKS)


def _card_params(method: str) -> Dict[str, Field]:
    return _obj(
        Field("variant", "choice", desc="structural layout: auto (picked from the data), all (contact sheet of every "
              "variant) or " + "|".join(_CM[method]), choices=_PICKS + _CM[method], default="auto",
              aliases=("layout", "variants", "layouts")),
        Field("density", "choice", desc="spacing: " + "|".join(_DENS), choices=tuple(_DENS), default="regular"),
        T_("emphasis", desc="item to stress: its label or 1-based number", n=80, aliases=("highlight", "recommended")),
        Field("order", "choice", desc="sort items by value: " + "|".join(_ORDERS), choices=_ORDERS),
        Field("per_row", "number", desc="items per row in grid variants", minimum=1, aliases=("grid_columns",)),
        Field("flip", "bool", desc="mirror side-by-side arrangements", default=False, aliases=("mirror",)),
        Field("height", "number", desc="px; with width the card is exactly width x height (content centred, "
              "shrunk to fit if taller); leave out to size to the content", minimum=VISUAL_CARD_MIN_HEIGHT),
    )


_FIG = _obj(T_("label", True, "what is measured", 80, ("name", "metric")),
            T_("value", True, "display value, e.g. $4.2M", 32),
            T_("delta", desc="signed change, e.g. +12%", n=24),
            T_("delta_label", desc="e.g. vs last month", n=48, aliases=("period",)), _GOOD,
            T_("caption", n=160, aliases=("detail",)),
            Field("trend", "numbers", desc="numbers for a sparkline", max_items=60, aliases=("sparkline", "history")))
_EVENT = _obj(T_("date", True, "date or period label", 40, ("when", "time", "year")),
              T_("title", True, "what happened", 120, ("label", "event", "name")),
              T_("detail", desc="one or two sentences", n=300, aliases=("description", "text")))
_STEP = _obj(T_("title", True, "step name", 100, ("label", "name", "step")),
             T_("detail", desc="what happens", n=300, aliases=("description", "text")))
_RANKED = _obj(T_("label", True, n=80, aliases=("name", "title")), Field("value", "any", max_len=32),
               T_("detail", n=200, aliases=("description", "caption")))
_SIDE = _obj(T_("label", n=40, aliases=("title", "name")), T_("value", n=32),
             Field("items", "list", item=T_("i", n=120), max_items=8, aliases=("points", "lines")))
_PAIR = _obj(T_("label", True, n=60, aliases=("name", "key")), Field("value", "any", True, max_len=120))
_FACT = {**_PAIR, "tone": Field("tone", "choice", desc="value colour: bad (red), warn, good; 0 / false read as bad",
                                choices=("bad", "warn", "good"))}
_CHECK = _obj(T_("text", True, n=160, aliases=("title", "label", "item", "task")), Field("done", "bool", default=False),
              T_("time", n=24, aliases=("at", "when")), T_("owner", n=40, aliases=("who",)),
              T_("detail", n=200, aliases=("description",)))
_TERM = _obj(T_("term", True, n=60, aliases=("word", "name")), T_("definition", True, n=400, aliases=("meaning",)))
_QUAD = _obj(T_("title", True, n=60, aliases=("label", "name")),
             Field("items", "list", item=T_("i", n=80), max_items=6))
_DOT = _obj(T_("label", True, n=40, aliases=("name",)), Field("x", "number", True), Field("y", "number", True))
_LINK = _obj(T_("to", True, n=60, aliases=("target", "name")), T_("label", n=60, aliases=("relation", "as")),
             T_("group", n=30))
_ROW = Field("row", "list", item=Field("v", "any", max_len=160), max_items=12)


def _card(name: str, summary: str, *fields: Field, width: int = 1200, own_header: Tuple[str, ...] = ()) -> None:
    _t(Template(name, "card", summary, {**_obj(*fields), **_card_params(name)},
                f"src.gallery.visuals.card_methods:render_{name}", width=width, own_header=own_header))


_card("figure", "one key figure with its context (change, caption, trend, target)",
      *_FIG.values(), T_("target", desc="goal the figure is measured against, e.g. 100 or $5M", n=32,
                         aliases=("goal",)),
      T_("icon", desc="app icon name, e.g. users", n=40), width=800)
_card("figures", "a set of key figures (KPI strip / grid)",
      Field("items", "list", True, "figures", item=_FIG, min_items=2, max_items=12, aliases=("figures", "kpis", "metrics")))
_card("compare", "N options compared on the same criteria",
      Field("options", "list", True, "option names", item=T_("o", n=60), min_items=2, max_items=6,
            aliases=("columns",)),
      Field("criteria", "list", True, "criteria; values: text, true/false or yes/no/partial (icons)", item=_obj(
          T_("label", True, "criterion", 100, ("name", "criterion")),
          Field("values", "list", True, "one cell per option", item=Field("v", "any", max_len=160), max_items=6,
                aliases=("cells",))), min_items=1, max_items=16, aliases=("rows",)))
_card("ranking", "an ordered list: top N, leaderboard, priorities",
      Field("items", "list", True, "items, best first (strings or {label, value, detail})", item=_RANKED,
            min_items=2, max_items=20, shorthand="label", aliases=("ranks", "entries")),
      *_NUMFMT)
_card("steps", "a sequence of steps / a process",
      Field("steps", "list", True, "steps in order (strings or {title, detail})", item=_STEP, min_items=2,
            max_items=12, shorthand="title", aliases=("stages", "phases")))
_card("timeline", "dated events in order",
      Field("events", "list", True, "events in order", item=_EVENT, min_items=1, max_items=30,
            aliases=("milestones", "entries")))
_card("breakdown", "parts of a whole (shares, budget split)",
      Field("parts", "list", True, "[{label, value}] or {label: value}", item=_obj(
          T_("label", True, n=60, aliases=("name",)), Field("value", "number", True, minimum=0)),
          min_items=2, max_items=12, aliases=("slices", "shares", "segments")),
      Field("total", "number", desc="the whole (default: sum of parts; a bigger total shows the rest as Other)",
            minimum=0), *_NUMFMT)
_card("trend", "a series over time with its headline and notes",
      Field("values", "numbers", True, "the series", min_items=3, max_items=120, aliases=("series", "trend")),
      Field("x", "list", desc="x labels (dates, periods), one per value", item=Field("x", "any", max_len=24),
            max_items=120, aliases=("labels", "dates")),
      T_("label", desc="what is measured", n=80, aliases=("metric", "name")),
      T_("value", desc="headline figure (default: the last value)", n=32),
      T_("delta", n=24), T_("delta_label", n=48, aliases=("period",)), _GOOD,
      Field("notes", "list", desc="annotations [{at: x label or 1-based index, text}]", item=_obj(
          Field("at", "any", True, max_len=24, aliases=("x", "index")), T_("text", True, n=80, aliases=("label",))),
          max_items=4, aliases=("annotations", "events")), *_NUMFMT)
_card("change", "before and after (a change, a fix, an upgrade)",
      Field("before", "list", True, 'text, or {label, value, items}', item=_SIDE, min_items=1, max_items=1,
            shorthand="value"),
      Field("after", "list", True, "same shape as before", item=_SIDE, min_items=1, max_items=1, shorthand="value"),
      T_("change", desc="the difference, e.g. -83% or 6x faster", n=32, aliases=("delta",)), _GOOD)
_card("tradeoff", "pros and cons / a trade-off with an optional verdict",
      Field("pros", "list", True, item=T_("pro", n=200), min_items=1, max_items=10, aliases=("advantages", "for")),
      Field("cons", "list", True, item=T_("con", n=200), min_items=1, max_items=10,
            aliases=("disadvantages", "against")),
      T_("verdict", n=400, aliases=("conclusion", "summary")),
      T_("pros_label", n=40), T_("cons_label", n=40), T_("verdict_label", n=40))
_card("definition", "a term and its meaning, or a short glossary",
      T_("term", desc="the word", n=60, aliases=("word",)), T_("definition", n=600, aliases=("meaning",)),
      T_("kind", desc="part of speech or category", n=40, aliases=("category", "type_of")),
      T_("pronunciation", n=60, aliases=("ipa",)),
      Field("examples", "list", item=T_("e", n=200), max_items=4, aliases=("example", "usage")),
      Field("related", "list", item=T_("r", n=40), max_items=8, aliases=("see_also", "synonyms")),
      Field("terms", "list", desc="glossary: [{term, definition}]", item=_TERM, max_items=12,
            aliases=("glossary", "entries")))
_card("quote", "a quote with attribution",
      T_("quote", True, "the quote text", 600, ("text", "body")), T_("author", n=80, aliases=("by", "name")),
      T_("role", desc="author's role or source", n=120, aliases=("position", "company")), width=1000)
_card("callout", "one takeaway / key message",
      T_("text", True, "the message", 300, ("message", "takeaway", "body")),
      T_("label", desc="small label, e.g. Key takeaway", n=40, aliases=("tag",)),
      T_("detail", n=400, aliases=("description", "caption")),
      T_("icon", desc="app icon name, e.g. lightbulb", n=40), width=1000)
_card("profile", "a person, team, product or place with key facts",
      T_("name", True, n=80, aliases=("title_of", "who")), T_("role", n=120, aliases=("position", "kind")),
      T_("about", n=400, aliases=("bio", "description", "summary")),
      Field("facts", "list", desc="[{label, value, tone bad|warn|good}] or {label: value}", item=_FACT, max_items=10,
            aliases=("details", "info")),
      Field("tags", "list", item=T_("t", n=30), max_items=8, aliases=("skills", "labels")),
      T_("initials", desc="avatar letters (default from name)", n=3),
      T_("avatar", desc="initials (default with a role / initials: people, teams), none (default otherwise: products, places), or an app icon name, e.g. box",
         n=40, aliases=("icon",)), width=1000)
_card("matrix", "a 2x2: four quadrants, or items placed on two axes",
      T_("x_label", desc="horizontal axis", n=40), T_("y_label", desc="vertical axis", n=40),
      T_("x_low", n=24), T_("x_high", n=24), T_("y_low", n=24), T_("y_high", n=24),
      Field("quadrants", "list", desc="4: top-left, top-right, bottom-left, bottom-right", item=_QUAD,
            max_items=4, shorthand="title"),
      Field("items", "list", desc="[{label, x, y}] placed on the axes (any numbers)", item=_DOT, max_items=24,
            aliases=("points",)))
_card("outline", "a hierarchy as an outline (topics, sections, org)",
      Field("root", "tree", True, "tree: {label, detail, children: [...]} (strings for leaves)", max_items=60,
            aliases=("tree", "topic")))
_card("relations", "one thing and how others relate to it",
      T_("centre", True, "the subject", 60, ("center", "subject", "hub")),
      Field("links", "list", True, '[{to, label, group}] or "to" strings', item=_LINK, min_items=1, max_items=16,
            shorthand="to", aliases=("relations", "related", "connections")))
_card("checklist", "an agenda or checklist",
      Field("items", "list", True, "strings or {text, done, time, owner, detail}", item=_CHECK, min_items=1,
            max_items=24, shorthand="text", aliases=("tasks", "agenda", "todo")))
_card("digest", "a table boiled down: top rows, row cards or a summary",
      Field("columns", "list", True, "header cells", item=Field("c", "any", max_len=60), min_items=2, max_items=8,
            aliases=("headers",)),
      Field("rows", "list", True, "rows: lists of cells or {column: value}", item=_ROW, min_items=1, max_items=200),
      T_("key", desc="numeric column to rank and total (default: the first numeric one)", n=60,
         aliases=("value_column", "by")),
      Field("top", "number", desc="rows shown (default 5)", minimum=1), *_NUMFMT)
_card("cover", "a cover / title card (1200x630)",
      T_("title", True, "main title", 160), T_("subtitle", n=300), T_("kicker", desc="eyebrow label", n=60),
      T_("author", n=80), T_("date", n=40), own_header=("title", "subtitle", "kicker"))


_t(Template("flowchart", "diagram", "boxes and arrows, auto-laid-out in layers", _obj(
    Field("nodes", "list", desc="optional; nodes are inferred from edges. strings or {id, label, shape, detail, group}",
          item=_NODE, max_items=60, shorthand="id"),
    Field("edges", "list", True, 'edges: {from, to, label, style} or "A -> B: label"', item=_EDGE, min_items=1,
          max_items=120, aliases=("links", "arrows", "connections")),
    Field("direction", "choice", desc="TB (top to bottom) or LR (left to right)", choices=("TB", "LR"), default="TB"),
), "src.gallery.visuals.diagrams:render_flowchart", aliases=("flow", "flow_chart", "dag", "workflow", "diagram")))

_t(Template("sequence", "diagram", "sequence diagram: participants exchanging messages", _obj(
    Field("participants", "list", desc="order of lifelines (inferred from messages if omitted)", item=T_("p", n=60),
          max_items=12, aliases=("actors",)),
    Field("messages", "list", True, 'messages: {from, to, text, style} or "A -> B: text" (--> reply, ->> async); '
          '{note, over} for notes', item=_MSG, min_items=1, max_items=60, aliases=("steps", "calls")),
    Field("numbered", "bool", desc="number the messages", default=False),
), "src.gallery.visuals.diagrams:render_sequence", aliases=("sequence_diagram", "seq")))

_TREE_DOC = "tree: {label, detail, children: [...]} (strings allowed for leaves)"
_t(Template("mindmap", "diagram", "mind map: a central topic with branches (3 levels)", _obj(
    Field("root", "tree", True, _TREE_DOC, max_items=80, aliases=("topic", "center", "central")),
    Field("branches", "list", desc="alternative to root.children", item=Field("b", "tree"), max_items=12,
          aliases=("children",)),
), "src.gallery.visuals.diagrams:render_mindmap", aliases=("mind_map", "brainstorm")))

_t(Template("tree", "diagram", "top-down hierarchy / org chart", _obj(
    Field("root", "tree", True, _TREE_DOC + "; detail = role", max_items=60, aliases=("top", "head", "ceo")),
), "src.gallery.visuals.diagrams:render_tree", aliases=("org_chart", "orgchart", "hierarchy", "tree_diagram")))

_t(Template("network", "diagram", "network graph (force-directed)", _obj(
    Field("nodes", "list", desc="optional; strings or {id, label, group}", item=_NODE, max_items=60, shorthand="id"),
    Field("edges", "list", True, 'edges: {from, to, label, weight} or "A - B"', item=_EDGE, min_items=1, max_items=200,
          aliases=("links", "connections")),
    Field("directed", "bool", default=False),
), "src.gallery.visuals.diagrams:render_network", aliases=("graph", "network_graph", "relationships")))

_t(Template("bar", "chart", "bar / column chart (grouped or stacked)", _obj(
    Field("categories", "list", True, "x categories", item=T_("c", n=80), min_items=1, max_items=40,
          aliases=("labels", "x")),
    Field("series", "list", desc="[{name, values}] (or use values for one series)", item=_SERIES, max_items=12,
          aliases=("datasets",)),
    Field("values", "numbers", desc="one series' values", max_items=40, aliases=("data",)),
    T_("series_name", n=60),
    Field("orientation", "choice", choices=("auto", "vertical", "horizontal"), default="auto"),
    Field("stacked", "bool", default=False), Field("value_labels", "bool"),
    T_("y_label", desc="value axis title", n=60, aliases=("axis_label", "unit")), *_NUMFMT, _DATA, _SCALE,
), "src.gallery.visuals.charts:render_bar", aliases=("bar_chart", "column", "column_chart", "histogram")))

_t(Template("line", "chart", "line chart over an ordered x axis", _obj(
    Field("x", "list", True, "x labels (dates, periods, numbers)", item=Field("x", "any", max_len=40), min_items=2,
          max_items=200, aliases=("labels", "categories", "dates")),
    Field("series", "list", desc="[{name, values}] (or use values)", item=_SERIES, max_items=12, aliases=("datasets",)),
    Field("values", "numbers", max_items=200, aliases=("data",)), T_("series_name", n=60),
    Field("area", "bool"), Field("zero", "bool", desc="start the y axis at zero"),
    T_("y_label", n=60, aliases=("axis_label", "unit")), *_NUMFMT, _DATA,
), "src.gallery.visuals.charts:render_line", aliases=("line_chart", "time_series", "area")))

_t(Template("pie", "chart", "pie / donut of parts of a whole", _obj(
    Field("slices", "list", True, "[{label, value}] or {label: value}", item=_SLICE, min_items=1, max_items=30,
          aliases=("data", "parts", "segments", "values")),
    Field("donut", "bool", default=True), T_("centre_label", n=40), T_("centre_value", n=24), *_NUMFMT, _DATA,
), "src.gallery.visuals.charts:render_pie", aliases=("donut", "pie_chart", "donut_chart", "share")))

_t(Template("scatter", "chart", "scatter plot of x/y points", _obj(
    Field("points", "list", True, "[{x, y, label, group}] or [x, y]", item=_POINT, min_items=1, max_items=1000,
          aliases=("data",)),
    T_("x_label", n=60), T_("y_label", n=60), Field("zero", "bool"), *_NUMFMT,
    T_("x_prefix", n=4), T_("x_suffix", n=6), _DATA, _SCALE,
), "src.gallery.visuals.charts:render_scatter", aliases=("scatter_plot", "xy", "bubble")))

_t(Template("table", "chart", "data table: header row + rows; numeric columns right-aligned", _obj(
    Field("columns", "list", desc="header cells", item=Field("c", "any", max_len=120), max_items=24,
          aliases=("headers", "header")),
    Field("rows", "list", True, 'rows: lists of cells, {column: value} objects or "a | b | c" lines',
          item=Field("row", "list", item=Field("v", "any", max_len=400), max_items=24), min_items=1,
          max_items=200, aliases=("data_rows", "body")),
    Field("first_column", "bool", desc="bold first column (row labels)", default=False),
    Field("zebra", "bool", desc="striped rows", default=False), _DATA,
), "src.gallery.visuals.table:render_table_template", width=1000, aliases=("data_table", "grid", "spreadsheet")))

from src.constants import VISUAL_CODE_FORMATS as _CODE_FORMATS  # noqa: E402
_t(Template("code", "card", "QR code, Data Matrix, Aztec, PDF417 or barcode (Code 128, Code 39, EAN-13, EAN-8, "
            "UPC-A, ITF): a link, Wi-Fi login, contact card (vCard), text or number", _obj(
    Field("format", "choice", desc="symbology: qr (default), datamatrix, aztec, pdf417 (2-D); code128, code39, ean13 "
          "(12 digits), ean8 (7), upca (11), itf (even digit count) (linear)", choices=_CODE_FORMATS, default="qr",
          aliases=("symbology", "barcode_type", "code_type")),
    Field("kind", "choice", desc="what the code holds (wifi / vcard: 2-D formats; default url for qr, else text)",
          choices=("url", "wifi", "vcard", "text"), aliases=("type_of", "qr_kind", "payload")),
    T_("data", desc="url / text / number to encode", n=1500, aliases=("url", "text", "link", "value", "content",
                                                                    "number")),
    T_("ssid", desc="wifi: network name", n=64, aliases=("network", "wifi_name")),
    T_("password", desc="wifi: password (not shown on the card)", n=128, aliases=("pass", "wifi_password")),
    Field("security", "choice", desc="wifi: WPA (also WPA2/3), WEP or nopass", choices=("WPA", "WEP", "nopass"),
          default="WPA"),
    Field("hidden", "bool", desc="wifi: hidden network", default=False),
    T_("entity_id", desc="vcard: fill from this person entity", n=80, aliases=("entity", "contact_id")),
    T_("name", desc="vcard: full name", n=120), T_("org", desc="vcard", n=120, aliases=("company",)),
    T_("job_title", desc="vcard", n=120, aliases=("role", "position")),
    Field("phones", "list", desc="vcard", item=T_("phone", n=40), max_items=4, aliases=("phone", "tel")),
    Field("emails", "list", desc="vcard", item=T_("email", n=120), max_items=4, aliases=("email",)),
    T_("address", desc="vcard", n=300), T_("website", desc="vcard", n=300, aliases=("homepage",)),
    T_("label", desc="caption under the code (default: the link, network or name; linear codes show their digits)",
       n=200, aliases=("caption",)),
    Field("hrt", "bool", desc="linear codes: human-readable text under the bars", default=True,
          aliases=("human_readable", "show_text", "digits")),
    Field("ec", "choice", desc="qr error correction L|M|Q|H", choices=("L", "M", "Q", "H"), default="M"),
), "src.gallery.visuals.codes:render_code", width=800,
    aliases=("qr", "qr_code", "qrcode", "barcode", "wifi_qr", "vcard", "codes")))

_CANVAS = _obj(
    Field("canvas", "choice", desc="fit (shrink to the drawing) | template (template width) | fixed (width + "
          "canvas_height); default: the Diagram canvas setting", choices=("fit", "template", "fixed")),
    Field("canvas_height", "number", desc="px, with canvas=fixed (content centred; raised if too small)",
          minimum=200),
)
for _name in ("flowchart", "sequence", "mindmap", "tree", "network"):
    TEMPLATES[_name].fields.update(_CANVAS)

ALIASES: Dict[str, str] = {}
for _name, _tpl in TEMPLATES.items():
    ALIASES[_name] = _name
    for _a in _tpl.aliases:
        ALIASES.setdefault(_a, _name)


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s or "").strip().lower()).strip("_")


def resolve_template(name: Any) -> Template:
    key = _key(name)
    if key in ALIASES:
        return TEMPLATES[ALIASES[key]]
    names = ", ".join(TEMPLATES)
    raise VisualError(f"Unknown template {str(name)!r}. Pick one of: {names}. "
                      f"Call make_graphic with template=\"help\" for every template's fields.")


# ── describe ──────────────────────────────────────────────────────────────

def _field_doc(f: Field) -> str:
    if f.kind == "list" and isinstance(f.item, dict):
        inner = ", ".join(k + ("*" if v.required else "") for k, v in f.item.items())
        kind = f"list of {{{inner}}}"
    elif f.kind == "list":
        kind = "list of text" if getattr(f.item, "kind", "text") in ("text", "any") else "list"
    elif f.kind == "choice":
        kind = "|".join(f.choices)
    elif f.kind == "numbers":
        kind = "list of numbers"
    else:
        kind = f.kind
    lim = ""
    if f.max_items:
        lim = f" ({f.min_items or 0}-{f.max_items})" if f.kind in ("list", "numbers") else ""
    req = " required" if f.required else ""
    desc = f" - {f.desc}" if f.desc else ""
    return f"{f.name}{req}: {kind}{lim}{desc}"


def _variant_docs(t: "Template") -> List[str]:
    """Gallery variants as the layout fields they set, never sample data."""
    from src.gallery.visuals.catalog import VARIANTS
    out = []
    for v in VARIANTS.get(t.name) or []:
        if v["id"] == "default":
            continue
        sets = []
        for key, value in (v.get("fields") or {}).items():
            f = t.fields.get(key) or COMMON.get(key)
            if f is None:
                continue
            if value in ("", [], None):
                sets.append(f"{key}=(empty)")
            elif isinstance(value, bool) or f.kind in ("bool", "choice"):
                sets.append(f"{key}={str(value).lower() if isinstance(value, bool) else value}")
        label = f"{v['id']} ({v['label']})"
        out.append(f"{label}: {', '.join(sets)}" if sets else label)
    return out


def describe(name: Optional[str] = None) -> str:
    """Field reference for one template, or compact list of all."""
    if name and _key(name) in ("card", "cards"):
        from src.gallery.visuals.cards import describe_methods
        return describe_methods()
    if name:
        t = resolve_template(name)
        if t.group == "card" and t.name != "code":
            from src.gallery.visuals.cards import describe_method
            return describe_method(t)
        lines = [f"{t.name} ({t.group}): {t.summary}."]
        lines += ["  " + _field_doc(f) for f in t.fields.values()]
        common = [k for k in COMMON if k not in t.own_header]
        lines.append("  common: " + ", ".join(common))
        variants = _variant_docs(t)
        if variants:
            lines.append("  variants: " + "; ".join(variants))
        return "\n".join(lines)
    out = []
    for group in ("card", "diagram", "chart"):
        items = [f"{t.name} ({t.summary})" for t in TEMPLATES.values() if t.group == group]
        lead = ("cards (methods of presenting information; template=card picks one from the data; each has "
                "structural variants, about=<method>)" if group == "card" else f"{group}s")
        out.append(f"{lead}: " + "; ".join(items))
    out.append("Common fields: title, subtitle, kicker, note, theme (dark|light), width, "
               "font (theme|worksans|figtree|sans|opendyslexic|serif|mono; default the app theme font), "
               "style (" + "|".join(STYLES) + ").")
    return "\n".join(out)


# ── coercion ──────────────────────────────────────────────────────────────

_NUM_RE = re.compile(r"^[\s$€£¥+]*(-?[\d.,]+)\s*(%|k|m|b|bn)?\s*$", re.I)


def to_number(v: Any) -> float:
    if isinstance(v, bool):
        raise ValueError("boolean")
    if isinstance(v, (int, float)):
        x = float(v)
    else:
        s = str(v).strip().replace("−", "-")
        m = _NUM_RE.match(s)
        if not m:
            raise ValueError(s)
        num = m.group(1)
        if num.count(",") and num.count("."):
            num = num.replace(",", "")
        elif num.count(",") == 1 and len(num.split(",")[1]) != 3:
            num = num.replace(",", ".")
        else:
            num = num.replace(",", "")
        x = float(num)
        mult = {"k": 1e3, "m": 1e6, "b": 1e9, "bn": 1e9}.get((m.group(2) or "").lower(), 1)
        x *= mult
    if math.isnan(x) or math.isinf(x):
        raise ValueError("not finite")
    return x


def _clean_text(v: Any, limit: int) -> str:
    s = "" if v is None else str(v)
    s = "".join(ch if ch.isprintable() or ch in "\t\n" else " " for ch in s)
    s = " ".join(s.split())
    return s[:limit]


class _V:
    def __init__(self):
        self.errors: List[str] = []

    def err(self, path: str, msg: str):
        if len(self.errors) < 12:
            self.errors.append(f"{path}: {msg}")

    def obj(self, raw: Any, fields: Dict[str, Field], path: str, shorthand: str = "") -> Optional[Dict]:
        if isinstance(raw, str) and shorthand:
            raw = {shorthand: raw}
        if not isinstance(raw, dict):
            want = "{" + ", ".join(fields) + "}"
            self.err(path, f"expected an object {want}" + (f" or a string ({shorthand})" if shorthand else ""))
            return None
        lowered = {_key(k): v for k, v in raw.items()}
        out: Dict[str, Any] = {}
        for f in fields.values():
            val, found = None, False
            for k in (f.name,) + f.aliases:
                if _key(k) in lowered:
                    val, found = lowered[_key(k)], True
                    break
            if not found or val is None or val == "" or val == []:
                if f.required:
                    self.err(f"{path}.{f.name}" if path else f.name, "required" + (f" ({f.desc})" if f.desc else ""))
                elif f.default is not None:
                    out[f.name] = f.default
                continue
            res = self.value(val, f, f"{path}.{f.name}" if path else f.name)
            if res is not None:
                out[f.name] = res
        return out

    def value(self, val: Any, f: Field, path: str):
        k = f.kind
        if k == "text":
            if isinstance(val, (dict, list)):
                self.err(path, "expected text")
                return None
            return _clean_text(val, f.max_len)
        if k == "scale":
            from src.gallery.visuals.colourscale import clean
            errs: List[str] = []
            out = clean(val, path=path, errs=errs)
            for e in errs:
                where, _sep, msg = e.partition(": ")
                self.err(where, msg)
            return None if errs else out
        if k == "any":
            if isinstance(val, bool):
                return val
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                from src.gallery.visuals.base import compact_number
                return compact_number(val) if abs(val) >= 10000 else (str(int(val)) if float(val).is_integer() else str(val))
            if isinstance(val, (dict, list)):
                self.err(path, "expected text, a number or true/false")
                return None
            return _clean_text(val, f.max_len)
        if k == "number":
            try:
                x = to_number(val)
            except (ValueError, TypeError):
                self.err(path, f"expected a number, got {str(val)[:40]!r}")
                return None
            if f.minimum is not None and x < f.minimum:
                self.err(path, f"must be >= {f.minimum:g}")
                return None
            return x
        if k == "bool":
            if isinstance(val, bool):
                return val
            s = str(val).strip().lower()
            if s in ("true", "yes", "1", "on"):
                return True
            if s in ("false", "no", "0", "off"):
                return False
            if s == "auto":
                return None
            self.err(path, "expected true or false")
            return None
        if k == "choice":
            s = str(val).strip()
            for ch in f.choices:
                if s.lower() == ch.lower():
                    return ch
            syn = {"td": "TB", "top_down": "TB", "topdown": "TB", "vertical": "TB", "down": "TB",
                   "left_right": "LR", "horizontal": "LR", "right": "LR"}
            if "TB" in f.choices and _key(s) in syn:
                return syn[_key(s)]
            if "worksans" in f.choices:
                from src.gallery.visuals.text import FAMILY_ALIASES
                alias = {**FAMILY_ALIASES, "app": "theme", "default": "theme"}.get(_key(s))
                if alias in f.choices:
                    return alias
            self.err(path, f"expected one of {', '.join(f.choices)}, got {s[:30]!r}")
            return None
        if k == "numbers":
            if isinstance(val, str):
                val = [v for v in re.split(r"[;\s]+|,\s+", val) if v]
            if not isinstance(val, list):
                self.err(path, "expected a list of numbers")
                return None
            if f.max_items and len(val) > f.max_items:
                self.err(path, f"at most {f.max_items} numbers (got {len(val)})")
                return None
            if len(val) < f.min_items:
                self.err(path, f"at least {f.min_items} numbers")
                return None
            out = []
            for i, v in enumerate(val):
                if v is None or (isinstance(v, str) and v.strip().lower() in ("", "null", "none", "-", "n/a")):
                    out.append(None)
                    continue
                try:
                    out.append(to_number(v))
                except (ValueError, TypeError):
                    self.err(f"{path}[{i}]", f"expected a number, got {str(v)[:30]!r}")
                    return None
            return out
        if k == "list":
            if isinstance(val, dict) and isinstance(f.item, dict) and set(f.item) >= {"label", "value"}:
                val = [{"label": a, "value": b} for a, b in val.items()]
            if isinstance(val, str) and not isinstance(f.item, dict):
                val = [v.strip() for v in re.split(r"\n|;", val) if v.strip()]
            if not isinstance(val, list):
                self.err(path, "expected a list")
                return None
            if f.max_items and len(val) > f.max_items:
                self.err(path, f"at most {f.max_items} items (got {len(val)}); split it into several visuals")
                return None
            if len(val) < f.min_items:
                self.err(path, f"at least {f.min_items} item{'s' if f.min_items > 1 else ''}")
                return None
            out = []
            for i, raw in enumerate(val):
                ip = f"{path}[{i}]"
                if isinstance(f.item, dict):
                    res = self.obj(raw, f.item, ip, f.shorthand)
                elif isinstance(f.item, Field):
                    res = self.value(raw, f.item, ip)
                else:
                    res = raw
                if res is not None:
                    out.append(res)
            return out
        if k == "data":
            if isinstance(val, list):
                return None
            if isinstance(val, str):
                import json
                try:
                    val = json.loads(val)
                except ValueError:
                    self.err(path, "expected a JSON object {source, x, y, ...}")
                    return None
            if not isinstance(val, dict):
                self.err(path, "expected an object {source, x, y, ...}")
                return None
            return val
        if k == "tree":
            counter = [0]
            res = self.tree(val, path, 0, counter, f.max_items or 80)
            return res
        self.err(path, "unsupported field")
        return None

    def tree(self, raw: Any, path: str, depth: int, counter: List[int], limit: int) -> Optional[Dict]:
        counter[0] += 1
        if counter[0] > limit:
            if counter[0] == limit + 1:
                self.err(path, f"too many nodes (max {limit}); trim or split the tree")
            return None
        if depth > 6:
            self.err(path, "tree deeper than 6 levels")
            return None
        if isinstance(raw, str):
            return {"label": _clean_text(raw, 120), "children": []}
        if isinstance(raw, dict) and not any(_key(k) in ("label", "name", "title", "text", "children") for k in raw) \
                and len(raw) == 1:
            ((k, v),) = raw.items()
            raw = {"label": k, "children": v if isinstance(v, list) else [v]}
        if not isinstance(raw, dict):
            self.err(path, "expected {label, children} or a string")
            return None
        low = {_key(k): v for k, v in raw.items()}
        label = next((low[k] for k in ("label", "name", "title", "text") if low.get(k) not in (None, "")), None)
        if label is None:
            self.err(path, "label required")
            return None
        detail = next((low[k] for k in ("detail", "role", "description", "subtitle") if low.get(k)), "")
        kids_raw = low.get("children") or low.get("items") or low.get("reports") or []
        if not isinstance(kids_raw, list):
            kids_raw = [kids_raw]
        kids = []
        for i, kr in enumerate(kids_raw):
            res = self.tree(kr, f"{path}.children[{i}]", depth + 1, counter, limit)
            if res is not None:
                kids.append(res)
        return {"label": _clean_text(label, 120), "detail": _clean_text(detail, 140), "children": kids}


# ── shorthands ────────────────────────────────────────────────────────────

_EDGE_RE = re.compile(r"^\s*(.+?)\s*(-->|->>|->|=>|<->)\s*(.+?)\s*(?::\s*(.*))?$")
_UNDIRECTED_RE = re.compile(r"^\s*(.+?)\s+(--|-)\s+(.+?)\s*(?::\s*(.*))?$")


def _split_arrow(s: str):
    return _EDGE_RE.match(s) or _UNDIRECTED_RE.match(s)


def _edge_from_string(s: str) -> Optional[Dict]:
    m = _split_arrow(s)
    if not m:
        return None
    a, arrow, b, label = m.groups()
    out = {"from": a, "to": b}
    if label:
        out["label"] = label
    if arrow in ("-->",):
        out["style"] = "dashed"
    return out


def _msg_from_string(s: str) -> Optional[Dict]:
    m = _EDGE_RE.match(s)
    if not m:
        return None
    a, arrow, b, label = m.groups()
    style = {"-->": "reply", "->>": "async"}.get(arrow, "sync")
    return {"from": a, "to": b, "text": label or "", "style": style}


def cell_text(v: Any) -> Any:
    """Table cell: exact numbers with separators (never 12.9K)."""
    if v is None:
        return ""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return v
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return ""
    if float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,.6f}".rstrip("0").rstrip(".") if abs(v) < 1e15 else str(v)


def _pre(tpl: Template, raw: Dict) -> Dict:
    """Template-specific shorthand expansion before validation."""
    raw = dict(raw)
    low = {_key(k): k for k in raw}

    def get(*names):
        for n in names:
            if _key(n) in low:
                return low[_key(n)]
        return None

    if tpl.name in ("flowchart", "network"):
        k = get("edges", "links", "arrows", "connections")
        if k and isinstance(raw[k], (list, str)):
            items = raw[k] if isinstance(raw[k], list) else [l for l in str(raw[k]).splitlines() if l.strip()]
            out = []
            for e in items:
                if isinstance(e, str):
                    out.append(_edge_from_string(e) or e)
                elif isinstance(e, (list, tuple)) and len(e) in (2, 3):
                    out.append({"from": e[0], "to": e[1], **({"label": e[2]} if len(e) == 3 else {})})
                else:
                    out.append(e)
            raw[k] = out
    if tpl.name == "sequence":
        k = get("messages", "steps", "calls")
        if k and isinstance(raw[k], (list, str)):
            items = raw[k] if isinstance(raw[k], list) else [l for l in str(raw[k]).splitlines() if l.strip()]
            raw[k] = [(_msg_from_string(m) or {"note": m}) if isinstance(m, str) else m for m in items]
    if tpl.name == "scatter":
        k = get("points", "data")
        if k and isinstance(raw[k], list):
            raw[k] = [{"x": p[0], "y": p[1], **({"label": p[2]} if len(p) > 2 else {})}
                      if isinstance(p, (list, tuple)) and len(p) >= 2 else p for p in raw[k]]
    if tpl.name in ("table", "digest"):
        k = get("rows", "data_rows", "body")
        ck = get("columns", "headers", "header")
        cols = raw.get(ck) if ck else None
        if isinstance(cols, str):
            cols = [c.strip() for c in re.split(r"\s*\|\s*|\t", cols.strip().strip("|")) if c.strip()]
            raw[ck] = cols
        if k and isinstance(raw[k], str):
            raw[k] = [l for l in raw[k].splitlines() if l.strip()]
        if k and isinstance(raw[k], list):
            rows = []
            for r in raw[k]:
                if isinstance(r, dict):
                    if not cols:
                        cols = list(r)
                        raw[ck or "columns"] = cols
                    r = [r.get(c, "") for c in cols]
                elif isinstance(r, str):
                    r = [c.strip() for c in (r.strip().strip("|").split("|") if "|" in r else
                                             r.split("\t") if "\t" in r else r.split(","))]
                rows.append([cell_text(v) for v in r] if isinstance(r, (list, tuple)) else r)
            raw[k] = rows
    if tpl.name == "code":
        from src.gallery.visuals.codes import format_name
        k = get("format", "symbology", "barcode_type", "code_type")
        if k and format_name(raw[k]):
            raw[k] = format_name(raw[k])
    if tpl.name == "compare":
        k = get("criteria", "rows")
        if k and isinstance(raw[k], dict):
            raw[k] = [{"label": a, "values": b if isinstance(b, list) else [b]} for a, b in raw[k].items()]
        elif k and isinstance(raw[k], list):
            raw[k] = [{"label": r[0], "values": list(r[1:])} if isinstance(r, (list, tuple)) and r else r
                      for r in raw[k]]
    if tpl.name == "change":
        for side in ("before", "after"):
            k = get(side)
            if k and not isinstance(raw[k], list):
                raw[k] = [raw[k] if isinstance(raw[k], dict) else str(raw[k])]
    if tpl.name == "matrix":
        k = get("items", "points")
        if k and isinstance(raw[k], list):
            raw[k] = [{"label": p[0], "x": p[1], "y": p[2]} if isinstance(p, (list, tuple)) and len(p) >= 3 else p
                      for p in raw[k]]
    return raw


def _emphasis_labels(out: Dict) -> List[Any]:
    """The labels a card's ``emphasis`` may name (its lists' item labels, in order)."""
    labels: List[Any] = []
    for key, sub in (("items", ("label", "text", "name")), ("steps", ("title",)), ("events", ("title", "date")),
                     ("quadrants", ("title",)), ("links", ("to",)), ("options", ()), ("parts", ())):
        raw = out.get(key)
        if isinstance(raw, dict):
            labels += list(raw)
        elif isinstance(raw, list):
            labels += [next((it.get(k) for k in sub if it.get(k) not in (None, "")), "") if isinstance(it, dict)
                       else it for it in raw]
    return labels


def _post(tpl: Template, out: Dict, v: _V) -> None:
    """Cross-field checks and normalisation after validation."""
    name = tpl.name
    if out.get("emphasis") not in (None, "") and tpl.group == "card":
        labels = _emphasis_labels(out)
        e = str(out["emphasis"]).strip()
        num = e.isdigit() and 1 <= int(e) <= len(labels)
        if labels and not num and e.lower() not in {str(x).strip().lower() for x in labels}:
            v.err("emphasis", f"{e!r} is not an item here; one of " + ", ".join(repr(str(x)) for x in labels[:12])
                  + f" or a number 1-{len(labels)}")
    if out.get("icon") and name in ("figure", "callout"):
        from src.gallery.visuals import icons
        key = str(out["icon"]).strip().lower().replace("_", "-").replace(" ", "-")
        if icons.has(key):
            out["icon"] = key
        else:
            close = [n for n in icons.names() if len(key) > 2 and (key in n or n in key
                                                                   or key.split("-")[0] == n.split("-")[0])][:6]
            v.err("icon", f"unknown icon {key!r}" + (f"; close: {', '.join(close)}" if close else
                                                     "; app icon names such as users, info, shield, star"))
    if name in ("flowchart", "network"):
        nodes = out.get("nodes") or []
        seen: Dict[str, Dict] = {}
        for n in nodes:
            n.setdefault("label", n["id"])
            if not n.get("label"):
                n["label"] = n["id"]
            if n["id"] in seen:
                v.err("nodes", f"duplicate id {n['id']!r}")
            seen[n["id"]] = n
        by_label = {n["label"].lower(): n["id"] for n in nodes}
        for e in out.get("edges") or []:
            for end in ("from", "to"):
                ref = e[end]
                if ref not in seen and ref.lower() in by_label:
                    e[end] = by_label[ref.lower()]
                elif ref not in seen:
                    seen[ref] = {"id": ref, "label": ref, "shape": "box"}
                    nodes.append(seen[ref])
        if len(nodes) > 60:
            v.err("nodes", f"at most 60 nodes (got {len(nodes)}); split the diagram")
        out["nodes"] = nodes
    if name == "sequence":
        msgs = out.get("messages") or []
        for i, m in enumerate(msgs):
            if m.get("note"):
                continue
            if not m.get("from") or not m.get("to"):
                v.err(f"messages[{i}]", "needs from and to (or note)")
        parts = list(out.get("participants") or [])
        for m in msgs:
            for key in ("from", "to"):
                if m.get(key) and m[key] not in parts:
                    parts.append(m[key])
        if len(parts) > 12:
            v.err("participants", f"at most 12 participants (got {len(parts)})")
        if not parts:
            v.err("participants", "no participants")
        out["participants"] = parts
    if name in ("bar", "line"):
        cats = out.get("categories") if name == "bar" else out.get("x")
        n = len(cats or [])
        series = out.get("series") or []
        if not series and out.get("values"):
            series = [{"name": out.get("series_name") or out.get("y_label") or "Value", "values": out["values"]}]
        if not series:
            v.err("series", "give series=[{name, values}] or values=[...]")
        for i, s in enumerate(series):
            if len(s["values"]) > n:
                v.err(f"series[{i}].values", f"{len(s['values'])} values for {n} {'categories' if name == 'bar' else 'x labels'}")
            if not any(x is not None for x in s["values"]):
                v.err(f"series[{i}].values", "no numbers")
        out["series"] = series
        if name == "line":
            out["x"] = [str(x) for x in cats or []]
    if name == "pie":
        if not any(s["value"] > 0 for s in out.get("slices") or []):
            v.err("slices", "at least one slice must be > 0")
    if name == "mindmap":
        root = out.get("root")
        if root is not None:
            root["children"] = list(root.get("children") or []) + list(out.pop("branches", None) or [])
            if not root["children"]:
                v.err("root.children", "a mind map needs at least one branch")
    if name == "compare":
        cols = len(out.get("options") or [])
        for i, r in enumerate(out.get("criteria") or []):
            if len(r["values"]) > cols:
                v.err(f"criteria[{i}].values", f"{len(r['values'])} values for {cols} options")
    if tpl.group == "card" and name != "code":
        from src.gallery.visuals.cards import check_fields
        for path, msg in check_fields(name, out):
            v.err(path, msg)
    if name == "code":
        from src.gallery.visuals.codes import payload, symbol
        try:
            symbol(payload(out), out.get("format") or "qr", ec=out.get("ec"), hrt=False)
        except VisualError as exc:
            v.err("data" if out.get("kind") not in ("wifi", "vcard") else "kind", str(exc))
    if name == "table" and not out.get("rows"):
        v.err("rows", "no rows")


def validate(template: Any, fields: Any) -> Tuple[Template, Dict]:
    """(template, clean fields incl. common ones) or VisualError."""
    tpl = resolve_template(template)
    if not isinstance(fields, dict):
        raise VisualError(f"fields must be an object.\n{describe(tpl.name)}")
    raw = _pre(tpl, fields)
    v = _V()
    common = {k: f for k, f in COMMON.items() if k not in tpl.own_header}
    out = v.obj(raw, {**common, **tpl.fields}, "") or {}
    if not v.errors:
        _post(tpl, out, v)
    if v.errors:
        from src.gallery.visuals.library_refs import reference
        raise VisualError(f"Invalid fields for template {tpl.name!r}:\n- " + "\n- ".join(v.errors)
                          + reference(tpl.name, describe(tpl.name)))
    known = {_key(n) for f in list(common.values()) + list(tpl.fields.values()) for n in (f.name,) + f.aliases}
    ignored = [k + _did_you_mean(_key(k), known) for k in fields
               if _key(k) not in known and _key(k) not in ("template", "type", "kind")]
    out["_ignored"] = ignored
    return tpl, out
