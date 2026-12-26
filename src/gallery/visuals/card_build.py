"""Built card methods (card L4): a new structural method as data, not a preset.

A built method is a saved card (library kind ``card``) with its own data shape and one or more layouts:

    {"name": "Release notes", "description": "...",
     "data": {"version": "text*", "date": "text", "changes": [{"kind": "text", "text": "text*"}]},
     "layouts": {"grid": [blocks], "list": [blocks]},          # each layout = a variant of the method
     "pick": [{"layout": "list", "when": {"field": "changes", "min": 7}}],   # auto rule (data shape only)
     "example": {...},                                        # data for previews, the Create form, checks
     "width": 1000}

Blocks (one key names the block; the rest are options), drawn top to bottom:
``text`` (a field; ``as`` hero | title | heading | value | label | body | caption | delta | chip), ``fixed``
(literal text, same ``as``), ``row`` (blocks side by side: ``widths``, ``valign``, ``divide``), ``stack``,
``panel`` (boxed blocks, ``accent``), ``each`` (a list field: ``as`` grid | rows | columns | chips, ``item`` =
blocks over one entry, ``per_row``, ``limit``, ``panel``, ``divide``), ``bar`` (a number against ``of``: a number,
a field or ``max`` of the list), ``spark`` (numbers field), ``icon`` (icon name), ``rule``, ``gap``.

Validated as a whole (every field a block names exists in the data shape, lists are lists, roles / options
known, the example renders in every layout) with paths in every message. Used like a built-in method at L1
(``template="<name>"`` or ``template=card method=<name>`` + data), ``variant`` = a layout name, ``all`` = contact
sheet. A render inlines the spec as ``fields.card_method``, so the Gallery item re-renders without the library.
Every top-level block and every list entry is a part (``item:<id>``): animate build / highlight, effects, the
storyboard / Adjust board and saved layouts treat it like any card.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.constants import (VISUAL_CARD_BUILD_AS, VISUAL_CARD_BUILD_EACH_AS, VISUAL_CARD_BUILD_LIST_MAX,
                           VISUAL_CARD_BUILD_MAX_BLOCKS, VISUAL_CARD_BUILD_MAX_DEPTH, VISUAL_CARD_BUILD_MAX_FIELDS,
                           VISUAL_CARD_BUILD_MAX_LAYOUTS, VISUAL_CARD_BUILD_TONES, VISUAL_CARD_DENSITY,
                           VISUAL_CARD_PICKS)
from src.gallery.visuals.schema import COMMON, Field, Template, VisualError

KEY = "card_method"
_TYPES = ("text", "number", "numbers", "bool", "any")
_BLOCKS = ("text", "fixed", "row", "stack", "panel", "each", "bar", "spark", "icon", "rule", "gap")
_HEAD = ("title", "subtitle", "kicker")
_COMMON_DATA = ("title", "subtitle", "kicker", "note")
_RESERVED = set(COMMON) | {"variant", "density", "animate", "effects", "fx", "placement", "batch", "group_by",
                           KEY, "method", "template", "type", "kind"}
_GAPS = ("xs", "s", "m", "l", "xl")
_OPTS = {
    "text": ("as", "align", "lines", "tone", "unit", "id"),
    "fixed": ("as", "align", "lines", "tone", "id"),
    "row": ("widths", "gap", "valign", "divide", "id"),
    "stack": ("gap", "id"),
    "panel": ("accent", "fill", "id"),
    "each": ("as", "item", "per_row", "limit", "panel", "divide", "gap", "id"),
    "bar": ("of", "tone", "id"),
    "spark": ("tone", "id"),
    "icon": ("size", "tone", "align", "id"),
    "rule": ("id",),
    "gap": (),
}
EXAMPLE_SPEC: Dict[str, Any] = {
    "name": "Release notes", "description": "a version, its date, what changed and a few numbers",
    "data": {"version": "text*", "date": "text", "summary": "text",
             "changes": [{"kind": "text", "text": "text*"}], "stats": [{"label": "text*", "value": "text*"}]},
    "layouts": {
        "grid": [{"row": [{"text": "version", "as": "hero"}, {"text": "date", "as": "label", "align": "end"}],
                  "widths": [2, 1], "valign": "bottom"},
                 {"text": "summary", "as": "body"},
                 {"each": "changes", "as": "grid", "per_row": 3,
                  "item": [{"text": "kind", "as": "label", "tone": "accent"}, {"text": "text", "as": "body"}]},
                 {"each": "stats", "as": "columns", "divide": True,
                  "item": [{"text": "value", "as": "value"}, {"text": "label", "as": "caption"}]}],
        "list": [{"text": "version", "as": "title"}, {"text": "date", "as": "label"},
                 {"each": "changes", "as": "rows", "divide": True,
                  "item": [{"row": [{"text": "kind", "as": "chip"}, {"text": "text", "as": "body"}],
                            "widths": [1, 7], "valign": "middle"}]}]},
    "pick": [{"layout": "list", "when": {"field": "changes", "min": 7}}],
    "example": {"version": "v2.4", "date": "29 Nov 2026", "summary": "Cards you design yourself.",
                "changes": [{"kind": "New", "text": "Built card methods"}, {"kind": "Fix", "text": "Batch names"},
                            {"kind": "New", "text": "Card entrances"}],
                "stats": [{"label": "commits", "value": "182"}, {"label": "tests", "value": "+96"}]},
}


def _key(s: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s or "").strip().lower()).strip("_")


def is_built(fields: Any) -> bool:
    return isinstance(fields, dict) and isinstance(fields.get(KEY), dict)


def is_spec(data: Any) -> bool:
    """A saved card body that defines a method (layouts), not a preset of a built-in one."""
    return isinstance(data, dict) and data.get("layouts") not in (None, "", {}, [])


# ── data shape ────────────────────────────────────────────────────────────

def _type_of(raw: Any, path: str, errs: List[str], inner: bool = False) -> Optional[Dict[str, Any]]:
    """Shorthand type -> {"type", "required", "item"?}: "text" / "text*" / "number" / "numbers" / "bool" / "any",
    ["text"] (list of text), [{key: type}] (list of entries; inner keys take the scalar types and ["text"])."""
    if isinstance(raw, str):
        t = raw.strip().lower()
        req = t.endswith("*")
        t = t.rstrip("*").strip()
        if t not in _TYPES:
            errs.append(f"{path}: type {raw!r}: one of {', '.join(_TYPES)} (add * for required), [\"text\"] or "
                        "[{key: type}]")
            return None
        return {"type": t, "required": req}
    if isinstance(raw, list) and len(raw) == 1:
        it = raw[0]
        if isinstance(it, str):
            sub = _type_of(it, path + "[]", errs, True)
            return {"type": "list", "required": False, "item": sub} if sub else None
        if isinstance(it, dict) and not inner:
            if not it:
                errs.append(f"{path}: [{{}}] needs the entry's keys, e.g. [{{\"label\": \"text*\"}}]")
                return None
            keys: Dict[str, Any] = {}
            for k, v in it.items():
                kk = _key(k)
                if not kk:
                    errs.append(f"{path}[].{k!r}: key must have letters or digits")
                    continue
                sub = _type_of(v, f"{path}[].{kk}", errs, True)
                if sub:
                    keys[kk] = sub
            return {"type": "list", "required": False, "item": {"type": "object", "keys": keys}}
        errs.append(f"{path}: lists inside list entries take [\"text\"] only")
        return None
    errs.append(f"{path}: give a type: \"text\" (\"text*\" = required), \"number\", \"numbers\", \"bool\", "
                "[\"text\"] or [{key: type}]")
    return None


def _clean_data(raw: Any, errs: List[str]) -> Dict[str, Dict[str, Any]]:
    if not isinstance(raw, dict) or not raw:
        errs.append('data: the fields this method takes, e.g. {"version": "text*", "changes": [{"text": "text*"}]}')
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for k, v in list(raw.items())[:VISUAL_CARD_BUILD_MAX_FIELDS + 1]:
        kk = _key(k)
        if not kk:
            errs.append(f"data.{k!r}: field names need letters or digits")
            continue
        if kk in _RESERVED and kk not in _COMMON_DATA:
            errs.append(f"data.{kk}: reserved for every card (pick another name)")
            continue
        t = _type_of(v, f"data.{kk}", errs)
        if t:
            out[kk] = t
    if len(raw) > VISUAL_CARD_BUILD_MAX_FIELDS:
        errs.append(f"data: at most {VISUAL_CARD_BUILD_MAX_FIELDS} fields")
    return out


def _field_for(name: str, t: Dict[str, Any]) -> Field:
    req = bool(t.get("required"))
    kind = t["type"]
    if kind == "list":
        item = t["item"]
        if item.get("type") == "object":
            sub = {k: _field_for(k, v) for k, v in item["keys"].items()}
            return Field(name, "list", req, item=sub, min_items=1 if req else 0,
                         max_items=VISUAL_CARD_BUILD_LIST_MAX)
        return Field(name, "list", req, item=_field_for("i", item), min_items=1 if req else 0,
                     max_items=VISUAL_CARD_BUILD_LIST_MAX)
    if kind == "numbers":
        return Field(name, "numbers", req, max_items=200)
    if kind == "bool":
        return Field(name, "bool", req, default=False)
    if kind == "number":
        return Field(name, "number", req)
    return Field(name, "any" if kind == "any" else "text", req, max_len=400)


# ── layouts ───────────────────────────────────────────────────────────────

def _scope_of(data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    base = {k: {"type": "text", "required": False} for k in _COMMON_DATA}
    return {**base, **data}


def _block_kind(b: Dict[str, Any]) -> Optional[str]:
    hits = [k for k in _BLOCKS if k in b]
    return hits[0] if len(hits) == 1 else None


class _LayoutCheck:
    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.errs: List[str] = []
        self.count = 0

    def blocks(self, raw: Any, scope: Dict[str, Any], path: str, depth: int, in_list: bool) -> List[Dict[str, Any]]:
        if isinstance(raw, dict):
            raw = [raw]
        if not isinstance(raw, list) or not raw:
            self.errs.append(f"{path}: a list of blocks, e.g. [{{\"text\": \"title\", \"as\": \"title\"}}]")
            return []
        if depth > VISUAL_CARD_BUILD_MAX_DEPTH:
            self.errs.append(f"{path}: nested deeper than {VISUAL_CARD_BUILD_MAX_DEPTH} levels")
            return []
        return [b for b in (self.block(x, scope, f"{path}[{i}]", depth, in_list) for i, x in enumerate(raw)) if b]

    def _field(self, name: Any, scope: Dict[str, Any], path: str, want: Tuple[str, ...] = ()) -> Optional[str]:
        raw = str(name).strip()
        k = "." if raw == "." else ("^" + _key(raw[1:])) if raw.startswith("^") else _key(raw)
        if k not in scope:
            self.errs.append(f"{path}: {name!r} is not a data field here (fields: {', '.join(scope) or 'none'})")
            return None
        if want and scope[k]["type"] not in want:
            self.errs.append(f"{path}: {k} is {scope[k]['type']}; this block takes {' or '.join(want)}")
            return None
        return k

    def block(self, b: Any, scope: Dict[str, Any], path: str, depth: int, in_list: bool) -> Optional[Dict[str, Any]]:
        self.count += 1
        if self.count > VISUAL_CARD_BUILD_MAX_BLOCKS:
            if self.count == VISUAL_CARD_BUILD_MAX_BLOCKS + 1:
                self.errs.append(f"{path}: at most {VISUAL_CARD_BUILD_MAX_BLOCKS} blocks per layout")
            return None
        if b == "rule":
            b = {"rule": True}
        if not isinstance(b, dict):
            self.errs.append(f"{path}: a block object, e.g. {{\"text\": \"<field>\", \"as\": \"body\"}}")
            return None
        b = {_key(k): v for k, v in b.items()}
        kind = _block_kind(b)
        if kind is None:
            named = [k for k in _BLOCKS if k in b]
            self.errs.append(f"{path}: " + (f"one block key, not {' + '.join(named)}" if named else
                                            "name the block with one of " + ", ".join(_BLOCKS)))
            return None
        bad = [k for k in b if k != kind and k not in _OPTS[kind]]
        if bad:
            self.errs.append(f"{path}: {kind} takes {', '.join(_OPTS[kind]) or 'no options'}; not {', '.join(bad)}")
        out: Dict[str, Any] = {"kind": kind}
        if b.get("id") not in (None, ""):
            out["id"] = _key(b["id"])[:40] or None
        if kind in ("text", "fixed"):
            role = _key(b.get("as") or ("title" if b.get(kind) == "title" else "body"))
            if role not in VISUAL_CARD_BUILD_AS:
                self.errs.append(f"{path}.as: {b.get('as')!r}: one of {', '.join(VISUAL_CARD_BUILD_AS)}")
            out["as"] = role
            if kind == "text":
                out["field"] = self._field(b["text"], scope, path + ".text",
                                           ("text", "number", "any", "bool", "list"))
                if out["field"] and scope[out["field"]]["type"] == "list" and role != "chip":
                    self.errs.append(f"{path}: {out['field']} is a list: use each (or as: chip for chips)")
            else:
                out["text"] = str(b.get("fixed") or "")[:200]
            out["align"] = self._choice(b.get("align"), ("start", "middle", "end"), "start", path + ".align")
            out["tone"] = self._choice(b.get("tone"), VISUAL_CARD_BUILD_TONES, "", path + ".tone")
            out["lines"] = self._int(b.get("lines"), 1, 8, 0, path + ".lines")
            if b.get("unit") not in (None, ""):
                u = str(b["unit"])
                if role not in ("hero", "value"):
                    self.errs.append(f"{path}.unit: only with as hero or value")
                elif u.startswith("="):
                    out["unit"] = u
                elif _key(u) in scope:
                    out["unit"] = self._field(u, scope, path + ".unit", ("text", "number", "any"))
                else:
                    out["unit"] = "=" + u.strip()
        elif kind in ("row", "stack", "panel"):
            kids = self.blocks(b[kind], scope, f"{path}.{kind}", depth + 1, in_list)
            out["blocks"] = kids
            if kind == "row":
                w = b.get("widths")
                if w is not None and not (isinstance(w, list) and len(w) == len(kids)
                                          and all(isinstance(x, (int, float)) and x > 0 for x in w)):
                    self.errs.append(f"{path}.widths: one positive number per block in the row ({len(kids)})")
                    w = None
                out["widths"] = [float(x) for x in w] if w else [1.0] * len(kids)
                out["valign"] = self._choice(b.get("valign"), ("top", "middle", "bottom"), "top", path + ".valign")
                out["divide"] = bool(b.get("divide"))
            if kind in ("row", "stack"):
                out["gap"] = self._choice(b.get("gap"), _GAPS, "m" if kind == "row" else "s", path + ".gap")
            if kind == "panel":
                out["accent"] = bool(b.get("accent"))
                out["fill"] = self._choice(b.get("fill"), ("surface", "alt", "accent"), "surface", path + ".fill")
        elif kind == "each":
            f = self._field(b["each"], scope, path + ".each", ("list",))
            out["field"] = f
            out["as"] = self._choice(b.get("as"), VISUAL_CARD_BUILD_EACH_AS, "rows", path + ".as")
            out["per_row"] = self._int(b.get("per_row"), 1, 6, 0, path + ".per_row")
            out["limit"] = self._int(b.get("limit"), 1, VISUAL_CARD_BUILD_LIST_MAX, 0, path + ".limit")
            out["panel"] = bool(b["panel"]) if "panel" in b else out["as"] == "grid"
            out["divide"] = bool(b.get("divide"))
            out["gap"] = self._choice(b.get("gap"), _GAPS, "m", path + ".gap")
            if f:
                item = scope[f]["item"]
                inner = (dict(item["keys"]) if item.get("type") == "object" else {".": item})
                inner = {**inner, **{"^" + k: v for k, v in self.data.items() if k not in inner}}
                if in_list:
                    self.errs.append(f"{path}: each inside each is not supported (one list level)")
                elif out["as"] == "chips":
                    first = None
                    if "item" in b:
                        kids = self.blocks(b["item"], inner, path + ".item", depth + 1, True)
                        first = next((x for x in kids if x["kind"] == "text"), None)
                        out["item"] = kids
                    if item.get("type") == "object" and first is None:
                        self.errs.append(f"{path}.item: chips of entries need a text block naming the key shown")
                else:
                    if "item" not in b:
                        if item.get("type") != "object":
                            b["item"] = [{"text": ".", "as": "body"}]
                        else:
                            self.errs.append(f"{path}.item: the blocks drawn for one entry (keys: "
                                             f"{', '.join(item['keys'])})")
                    out["item"] = self.blocks(b.get("item") or [], inner, path + ".item", depth + 1, True)
        elif kind == "bar":
            out["field"] = self._field(b["bar"], scope, path + ".bar", ("number", "text", "any"))
            of = b.get("of", "max" if in_list else None)
            if isinstance(of, (int, float)) and not isinstance(of, bool) and of > 0:
                out["of"] = float(of)
            elif of == "max" and in_list:
                out["of"] = "max"
            elif isinstance(of, str) and of.strip():
                out["of"] = self._field(of, scope, path + ".of", ("number", "text", "any"))
            else:
                self.errs.append(f"{path}.of: the full-bar value: a number, a field" + (", or max" if in_list else ""))
            out["tone"] = self._choice(b.get("tone"), VISUAL_CARD_BUILD_TONES, "accent", path + ".tone")
        elif kind == "spark":
            out["field"] = self._field(b["spark"], scope, path + ".spark", ("numbers",))
            out["tone"] = self._choice(b.get("tone"), VISUAL_CARD_BUILD_TONES, "accent", path + ".tone")
        elif kind == "icon":
            from src.gallery.visuals import icons
            name = str(b.get("icon") or "")
            if not icons.has(name):
                self.errs.append(f"{path}.icon: {name!r} is not an app icon name (e.g. users, chart, calendar)")
            out["name"] = name
            out["size"] = self._int(b.get("size"), 16, 120, 40, path + ".size")
            out["tone"] = self._choice(b.get("tone"), VISUAL_CARD_BUILD_TONES, "accent", path + ".tone")
            out["align"] = self._choice(b.get("align"), ("start", "middle", "end"), "start", path + ".align")
        elif kind == "gap":
            out["size"] = self._choice(b.get("gap") if b.get("gap") is not True else "m", _GAPS, "m", path + ".gap")
        return out

    def _choice(self, v: Any, choices: Sequence[str], default: str, path: str) -> str:
        if v in (None, ""):
            return default
        k = _key(v)
        if k not in choices:
            self.errs.append(f"{path}: {v!r}: one of {', '.join(c for c in choices if c)}")
            return default
        return k

    def _int(self, v: Any, lo: int, hi: int, default: int, path: str) -> int:
        if v in (None, ""):
            return default
        try:
            n = int(v)
        except (TypeError, ValueError):
            self.errs.append(f"{path}: a whole number {lo}-{hi}")
            return default
        if not lo <= n <= hi:
            self.errs.append(f"{path}: {n} is out of range ({lo}-{hi})")
            return default
        return n


def _clean_pick(raw: Any, layouts: Dict[str, Any], data: Dict[str, Any], errs: List[str]) -> List[Dict[str, Any]]:
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list):
        errs.append('pick: a list of rules [{"layout": "<name>", "when": {"field": "<list or text>", "min": n}}]')
        return []
    out = []
    for i, r in enumerate(raw[:8]):
        if not isinstance(r, dict) or not isinstance(r.get("when"), dict):
            errs.append(f"pick[{i}]: {{layout, when: {{field, min?, max?}}}} (counts list entries or text length)")
            continue
        lay = _key(r.get("layout"))
        if lay not in layouts:
            errs.append(f"pick[{i}].layout: {r.get('layout')!r} is not a layout ({', '.join(layouts)})")
            continue
        w = r["when"]
        f = _key(w.get("field"))
        if f not in data:
            errs.append(f"pick[{i}].when.field: {w.get('field')!r} is not a data field ({', '.join(data)})")
            continue
        rule: Dict[str, Any] = {"layout": lay, "field": f}
        for k in ("min", "max"):
            if w.get(k) not in (None, ""):
                try:
                    rule[k] = float(w[k])
                except (TypeError, ValueError):
                    errs.append(f"pick[{i}].when.{k}: a number")
        if "min" not in rule and "max" not in rule:
            rule["min"] = 1
        out.append(rule)
    return out


def validate_method(raw: Any, *, check_render: bool = True) -> Dict[str, Any]:
    """Clean built-method spec or VisualError listing every problem (path: what to fix)."""
    from src.gallery.visuals import saved_looks as LK
    from src.gallery.visuals.cards import is_method
    if not isinstance(raw, dict):
        raise VisualError("card method: an object {name, data, layouts, pick?, example, description?} "
                          "(about=card_layout for the blocks)")
    errs: List[str] = []
    name = LK.clean_name(raw.get("name"))
    if not name:
        errs.append("name: required (letters, digits, spaces)")
    elif is_method(name) or _key(name) in ("card", "cards"):
        errs.append(f"name: {name!r} is a built-in method name; pick another")
    data = _clean_data(raw.get("data"), errs)
    scope = _scope_of(data)
    lays_raw = raw.get("layouts")
    if isinstance(lays_raw, list):
        lays_raw = {"main": lays_raw}
    layouts: Dict[str, Dict[str, Any]] = {}
    refs: set = set()
    if not isinstance(lays_raw, dict) or not lays_raw:
        errs.append('layouts: {"<variant name>": [blocks], ...} (one or more)')
    else:
        if len(lays_raw) > VISUAL_CARD_BUILD_MAX_LAYOUTS:
            errs.append(f"layouts: at most {VISUAL_CARD_BUILD_MAX_LAYOUTS}")
        for lname, body in list(lays_raw.items())[:VISUAL_CARD_BUILD_MAX_LAYOUTS]:
            lk = _key(lname)
            if not lk or lk in VISUAL_CARD_PICKS:
                errs.append(f"layouts.{lname!r}: a name other than auto / all")
                continue
            label = ""
            if isinstance(body, dict) and "blocks" in body:
                label = str(body.get("label") or "")[:40]
                body = body["blocks"]
            chk = _LayoutCheck(scope)
            blocks = chk.blocks(body, scope, f"layouts.{lk}", 1, False)
            errs += chk.errs
            refs |= _refs(blocks)
            layouts[lk] = {"label": label or lk.replace("_", " ").capitalize(), "blocks": blocks}
    unused = [k for k in data if k not in refs and k not in _COMMON_DATA]
    if layouts and unused and not any(e.startswith("layouts.") for e in errs):
        errs.append(f"data: {', '.join(unused)} not drawn by any layout (use it in a block or drop it)")
    pick = _clean_pick(raw.get("pick"), layouts, data, errs)
    width = raw.get("width")
    if width not in (None, ""):
        try:
            width = int(width)
            if not 600 <= width <= 2000:
                raise ValueError
        except (TypeError, ValueError):
            errs.append("width: 600-2000 px")
            width = None
    spec = {"name": name, "key": _key(name), "data": data, "layouts": layouts, "pick": pick,
            "description": str(raw.get("description") or "")[:400], "width": width or 1000,
            "example": raw.get("example") if isinstance(raw.get("example"), dict) else {},
            "raw": {k: copy.deepcopy(raw[k]) for k in ("data", "layouts", "pick", "width") if k in raw}}
    if not errs and not spec["example"]:
        errs.append("example: data to preview the layouts with (and the Create form starts from)")
    if errs:
        raise VisualError("Invalid card method:\n- " + "\n- ".join(errs[:16])
                          + "\n\nExample:\n" + _example_json())
    if check_render:  # the example draws in every layout (catches data the blocks cannot show)
        tpl = template_of(spec)
        for lk in layouts:
            try:
                d = _validate_data(tpl, spec, {**spec["example"], "variant": lk})
                _draw_check(tpl, d)
            except VisualError as exc:
                raise VisualError(f"card method: example in layout {lk}: {str(exc).split(chr(10) + chr(10))[0]}")
    return spec


def _refs(blocks: List[Dict[str, Any]]) -> set:
    out = set()
    for b in blocks:
        for k in ("field", "of"):
            v = b.get(k)
            if isinstance(v, str) and v not in (".", "max"):
                out.add(v.lstrip("^"))
        u = b.get("unit")
        if isinstance(u, str) and u and not u.startswith("="):
            out.add(u.lstrip("^"))
        for k in ("blocks", "item"):
            out |= _refs(b.get(k) or [])
    return out


def _example_json() -> str:
    import json
    ex = {k: EXAMPLE_SPEC[k] for k in ("name", "data", "layouts", "example")}
    ex["layouts"] = {"grid": EXAMPLE_SPEC["layouts"]["grid"]}
    return json.dumps(ex, ensure_ascii=False)


def to_saved(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Library body of a built method (the author's own spelling kept: shown / edited as written)."""
    out = {"name": spec["name"], **copy.deepcopy(spec["raw"]), "example": copy.deepcopy(spec["example"]),
           "description": spec["description"]}
    return out


# ── template + data ───────────────────────────────────────────────────────

def template_of(spec: Dict[str, Any]) -> Template:
    from src.gallery.visuals.schema import _card_params
    fields = {k: _field_for(k, t) for k, t in spec["data"].items() if k not in _COMMON_DATA}
    params = _card_params("figure")
    lays = tuple(spec["layouts"])
    params["variant"] = Field("variant", "choice", desc="layout: auto, all (contact sheet) or " + "|".join(lays),
                              choices=VISUAL_CARD_PICKS + lays, default="auto", aliases=("layout", "variants"))
    params = {k: params[k] for k in ("variant", "density", "height")}
    own = _HEAD if _refs([b for lay in spec["layouts"].values() for b in lay["blocks"]]) & set(_HEAD) else ()
    return Template(spec["key"] or "card", "card", spec["description"] or f"{spec['name']} (built card method)",
                    {**fields, **params}, "src.gallery.visuals.card_build:render_body", width=spec["width"],
                    own_header=own)


def _validate_data(tpl: Template, spec: Dict[str, Any], fields: Dict[str, Any]) -> Dict[str, Any]:
    from src.gallery.visuals.schema import _V, _did_you_mean
    v = _V()
    common = dict(COMMON)
    out = v.obj(dict(fields), {**common, **tpl.fields}, "") or {}
    if v.errors:
        raise VisualError(f"Invalid fields for card method {spec['name']!r}:\n- " + "\n- ".join(v.errors)
                          + "\n\nFields: " + describe_fields(spec))
    known = {_key(n) for f in list(common.values()) + list(tpl.fields.values()) for n in (f.name,) + f.aliases}
    out["_ignored"] = [k + _did_you_mean(_key(k), known) for k in fields
                       if _key(k) not in known and _key(k) not in ("template", "type", "kind", KEY)]
    out["_spec"] = spec
    return out


def pick_layout(spec: Dict[str, Any], d: Dict[str, Any]) -> str:
    v = d.get("variant")
    if v in spec["layouts"]:
        return v
    for r in spec["pick"]:
        val = d.get(r["field"])
        n = len(val) if isinstance(val, (list, str)) else (0 if val in (None, "") else 1)
        if ("min" not in r or n >= r["min"]) and ("max" not in r or n <= r["max"]):
            return r["layout"]
    return next(iter(spec["layouts"]))


def describe_fields(spec: Dict[str, Any]) -> str:
    def t(x):
        if x["type"] == "list":
            it = x["item"]
            if it.get("type") == "object":
                return "[{" + ", ".join(k + ("*" if v.get("required") else "") for k, v in it["keys"].items()) + "}]"
            return "[" + it["type"] + "]"
        return x["type"]
    return ", ".join(f"{k}{'*' if v.get('required') else ''} {t(v)}" for k, v in spec["data"].items()) \
        + "; layouts (variant): " + ", ".join(spec["layouts"])


# ── drawing ───────────────────────────────────────────────────────────────

def render_body(ctx, d: Dict[str, Any]) -> str:
    """Schema render hook: the picked layout's blocks from ``ctx.y``; returns a footnote (entries left out)."""
    spec = d["_spec"]
    ctx.dens = VISUAL_CARD_DENSITY.get(d.get("density") or "regular", 1.0)
    lay = spec["layouts"][pick_layout(spec, d)]
    st = _Draw(ctx, d)
    ctx.y = st.stack(lay["blocks"], d, ctx.x0, ctx.y, ctx.width, top=True)
    return " ".join(dict.fromkeys(st.notes))


class _Draw:
    def __init__(self, ctx, d):
        self.ctx, self.d = ctx, d
        self.notes: List[str] = []
        self.ids: Dict[str, int] = {}
        self.n = 0

    def _pid(self, b: Dict[str, Any], fallback: str) -> str:
        base = b.get("id") or fallback
        n = self.ids[base] = self.ids.get(base, 0) + 1
        return base if n == 1 else f"{base}{n}"

    def sp(self, key: str) -> float:
        from src.gallery.visuals.theme import SPACE
        return round(SPACE[key] * getattr(self.ctx, "dens", 1.0), 1)

    def stack(self, blocks, scope, x, y, w, gap: str = "s", top: bool = False, list_ctx=None) -> float:
        from src.gallery.visuals.animate import part
        first = True
        for b in blocks:
            if not first and b["kind"] != "gap":
                y += self.sp(gap if not top else "m")
            if top:
                self.n += 1
                pid = self._pid(b, b.get("field") or b["kind"])
                with part(self.ctx.canvas, "item", pid, step=self.n):
                    ny = self.block(b, scope, x, y, w, list_ctx)
            else:
                ny = self.block(b, scope, x, y, w, list_ctx)
            if ny > y or b["kind"] == "gap":
                first = False
            y = ny
        return y

    def _val(self, scope, field):
        if field == ".":
            return scope.get(".")
        if field and field.startswith("^"):
            return self.d.get(field[1:])
        return scope.get(field)

    def colour(self, tone: str, default: str, value: Any = None) -> str:
        p = self.ctx.p
        if tone == "sign":
            from src.gallery.visuals.card_methods import delta_color
            return delta_color(self.ctx, str(value or ""), "up")
        return {"accent": p.accent, "muted": p.muted, "text": p.text, "good": p.good, "bad": p.bad,
                "warn": p.warn, "soft": p.text2}.get(tone, default)

    def block(self, b, scope, x, y, w, list_ctx) -> float:
        k = b["kind"]
        if k in ("text", "fixed"):
            val = b["text"] if k == "fixed" else self._val(scope, b["field"])
            u = b.get("unit")
            unit = u[1:] if isinstance(u, str) and u.startswith("=") else self._val(scope, u) if u else None
            return self.text(b, val, x, y, w, unit)
        if k == "stack":
            return self.stack(b["blocks"], scope, x, y, w, b["gap"], list_ctx=list_ctx)
        if k == "row":
            return self.row(b, scope, x, y, w, list_ctx)
        if k == "panel":
            return self.panel(b, scope, x, y, w, list_ctx)
        if k == "each":
            return self.each(b, scope, x, y, w)
        if k == "bar":
            return self.bar(b, scope, x, y, w, list_ctx)
        if k == "spark":
            from src.gallery.visuals.card_methods import sparkline
            vals = [v for v in (self._val(scope, b["field"]) or []) if v is not None]
            if len(vals) < 2:
                return y
            sparkline(self.ctx, x, y + 4, w, 44, vals, self.colour(b["tone"], self.ctx.p.s(0)), dot=True, fill=0.12)
            return y + 52
        if k == "icon":
            from src.gallery.visuals.card_methods import icon_disc
            r = b["size"] / 2
            cx = x + r if b["align"] == "start" else x + w - r if b["align"] == "end" else x + w / 2
            icon_disc(self.ctx, b["name"], cx, y + r, r, self.colour(b["tone"], self.ctx.p.accent))
            return y + 2 * r
        if k == "rule":
            from src.gallery.visuals.card_methods import hline
            self.ctx.canvas.shapes.append(hline(self.ctx, x, x + w, y + self.sp("xs")))
            return y + 2 * self.sp("xs")
        if k == "gap":
            return y + self.sp(b["size"])
        return y

    def text(self, b, val, x, y, w, unit: Any = None) -> float:
        from src.gallery.visuals import text as T
        from src.gallery.visuals import card_methods as CM
        from src.gallery.visuals.theme import TYPE
        ctx, p = self.ctx, self.ctx.p
        if isinstance(val, list) and b["as"] == "chip":
            labels = [str(v) for v in val if v not in (None, "")]
            if not labels:
                return y
            anchor = b["align"]
            ax = x + w / 2 if anchor == "middle" else x + w if anchor == "end" else x
            return CM.chip_row(ctx, ax, y, w, labels, anchor=anchor)
        if isinstance(val, bool):
            val = "Yes" if val else "No"
        if isinstance(val, float) and val.is_integer():
            val = int(val)
        s = " ".join(str(val if val is not None else "").split())
        if not s:
            return y
        role, anchor = b["as"], b["align"]
        ax = x + w / 2 if anchor == "middle" else x + w if anchor == "end" else x
        lines = b.get("lines") or 0
        if role in ("hero", "value"):
            sizes = CM.HERO if role == "hero" else CM.MID
            u = " ".join(str(unit).split()) if unit not in (None, "") else ""
            if not u:
                return CM.value_text(ctx, ax, y, s, w, sizes, color=self.colour(b["tone"], p.text, s), anchor=anchor)
            from src.gallery.visuals.canvas import baseline
            us = max(TYPE["small"], round(sizes[0] * 0.3))
            uw = ctx.measure(u, us, 600) + 6
            size, _l = ctx.fit(s, max(40.0, w - uw), 1, sizes, 600)
            us = max(TYPE["body"], round(size * 0.4))
            uw = ctx.measure(u, us, 600) + max(4.0, size * 0.08)
            vw = ctx.measure(s, size, 600)
            total = vw + uw
            x0 = x if anchor == "start" else x + w - total if anchor == "end" else x + (w - total) / 2
            bottom = CM.value_text(ctx, x0, y, s, vw + 2, (size,), color=self.colour(b["tone"], p.text, s))
            base = baseline(y, T.line_height(size, 1.15), size)
            ctx.canvas.text(x0 + total - ctx.measure(u, us, 600), base, u, us, p.text2, 600)
            return bottom
        if role == "title":
            return CM.head_text(ctx, ax, y, s, w, CM.BIG[1:], max_lines=lines or 2,
                                color=self.colour(b["tone"], p.text, s), anchor=anchor)
        if role == "heading":
            return CM.head_text(ctx, ax, y, s, w, (TYPE["h2"], TYPE["h3"], 18), max_lines=lines or 2,
                                color=self.colour(b["tone"], p.text, s), anchor=anchor)
        if role == "label":
            return CM.caps(ctx, ax, y, s, w, self.colour(b["tone"], p.text2, s), TYPE["small"], anchor=anchor)
        if role == "caption":
            return CM.text_block(ctx, ax, y, s, w, TYPE["caption"], self.colour(b["tone"], p.muted, s), 400,
                                 lines or 2, anchor)
        if role == "delta":
            return CM.delta_row(ctx, x if anchor == "start" else ax, y, s, "", "up", TYPE["body"], w, anchor=anchor)
        if role == "chip":
            from src.gallery.visuals.canvas import baseline
            size = TYPE["small"]
            h = T.line_height(size) + 8
            pw = min(w, ctx.measure(s, size, 600) + 24)
            px = x if anchor == "start" else x + w - pw if anchor == "end" else x + (w - pw) / 2
            shown = ctx.trunc(s, pw - 20, size, 600)
            if b["tone"]:
                fill = self.colour(b["tone"], p.accent, s)
                ctx.canvas.rect(px, y, pw, h, fill=p.tint(fill, 0.22), r=h / 2)
                ink = fill
            else:
                ctx.canvas.rect(px, y, pw, h, fill=p.surface_alt, stroke=p.border, sw=1, r=h / 2)
                ink = p.text2
            ctx.canvas.text(px + pw / 2, baseline(y, h, size), shown, size, ink, 600, "middle")
            return y + h
        return CM.text_block(ctx, ax, y, s, w, TYPE["body"], self.colour(b["tone"], p.text, s), 400, lines or 3,
                             anchor)

    def row(self, b, scope, x, y, w, list_ctx) -> float:
        from src.gallery.visuals.cards import _shift
        from src.gallery.visuals.card_methods import vline
        kids = b["blocks"]
        if not kids:
            return y
        gap = self.sp(b["gap"])
        total = sum(b["widths"]) or 1.0
        avail = w - gap * (len(kids) - 1)
        c = self.ctx.canvas
        spans, cx = [], x
        for kid, wt in zip(kids, b["widths"]):
            cw = avail * wt / total
            start = len(c.shapes)
            bottom = self.block(kid, scope, cx, y, cw, list_ctx)
            spans.append((start, len(c.shapes), bottom, cx, cw))
            cx += cw + gap
        h = max(s[2] for s in spans) - y
        if b["valign"] != "top":
            for start, end, bottom, _cx, _cw in spans:
                dy = (h - (bottom - y)) * (0.5 if b["valign"] == "middle" else 1.0)
                if dy > 0.5:
                    for sh in c.shapes[start:end]:
                        _shift(sh, 0, dy)
        if b["divide"]:
            for _s, _e, _b, sx, _w in spans[1:]:
                c.shapes.append(vline(self.ctx, sx - gap / 2, y, y + h))
        return y + h

    def panel(self, b, scope, x, y, w, list_ctx) -> float:
        from src.gallery.visuals.card_methods import pad, panel, under
        P = pad(self.ctx)
        c = self.ctx.canvas
        start = len(c.shapes)
        bottom = self.stack(b["blocks"], scope, x + P, y + P, w - 2 * P, "s", list_ctx=list_ctx)
        if len(c.shapes) == start:
            return y
        p = self.ctx.p
        fill = {"alt": p.surface_alt, "accent": p.tint(p.accent, 0.16)}.get(b["fill"])
        under(self.ctx, start, panel(self.ctx, x, y, w, bottom + P - y, fill=fill, accent=b["accent"]))
        return bottom + P

    def bar(self, b, scope, x, y, w, list_ctx) -> float:
        from src.gallery.visuals.cards import _num
        v = _num(self._val(scope, b["field"]))
        if v is None:
            return y
        of = b["of"]
        if of == "max":
            vals = [_num(e.get(b["field"])) if isinstance(e, dict) else _num(e) for e in (list_ctx or [])]
            full = max([x_ for x_ in vals if x_ is not None] or [v])
        elif isinstance(of, (int, float)):
            full = float(of)
        else:
            full = _num(self._val(scope, of))
        if not full or full <= 0:
            return y
        p = self.ctx.p
        h = max(8.0, 10 * getattr(self.ctx, "dens", 1.0))
        frac = max(0.0, min(1.0, v / full))
        self.ctx.canvas.rect(x, y + 4, w, h, fill=p.border, r=h / 2)
        if frac > 0:
            self.ctx.canvas.rect(x, y + 4, max(h, w * frac), h, fill=self.colour(b["tone"], p.accent), r=h / 2)
        return y + 8 + h

    def each(self, b, scope, x, y, w) -> float:
        from src.gallery.visuals import animate as A
        from src.gallery.visuals.base import overflow_note
        from src.gallery.visuals.card_methods import grid_cols, hline, pad, panel, under, vline, chip_row
        ctx, c = self.ctx, self.ctx.canvas
        items = list(self._val(scope, b["field"]) or [])
        if not items:
            return y
        limit = b["limit"] or len(items)
        if len(items) > limit:
            self.notes.append(overflow_note(limit, len(items), "items"))
            items = items[:limit]
        fid = b["field"].lstrip("^")
        if b["as"] == "chips":
            first = next((k for k in b.get("item") or [] if k["kind"] == "text"), None)
            labels = [str(e.get(first["field"]) if isinstance(e, dict) and first else e) for e in items]
            return chip_row(ctx, x, y, w, [s for s in labels if s and s != "None"])
        scopes = [(e if isinstance(e, dict) else {".": e}) for e in items]
        P = pad(ctx) if b["panel"] else 0.0
        gap = self.sp(b["gap"])
        base_step = self.n
        if b["as"] == "rows":
            start_all = len(c.shapes)
            yy = y + (self.sp("s") if b["panel"] else 0)
            for i, sc in enumerate(scopes):
                if i:
                    yy += gap / 2 if b["divide"] else gap
                with A.part(c, "item", f"{fid}-{i + 1}", step=base_step + (i + 1) / 100):
                    if i and b["divide"]:
                        c.shapes.append(hline(ctx, x + P, x + w - P, yy))
                        yy += gap / 2
                    yy = self.stack(b["item"], sc, x + P, yy, w - 2 * P, "xs", list_ctx=items)
            yy += self.sp("s") if b["panel"] else 0
            if b["panel"]:
                under(ctx, start_all, panel(ctx, x, y, w, yy - y))
            return yy
        n = len(scopes)
        if b["as"] == "columns":
            cols = min(n, b["per_row"] or min(n, 6))
        else:
            cols = grid_cols(n, w, 200, 4, b["per_row"] or None)
        cw = (w - gap * (cols - 1)) / cols
        yy = y
        for r0 in range(0, n, cols):
            row = scopes[r0:r0 + cols]
            bottoms, spans = [], []
            for j, sc in enumerate(row):
                tx = x + j * (cw + gap)
                s0 = len(c.shapes)
                with A.part(c, "item", f"{fid}-{r0 + j + 1}", step=base_step + (r0 + j + 1) / 100):
                    bottoms.append(self.stack(b["item"], sc, tx + P, yy + P, cw - 2 * P, "xs", list_ctx=items))
                spans.append((s0, tx))
            h = max(bottoms) + P - yy
            if b["panel"]:
                for j in range(len(spans) - 1, -1, -1):
                    s0, tx = spans[j]
                    under(ctx, s0, A.tag(panel(ctx, tx, yy, cw, h), f"item:{fid}-{r0 + j + 1}"))
            if b["divide"] and not b["panel"]:
                for j, (s0, tx) in enumerate(spans[1:], start=1):
                    c.shapes.append(A.tag(vline(ctx, tx - gap / 2, yy, yy + h), f"item:{fid}-{r0 + j + 1}"))
            yy += h + gap
        return yy - gap


def _draw_check(tpl: Template, d: Dict[str, Any]) -> None:
    from src.gallery.visuals.cards import card_canvas
    card_canvas(tpl, d, None, None)


# ── request path (visuals.render hook) ────────────────────────────────────

def inline(spec: Dict[str, Any], fields: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """("card", fields with the spec inlined) for a saved built method named at L1."""
    out = {k: v for k, v in (fields or {}).items() if k not in ("method", KEY)}
    out[KEY] = to_saved(spec)
    return "card", out


def split(fields: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any], Any]:
    """(spec, data fields, animate raw) of a built-method request."""
    fields = dict(fields)
    spec = validate_method(fields.pop(KEY), check_render=False)
    anim = None
    for k in [k for k in fields if str(k).lower() == "animate"]:
        anim = fields.pop(k)
    return spec, fields, anim


def check(fields: Dict[str, Any]) -> None:
    """validate_any hook."""
    from src.gallery.visuals import animate as A
    from src.gallery.visuals.cards import scene_keys
    spec, data, anim = split(fields)
    data, _passes = scene_keys(data)
    _validate_data(template_of(spec), spec, data)
    if A.wanted(anim):
        A.options(anim, spec["key"], modes=("build", "highlight"))


def render(fields: Dict[str, Any], *, theme=None, fmt="png", scale=2.0, embed_fonts=True, style=None):
    """Render a built-method request (``fields.card_method`` + data) -> Visual (template ``card``)."""
    from src.gallery.visuals import Visual, _SCENE_SINK, _STILL_CARDS
    from src.gallery.visuals import animate as A
    from src.gallery.visuals.cards import card_canvas, scene_keys, scene_render
    spec, data, anim_raw = split(fields)
    data, passes = scene_keys(data)
    tpl = template_of(spec)
    d = _validate_data(tpl, spec, data)
    anim = A.options(anim_raw, spec["key"], modes=("build", "highlight")) if A.wanted(anim_raw) else None
    if d.get("variant") == "all":
        return render_sheet(tpl, spec, d, theme=theme, fmt=fmt, scale=scale, embed_fonts=embed_fonts, style=style)
    canvas, pal, style_name = card_canvas(tpl, d, theme, style)
    alt = alt_of(spec, d)
    canvas.title, canvas.desc = title_of(spec, d), alt
    notes: List[str] = [n for n in (getattr(canvas, "fit_note", ""),) if n]
    sink = _SCENE_SINK.get() is not None and _STILL_CARDS.get()
    if passes.get("effects") or passes.get("placement") or sink or (anim and fmt not in ("svg", "both")):
        moving = anim if fmt not in ("svg", "both") else None
        v_alt = f"{alt.rstrip('.')}. Animated ({anim['mode']})."[:400] if moving else alt
        v = scene_render(canvas, "card", pal, anim=moving, passes=passes, fmt=fmt, theme=pal.name, style=style_name,
                         title=canvas.title or "", alt=v_alt, notes=notes, embed_fonts=embed_fonts)
        v.ignored = d.get("_ignored", [])
        return v
    out = Visual(template="card", width=int(round(canvas.width)), height=int(round(canvas.height)), alt=alt,
                 theme=pal.name, style=style_name, notes=notes, ignored=d.get("_ignored", []))
    out.title = canvas.title
    if fmt in ("svg", "both"):
        out.svg = canvas.to_svg(embed_fonts=embed_fonts)
    if fmt in ("png", "both"):
        out.png = canvas.to_png(scale=scale)
        out.raster, out.fmt = out.png, "png"
    elif fmt == "webp":
        out.raster, out.fmt = canvas.to_raster("webp", scale=scale), "webp"
    return out


def render_sheet(tpl, spec, d, *, theme=None, fmt="png", scale=2.0, embed_fonts=True, style=None):
    """``variant: all``: every layout of the built method with the same data, labelled."""
    from src.gallery.visuals import Visual
    from src.gallery.visuals.cards import card_canvas, sheet_canvas
    cell_d = dict(d)
    if not tpl.own_header:
        cell_d.update(title="", subtitle="", kicker="", note="")
    pal_box: List[Any] = []

    def draw(lk):
        canvas, pal, style_name = card_canvas(tpl, {**cell_d, "variant": lk}, theme, style)
        pal_box[:] = [pal, style_name]
        return canvas
    first = next(iter(spec["layouts"]))
    _c, pal, _s = card_canvas(tpl, {**cell_d, "variant": first}, theme, style)
    variants = [(lk, lay["label"]) for lk, lay in spec["layouts"].items()]
    heading = d.get("title") or spec["name"]
    sheet, note = sheet_canvas("", d, draw, pal, heading=heading, variants=variants, noun=spec["name"].lower())
    sheet.title = f"{heading}: layouts"
    alt = (f"{spec['name']} card layouts ({', '.join(spec['layouts'])}): " + alt_of(spec, d).split(": ", 1)[-1])[:400]
    sheet.desc = alt
    out = Visual(template="card", width=int(round(sheet.width)), height=int(round(sheet.height)), alt=alt,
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


def alt_of(spec: Dict[str, Any], d: Dict[str, Any]) -> str:
    """What the card says in reading order: its scalar fields, then each list (first entries)."""
    from src.gallery.visuals.cards import _list_text
    head = f"{spec['name']} card" + (f": {d['title']}" if d.get("title") else "")
    bits: List[str] = []
    for k, t in spec["data"].items():
        if k in _COMMON_DATA:
            continue
        v = d.get(k)
        if v in (None, "", []):
            continue
        if t["type"] == "list":
            vals = [" ".join(_fmt(x) for x in e.values() if x not in (None, "")) if isinstance(e, dict) else _fmt(e)
                    for e in v]
            bits.append(f"{k.replace('_', ' ')}: {_list_text(vals, 4)}")
        elif t["type"] == "numbers":
            bits.append(f"{k.replace('_', ' ')} {v[0]:g} to {v[-1]:g}" if v else "")
        else:
            bits.append(_fmt(v))
    text = f"{head}. {'; '.join(b for b in bits if b)}" if bits else head
    return " ".join(text.split())[:400]


def _fmt(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def title_of(spec: Dict[str, Any], d: Dict[str, Any]) -> str:
    """SVG <title>: the card's title, else its first required text field, else the method name."""
    keys = ("title",) + tuple(k for k, t in spec["data"].items() if t["type"] == "text" and t.get("required"))
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return " ".join(v.split())[:120]
    return spec["name"]


# ── library / tool text / Create form ─────────────────────────────────────

def line(saved: Dict[str, Any]) -> str:
    lays = saved.get("layouts") or {}
    data = saved.get("data") or {}
    return (f"{saved['name']}: built method; data {', '.join(map(str, data))}; layouts {', '.join(map(str, lays))}"
            + (f" ({saved['description']})" if saved.get("description") else ""))


def form_json(saved: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Create form entry for a saved built method (fields from its data shape, layouts as variants); the spec
    rides in the example / variant fields as ``card_method`` (kept by the form, not edited there)."""
    from src.gallery.visuals.catalog import field_json
    try:
        spec = validate_method(saved, check_render=False)
    except VisualError:
        return None
    tpl = template_of(spec)
    body = to_saved(spec)
    example = {**copy.deepcopy(spec["example"]), KEY: body}
    variants = [{"id": "default", "label": "Auto", "fields": {}}] + [
        {"id": lk, "label": lay["label"], "fields": {"variant": lk}} for lk, lay in spec["layouts"].items()]
    common = [field_json(f, tpl.name) for k, f in COMMON.items() if k not in ("theme", "style")
              and not (k in tpl.own_header and k in _HEAD)]
    fields = [field_json(f, tpl.name) for f in tpl.fields.values()]
    for f in fields:
        if f["name"] == "variant":
            f["hidden"] = True
    from src.gallery.visuals import catalog as CAT
    if hasattr(CAT, "effects_field"):
        from src.gallery.visuals import effects as FX
        frame_fx = tuple(k for k, e in FX.CATALOGUE.items() if "frame" in e["scopes"])
        fx = field_json(CAT.effects_field(frame_fx, "effects over the whole card, in order"), tpl.name)
        fields.append(CAT.form_hints(fx) if hasattr(CAT, "form_hints") else fx)
    variants = variants[:1] + [{"id": "all", "label": "All layouts", "fields": {"variant": "all"}, "sheet": True}] \
        + variants[1:]
    return {"name": f"card:{spec['key']}", "label": spec["name"], "group": "card",
            "summary": spec["description"] or "Built card method", "width": tpl.width,
            "fields": fields, "common": common, "example": example, "variants": variants,
            "animate_modes": ["build", "highlight"], "built": True, "card": True,
            "param_keys": ["variant", "placement", "density"]}


def describe() -> str:
    import json
    return "\n".join([
        "Build a card method (card L4): a new structure for a data shape, saved by name and used like a built-in "
        "method (template=\"<name>\" or template=card method=\"<name>\" + its data; variant = a layout name, "
        "all = contact sheet of every layout).",
        "Save: make_graphic action=save_card card={name, description, data, layouts, pick, example, width}. "
        "Preview before saving: template=card with fields {card_method: {...same object...}, variant: \"all\", "
        "...data}. show_card / delete_card / restore_card as for any saved card.",
        "data: field -> type: \"text\" (\"text*\" = required), \"number\", \"numbers\", \"bool\", \"any\", "
        "[\"text\"] (a list of text) or [{key: type}] (a list of entries). title / subtitle / kicker / note "
        "exist on every card; name them in a block to place them yourself (else the usual header draws them).",
        "layouts: {\"<variant>\": [blocks]} (up to " + str(VISUAL_CARD_BUILD_MAX_LAYOUTS) + "); blocks draw top "
        "to bottom; each top-level block and each list entry is one part (animate build / highlight, Adjust).",
        "Blocks (one key names it, the rest are options):",
        "  {text: <field>, as: " + "|".join(VISUAL_CARD_BUILD_AS) + ", align: start|middle|end, lines, "
        "tone: " + "|".join(t for t in VISUAL_CARD_BUILD_TONES if t) + " (sign = +/- colours), "
        "unit (hero / value only: a small unit after the number: a field name, else fixed text such as \"£\")}",
        "  {fixed: \"literal text\", as, align, tone}",
        "  {row: [blocks], widths: [2, 1], valign: top|middle|bottom, divide: true (rules between), gap}",
        "  {stack: [blocks], gap}   {panel: [blocks], accent: true, fill: surface|alt|accent}",
        "  {each: <list field>, as: " + "|".join(VISUAL_CARD_BUILD_EACH_AS) + ", item: [blocks over one entry's "
        "keys; \".\" = the entry of a text list; ^field = a top-level field], per_row, limit, panel, divide, gap}",
        "  {bar: <number field>, of: <number | field | max (largest in the list)>, tone}   {spark: <numbers field>}",
        "  {icon: <app icon name>, size, tone, align}   {rule: true}   {gap: xs|s|m|l|xl}",
        "pick (auto variant, from the data shape only): [{layout, when: {field, min, max}}] counts list entries / "
        "text length; first match wins, else the first layout.",
        "Errors name the path (layouts.grid[2].each: ...) and the fix; the example must draw in every layout.",
        "Example: " + json.dumps({k: EXAMPLE_SPEC[k] for k in ("name", "data", "layouts", "pick", "example")},
                                 ensure_ascii=False),
    ])
