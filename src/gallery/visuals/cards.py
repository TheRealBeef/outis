"""Card methods: ways of presenting information, each with structural variants.

A method takes one data shape (fields in ``schema.py``); a variant changes structure only (layout, hierarchy,
emphasis, density, orientation, grouping, chart / icon, reading order). Colours, fonts, plates, motion and effects
come from style / look like every visual. Levels: L1 method (or ``card``) + data; L2 ``variant`` + params (density,
emphasis, order, columns, flip); L3 seed a storyboard from the card (``animate``) and lay it out there; L4 saved
cards (library kind ``card``: a method + variant + params, optional field map for a new data shape).

``template="card"`` picks the method from the data's keys and the variant from its shape (rules below, never
from the wording). ``variant: "all"`` renders a contact sheet of every variant that fits the data; ``batch``
makes one card per row / group (``tools/impl/visuals.py``). Renderers: ``card_methods.py``.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.constants import VISUAL_CARD_METHODS, VISUAL_CARD_PICKS
from src.gallery.visuals.schema import TEMPLATES, VisualError, to_number


@dataclass(frozen=True)
class Method:
    name: str
    label: str
    variants: Dict[str, Tuple[str, str]]
    rule: str
    params: Tuple[str, ...]
    example: Dict[str, Any]
    list_field: str = ""


def _m(name, label, variants, rule, params, example, list_field=""):
    assert tuple(variants) == VISUAL_CARD_METHODS[name], name
    return Method(name, label, variants, rule, params, example, list_field)


_BASE = ("variant", "density")
METHODS: Dict[str, Method] = {m.name: m for m in (
    _m("figure", "Key figure", {
        "stacked": ("Stacked", "label, big figure, change and context in one column; sparkline under"),
        "split": ("Split", "figure left, context column right (flip swaps)"),
        "banner": ("Banner", "figure centred and large, label under; sparse"),
        "chart": ("Chart", "the trend fills the card, figure on top of it (needs trend)"),
        "meter": ("Meter", "figure with a bar to its target (needs a numeric value and target)")},
       "numeric value + target -> meter; trend of 8+ -> chart; long caption -> split; else stacked",
       _BASE + ("flip",),
       {"title": "Monthly active users", "label": "Active users", "value": "128,430", "delta": "+12%",
        "delta_label": "vs August", "caption": "Signed-in users over the last 30 days.",
        "trend": [82, 90, 88, 97, 104, 111, 118, 128], "target": "150,000", "icon": "users"}),
    _m("figures", "Figure set", {
        "tiles": ("Tiles", "one tile per figure in a grid (columns sets it)"),
        "strip": ("Strip", "one panel, figures in columns split by rules; dense"),
        "list": ("List", "one row per figure: label left, figure right"),
        "lead": ("Lead", "one figure large, the rest small beneath it (lead = emphasis, else the largest value "
                          "when all share a unit, else the first)")},
       "7+ figures -> list; else tiles", _BASE + ("emphasis", "order", "per_row"),
       {"title": "Q3 at a glance", "items": [
           {"label": "Revenue", "value": "$4.2M", "delta": "+8%", "delta_label": "QoQ"},
           {"label": "Churn", "value": "2.1%", "delta": "-0.4%", "good": "down"},
           {"label": "NPS", "value": "47", "delta": "+5"},
           {"label": "Orders", "value": "18.4K", "delta": "+3%"}]}, "items"),
    _m("compare", "Comparison", {
        "table": ("Table", "options as columns, criteria as rows"),
        "transposed": ("Transposed", "options as rows, criteria as columns"),
        "cards": ("Cards", "one card per option, its criteria listed inside"),
        "versus": ("Versus", "two options face to face, criteria down the middle (needs 2 options)")},
       "2 options -> versus; 5+ options on 4 or fewer criteria -> transposed; else table",
       _BASE + ("emphasis", "per_row"),
       {"title": "Pick a database", "options": ["SQLite", "Postgres", "MySQL"], "criteria": [
           {"label": "Setup", "values": ["None", "Server", "Server"]},
           {"label": "Concurrent writes", "values": [False, True, True]},
           {"label": "JSON support", "values": ["partial", True, "partial"]},
           {"label": "Best for", "values": ["Local apps", "Most apps", "Web hosting"]}], "emphasis": "Postgres"}),
    _m("ranking", "Ranking", {
        "bars": ("Bars", "rank, label and a bar sized by value (needs numeric values)"),
        "list": ("List", "big rank numerals with label and detail"),
        "podium": ("Podium", "top three raised side by side, the rest listed under (needs 3+)")},
       "numeric values -> bars; else list", _BASE + ("emphasis", "order"),
       {"title": "Most used tools", "items": [
           {"label": "Search", "value": 412, "detail": "web and wiki"}, {"label": "Shell", "value": 305},
           {"label": "Notes", "value": 221}, {"label": "Email", "value": 140}, {"label": "Calendar", "value": 96}],
        "suffix": " runs"}, "items"),
    _m("steps", "Steps", {
        "row": ("Row", "numbered cards side by side with arrows"),
        "column": ("Column", "numbered column top to bottom"),
        "chevrons": ("Chevrons", "one arrow band of step names, details under"),
        "loop": ("Loop", "steps round a circle, the last leads back to the first")},
       "5 or fewer -> row; else column", _BASE + ("emphasis",),
       {"title": "How a release ships", "steps": [
           {"title": "Plan", "detail": "Pick the issues."}, {"title": "Build", "detail": "Code and review."},
           {"title": "Test", "detail": "Full suite green."}, {"title": "Ship", "detail": "Tag and deploy."}]},
       "steps"),
    _m("timeline", "Timeline", {
        "axis": ("Axis", "horizontal axis, dates above, events below"),
        "vertical": ("Vertical", "vertical line, dates left, events right"),
        "alternate": ("Alternate", "horizontal axis, events alternate above and below")},
       "5 or fewer -> axis; 6-8 -> alternate; else vertical", _BASE + ("emphasis",),
       {"title": "Project roadmap", "events": [
           {"date": "Jan", "title": "Kickoff", "detail": "Scope and team."},
           {"date": "Mar", "title": "Beta", "detail": "First users."},
           {"date": "Jun", "title": "Launch"}, {"date": "Sep", "title": "Version 2"}]}, "events"),
    _m("breakdown", "Breakdown", {
        "bar": ("Bar", "one bar split by share, legend under"),
        "donut": ("Donut", "ring with the total inside, legend beside"),
        "waffle": ("Waffle", "100 squares coloured by share"),
        "list": ("List", "one row per part: label, share and a thin bar")},
       "5 or fewer parts -> bar; else list", _BASE + ("emphasis", "order"),
       {"title": "Where the time goes", "parts": {"Chat": 40, "Research": 25, "Documents": 20, "Other": 15},
        "suffix": "%"}, "parts"),
    _m("trend", "Trend", {
        "headline": ("Headline", "figure and change first, the chart under"),
        "chart": ("Chart", "chart fills the card, notes as callouts, figure small in the corner"),
        "side": ("Side", "chart left, figure and notes in a column right (flip swaps)")},
       "notes -> chart; else headline", _BASE + ("flip",),
       {"title": "Weekly visitors", "label": "Visitors", "values": [120, 132, 150, 148, 171, 190, 184, 210],
        "x": ["W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8"], "delta": "+14%", "delta_label": "vs W7",
        "notes": [{"at": "W5", "text": "Newsletter"}]}),
    _m("change", "Before and after", {
        "columns": ("Columns", "before and after side by side with an arrow"),
        "stacked": ("Stacked", "before above, after below"),
        "delta": ("Delta", "the change as the hero, before -> after on one line")},
       "both sides only a value -> delta; else columns", _BASE + ("flip",),
       {"title": "Caching", "before": {"label": "Before", "value": "12 s", "items": ["3 servers", "No cache"]},
        "after": {"label": "After", "value": "2 s", "items": ["1 server", "Edge cache"]}, "change": "6x faster"}),
    _m("tradeoff", "Trade-off", {
        "columns": ("Columns", "pros and cons side by side, verdict below"),
        "ledger": ("Ledger", "one table: a pro and a con per row"),
        "verdict": ("Verdict", "the verdict as the headline, pros and cons small under (needs verdict)"),
        "stacked": ("Stacked", "pros then cons in one column")},
       "6+ on both sides -> ledger; else columns", _BASE + ("flip",),
       {"title": "Move to the cloud?", "pros": ["No hardware to run", "Scales on demand"],
        "cons": ["Monthly cost", "Data leaves the house"], "verdict": "Keep it local for now."}),
    _m("definition", "Definition", {
        "entry": ("Entry", "dictionary entry: term, kind, meaning, examples"),
        "split": ("Split", "term in a column left, meaning right"),
        "glossary": ("Glossary", "many terms, one row each (needs terms)")},
       "terms -> glossary; else entry", _BASE,
       {"title": "", "term": "Idempotent", "kind": "adjective", "pronunciation": "eye-dem-POH-tent",
        "definition": "An operation that has the same effect whether it runs once or many times.",
        "examples": ["Setting a value is idempotent; adding to it is not."], "related": ["pure", "retry-safe"]}),
    _m("quote", "Quote", {
        "mark": ("Mark", "big quote mark, the words, attribution under"),
        "centred": ("Centred", "centred words between rules"),
        "bar": ("Bar", "accent bar left, compact"),
        "profile": ("Profile", "initials and attribution left, the words right")},
       "over 220 characters -> bar; else mark", _BASE + ("flip",),
       {"quote": "Simplicity is prerequisite for reliability.", "author": "Edsger W. Dijkstra",
        "role": "Computer scientist"}),
    _m("callout", "Callout", {
        "banner": ("Banner", "accent edge, label, the message"),
        "icon": ("Icon", "icon disc left, message right"),
        "headline": ("Headline", "the message large, label small under")},
       "icon -> icon; 70 characters or fewer and no detail -> headline; else banner", _BASE + ("flip",),
       {"label": "Key takeaway", "text": "Backups you have not restored are only hopes.",
        "detail": "Run a restore drill every month.", "icon": "shield"}),
    _m("profile", "Profile", {
        "card": ("Card", "avatar and name on top, facts in a grid below"),
        "side": ("Side", "avatar, name and the main fact in a column left, facts table right"),
        "badge": ("Badge", "one row: avatar, name, role and tags; facts as chips under it")},
       "no facts or about -> badge; 5+ facts -> side; else card", _BASE + ("per_row", "flip"),
       {"name": "Ada Lovelace", "role": "Analyst, Analytical Engine", "about": "Wrote the first published program.",
        "facts": {"Born": "1815", "Field": "Mathematics", "Known for": "Note G"}, "tags": ["maths", "computing"]}),
    _m("matrix", "2x2 matrix", {
        "quadrants": ("Quadrants", "four boxes with titles and items"),
        "plot": ("Plot", "two axes with the items placed on them (needs items)")},
       "items with x and y -> plot; else quadrants", _BASE + ("emphasis",),
       {"title": "Priorities", "x_label": "Effort", "y_label": "Impact", "x_low": "Low", "x_high": "High",
        "y_low": "Low", "y_high": "High", "quadrants": [
            {"title": "Quick wins", "items": ["Dark mode", "Export"]}, {"title": "Big bets", "items": ["New editor"]},
            {"title": "Fill-ins", "items": ["Icons"]}, {"title": "Money pits", "items": ["Rewrite"]}],
        "emphasis": "Quick wins"}),
    _m("outline", "Outline", {
        "indent": ("Indent", "indented outline with guide lines"),
        "columns": ("Columns", "top branches as columns, their children listed under")},
       "2 levels and 5 or fewer branches -> columns; else indent", _BASE,
       {"title": "Site map", "root": {"label": "Outis", "children": [
           {"label": "Chat", "children": ["Agents", "Personas"]}, {"label": "Library", "children": ["Wiki", "Gallery"]},
           {"label": "Studio", "children": ["Create", "Animation library"]}]}}),
    _m("relations", "Relations", {
        "hub": ("Hub", "the subject in the middle, related things round it"),
        "list": ("List", "subject left, one row per relation")},
       "8 or fewer links -> hub; else list", _BASE + ("emphasis",),
       {"title": "Who touches billing", "centre": "Billing", "links": [
           {"to": "Finance", "label": "owns"}, {"to": "Support", "label": "refunds"},
           {"to": "Sales", "label": "quotes"}, {"to": "Platform", "label": "runs"}]}, "links"),
    _m("checklist", "Checklist", {
        "checks": ("Checks", "one box per item, done ones ticked"),
        "agenda": ("Agenda", "time column, item, owner"),
        "columns": ("Columns", "checks in two columns")},
       "any time -> agenda; 9+ items -> columns; else checks", _BASE + ("per_row",),
       {"title": "Launch checklist", "items": [{"text": "Backups verified", "done": True},
                                              {"text": "Release notes", "done": True, "owner": "Ana"},
                                              {"text": "Status page updated"}, {"text": "Announce", "owner": "Ben"}]},
       "items"),
    _m("digest", "Table digest", {
        "top": ("Top rows", "compact table of the top rows by the key column, total under"),
        "cards": ("Row cards", "one small card per row: first cell as title, the rest as label: value"),
        "summary": ("Summary", "row count, total and range of the key column as figures, top three under")},
       "4 or fewer rows -> cards; else top", _BASE + ("order", "per_row"),
       {"title": "Top regions", "columns": ["Region", "Orders", "Revenue"], "rows": [
           ["North", 1204, "$48,200"], ["South", 986, "$39,100"], ["West", 1532, "$61,900"],
           ["East", 811, "$30,400"], ["Central", 640, "$22,800"]], "key": "Orders"}, "rows"),
    _m("cover", "Cover", {
        "left": ("Left", "title left, footer rule"),
        "centred": ("Centred", "everything centred"),
        "split": ("Split", "title left, subtitle in a column right")},
       "left", _BASE,
       {"title": "The state of home labs", "subtitle": "What 2,000 self-hosters run, and why", "kicker": "Report",
        "author": "Outis", "date": "October 2026"}),
)}


def is_method(name: Any) -> bool:
    return _key(name) in METHODS


def _key(s: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s or "").strip().lower()).strip("_")


# ── picking the method (data keys) ────────────────────────────────────────

def _has(fields: Dict[str, Any], *names: str) -> Optional[str]:
    low = {_key(k): k for k in fields}
    for n in names:
        if n in low and fields[low[n]] not in (None, "", [], {}):
            return low[n]
    return None


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v in (None, ""):
        return None
    try:
        return to_number(v)
    except (ValueError, TypeError):
        return None


def select_method(fields: Dict[str, Any]) -> str:
    """Method for ``fields`` from which keys hold data (and their item shapes); VisualError when none fits."""
    f = fields if isinstance(fields, dict) else {}
    if _has(f, "quote"):
        return "quote"
    if _has(f, "pros", "cons", "advantages", "disadvantages"):
        return "tradeoff"
    if _has(f, "before") and _has(f, "after"):
        return "change"
    if _has(f, "events", "milestones"):
        return "timeline"
    if _has(f, "steps", "stages", "phases"):
        return "steps"
    if _has(f, "parts", "slices", "shares", "segments"):
        return "breakdown"
    if _has(f, "quadrants"):
        return "matrix"
    if _has(f, "root"):
        return "outline"
    if _has(f, "centre", "center", "hub") and _has(f, "links", "relations", "related", "connections"):
        return "relations"
    if _has(f, "options") and _has(f, "criteria"):
        return "compare"
    if _has(f, "columns", "headers") and _has(f, "rows"):
        rows = f[_has(f, "rows")]
        if isinstance(rows, list) and rows and all(isinstance(r, dict) and "values" in r for r in rows):
            return "compare"
        return "digest"
    if _has(f, "terms", "glossary") or (_has(f, "term") and _has(f, "definition")):
        return "definition"
    if _has(f, "name") and _has(f, "facts", "role", "about", "bio", "tags"):
        return "profile"
    k = _has(f, "items", "tasks", "agenda", "figures", "kpis", "metrics")
    if k:
        return _items_method(f[k], f)
    k = _has(f, "values", "series")
    if k and isinstance(f[k], list) and len(f[k]) >= 3 and not _has(f, "value"):
        return "trend"
    if _has(f, "value") and _has(f, "label", "metric"):
        return "figure"
    if _has(f, "text", "message", "takeaway"):
        return "callout"
    if _has(f, "title"):
        return "cover"
    raise VisualError("card: no method fits these fields. Name one with method=..., or give data a method "
                      "takes: " + "; ".join(f"{m.name} ({TEMPLATES[m.name].summary})" for m in METHODS.values())
                      + ". about=card lists the fields.")


def pick_batch_method(rows: List[Dict[str, Any]]) -> str:
    """template=card + batch: the method from the first row's keys (like a single call); a row of a name and plain
    columns (name, price, rating) is a profile (the columns become facts)."""
    row = rows[0] if rows else {}
    try:
        got = select_method(row)
    except VisualError:
        got = None
    if got in (None, "cover", "callout") and _has(row, "name") and len(row) > 1:
        return "profile"
    if got is None:
        raise VisualError("batch: no card method fits the first row (keys: " + ", ".join(map(str, row))
                          + "); name one with template=<method> (about=card)")
    return got


def _items_method(items: Any, f: Dict[str, Any]) -> str:
    if not isinstance(items, list) or not items:
        return "checklist"
    dicts = [i for i in items if isinstance(i, dict)]
    if len(dicts) == len(items) and all({"x", "y"} <= {_key(k) for k in i} for i in dicts):
        return "matrix"
    if len(dicts) < len(items) or any({_key(k) for k in i} & {"done", "time", "owner", "at", "when", "task"}
                                      for i in dicts):
        return "checklist"
    keys = [{_key(k) for k in i} for i in dicts]
    if all("value" in k for k in keys):
        if any(k & {"delta", "trend", "caption", "delta_label"} for k in keys):
            return "figures"
        numeric = all(_num(i.get(next(x for x in i if _key(x) == "value"))) is not None for i in dicts)
        if numeric and (len(items) >= 5 or _has(f, "order")):
            return "ranking"
        return "figures" if len(items) <= 12 else "ranking"
    return "ranking" if all(k & {"label", "name", "title"} for k in keys) else "checklist"


def route(kind: Any, fields: Dict[str, Any]) -> Tuple[Any, Dict[str, Any]]:
    """``card`` (+ optional ``method``) -> (method, fields without ``method``); method kinds lose a ``method``
    key; other kinds pass through."""
    if not isinstance(fields, dict):
        return kind, fields
    k = _key(kind)
    if k in ("card", "cards"):
        fields = dict(fields)
        named = fields.pop("method", None)
        if named not in (None, ""):
            if not is_method(named):
                raise VisualError(f"method {str(named)!r} is not a card method; pick one of: "
                                  + ", ".join(METHODS) + " (or leave it out to pick from the data).")
            return _key(named), fields
        return select_method(fields), fields
    if k in METHODS and "method" in fields:
        fields = {a: b for a, b in fields.items() if a != "method"}
    return kind, fields


# ── cross-checks + picking the variant (validated data) ───────────────────

def check_fields(name: str, d: Dict[str, Any]) -> List[Tuple[str, str]]:
    """(path, message) problems after field validation; normalises a few shapes in place."""
    errs: List[Tuple[str, str]] = []
    if name == "change":
        for side in ("before", "after"):
            val = d.get(side)
            if isinstance(val, list):
                d[side] = val[0] if val else {}
            if not any(d[side].get(k) for k in ("value", "items", "label")):
                errs.append((side, "give a value, items or a label"))
    if name == "definition" and not d.get("terms") and not (d.get("term") and d.get("definition")):
        errs.append(("term", "give term + definition, or terms=[{term, definition}]"))
    if name == "matrix" and not d.get("quadrants") and not d.get("items"):
        errs.append(("quadrants", "give 4 quadrants [{title, items}] or items [{label, x, y}]"))
    if name == "trend" and len(d.get("x") or []) > len(d.get("values") or []):
        errs.append(("x", f"{len(d['x'])} labels for {len(d['values'])} values"))
    if name == "digest":
        cols = [str(c) for c in d.get("columns") or []]
        d["columns"] = cols
        if d.get("key") and d["key"] not in cols:
            low = {c.lower(): c for c in cols}
            if str(d["key"]).lower() in low:
                d["key"] = low[str(d["key"]).lower()]
            else:
                errs.append(("key", f"not a column; columns: {', '.join(cols)}"))
    v = d.get("variant")
    if v and v not in VISUAL_CARD_PICKS:
        why = fits(name, v, d)
        if why:
            errs.append(("variant", f"{v} {why}; pick another variant or leave variant out (auto)"))
    return errs


def fits(name: str, variant: str, d: Dict[str, Any]) -> str:
    """"" when ``variant`` can show ``d``, else what it needs."""
    if name == "figure" and variant == "chart" and len(d.get("trend") or []) < 2:
        return "needs trend (2+ numbers)"
    if name == "figure" and variant == "meter" and (_num(d.get("value")) is None or not _num(d.get("target"))):
        return "needs a numeric value and target"
    if name == "compare" and variant == "versus" and len(d.get("options") or []) != 2:
        return "needs exactly 2 options"
    if name == "ranking" and variant == "bars" and any(_num(i.get("value")) is None for i in d.get("items") or []):
        return "needs a number as every item's value"
    if name == "ranking" and variant == "podium" and len(d.get("items") or []) < 3:
        return "needs 3 or more items"
    if name == "tradeoff" and variant == "verdict" and not d.get("verdict"):
        return "needs a verdict"
    if name == "definition" and variant == "glossary" and not d.get("terms"):
        return "needs terms=[{term, definition}]"
    if name == "definition" and variant in ("entry", "split") and not (d.get("term") and d.get("definition")):
        return "needs term + definition"
    if name == "matrix" and variant == "plot" and not d.get("items"):
        return "needs items [{label, x, y}]"
    if name == "matrix" and variant == "quadrants" and not d.get("quadrants"):
        return "needs quadrants [{title, items}]"
    return ""


def pick_variant(name: str, d: Dict[str, Any]) -> str:
    """The variant ``auto`` gives for validated ``d`` (rules in METHODS[name].rule)."""
    n_items = len(d.get("items") or [])
    if name == "figure":
        if not fits(name, "meter", d):
            return "meter"
        if len(d.get("trend") or []) >= 8:
            return "chart"
        return "split" if len(d.get("caption") or "") > 90 else "stacked"
    if name == "figures":
        return "list" if n_items >= 7 else "tiles"
    if name == "compare":
        n_opt, n_crit = len(d.get("options") or []), len(d.get("criteria") or [])
        if n_opt == 2:
            return "versus"
        return "transposed" if n_opt >= 5 and n_crit <= 4 else "table"
    if name == "ranking":
        return "bars" if not fits(name, "bars", d) else "list"
    if name == "steps":
        return "row" if len(d.get("steps") or []) <= 5 else "column"
    if name == "timeline":
        n = len(d.get("events") or [])
        return "axis" if n <= 5 else "alternate" if n <= 8 else "vertical"
    if name == "breakdown":
        return "bar" if len(d.get("parts") or []) <= 5 else "list"
    if name == "trend":
        return "chart" if d.get("notes") else "headline"
    if name == "change":
        sides = (d.get("before") or {}, d.get("after") or {})
        return "delta" if all(s.get("value") and not s.get("items") for s in sides) else "columns"
    if name == "tradeoff":
        return "ledger" if min(len(d.get("pros") or []), len(d.get("cons") or [])) >= 6 else "columns"
    if name == "definition":
        return "glossary" if d.get("terms") else "entry"
    if name == "quote":
        return "bar" if len(d.get("quote") or "") > 220 else "mark"
    if name == "callout":
        if d.get("icon"):
            return "icon"
        return "headline" if len(d.get("text") or "") <= 70 and not d.get("detail") else "banner"
    if name == "profile":
        if not d.get("facts") and not d.get("about"):
            return "badge"
        return "side" if len(d.get("facts") or []) >= 5 else "card"
    if name == "matrix":
        return "plot" if d.get("items") else "quadrants"
    if name == "outline":
        root = d.get("root") or {}
        kids = root.get("children") or []
        deep = any(g.get("children") for k in kids for g in k.get("children") or [])
        return "columns" if kids and len(kids) <= 5 and not deep else "indent"
    if name == "relations":
        return "hub" if len(d.get("links") or []) <= 8 else "list"
    if name == "checklist":
        items = d.get("items") or []
        if any(i.get("time") for i in items):
            return "agenda"
        return "columns" if len(items) >= 9 else "checks"
    if name == "digest":
        return "cards" if len(d.get("rows") or []) <= 4 else "top"
    return VISUAL_CARD_METHODS[name][0]


def variant_of(name: str, d: Dict[str, Any]) -> str:
    v = d.get("variant")
    return v if v in VISUAL_CARD_METHODS.get(name, ()) else pick_variant(name, d)


def sheet_variants(name: str, d: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """(variants that fit ``d``, notes for the ones left out) for ``variant: all``."""
    ok, skipped = [], []
    for v in VISUAL_CARD_METHODS[name]:
        why = fits(name, v, d)
        (skipped.append(f"{v} {why}") if why else ok.append(v))
    return ok, skipped


# ── reference text ────────────────────────────────────────────────────────

def _field_line(f) -> str:
    from src.gallery.visuals.schema import _field_doc
    return "  " + _field_doc(f)


def describe_method(t) -> str:
    m = METHODS[t.name]
    data = [f for k, f in t.fields.items() if k not in ("variant", "density", "emphasis", "order", "per_row",
                                                         "flip")]
    lines = [f"{t.name} (card method): {t.summary}. L1: these fields (template={t.name}, or template=card "
             "and the method is picked from them)."]
    lines += [_field_line(f) for f in data]
    lines.append("  variants (structure only; variant=all = contact sheet of every variant that fits):")
    for vid, (label, what) in m.variants.items():
        lines.append(f"    {vid}: {what}")
    lines.append(f"  auto picks: {m.rule}")
    params = [p for p in m.params if p != "variant"]
    if params:
        lines.append("  L2 params: " + "; ".join(_field_line(t.fields[p]).strip() for p in params))
    lines.append("  common: title, subtitle, kicker, note, theme, width, font, style, look (colours, fonts, plates, "
                 "motion come from style / look, not the variant); batch=[{...}, ...] one card per entry "
                 "(group_by=<key> folds rows into "
                   f"{m.list_field or 'the list field'}); save a method + variant + params with action=save_card.")
    return "\n".join(lines)


def _field_shape(m: "Method") -> str:
    """The data fields a method takes, from its example: "options [..], criteria [{label, values}]" (params left
    out)."""
    bits = []
    for k, v in m.example.items():
        if k in m.params or k in _BASE:
            continue
        if isinstance(v, list) and v and isinstance(v[0], dict):
            keys = list(dict.fromkeys(kk for it in v if isinstance(it, dict) for kk in it))
            bits.append(f"{k} [{{{', '.join(keys)}}}]")
        elif isinstance(v, list):
            bits.append(f"{k} [..]")
        elif isinstance(v, dict) and any(str(kk)[:1].isupper() for kk in v):
            bits.append(f"{k} {{<label>: value}}")
        elif isinstance(v, dict):
            bits.append(f"{k} {{{', '.join(v)}}}")
        else:
            bits.append(k)
    return ", ".join(bits)


def describe_methods() -> str:
    out = ["Card methods (template=<method>, or template=card to pick from the data; variant=auto|all|<id>):"]
    for m in METHODS.values():
        out.append(f"- {m.name}: {TEMPLATES[m.name].summary}. Fields: {_field_shape(m)}. Variants: "
                   f"{', '.join(m.variants)}. Auto: {m.rule}.")
    out.append("L2 params: density compact|regular|airy, emphasis (item label or number), order given|desc|asc, "
               "per_row, flip. batch=[{fields}, ...] (or {source: workspace .csv/.xlsx}) = one card per row; "
               "group_by=<key> = one card per group. Any card: effects=[...] (frame effects, about=effects), "
               "animate=build|highlight (about=animate). L3: Adjust the card on the storyboard (still or animated: "
               "move / resize / drop parts, add blocks). L4: action=save_card card={name} image_id=<the adjusted "
               "card> (or card={name, method, variant, params, map, layout}) = a new variant: template=card "
               "method=<name>, or variant=<name> on its method; variant=all shows it too. "
               "New method of your own (own data shape + layouts of blocks): action=save_card card={name, data, "
               "layouts, example}; about=card_layout.")
    return "\n".join(out)


# ── saved cards (library kind "card") ─────────────────────────────────────

_PARAM_KEYS = ("density", "emphasis", "order", "per_row", "flip")


def clean_layout(raw: Any) -> Optional[Dict[str, Any]]:
    """A saved card's ``layout`` = an Adjust placement over the method's parts ({frame: [W, H], parts: {"#item-b1":
    [x, y, w, h, rotation]}, drop: [...], order: [...], added: [blocks]}); None when empty. Same shape as
    ``storyboard.placement.clean`` (kept here: gallery sits below storyboard)."""
    if raw in (None, "", {}):
        return None
    if not isinstance(raw, dict):
        raise VisualError("card: layout is an object {frame, parts, drop, order, added} (Adjust a card on the "
                          "storyboard, then save_card with its image_id)")
    out: Dict[str, Any] = {}
    fr = raw.get("frame")
    if isinstance(fr, (list, tuple)) and len(fr) == 2 and all(isinstance(v, (int, float)) and v > 0 for v in fr):
        out["frame"] = [float(fr[0]), float(fr[1])]
    parts = raw.get("parts") if isinstance(raw.get("parts"), dict) else {}
    bad = [k for k, v in parts.items() if not (isinstance(v, (list, tuple)) and len(v) == 5
                                               and all(isinstance(x, (int, float)) for x in v))]
    if bad:
        raise VisualError(f"card: layout.parts {', '.join(map(str, bad[:4]))}: [x, y, w, h, rotation] numbers")
    if parts:
        out["parts"] = {str(k)[:60]: [round(float(x), 1) for x in v] for k, v in parts.items()}
    for k in ("drop", "order"):
        if isinstance(raw.get(k), list) and raw[k]:
            out[k] = [str(x)[:60] for x in raw[k]][:400]
    if isinstance(raw.get("added"), list) and raw["added"]:
        out["added"] = [b for b in raw["added"] if isinstance(b, dict)][:60]
    if not any(k in out for k in ("parts", "drop", "order", "added")):
        return None
    if "frame" not in out:
        raise VisualError("card: layout.frame [width, height] is required (the card size the boxes are in)")
    return out


def validate_saved(data: Any) -> Dict[str, Any]:
    """Saved card: {name, method, variant, params, map: {their key: method key}, layout, description}. ``layout``
    (an Adjust placement over the variant's parts) makes it a new structural variant: parts moved / resized
    / dropped / reordered, blocks added; the variant is then fixed (not auto)."""
    from src.gallery.visuals import saved_looks as LK
    from src.gallery.visuals import card_build as CB
    if CB.is_spec(data):
        return CB.to_saved(CB.validate_method(data))
    if not isinstance(data, dict):
        raise VisualError('card: {name, method, variant, params, map, description}')
    name = LK.clean_name(data.get("name"))
    if not name:
        raise VisualError("card: name required (letters, digits, spaces)")
    if is_method(name):
        raise VisualError(f"card: {name!r} is a built-in method name; pick another name")
    method = _key(data.get("method"))
    if method not in METHODS:
        raise VisualError(f"card: method must be one of {', '.join(METHODS)}")
    t = TEMPLATES[method]
    variant = str(data.get("variant") or "auto").strip().lower()
    if variant not in VISUAL_CARD_PICKS + VISUAL_CARD_METHODS[method]:
        raise VisualError(f"card: variant for {method}: auto, " + ", ".join(VISUAL_CARD_METHODS[method]))
    params = data.get("params") or {}
    if not isinstance(params, dict) or any(k not in _PARAM_KEYS for k in params):
        raise VisualError("card: params is an object with " + ", ".join(_PARAM_KEYS))
    fmap = data.get("map") or {}
    if not isinstance(fmap, dict):
        raise VisualError("card: map is {your key: method field}")
    _check_map(method, fmap)
    unit = str(data.get("unit") or "").strip()[:6]
    layout = clean_layout(data.get("layout"))
    if layout and variant in VISUAL_CARD_PICKS:
        raise VisualError(f"card: a layout belongs to one variant; set variant to one of "
                          f"{', '.join(VISUAL_CARD_METHODS[method])} (the one the layout was made on)")
    from src.gallery.visuals.schema import validate
    try:
        validate(method, {**copy.deepcopy(METHODS[method].example), **params,
                          **({"variant": variant} if variant != "all" else {})})
    except VisualError as exc:
        if "variant" not in str(exc):  # a variant the example cannot show is fine; bad params are not
            raise VisualError("card: params: " + str(exc).split("\n\nExpected:")[0])
    return {"name": name, "method": method, "variant": variant, "params": dict(params),
            "map": {str(k): str(v) for k, v in fmap.items()}, **({"unit": unit} if unit else {}),
            **({"layout": layout} if layout else {}),
            "description": str(data.get("description") or "")[:400]}


# ── map targets ───────────────────────────────────────────────────────────

_COMMON_TARGETS = ("title", "subtitle", "kicker", "note")
COMMON_NAMES = ("variant",) + _PARAM_KEYS
_REQUEST_KEYS = {"look", "format", "quality", "unit", "method", "template", "type", "kind", "replace", "preview",
                 "animate", "variant", "batch", "group_by", "name_by", "saved"}


def _field_of(method: str, name: Any):
    """The method's top-level Field called ``name`` (or one of its aliases), else None."""
    k = _key(name)
    for f in TEMPLATES[method].fields.values():
        if k in {_key(n) for n in (f.name,) + f.aliases}:
            return f
    return None


def _pair_field(method: str, name: Any):
    """A [{label, value}] list field (profile ``facts``): dotted map targets ``facts.Price`` add one pair."""
    f = _field_of(method, name)
    item = getattr(f, "item", None)
    return f if f is not None and f.kind == "list" and isinstance(item, dict) and {"label", "value"} <= set(item) \
        else None


def _check_map(method: str, fmap: Dict[str, Any]) -> None:
    """Map targets must be the method's own fields (or title / subtitle / kicker / note, or ``<pairs>.<Label>``);
    the method's required fields must still be reachable (a column mapped to title cannot also be label)."""
    bad, targets = [], set()
    for src, v in fmap.items():
        base, dot, label = str(v).partition(".")
        if dot:
            f = _pair_field(method, base)
            if f is None or not label.strip():
                bad.append(str(v))
            else:
                targets.add(f.name)
            continue
        f = _field_of(method, v)
        if f is None and _key(v) not in _COMMON_TARGETS:
            bad.append(str(v))
        targets.add(f.name if f is not None else _key(v))
    if bad:
        pairs = [f.name for f in TEMPLATES[method].fields.values() if _pair_field(method, f.name)]
        raise VisualError(f"card: map targets not fields of {method}: {', '.join(bad)}. Fields: "
                          + ", ".join(f.name for f in TEMPLATES[method].fields.values() if f.name not in COMMON_NAMES)
                          + (f"; or {pairs[0]}.<Label> to add a {pairs[0]} row" if pairs else ""))
    common = [s for s, v in fmap.items() if _key(v) in _COMMON_TARGETS]
    missing = [f for f in TEMPLATES[method].fields.values() if f.required and f.name not in targets
               and f.name not in COMMON_NAMES]
    if common and missing:
        f = missing[0]
        raise VisualError(f"card: map {common[0]}->{fmap[common[0]]}: {fmap[common[0]]} is the card heading, and "
                          f"{method} needs {f.name} ({f.desc or 'required'}); map {common[0]} to {f.name} instead")


def apply_map(fmap: Dict[str, Any], row: Dict[str, Any]) -> Dict[str, Any]:
    """``row`` with keys renamed by ``fmap`` ({their key: field}); ``facts.Price`` targets add {label, value}
    pairs to that list field (a {label: value} dict stays a dict)."""
    m = {_key(k): str(v) for k, v in (fmap or {}).items()}
    out: Dict[str, Any] = {}
    for k, v in row.items():
        target = m.get(_key(k))
        if target is None:
            out[k] = v
            continue
        base, dot, label = target.partition(".")
        if not dot:
            out[target] = v
            continue
        cur = out.get(base, row.get(base))
        if isinstance(cur, dict):
            out[base] = {**cur, label: v}
        else:
            out[base] = (list(cur) if isinstance(cur, list) else []) + [{"label": label, "value": v}]
    return out


def apply_unit(method: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    """``unit`` on a figure: a numeric value gets it ("£" before, "kg" after); on figures  every numeric item value
    gets it."""
    from src.constants import VISUAL_CARD_UNIT_PREFIXES
    if method not in ("figure", "figures", "profile") or not isinstance(fields, dict) or "unit" not in fields:
        return fields
    out = dict(fields)
    unit = str(out.pop("unit") or "").strip()

    def with_unit(val):
        if unit and _num(val) is not None and not isinstance(val, bool):
            return f"{unit}{val}" if unit in VISUAL_CARD_UNIT_PREFIXES else f"{val} {unit}"
        return val
    if method == "figure":
        if "value" in out:
            out["value"] = with_unit(out["value"])
    elif method == "profile":
        for k in [k for k in out if _money(k)]:
            out[k] = with_unit(out[k])
        facts = out.get("facts")
        if isinstance(facts, list):
            out["facts"] = [{**f, "value": with_unit(f.get("value"))} if isinstance(f, dict) and _money(f.get("label"))
                            else f for f in facts]
        elif isinstance(facts, dict):
            out["facts"] = {lab: with_unit(v) if _money(lab) else v for lab, v in facts.items()}
    elif isinstance(out.get("items"), list):
        out["items"] = [{**it, "value": with_unit(it.get("value"))} if isinstance(it, dict) else it
                        for it in out["items"]]
    return out


def _money(label: Any) -> bool:
    from src.constants import VISUAL_CARD_MONEY_KEYS
    words = set(re.sub(r"[^a-z0-9]+", "_", str(label or "").lower()).strip("_").split("_"))
    return bool(words & set(VISUAL_CARD_MONEY_KEYS))


def unit_hint(method: str, rows: List[Dict[str, Any]], given: Dict[str, Any]) -> str:
    """A price-like column of bare numbers and no unit -> a note naming the field to set."""
    if given.get("unit") or given.get("prefix") or given.get("suffix"):
        return ""
    cols: List[str] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        pairs = list(r.items())
        facts = r.get("facts")
        if isinstance(facts, list):
            pairs += [(f.get("label"), f.get("value")) for f in facts if isinstance(f, dict)]
        elif isinstance(facts, dict):
            pairs += list(facts.items())
        for k, v in pairs:
            bare = (isinstance(v, (int, float)) and not isinstance(v, bool)) or (
                isinstance(v, str) and re.fullmatch(r"\s*-?[\d,]+(\.\d+)?\s*", v) is not None)
            if _money(k) and bare and str(k) not in cols:
                cols.append(str(k))
    if not cols:
        return ""
    field = "prefix" if method == "digest" else "unit"
    return (f"{', '.join(cols)} {'has' if len(cols) == 1 else 'have'} numbers with no currency: add {field}: \"£\" "
            f"(or $, €) to show it" + (" on the price / cost facts." if method == "profile" else "."))


def _person_height(k: Any, v: Any) -> bool:
    """A profile's ``height`` that is no frame size ("1.85 m", 180) is a fact, not the card's."""
    from src.constants import VISUAL_CARD_MIN_HEIGHT
    if _key(k) != "height":
        return False
    if isinstance(v, str) and not re.fullmatch(r"\s*\d+(\.\d+)?\s*(px)?\s*", v):
        return True
    try:
        return to_number(v) < VISUAL_CARD_MIN_HEIGHT
    except ValueError:
        return True


def fold_facts(method: str, fields: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Profile: columns that are no field of it (price, rating, ...) with plain values become facts (title-cased
    labels) instead of being dropped. (fields, folded keys)."""
    if method != "profile" or not isinstance(fields, dict):
        return fields, []
    from src.gallery.visuals.schema import COMMON
    common = {_key(n) for f in COMMON.values() for n in (f.name,) + f.aliases} | _REQUEST_KEYS | set(_PARAM_KEYS)
    extra = [k for k, v in fields.items() if not str(k).startswith("_") and (_field_of("profile", k) is None
             or _person_height(k, v)) and _key(k) not in common and isinstance(v, (str, int, float))
             and not isinstance(v, bool) and str(v).strip() != ""]
    if not extra:
        return fields, []
    out = {k: v for k, v in fields.items() if k not in extra}
    facts = out.get("facts")
    pairs = [{"label": str(k).replace("_", " ").strip().title(), "value": fields[k]} for k in extra]
    if isinstance(facts, dict):
        out["facts"] = {**facts, **{p["label"]: p["value"] for p in pairs}}
    else:
        out["facts"] = (list(facts) if isinstance(facts, list) else []) + pairs
    return out, extra


def apply_saved(saved: Dict[str, Any], fields: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """(method, fields): the call's keys renamed by the map, the saved variant + params under the call's own."""
    fmap = dict(saved.get("map") or {})
    out = apply_map(fmap, dict(fields or {}))
    if out.get("batch") not in (None, "", []) and fmap:
        out["_card_map"] = fmap
    if saved.get("unit") and "unit" not in out:
        out["unit"] = saved["unit"]
    for k, v in (saved.get("params") or {}).items():
        out.setdefault(k, v)
    if saved.get("variant") not in (None, "", "auto"):
        out.setdefault("variant", saved["variant"])
    if saved.get("layout") and out.get("placement") in (None, "", {}):
        out["placement"] = copy.deepcopy(saved["layout"])
    return saved["method"], out


def expand_saved(kind: Any, fields: Dict[str, Any], owner: Optional[str]) -> Tuple[Any, Dict[str, Any], str]:
    """A saved card named by ``template`` or ``method`` -> (method, fields, note); else unchanged."""
    if not isinstance(fields, dict):
        return kind, fields, ""
    k = _key(kind)
    name = None
    if k in ("card", "cards") and fields.get("method") not in (None, "") and not is_method(fields["method"]):
        name = fields["method"]
    elif k and k not in ("card", "cards") and not is_method(k) and k not in TEMPLATES:
        from src.gallery.visuals import free_kind
        from src.gallery.visuals.schema import ALIASES
        if free_kind(kind) or k in ALIASES:
            return kind, fields, ""
        name = kind
    if name is None:
        return _saved_variant(kind, fields, owner)
    from src.gallery import visual_library as VL
    hit = VL.get(owner, "card", name)
    if hit is None:
        if k in ("card", "cards"):
            raise VisualError(f"method {str(name)!r}: not a card method ({', '.join(METHODS)}) and "
                              + VL.unknown("card", name, owner))
        return kind, fields, ""
    rest = {a: b for a, b in fields.items() if a != "method"}
    from src.gallery.visuals import card_build as CB
    if CB.is_spec(hit):
        spec = CB.validate_method(hit, check_render=False)
        kind, out = CB.inline(spec, rest)
        return kind, out, (f"Built card method {hit['name']!r} (layouts {', '.join(spec['layouts'])}; variant="
                           f"<layout> or all).")
    method, out = apply_saved(hit, rest)
    return method, out, f"Saved card {hit['name']!r}: {method}, variant {hit.get('variant') or 'auto'}."


def _saved_variant(kind: Any, fields: Dict[str, Any], owner: Optional[str]) -> Tuple[Any, Dict[str, Any], str]:
    """``variant: "<saved card>"`` on its method (or on ``card``) = that saved card."""
    v = fields.get("variant")
    k = _key(kind)
    builtin = set(VISUAL_CARD_PICKS) | {x for vs in VISUAL_CARD_METHODS.values() for x in vs}
    if not isinstance(v, str) or not v.strip() or _key(v) in builtin or not (k in METHODS or k in ("card", "cards")):
        return kind, fields, ""
    from src.gallery import visual_library as VL
    hit = VL.get(owner, "card", v)
    if hit is None:
        return kind, fields, ""
    named = fields.get("method")
    if (k in METHODS and hit["method"] != k) or (named not in (None, "") and _key(named) != hit["method"]):
        raise VisualError(f"variant {v!r}: the saved card is a {hit['method']} layout, not {named or k}; use "
                          f"template={hit['method']} (or template=card method={hit['name']!r})")
    rest = {a: b for a, b in fields.items() if a not in ("variant", "method")}
    method, out = apply_saved(hit, rest)
    return method, out, f"Saved card {hit['name']!r}: {method}, variant {hit.get('variant') or 'auto'}."


def saved_variants(owner: Optional[str], method: str) -> List[Dict[str, Any]]:
    """The owner's saved cards of ``method`` (extra cells of ``variant: all``)."""
    from src.gallery import visual_library as VL
    try:
        rows = VL.list_items(owner, "card")
    except Exception:  # noqa: BLE001
        return []
    return [r for r in rows if r.get("method") == method and not r.get("layouts")][:8]


# ── batch (one card per row / group) ──────────────────────────────────────

def batch_rows(fields: Dict[str, Any], method: str, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Per-card fields from ``rows`` (each row = that card's fields over the shared ones); with ``group_by``,
    rows sharing the key's value fold into the method's list field (title = the value)."""
    from src.constants import VISUAL_CARD_BATCH_MAX
    shared = {k: v for k, v in fields.items() if k not in ("batch", "group_by")}
    group_by = fields.get("group_by")
    if group_by not in (None, ""):
        target = METHODS[method].list_field
        if not target:
            raise VisualError(f"group_by: {method} has no list to fold rows into; use one of "
                              + ", ".join(m.name for m in METHODS.values() if m.list_field))
        groups: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            low = {_key(k): k for k in r}
            if _key(group_by) not in low:
                raise VisualError(f"group_by: {group_by!r} missing in a row (keys: {', '.join(map(str, r))})")
            key = str(r[low[_key(group_by)]])
            groups.setdefault(key, []).append({a: b for a, b in r.items() if _key(a) != _key(group_by)})
        cards = [{**shared, "title": g, target: items} for g, items in groups.items()]
        if method == "digest":
            cards = [{**c, "rows": [list(r.values()) for r in c["rows"]],
                      "columns": shared.get("columns") or list(c["rows"][0]) if c["rows"] else []} for c in cards]
    else:
        if method == "profile" and shared.get("title") and not shared.get("kicker"):
            shared = {**{k: v for k, v in shared.items() if k != "title"}, "kicker": shared["title"]}
        cards = [{**shared, **r} for r in rows]
    if not cards:
        raise VisualError("batch: no rows")
    if len(cards) > VISUAL_CARD_BATCH_MAX:
        raise VisualError(f"batch: {len(cards)} cards; at most {VISUAL_CARD_BATCH_MAX} per call (split the rows "
                          "or use group_by)")
    return cards


def rows_of(batch: Any) -> Optional[List[Dict[str, Any]]]:
    """Inline batch rows (list of objects), or None for a file reference."""
    if isinstance(batch, list):
        if not all(isinstance(r, dict) for r in batch):
            raise VisualError("batch: a list of objects (one card's fields each), or {source: workspace file}")
        return [dict(r) for r in batch]
    if isinstance(batch, dict) and (batch.get("source") or batch.get("document_id")):
        return None
    raise VisualError("batch: a list of objects (one card's fields each), or {source: workspace .csv / .xlsx}")


def table_rows(header: Sequence[Any], rows: Sequence[Sequence[Any]]) -> List[Dict[str, Any]]:
    head = [str(h) for h in header]
    return [{h: (r[i] if i < len(r) else "") for i, h in enumerate(head)} for r in rows]


# ── contact sheet (variant: all) ──────────────────────────────────────────

def _shift(shape, dx: float, dy: float) -> None:
    d = shape.data
    for kx, ky in (("x", "y"), ("cx", "cy"), ("x1", "y1"), ("x2", "y2")):
        if kx in d and isinstance(d[kx], (int, float)):
            d[kx] += dx
        if ky in d and isinstance(d[ky], (int, float)):
            d[ky] += dy
    if isinstance(d.get("segs"), list):
        d["segs"] = [tuple((px + dx, py + dy) for px, py in seg) for seg in d["segs"]]
    for key in ("points", "p1", "c1", "c2", "p2"):
        val = d.get(key)
        if isinstance(val, list):
            d[key] = [(px + dx, py + dy) for px, py in val]
        elif isinstance(val, tuple) and len(val) == 2:
            d[key] = (val[0] + dx, val[1] + dy)


def _scale_shape(shape, s: float, ox: float, oy: float) -> None:
    """Scale a canvas shape by ``s`` about (ox, oy) (coordinates, lengths, type size)."""
    d = shape.data

    def pt(px, py):
        return (ox + (px - ox) * s, oy + (py - oy) * s)
    for kx, ky in (("x", "y"), ("cx", "cy")):
        if isinstance(d.get(kx), (int, float)) and isinstance(d.get(ky), (int, float)):
            d[kx], d[ky] = pt(d[kx], d[ky])
    for k in ("w", "h", "r", "ro", "ri", "size", "sw"):
        if isinstance(d.get(k), (int, float)):
            d[k] = d[k] * s
    if isinstance(d.get("points"), list):
        d["points"] = [pt(px, py) for px, py in d["points"]]
    if isinstance(d.get("segs"), list):
        d["segs"] = [tuple(pt(px, py) for px, py in seg) for seg in d["segs"]]


def place_canvas(canvas, layout: Optional[Dict[str, Any]]) -> str:
    """A saved layout on a still card canvas (contact sheet cells): parts moved / scaled into their boxes (uniform
    scale, no turn) and dropped; added blocks and a new order only in the real render. Part keys = ``#`` +
    ``animate.part_id`` (+ ``-n`` for a part's later runs), as ``compile_still`` names them."""
    from src.gallery.visuals import animate as A
    if not layout:
        return ""
    fw = (layout.get("frame") or [canvas.width, canvas.height])[0] or canvas.width
    k = canvas.width / float(fw)
    keys: List[Optional[str]] = []
    seen: Dict[str, int] = {}
    prev = None
    for sh in canvas.shapes:
        pid = sh.data.get("_part")
        if pid is None:
            keys.append(None)
            prev = None
            continue
        if pid != prev:
            seen[pid] = seen.get(pid, 0) + 1
        prev = pid
        n = seen[pid]
        keys.append("#" + A.part_id(pid) + (f"-{n}" if n > 1 else ""))
    drop = set(layout.get("drop") or [])
    for key, box in (layout.get("parts") or {}).items():
        shapes = [sh for sh, kk in zip(canvas.shapes, keys) if kk == key]
        b = A._union([A.shape_bbox(sh) for sh in shapes])
        if not b or key in drop:
            continue
        bw, bh = max(1e-6, b[2] - b[0]), max(1e-6, b[3] - b[1])
        sc = max(0.2, min(5.0, min(box[2] * k / bw, box[3] * k / bh)))
        for sh in shapes:
            _scale_shape(sh, sc, b[0], b[1])
            _shift(sh, box[0] * k - b[0], box[1] * k - b[1])
    canvas.shapes = [sh for sh, kk in zip(canvas.shapes, keys) if kk is None or kk not in drop]
    return "added blocks show in the full render" if layout.get("added") else ""


def sheet_canvas(name: str, d: Dict[str, Any], draw_one, pal, heading: str = "",
                 extra: Sequence[Tuple[str, Any]] = (), variants: Optional[Sequence[Tuple[str, str]]] = None,
                 noun: str = "") -> Tuple[Any, str]:
    """Contact sheet canvas of every variant that fits (``draw_one(variant) -> canvas``), labelled; + note.
    ``extra``: (label, canvas) cells after them . ``variants`` / ``noun`` : a built method's layouts [(id,
    label)] and its name."""
    from src.constants import VISUAL_CARD_SHEET_COLUMNS
    from src.gallery.visuals import text as T
    from src.gallery.visuals.base import PAD
    from src.gallery.visuals.canvas import Canvas, baseline
    from src.gallery.visuals.theme import SPACE, TYPE
    if variants is not None:
        ok, skipped, labels = [v for v, _l in variants], [], dict(variants)
    else:
        ok, skipped = sheet_variants(name, d)
        labels = {v: METHODS[name].variants[v][0] for v in ok}
    if not ok:
        raise VisualError(f"variant all: no variant of {name} fits these fields ({'; '.join(skipped)})")
    cells = [(f"{v}: {labels[v]}", draw_one(v)) for v in ok] + list(extra)
    first = cells[0][1]
    cols = min(VISUAL_CARD_SHEET_COLUMNS, len(cells))
    gap = SPACE["xl"]
    label_h = T.line_height(TYPE["body"]) + SPACE["s"]
    cell_w = max(c.width for _v, c in cells)
    rows = [cells[i:i + cols] for i in range(0, len(cells), cols)]
    width = PAD * 2 + cols * cell_w + (cols - 1) * gap
    sheet = Canvas(width, 0, first.background, first.family)
    sheet.gradient = first.gradient
    y = PAD
    if heading:
        hs = TYPE["h2"]
        sheet.text(PAD, baseline(y, T.line_height(hs), hs), heading, hs, pal.text, 600)
        y += T.line_height(hs)
        sub = f"{len(ok)} variants of {noun or METHODS[name].label.lower()}; same data, structure only" \
            + (f" (+ {len(extra)} saved)" if extra else "")
        sheet.text(PAD, baseline(y, T.line_height(TYPE["body"]), TYPE["body"]), sub, TYPE["body"], pal.muted, 400)
        y += T.line_height(TYPE["body"]) + gap
    for row in rows:
        h = max(c.height for _v, c in row)
        for i, (label, c) in enumerate(row):
            x = PAD + i * (cell_w + gap)
            sheet.text(x, baseline(y, T.line_height(TYPE["body"]), TYPE["body"]),
                       label, TYPE["body"], pal.text2, 600)
            sheet.rect(x, y + label_h, c.width, c.height, fill=c.background, stroke=pal.border, sw=1)
            for s in c.shapes:
                s = copy.deepcopy(s)
                if s.data.get("role") == "accent_bar":
                    s.data.pop("role", None)
                _shift(s, x, y + label_h)
                sheet.shapes.append(s)
            for key, chars in c.weights_used.items():
                sheet.weights_used.setdefault(key, set()).update(chars)
        y += label_h + h + gap
    sheet.height = y - gap + PAD
    note = ("Variants left out: " + "; ".join(skipped) + ".") if skipped else ""
    return sheet, note


def fit_height(canvas, body_at: int, body_top: float, height: Any) -> str:
    """A card asked for at a set ``height`` (with its width): the content sits centred in the frame, or shrinks
    uniformly about the page centre when taller. A header on a band (styles with ``header_band``) stays at
    the top and only the body + footer (shapes from ``body_at``, starting at ``body_top``) move. Returns the
    note naming a shrink ('' otherwise)."""
    from src.constants import VISUAL_CANVAS_MAX_HEIGHT
    from src.gallery.visuals.base import PAD
    if not height:
        return ""
    want = min(float(height), float(VISUAL_CANVAS_MAX_HEIGHT))
    have = float(canvas.height)
    if abs(want - have) < 0.5:
        return ""
    if not any(s.data.get("role") == "accent_bar" and s.data.get("y", 0) > 0 for s in canvas.shapes[:body_at]):
        body_at, body_top = 0, PAD
    body = [s for s in canvas.shapes[body_at:] if s.data.get("role") != "accent_bar"]
    span = max(1.0, have - body_top)
    note = ""
    if want >= have:
        dy = (want - have) / 2
        for s in body:
            _shift(s, 0, dy)
    else:
        k = max(0.05, (want - body_top - PAD) / max(1.0, span - PAD))
        cx = canvas.width / 2
        for s in body:
            _scale_shape(s, k, cx, body_top)
        note = (f"The content is taller than {int(canvas.width)}x{int(want)}, so it is shrunk to {round(k * 100)}% "
                "to fit (type smaller too). For full-size type: fewer items, density compact, or leave height out "
                "to size the card to its content.")
    canvas.height = int(round(want))
    return note


def card_canvas(tpl, d: Dict[str, Any], theme: Optional[str], style: Optional[str]):
    """(canvas, palette, style name) of one card from validated ``d``: header, method body, footer."""
    from src.constants import VISUAL_MAX_WIDTH, VISUAL_MIN_WIDTH
    from src.gallery.visuals import _renderer
    from src.gallery.visuals.base import footer, header, join_notes, new_ctx
    from src.gallery.visuals.defaults import current, font_family, heading_of
    from src.gallery.visuals.theme import palette
    style_name = style or d.get("style") or "classic"
    dflt = current()
    pal = palette(theme or d.get("theme") or dflt.theme, style_name)
    width = int(min(VISUAL_MAX_WIDTH, max(VISUAL_MIN_WIDTH, d.get("width") or tpl.width)))
    family = dflt.app_font if d.get("font") == "theme" else (font_family(d.get("font")) or dflt.font)
    ctx = new_ctx(pal, width, family, style_name)
    ctx.head = heading_of(family)
    head = None
    if "title" not in tpl.own_header:
        header(ctx, d.get("title", ""), d.get("subtitle", ""), d.get("kicker", ""))
        head = ctx.y if (d.get("title") or d.get("subtitle")) else None
    body_at, body_top = len(ctx.canvas.shapes), ctx.y
    extra = _renderer(tpl.render)(ctx, d) or ""
    foot_at = len(ctx.canvas.shapes)
    footer(ctx, join_notes(d.get("note", ""), extra))
    if len(ctx.canvas.shapes) > foot_at and getattr(ctx.canvas, "anim_parts", None):
        from src.gallery.visuals import animate as A
        pid = A.register(ctx.canvas, "item", "footnote", step=max(p.step for p in ctx.canvas.anim_parts.values()) + 1)
        for s in ctx.canvas.shapes[foot_at:]:
            A.tag(s, pid)
    ctx.canvas.fit_note = fit_height(ctx.canvas, body_at, body_top, d.get("height"))
    dress(ctx, head)
    return ctx.canvas, pal, ctx.style.name


def render_sheet(tpl, fields: Dict[str, Any], d: Dict[str, Any], *, theme=None, fmt="png", scale=2.0,
                 embed_fonts=True, style=None, saved: Sequence[Dict[str, Any]] = ()):
    """``variant: all``: one image with every variant that fits the data, each labelled with its id; then the
    owner's saved cards of this method (``saved``,  R6), labelled ``saved <name>``."""
    from src.gallery.visuals import Visual
    cell_d = dict(d)
    if "title" not in tpl.own_header:
        cell_d.update(title="", subtitle="", kicker="", note="")
    pal_box: List[Any] = []

    def draw(v):
        canvas, pal, style_name = card_canvas(tpl, {**cell_d, "variant": v}, theme, style)
        pal_box[:] = [pal, style_name]
        return canvas
    first_ok = sheet_variants(tpl.name, d)[0]
    if not first_ok:
        raise VisualError(f"variant all: no variant of {tpl.name} fits these fields")
    _c, pal, _s = card_canvas(tpl, {**cell_d, "variant": first_ok[0]}, theme, style)
    extra: List[Tuple[str, Any]] = []
    left: List[str] = []
    for sv in saved:
        v = sv.get("variant") if sv.get("variant") in VISUAL_CARD_METHODS[tpl.name] else None
        why = fits(tpl.name, v, d) if v else ""
        if why:
            left.append(f"saved {sv['name']} {why}")
            continue
        cd = {**cell_d, **(sv.get("params") or {})}
        cd = {**cd, "variant": v} if v else {k: x for k, x in cd.items() if k != "variant"}
        c, _p, _s2 = card_canvas(tpl, cd, theme, style)
        place_canvas(c, sv.get("layout"))
        extra.append((f"saved {sv['name']}: {v or 'auto'}" + (" + layout" if sv.get("layout") else ""), c))
    sheet, note = sheet_canvas(tpl.name, d, draw, pal, heading=d.get("title") or METHODS[tpl.name].label,
                               extra=extra)
    if left:
        note = " ".join(x for x in (note, "Saved cards left out: " + "; ".join(left) + ".") if x)
    sheet.title = f"{d.get('title') or METHODS[tpl.name].label}: variants"
    alt = (f"{METHODS[tpl.name].label} card variants ({', '.join(first_ok)}): "
           + alt_of(tpl.name, d).split(": ", 1)[-1])[:400]
    sheet.desc = alt
    out = Visual(template=tpl.name, width=int(round(sheet.width)), height=int(round(sheet.height)), alt=alt,
                 theme=pal.name, style=pal_box[1] if pal_box else "classic", notes=[note] if note else [],
                 ignored=d.get("_ignored", []))
    out.title = sheet.title
    sc = min(scale, 1.5)
    if fmt in ("svg", "both"):
        out.svg = sheet.to_svg(embed_fonts=embed_fonts)
    if fmt in ("png", "both"):
        out.png = sheet.to_png(scale=sc)
        out.raster, out.fmt = out.png, "png"
    elif fmt == "webp":
        out.raster, out.fmt = sheet.to_raster("webp", scale=sc), "webp"
    return out


# ── cards through the scene engine ────────────────────────────────────────

SCENE_KEYS = ("effects", "fx", "placement")


def scene_keys(fields: Any) -> Tuple[Any, Dict[str, Any]]:
    """(fields without effects / fx / placement, {effects, placement}) of a card request: those are not card data
    but scene passes (frame effects, an Adjust layout) run after the card is drawn."""
    if not isinstance(fields, dict):
        return fields, {}
    low = {_key(k): k for k in fields}
    if not any(k in low for k in SCENE_KEYS) and "_saved_cards" not in fields:
        return fields, {}
    out = dict(fields)
    got: Dict[str, Any] = {}
    if isinstance(out.get("_saved_cards"), list):
        got["saved"] = out.pop("_saved_cards")
    out.pop("_saved_cards", None)
    fx = [out.pop(low[k]) for k in ("effects", "fx") if k in low]
    fx = [x for x in fx if x not in (None, "", [], {})]
    if fx:
        got["effects"] = [e for x in fx for e in (x if isinstance(x, list) else [x])]
    if "placement" in low:
        pl = out.pop(low["placement"])
        if pl not in (None, "", {}):
            got["placement"] = pl
    return out, got


def _effect_errors(text: str, effects: Any) -> str:
    """When every scene error is an effects[i] one, those lines plus each named effect's settings (no scene-wide
    help, no 'fewer items' advice); else ""."""
    import re
    lines = [ln.strip() for ln in text.split("\n\n")[0].split("\n") if ln.strip().startswith("- ")]
    if not lines or not all(re.match(r"- effects\[\d+\]", ln) for ln in lines):
        return ""
    from src.gallery.visuals.catalog import _effect_hints
    hints, kinds = _effect_hints(), []
    for ln in lines:
        i = int(re.match(r"- effects\[(\d+)\]", ln).group(1))
        k = effects[i].get("kind") if isinstance(effects, list) and i < len(effects) and isinstance(effects[i], dict) else None
        if k in hints and k not in kinds:
            kinds.append(k)
    return "\n".join(lines + [f"{k} settings: {hints[k][1]}" for k in kinds])

def scene_render(canvas, tpl_name: str, pal, *, anim: Optional[Dict[str, Any]], passes: Dict[str, Any], fmt: str,
                 theme: str, style: str, title: str, alt: str, notes: List[str], embed_fonts: bool = True):
    """A drawn card as a scene (still, or ``animate``d): frame ``effects`` (vector ones stay SVG, the rest raster,
    like any scene) and an Adjust ``placement`` (storyboard layout by part id) on top. -> Visual."""
    from src.gallery.visuals import animate as A
    from src.gallery.visuals import render as _render
    extra: List[str] = []

    def build(scale: float, notes_out: List[str]) -> Dict[str, Any]:
        sp = A.compile_scene(canvas, anim, tpl_name, pal, title=title, alt=alt, scale=scale) if anim else \
            A.compile_still(canvas, title=title, alt=alt, scale=scale)
        if passes.get("effects"):
            sp["effects"] = passes["effects"]
        if passes.get("placement"):
            from core import hooks
            placed = [x for x in hooks.run("visual.apply_placement", sp, passes["placement"], notes_out) if x]
            sp = placed[0] if placed else sp
        return sp
    spec = build(1.0, extra)
    if fmt in ("svg", "both") and not anim:
        from src.gallery.visuals import Visual
        from src.gallery.visuals import vector as VEC
        try:
            vec = VEC.to_svg(dict(spec), palette=pal)
        except VEC.NotVector as exc:
            extra.append(f"not SVG: {exc}; drawn as a picture")
        else:
            out = Visual(template=tpl_name, width=vec.width, height=vec.height, alt=alt, theme=theme, style=style,
                         notes=notes + extra + list(vec.notes))
            out.title, out.svg = title, vec.data.decode("utf-8")
            if fmt == "both":
                raster = _render("scene", spec, theme=theme, fmt="png", style=style)
                out.png, out.raster, out.fmt = raster.raster, raster.raster, "png"
            return out
    from src.constants import VISUAL_CARD_SCENE_SCALE
    from src.gallery.visuals import _SCENE_SINK
    if _SCENE_SINK.get() is None and (not anim or passes.get("effects")):
        spec1, spec = spec, build(VISUAL_CARD_SCENE_SCALE, [])
    else:
        spec1 = None
    out_fmt = fmt if fmt in ("png", "webp") else "webp"
    try:
        try:
            v = _render("scene", spec, theme=theme, fmt=out_fmt, style=style)
        except VisualError:
            if spec1 is None:
                raise
            v = _render("scene", spec1, theme=theme, fmt=out_fmt, style=style)
    except VisualError as exc:
        fx_err = _effect_errors(str(exc), passes.get("effects"))
        if fx_err:
            raise VisualError(f"effects could not render this {tpl_name}:\n{fx_err}")
        what = f"animate={anim['mode']}" if anim else "effects / layout"
        msg = str(exc).split("\n\nExpected:")[0]
        raise VisualError(f"{what} could not render this {tpl_name}: {msg[:1200]}\n"
                          "Fix: fewer items or effects, a shorter step / duration, or drop them for a plain card.")
    v.template, v.ignored, v.alt = tpl_name, [], alt
    v.title = getattr(v, "title", "") or title
    v.notes = notes + extra + [n for n in v.notes if "duration raised" not in n]
    if v.fmt == "png":
        v.png = v.raster
    return v


# ── a saved look on a card ────────────────────────────────────────────────

_CARD_SLOTS = ("colour", "palette", "background", "graphics", "seed", "base", "checks", "guard", "type")


def _rule_y(c, frame_top: float, h: float) -> float:
    """Y of a short rule between the bracket frame's top edge and the first text line."""
    tops = [sh.data["y"] - sh.data.get("size", 0) * 0.8 for sh in c.shapes if sh.kind == "text"]
    top = min(tops) if tops else frame_top + 48
    return round(max(frame_top + 8, (frame_top + top) / 2 - h / 2), 2)


def dress(ctx, head_bottom: Optional[float]) -> str:
    """Draw the render's saved look on a finished card canvas: background gradient / radial / solid as the page
    ground, graphics rule (under the header, else the top rule) and brackets (page corners). Returns the note
    naming look parts a still card cannot use ('' when none / no look)."""
    from src.gallery.visuals.defaults import current
    look = current().look
    parts = (look or {}).get("parts") if isinstance(look, dict) else None
    if not isinstance(parts, dict) or not parts:
        return ""
    from src.gallery.visuals import looks as L
    try:
        _n, comp = L.resolve_look(copy.deepcopy(parts), [])
    except Exception:
        return ""
    c, p = ctx.canvas, ctx.p
    unused: List[str] = []

    def col(key: Any) -> str:
        k = str(key or "")
        if k.startswith("#"):
            return k
        return {"bg": p.bg, "bg2": p.surface, "surface": p.surface, "text": p.text, "muted": p.muted,
                "accent": p.accent, "accent2": p.accent2, "plate": p.surface}.get(k, p.accent)
    bg = comp.get("background") or {}
    if "background" in parts:
        kind = bg.get("kind")
        if kind == "gradient":
            c.gradient = {"kind": "linear", "stops": [col(bg.get("from", "bg")), col(bg.get("to", "bg2"))],
                          "angle": float(bg.get("direction", 90))}
        elif kind == "radial":
            from src.gallery.visuals import looks as LK
            spec = LK._PARTS["background"]["radial"][-1]
            cx, cy = (LK.pos_share(bg.get(k), k[1], side, spec[k]["default"], 0.0, 1.0)
                      for k, side in (("cx", c.width), ("cy", c.height)))
            c.gradient = {"kind": "radial", "stops": [col(bg.get("inner", "bg2")), col(bg.get("outer", "bg"))],
                          "cx": cx, "cy": cy, "spread": float(bg.get("spread", 1.0))}
        elif kind == "solid":
            c.background = col(bg.get("colour", "bg"))
        elif kind not in (None, "none"):
            unused.append(f"background {kind}")
    from src.gallery.visuals.base import ACCENT_BAR, PAD
    from src.gallery.visuals.canvas import Shape
    W, H = c.width, c.height
    for g in (comp.get("graphics") or []) if "graphics" in parts else []:
        k = g.get("kind")
        colour = col(g.get("colour", "accent"))
        if k == "rule":
            th = max(1.5, min(6.0, float(g.get("thickness", 3))))
            if head_bottom is not None:
                y = head_bottom - PAD * 0.33
                w = max(48.0, ctx.width * float(g.get("width", 0.5)))
                c.shapes.append(Shape("polyline", dict(points=[(ctx.x0, y), (ctx.x0 + w, y)], stroke=colour, sw=th,
                                                       dash=None, cap="butt")))
            else:
                framed = any(gg.get("kind") == "brackets" for gg in comp.get("graphics") or [])
                for s in c.shapes:
                    if s.data.get("role") == "accent_bar":
                        s.data.update(x=ctx.x0, w=max(48.0, ctx.width * float(g.get("width", 0.5))), fill=colour,
                                      h=max(ACCENT_BAR, th))
                        s.data.pop("role", None)
                        if framed:
                            s.data.update(y=_rule_y(c, PAD * 0.4 + ACCENT_BAR, s.data["h"]))
        elif k == "brackets":
            s = min(float(g.get("size", 36)), 0.05 * W, 0.2 * H)
            sw = max(1.5, min(4.0, float(g.get("thickness", 3))))
            ins = PAD * 0.4
            x0, y0, x1, y1 = ins, ins + ACCENT_BAR, W - ins, H - ins
            for ax, ay, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
                c.shapes.append(Shape("polyline", dict(points=[(ax + dx * s, ay), (ax, ay), (ax, ay + dy * s)],
                                                       stroke=colour, sw=sw, dash=None, cap="butt")))
        elif k:
            unused.append(f"graphics {k}")
    unused += [slot for slot in parts if slot not in _CARD_SLOTS and parts.get(slot) not in (None, "", [], {})]
    return ("Look parts not used on cards: " + ", ".join(unused) + ".") if unused else ""


# ── alt text ──────────────────────────────────────────────────────────────

def _list_text(values: Sequence[Any], limit: int = 6) -> str:
    vals = [str(v) for v in values if v not in (None, "")]
    shown = vals[:limit]
    more = len(vals) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def alt_of(name: str, d: Dict[str, Any]) -> str:
    """Alt text: what the card says (title, then the data in reading order)."""
    m = METHODS[name]
    head = f"{m.label} card" + (f": {d['title']}" if d.get("title") and name != "cover" else "")
    if name == "figure":
        det = f"{d['label']}: {d['value']}" + (f" ({d['delta']} {d.get('delta_label', '')})".rstrip()
                                               if d.get("delta") else "")
        if d.get("target"):
            det += f", target {d['target']}"
    elif name == "figures":
        det = _list_text([f"{i['label']} {i['value']}" for i in d["items"]])
    elif name == "compare":
        det = f"{_list_text(d['options'])} compared on {_list_text([r['label'] for r in d['criteria']], 4)}"
    elif name == "ranking":
        from src.gallery.visuals.card_methods import _ranked
        ranked = _ranked(d)
        drawn = 3 if variant_of("ranking", d) == "podium" else len(ranked)
        det = "top: " + _list_text([f"{n} {i['label']}" + (f" {i['value']}" if i.get("value") not in (None, "")
                                                          else "") for n, i in enumerate(ranked, 1)], drawn)
    elif name == "steps":
        det = f"{len(d['steps'])} steps: " + _list_text([s["title"] for s in d["steps"]], 8)
    elif name == "timeline":
        det = _list_text([f"{e['date']} {e['title']}" for e in d["events"]], 5)
    elif name == "breakdown":
        total = sum(x["value"] for x in d["parts"]) or 1
        det = _list_text([f"{x['label']} {x['value'] / total * 100:.0f}%" for x in d["parts"]])
    elif name == "trend":
        vals = [v for v in d["values"] if v is not None]
        det = f"{d.get('label') or 'values'} from {vals[0]:g} to {vals[-1]:g}" if vals else ""
    elif name == "change":
        b, a = d["before"], d["after"]
        det = f"before {b.get('value') or b.get('label') or ''}, after {a.get('value') or a.get('label') or ''}"
        if d.get("change"):
            det += f" ({d['change']})"
    elif name == "tradeoff":
        det = f"{len(d['pros'])} pros, {len(d['cons'])} cons" + (f"; verdict: {d['verdict'][:120]}"
                                                                  if d.get("verdict") else "")
    elif name == "definition":
        det = (f"{d['term']}: {d['definition'][:160]}" if d.get("term") and d.get("definition")
               else _list_text([t["term"] for t in d.get("terms") or []], 8))
    elif name == "quote":
        det = f"“{d['quote'][:160]}”" + (f" - {d['author']}" if d.get("author") else "")
    elif name == "callout":
        det = d["text"][:200]
    elif name == "profile":
        det = d["name"] + (f", {d['role']}" if d.get("role") else "") + (
            "; " + _list_text([f"{f['label']} {f['value']}" for f in d.get("facts") or []], 4) if d.get("facts") else "")
    elif name == "matrix":
        det = (_list_text([q["title"] for q in d.get("quadrants") or []], 4) if d.get("quadrants")
               else f"{len(d['items'])} items on {d.get('x_label') or 'x'} and {d.get('y_label') or 'y'}")
    elif name == "outline":
        det = f"{d['root']['label']}: " + _list_text([k["label"] for k in d["root"].get("children") or []])
    elif name == "relations":
        det = f"{d['centre']}: " + _list_text([(f"{l['label']} " if l.get("label") else "") + l["to"]
                                               for l in d["links"]])
    elif name == "checklist":
        done = sum(1 for i in d["items"] if i.get("done"))
        det = f"{len(d['items'])} items, {done} done: " + _list_text([i["text"] for i in d["items"]], 5)
    elif name == "digest":
        det = f"{len(d['rows'])} rows; columns {_list_text(d['columns'], 8)}"
    else:
        det = d.get("subtitle", "")
        head = f"{m.label} card: {d['title']}"
    text = f"{head}. {det}".strip() if det else head
    return " ".join(text.split())[:400]


def title_of(name: str, d: Dict[str, Any]) -> str:
    """SVG <title> = the card's own title / subject, never the method id."""
    for k in ("title", "name", "term", "centre", "label"):
        val = d.get(k)
        if isinstance(val, str) and val.strip():
            return " ".join(val.split())[:120]
    root = d.get("root")
    if isinstance(root, dict) and str(root.get("label") or "").strip():
        return str(root["label"])[:120]
    alt = alt_of(name, d)
    _head, sep, rest = alt.partition(". ")
    return (rest if sep and rest else alt).split(". ")[0][:120]


# ── Gallery Create (catalog.py) ───────────────────────────────────────────

VARIANT_DATA: Dict[Tuple[str, str], Dict[str, Any]] = {
    ("compare", "versus"): {"options": ["Postgres", "SQLite"], "criteria": [
        {"label": "Setup", "values": ["Server", "None"]}, {"label": "Concurrent writes", "values": [True, False]},
        {"label": "JSON support", "values": [True, "partial"]}, {"label": "Best for", "values": ["Most apps",
                                                                                                "Local apps"]}]},
    ("definition", "glossary"): {"terms": [
        {"term": "Idempotent", "definition": "Same effect whether it runs once or many times."},
        {"term": "Pure", "definition": "No side effects; output depends only on input."},
        {"term": "Retry-safe", "definition": "Can be repeated after a failure without harm."}]},
    ("matrix", "plot"): {"items": [{"label": "Dark mode", "x": 0.2, "y": 0.75}, {"label": "Export", "x": 0.3, "y": 0.85},
                                   {"label": "New editor", "x": 0.8, "y": 0.8}, {"label": "Icons", "x": 0.25, "y": 0.25},
                                   {"label": "Rewrite", "x": 0.85, "y": 0.2}]},
}


def labels() -> Dict[str, str]:
    return {m.name: m.label for m in METHODS.values()}


def examples() -> Dict[str, Dict[str, Any]]:
    return {m.name: copy.deepcopy(m.example) for m in METHODS.values()}


def variant_forms() -> Dict[str, List[Dict[str, Any]]]:
    """Gallery variants per method: Auto (the data picks) then every structural variant."""
    from src.gallery.visuals.schema import validate
    out: Dict[str, List[Dict[str, Any]]] = {}
    for m in METHODS.values():
        _t, d = validate(m.name, copy.deepcopy(m.example))
        rows = [{"id": "default", "label": f"Auto ({m.variants[pick_variant(m.name, d)][0]})"}]
        for vid, (label, _what) in m.variants.items():
            rows.append({"id": vid, "label": label,
                         "fields": {"variant": vid, **copy.deepcopy(VARIANT_DATA.get((m.name, vid), {}))}})
        out[m.name] = rows
    return out


def with_saved_cards(cat: Dict[str, Any], owner: Optional[str]) -> Dict[str, Any]:
    """The owner's saved cards as extra variants of their base method's form (variant + params)."""
    try:
        from src.gallery import visual_library as VL
        saved = VL.list_items(owner, "card")
    except Exception:
        return cat
    forms = {t.get("name"): t for t in cat.get("templates") or []}
    from src.gallery.visuals import card_build as CB
    for s in [x for x in saved if CB.is_spec(x)]:
        form = CB.form_json(s)
        if form is not None and form["name"] not in forms:
            cat.setdefault("templates", []).append(form)
            forms[form["name"]] = form
    for s in [x for x in saved if not CB.is_spec(x)]:
        form = forms.get(s.get("method"))
        if form is None:
            continue
        fields = dict(s.get("params") or {})
        if s.get("variant") not in (None, "", "auto"):
            fields["variant"] = s["variant"]
            fields.update(copy.deepcopy(VARIANT_DATA.get((s["method"], s["variant"]), {})))
        if s.get("layout"):
            fields["placement"] = copy.deepcopy(s["layout"])
        form.setdefault("variants", []).append({"id": f"saved:{s['name']}", "label": s["name"], "fields": fields,
                                                "saved": True})
    return cat
