"""```query fences in wiki pages: a structured spec (YAML or JSON) run over ``search_pages`` or the open items
index, drawn as a live table (web editor / reading view, Android). The spec is explicit syntax the agent or
the user writes; nothing here reads free text. knowledge.md "Query blocks"."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

import src.constants as C

_KEYS = ("from", "folder", "tags", "tag", "where", "type", "entity", "text", "after", "before", "status", "who",
         "fields", "sort", "limit", "view")
_PAGE_ONLY = ("where", "type", "entity")
_ITEM_ONLY = ("status", "who")
_OPS = ("eq", "ne", "gt", "gte", "lt", "lte", "contains", "exists")
_PAGE_BUILTIN = ("title", "path", "folder", "tags", "summary", "created", "updated")
_ITEM_FIELDS = ("text", "page", "status", "type", "due", "scheduled", "done", "owners", "tags", "heading", "path")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LABELS = {"done": "Done on", "page": "Page", "text": "Item"}


class QueryError(ValueError):
    """Bad spec: the message says what to fix."""


def _list(v: Any, key: str) -> List[str]:
    if v is None or v == "":
        return []
    if isinstance(v, str):
        return [x.strip() for x in v.split(",") if x.strip()]
    if isinstance(v, (list, tuple)) and all(isinstance(x, (str, int, float)) for x in v):
        return [str(x).strip() for x in v if str(x).strip()]
    raise QueryError(f"{key}: a list of names, or one name.")


def _text(v: Any, key: str) -> str:
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        raise QueryError(f"{key}: one value, not a list or mapping.")
    return str(v).strip()


def _date(v: Any, key: str) -> str:
    s = _text(v, key)[:10]
    if s and not _DATE.match(s):
        raise QueryError(f"{key}: a date YYYY-MM-DD.")
    return s


def _sort(v: Any) -> List[Tuple[str, bool]]:
    out = []
    for part in _list(v, "sort") if not isinstance(v, str) else [p for p in v.split(",") if p.strip()]:
        bits = part.split()
        key, desc = bits[0], False
        if key.startswith("-"):
            key, desc = key[1:], True
        if len(bits) > 1:
            d = bits[1].lower()
            if d not in ("asc", "desc") or len(bits) > 2:
                raise QueryError(f"sort: 'field', 'field desc' or '-field' (got {part.strip()!r}).")
            desc = d == "desc"
        if key:
            out.append((key, desc))
    return out


def _where(v: Any) -> Dict[str, Any]:
    if v is None:
        return {}
    if not isinstance(v, dict):
        raise QueryError("where: a mapping of property: value ({status: reading}).")
    out: Dict[str, Any] = {}
    for k, want in v.items():
        if isinstance(want, dict):
            bad = [op for op in want if op not in _OPS]
            if bad:
                raise QueryError(f"where.{k}: unknown test {bad[0]!r}; tests: {', '.join(_OPS)}.")
        out[str(k)] = want
    return out


def parse(source: str) -> Dict[str, Any]:
    """Fence text -> spec dict; QueryError says what is wrong."""
    import yaml
    text = str(source or "")
    if len(text) > C.QUERY_BLOCK_MAX_CHARS:
        raise QueryError(f"The query is longer than {C.QUERY_BLOCK_MAX_CHARS} characters.")
    text = text.strip()
    m = re.match(r"^(`{3,}|~{3,})\s*query\b[^\n]*\n(.*?)(?:\n\1\s*)?$", text, re.S)
    if m:
        text = m.group(2)
    if not text.strip():
        raw: Any = {}
    else:
        try:
            raw = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            mark = getattr(exc, "problem_mark", None)
            where = f" (line {mark.line + 1})" if mark is not None else ""
            raise QueryError(f"Not valid YAML or JSON{where}.") from None
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise QueryError("The query is a mapping: from, folder, tags, where, fields, sort, limit, ...")
    unknown = [k for k in raw if k not in _KEYS]
    if unknown:
        raise QueryError(f"Unknown key {unknown[0]!r}; keys: {', '.join(_KEYS)}.")
    src = _text(raw.get("from"), "from").lower() or "pages"
    if src not in C.QUERY_BLOCK_SOURCES:
        raise QueryError(f"from: one of {', '.join(C.QUERY_BLOCK_SOURCES)}.")
    pages = src == "pages"
    for k in (_ITEM_ONLY if pages else _PAGE_ONLY):
        if k in raw:
            raise QueryError(f"{k} works with from: {'open-items, tasks or questions' if pages else 'pages'}.")
    view = _text(raw.get("view"), "view").lower() or "table"
    if view not in C.QUERY_BLOCK_VIEWS:
        raise QueryError(f"view: one of {', '.join(C.QUERY_BLOCK_VIEWS)}.")
    try:
        limit = int(raw.get("limit") or C.QUERY_BLOCK_DEFAULT_LIMIT)
    except (TypeError, ValueError):
        raise QueryError("limit: a number.") from None
    limit = max(1, min(limit, C.QUERY_BLOCK_MAX_ROWS))
    fields = _list(raw.get("fields"), "fields") or list(C.QUERY_BLOCK_PAGE_FIELDS if pages else C.QUERY_BLOCK_ITEM_FIELDS)
    if len(fields) > C.QUERY_BLOCK_MAX_FIELDS:
        raise QueryError(f"fields: at most {C.QUERY_BLOCK_MAX_FIELDS}.")
    if not pages:
        bad = [f for f in fields if f not in _ITEM_FIELDS]
        if bad:
            raise QueryError(f"fields: {bad[0]!r} is not an item field; fields: {', '.join(_ITEM_FIELDS)}.")
    status = _text(raw.get("status"), "status").lower() or "open"
    if not pages and status not in C.OPEN_ITEM_STATUSES + ("all",):
        raise QueryError(f"status: one of {', '.join(C.OPEN_ITEM_STATUSES)}, all.")
    return {
        "from": src, "view": view, "limit": limit, "fields": fields,
        "folder": _text(raw.get("folder"), "folder").strip("/"),
        "tags": [t.lstrip("#") for t in _list(raw.get("tags"), "tags") + _list(raw.get("tag"), "tag")],
        "where": _where(raw.get("where")),
        "types": [t.lower() for t in _list(raw.get("type"), "type")],
        "entities": _list(raw.get("entity"), "entity"),
        "text": _text(raw.get("text"), "text"),
        "after": _date(raw.get("after"), "after"), "before": _date(raw.get("before"), "before"),
        "status": status, "who": _text(raw.get("who"), "who"),
        "sort": _sort(raw.get("sort")),
    }


# ── values ────────────────────────────────────────────────────────────────

def _plain(v: Any) -> Any:
    """JSON-safe cell value: str / number / bool / list of str; nested mappings as compact JSON."""
    if v is None:
        return None
    if isinstance(v, bool) or isinstance(v, (int, float)):
        return v
    if isinstance(v, (list, tuple)):
        return [str(_plain(x)) if not isinstance(x, str) else x for x in v][:50]
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False, default=str)[:C.QUERY_BLOCK_CELL_CHARS]
    return str(v)[:C.QUERY_BLOCK_CELL_CHARS]


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def _cmp_values(have: Any) -> List[Any]:
    return list(have) if isinstance(have, (list, tuple)) else [have]


def _test(have: Any, op: str, want: Any) -> bool:
    if op == "exists":
        present = have not in (None, "", [])
        return present if want in (True, "true", "yes", 1) else not present
    if have is None:
        return op == "ne"
    vals = _cmp_values(have)
    if op in ("eq", "ne"):
        hit = any(str(x).casefold() == str(want).casefold() for x in vals)
        return hit if op == "eq" else not hit
    if op == "contains":
        return any(str(want).casefold() in str(x).casefold() for x in vals)
    a, b = _num(have if not isinstance(have, (list, tuple)) else (vals[0] if vals else None)), _num(want)
    if a is None or b is None:
        a, b = str(have).casefold(), str(want).casefold()
    return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]


def _matches(values: Dict[str, Any], where: Dict[str, Any]) -> bool:
    for key, want in where.items():
        have = values.get(key)
        if isinstance(want, dict):
            if not all(_test(have, op, w) for op, w in want.items()):
                return False
        elif isinstance(want, (list, tuple)):
            if not any(_test(have, "eq", w) for w in want):
                return False
        elif not _test(have, "eq", want):
            return False
    return True


def _sort_key(v: Any) -> Tuple:
    if v is None or v == "" or v == []:
        return (2, 0, "")
    if isinstance(v, (list, tuple)):
        v = v[0] if v else ""
    n = _num(v)
    return (0, n, "") if n is not None else (1, 0, str(v).casefold())


def _sorted(rows: List[Dict[str, Any]], sort: List[Tuple[str, bool]]) -> List[Dict[str, Any]]:
    for key, desc in reversed(sort):
        present = [r for r in rows if _sort_key(r["values"].get(key))[0] < 2]
        missing = [r for r in rows if _sort_key(r["values"].get(key))[0] == 2]
        present.sort(key=lambda r: _sort_key(r["values"].get(key)), reverse=desc)
        rows = present + missing
    return rows


# ── run ───────────────────────────────────────────────────────────────────

def _page_values(hit: Dict[str, Any]) -> Dict[str, Any]:
    fm = dict(hit.get("frontmatter") or {})
    path = hit.get("path") or ""
    vals = {k: v for k, v in fm.items() if k not in _PAGE_BUILTIN}
    vals.update({"title": hit.get("title") or "", "path": path,
                 "folder": path.rsplit("/", 1)[0] if "/" in path else "",
                 "tags": list(hit.get("tags") or []), "summary": str(fm.get("summary") or ""),
                 "created": fm.get("created"), "updated": fm.get("updated")})
    for k in ("created", "updated"):
        if vals[k] is not None:
            vals[k] = str(vals[k])[:19]
    return vals


def _run_pages(owner, spec: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], int]:
    from src.vault import search as vault_search, store as vs
    folder = spec["folder"]
    if folder:
        try:
            folder = vs.fold_folder(vs.owner_root(owner), folder)
        except Exception:
            pass
    found = vault_search.search_pages(
        owner, spec["text"], tags=spec["tags"], folder=folder, limit=None, types=spec["types"],
        entities=spec["entities"], date_from=spec["after"], date_to=spec["before"],
        exclude_folders=() if folder else C.VAULT_INTERNAL_FOLDERS)
    rows = []
    for hit in found.get("hits") or []:
        vals = _page_values(hit)
        if spec["where"] and not _matches(vals, spec["where"]):
            continue
        rows.append({"values": vals, "path": vals["path"], "title": vals["title"], "id": hit.get("id") or ""})
    if spec["sort"]:
        rows = _sorted(rows, spec["sort"])
    elif not spec["text"]:
        rows.sort(key=lambda r: r["path"].casefold())
    return rows, len(rows)


def _run_items(owner, spec: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], int]:
    from src.vault import open_items as oi, open_items_store as ois
    kind = {"tasks": "task", "questions": "question"}.get(spec["from"])
    try:
        res = ois.query(owner, type=kind, status=spec["status"], folder=spec["folder"] or None,
                        tag=spec["tags"][0] if spec["tags"] else None, who=spec["who"] or None,
                        before=spec["before"] or None, after=spec["after"] or None, text=spec["text"] or None,
                        limit=C.OPEN_ITEMS_QUERY_MAX)
    except oi.ItemError as exc:
        raise QueryError(str(exc)) from None
    rows = []
    more_tags = [t.casefold() for t in spec["tags"][1:]]
    for r in res.get("items") or []:
        if more_tags and not all(t in [x.casefold() for x in r.get("tags") or []] for t in more_tags):
            continue
        vals = {"text": r.get("text") or "", "page": r.get("title") or "", "status": r.get("status") or "",
                "type": r.get("type") or "", "due": r.get("due"), "scheduled": r.get("scheduled"),
                "done": r.get("done_on"), "owners": list(r.get("owners") or []), "tags": list(r.get("tags") or []),
                "heading": r.get("heading") or "", "path": r.get("path") or ""}
        rows.append({"values": vals, "path": vals["path"], "title": vals["page"], "id": r.get("page_id") or "",
                     "handle": r.get("handle") or "", "line": r.get("line") or 0})
    if spec["sort"]:
        rows = _sorted(rows, spec["sort"])
    return rows, int(res.get("total") or len(rows)) if not more_tags else len(rows)


def run(owner, spec: Dict[str, Any]) -> Dict[str, Any]:
    """Spec -> {from, view, columns [{key, label}], rows [{cells, path, title, id, handle?, line?}], total, shown}."""
    rows, total = (_run_pages if spec["from"] == "pages" else _run_items)(owner, spec)
    rows = rows[:spec["limit"]]
    fields = spec["fields"]
    out_rows = []
    for r in rows:
        row = {"cells": [_plain(r["values"].get(f)) for f in fields], "path": r["path"], "title": r["title"],
               "id": r.get("id") or ""}
        for k in ("handle", "line"):
            if r.get(k):
                row[k] = r[k]
        out_rows.append(row)
    columns = [{"key": f, "label": _LABELS.get(f) or f[:1].upper() + f[1:].replace("_", " ")} for f in fields]
    return {"from": spec["from"], "view": spec["view"], "columns": columns, "rows": out_rows,
            "total": total, "shown": len(out_rows)}


def run_source(owner, source: str) -> Dict[str, Any]:
    return run(owner, parse(source))
