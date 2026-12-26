"""Project sections, switchable per project.

Sections: ``code`` (data = ``projects.code``, src/projects/code.py), ``build`` (parts, purchases, budget),
``place`` (place entity, dates, people), ``media`` (Gallery album, measurements, specs, datasheets), ``steps``
(tasks + plan, existing tabs). The Log is always on (HOME's wiki ``Log.md``) and never listed. New-project
templates only switch sections on. Stored as JSON in ``projects.sections``; each data section is mirrored into
a readable page in the project's wiki spot (survives the project record; the app rewrites it on each change).

Interface:
- ``sections(owner, pid) -> set``; ``on_of(row) -> list`` (no DB; board rows ``"sections"``).
- ``set_sections(owner, pid, on) -> list``; ``apply_template(owner, pid, name) -> list``.
- ``get_data(owner, pid) -> {"on", "build", "place", "media", "totals", "pages"}``.
- ``update_section(owner, pid, section, *, fields=None, table=None, rows=None, remove=None, by="user")``:
  ``fields`` replace top-level keys of the section; ``rows`` add (no ``id``) or update (``id``, merged) rows of
  ``table``; ``remove`` = row ids. Entity refs take ``{"id"}`` or ``{"name"}`` (one exact match).
- ``build_totals(build) -> {"budget", "planned", "spent", "left", "currency"}``.
- ``context_lines(owner, pid, raw)``: compact agent block.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import threading
from datetime import date
from typing import Any, Dict, Iterable, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_CTRL_KEEP_NL_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
_ROW_ID_RE = re.compile(r"[a-z]{2}_[0-9a-f]{4,16}")
DATA_SECTIONS = ("build", "place", "media")
TABLES = {"build": ("parts", "purchases"), "place": ("people",), "media": ("measurements", "datasheets")}
_ROW_PREFIX = {"parts": "pt", "purchases": "pu", "people": "pe", "measurements": "ms", "datasheets": "ds"}


class SectionError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def empty() -> Dict[str, Any]:
    return {"on": None,  # None = never chosen: derived (``derived_on``)
            "build": {"budget": None, "currency": "", "parts": [], "purchases": []},
            "place": {"place": None, "dates": {k: "" for k in C.PROJECT_SECTION_DATE_KEYS}, "people": []},
            "media": {"album_id": "", "measurements": [], "specs": "", "datasheets": []}}


# ── validation ────────────────────────────────────────────────────────────

def _text(value: Any, label: str, limit: int = C.PROJECT_SECTION_TEXT_MAX, *, lines: bool = False) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        raise SectionError(f"{label} must be text.")
    text = value.strip()
    if len(text) > limit:
        raise SectionError(f"{label} is too long (at most {limit} characters).")
    return (_CTRL_KEEP_NL_RE if lines else _CTRL_RE).sub("" if lines else " ", text).strip()


def _number(value: Any, label: str, *, positive: bool = False) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise SectionError(f"{label} must be a number.")
    try:
        num = float(str(value).replace(",", ".").strip()) if isinstance(value, str) else float(value)
    except (TypeError, ValueError):
        raise SectionError(f"{label} must be a number.")
    if num != num or num in (float("inf"), float("-inf")) or num < 0 or (positive and num == 0):
        raise SectionError(f"{label} must be {'above' if positive else 'at least'} 0.")
    return int(num) if num == int(num) and abs(num) < 1e15 else round(num, 4)


def _day(value: Any, label: str) -> str:
    text = _text(value, label, 10)
    if not text:
        return ""
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise SectionError(f"{label} must be a date (YYYY-MM-DD).")


def _url(value: Any, label: str) -> str:
    text = _text(value, label, 2000)
    if text and not re.match(r"https?://\S+$", text):
        raise SectionError(f"{label} must be a web address (http:// or https://).")
    return text


def _wiki_path(value: Any, label: str) -> str:
    text = _text(value, label, 500).strip("/")
    if text.startswith("[[") and text.endswith("]]"):
        text = text[2:-2].split("|", 1)[0].strip()
    if not text or ".." in text.split("/") or "\\" in text:
        raise SectionError(f"{label} must be a wiki page path.")
    return text


def _entity(value: Any, label: str, owner: Optional[str], *, kinds: Iterable[str] = ()) -> Optional[Dict[str, str]]:
    """``{"id"}`` / ``{"name"}`` / id text -> ``{"id", "name", "kind"}`` of an existing entity; empty -> None."""
    if value in (None, "", {}):
        return None
    if isinstance(value, str):
        value = {"name": value}
    if not isinstance(value, dict):
        raise SectionError(f"{label} must be an entity ({{id}} or {{name}}).")
    from src.entities import store as ents
    eid = _text(value.get("id"), f"{label} id", 80)
    found = None
    if eid:
        found = ents.get_entities(owner or "", [eid]).get(eid)
        if found is None and not value.get("name"):
            raise SectionError(f"{label}: no entity with id {eid}.")
    if found is None:
        name = _text(value.get("name"), f"{label} name", 200)
        if not name:
            raise SectionError(f"{label}: give the entity's id or name.")
        hits = ents.find_by_name(owner or "", name)
        if kinds:
            hits = [h for h in hits if h.get("kind") in kinds] or hits
        if not hits:
            raise SectionError(f"{label}: no entity named {name} (add it as an entity first).")
        if len(hits) > 1:
            raise SectionError(f"{label}: {len(hits)} entities are named {name}; pass the id ("
                               + ", ".join(f"{h['id']} {h.get('kind')}" for h in hits[:5]) + ").")
        found = hits[0]
    return {"id": str(found["id"]), "name": str(found.get("name") or ""), "kind": str(found.get("kind") or "")}


def _link(value: Any, label: str) -> Dict[str, str]:
    if not isinstance(value, dict):
        raise SectionError(f"{label} must be {{kind, ...}}.")
    kind = _text(value.get("kind"), f"{label} kind", 16).lower()
    if kind not in C.PROJECT_SECTION_LINK_KINDS:
        raise SectionError(f"{label} kind is one of {', '.join(C.PROJECT_SECTION_LINK_KINDS)}.")
    out = {"kind": kind, "label": _text(value.get("label"), f"{label} label")}
    if kind == "email":
        uid = _text(value.get("uid"), f"{label} uid", 40)
        if not uid:
            raise SectionError(f"{label}: an email link needs uid (and folder).")
        out.update(uid=uid, folder=_text(value.get("folder"), f"{label} folder", 200) or "INBOX",
                   account=_text(value.get("account"), f"{label} account", 200))
    elif kind == "wiki":
        out["path"] = _wiki_path(value.get("path"), f"{label} path")
    else:
        out["url"] = _url(value.get("url"), f"{label} url")
        if not out["url"]:
            raise SectionError(f"{label}: a web link needs url.")
    return out


def _row(table: str, value: Any, old: Optional[Dict[str, Any]], owner: Optional[str]) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise SectionError(f"{table}: each row must be an object.")
    v = {**(old or {}), **value}
    rid = (old or {}).get("id") or f"{_ROW_PREFIX[table]}_{secrets.token_hex(4)}"
    if table == "parts":
        part = _text(v.get("part"), "Part")
        if not part:
            raise SectionError("Each part needs a name (part).")
        state = _text(v.get("state"), "Part state", 16).lower() or "need"
        if state not in C.PROJECT_SECTION_PART_STATES:
            raise SectionError(f"Part state is one of {', '.join(C.PROJECT_SECTION_PART_STATES)}.")
        qty = _number(v.get("qty"), "Quantity", positive=True)
        return {"id": rid, "part": part, "qty": 1 if qty is None else qty, "state": state,
                "supplier": _entity(v.get("supplier"), "Supplier", owner, kinds=("org", "person", "service")),
                "price": _number(v.get("price"), "Price"), "link": _url(v.get("link"), "Part link"),
                "note": _text(v.get("note"), "Part note")}
    if table == "purchases":
        order = _text(v.get("order"), "Order")
        if not order:
            raise SectionError("Each purchase needs what was ordered (order).")
        links = v.get("links") or []
        if not isinstance(links, list) or len(links) > C.PROJECT_SECTION_MAX_LINKS:
            raise SectionError(f"Purchase links: a list of at most {C.PROJECT_SECTION_MAX_LINKS}.")
        return {"id": rid, "order": order, "cost": _number(v.get("cost"), "Cost"),
                "supplier": _entity(v.get("supplier"), "Supplier", owner, kinds=("org", "person", "service")),
                "date": _day(v.get("date"), "Order date"), "delivery": _day(v.get("delivery"), "Delivery date"),
                "delivered": bool(v.get("delivered")),
                "links": [_link(x, "Purchase link") for x in links], "note": _text(v.get("note"), "Purchase note")}
    if table == "people":
        raw = value.get("entity") or ({"id": value["entity_id"]} if value.get("entity_id") else None) \
            or ({"name": value["name"]} if value.get("name") else None)
        ent = _entity(raw, "Person", owner, kinds=("person", "org", "group")) if raw else (old or {}).get("entity")
        if ent is None:
            raise SectionError("Each person needs an entity (entity: {id} or {name}).")
        return {"id": rid, "entity": ent, "role": _text(v.get("role"), "Role", 120)}
    if table == "measurements":
        name = _text(v.get("name"), "Measurement")
        if not name:
            raise SectionError("Each measurement needs a name.")
        return {"id": rid, "name": name, "value": _text(v.get("value"), "Value", 120),
                "unit": _text(v.get("unit"), "Unit", 40), "date": _day(v.get("date"), "Measurement date"),
                "note": _text(v.get("note"), "Measurement note")}
    if table == "datasheets":
        path = _wiki_path(v.get("path"), "Datasheet")
        return {"id": rid, "path": path, "title": _text(v.get("title"), "Datasheet title") or
                path.rsplit("/", 1)[-1].removesuffix(".md")}
    raise SectionError(f"Unknown table {table}.")


def _fields(section: str, fields: Dict[str, Any], cur: Dict[str, Any], owner: Optional[str]) -> Dict[str, Any]:
    out = dict(cur)
    for key, value in fields.items():
        if section == "build" and key == "budget":
            out["budget"] = _number(value, "Budget")
        elif section == "build" and key == "currency":
            out["currency"] = _text(value, "Currency", C.PROJECT_SECTION_CURRENCY_MAX)
        elif section == "place" and key == "place":
            out["place"] = _entity(value, "Place", owner, kinds=("place",))
        elif section == "place" and key == "dates":
            if not isinstance(value, dict) or set(value) - set(C.PROJECT_SECTION_DATE_KEYS):
                raise SectionError(f"dates takes {', '.join(C.PROJECT_SECTION_DATE_KEYS)}.")
            out["dates"] = {**cur["dates"], **{k: _day(v, f"{k.title()} date") for k, v in value.items()}}
        elif section == "media" and key == "specs":
            out["specs"] = _text(value, "Specs", C.PROJECT_SECTION_SPECS_MAX, lines=True)
        elif section == "media" and key == "album_id":
            out["album_id"] = _album(value, owner)
        else:
            raise SectionError(f"{section}: no field {key} (tables change with table + rows).")
    return out


def _album(value: Any, owner: Optional[str]) -> str:
    aid = _text(value, "Album", 80)
    if not aid:
        return ""
    from core import database
    from src.gallery import albums
    with database.SessionLocal() as db:
        try:
            return albums.get_album(db, aid, owner or None).id
        except albums.AlbumError as exc:
            raise SectionError(f"Album: {exc}", exc.status)


def _on(value: Any) -> List[str]:
    if not isinstance(value, (list, tuple, set)):
        raise SectionError("on must be a list of sections.")
    keys = {str(v).strip().lower() for v in value}
    bad = keys - set(C.PROJECT_SECTION_KEYS)
    if bad:
        raise SectionError(f"Sections are {', '.join(C.PROJECT_SECTION_KEYS)} (the Log is always on); "
                           f"not {', '.join(sorted(bad))}.")
    return [k for k in C.PROJECT_SECTION_KEYS if k in keys]


# ── storage ───────────────────────────────────────────────────────────────

def _load(raw: Any) -> Dict[str, Any]:
    try:
        data = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        data = {}
    out = empty()
    if not isinstance(data, dict):
        return out
    if isinstance(data.get("on"), list):
        out["on"] = [k for k in C.PROJECT_SECTION_KEYS if k in data["on"]]
    for sec in DATA_SECTIONS:
        if isinstance(data.get(sec), dict):
            for k, v in out[sec].items():
                got = data[sec].get(k, v)
                if got is None or isinstance(got, type(v)) or (v is None and isinstance(got, (int, float, dict))):
                    out[sec][k] = got
    out["place"]["dates"] = {k: str((out["place"]["dates"] or {}).get(k) or "") for k in C.PROJECT_SECTION_DATE_KEYS}
    return out


def _has_code(code_raw: Any) -> bool:
    if not code_raw:
        return False
    try:
        from src.projects import code as project_code
        return project_code._has_any(project_code._load(code_raw))
    except Exception:
        return False


def _has_data(data: Dict[str, Any], sec: str) -> bool:
    d = data.get(sec) or {}
    if sec == "build":
        return bool(d.get("parts") or d.get("purchases") or d.get("budget") is not None)
    if sec == "place":
        return bool(d.get("place") or d.get("people") or any(v for k, v in (d.get("dates") or {}).items() if k != "target"))
    if sec == "media":
        return bool(d.get("album_id") or d.get("measurements") or d.get("specs") or d.get("datasheets"))
    return False


def derived_on(data: Dict[str, Any], code_raw: Any) -> List[str]:
    """Sections never chosen: steps, + code / data sections that hold something."""
    have = {"steps"} | ({"code"} if _has_code(code_raw) else set()) | {s for s in DATA_SECTIONS if _has_data(data, s)}
    return [k for k in C.PROJECT_SECTION_KEYS if k in have]


def on_of(row) -> List[str]:
    """Sections on for a ``Project`` row (no DB read)."""
    data = _load(getattr(row, "sections", None))
    return list(data["on"]) if data["on"] is not None else derived_on(data, getattr(row, "code", None))


def place_of(row) -> Optional[Dict[str, str]]:
    """Place and time place ``{"id", "name"}`` when that section is on and a place is set (no DB read)."""
    data = _load(getattr(row, "sections", None))
    on = data["on"] if data["on"] is not None else derived_on(data, getattr(row, "code", None))
    ref = data["place"].get("place") if "place" in on else None
    return {"id": ref["id"], "name": ref.get("name", "")} if isinstance(ref, dict) and ref.get("id") else None


def dates_of(row) -> Dict[str, str]:
    """Place and time dates ``{start, target, done}`` when that section is on, else the card's target alone (no DB
    read)."""
    data = _load(getattr(row, "sections", None))
    on = data["on"] if data["on"] is not None else derived_on(data, getattr(row, "code", None))
    dates = data["place"]["dates"]
    return dict(dates) if "place" in on else {"target": dates["target"]}


def _row_of(db, owner: Optional[str], pid: str, *, write: bool):
    from src.projects import store as projects
    row = projects._row(db, owner or "", pid, statuses=(projects.ACTIVE, projects.ARCHIVED))
    if write:
        projects._writable(row)
    return row


def _wrap(fn):
    def inner(*a, **kw):
        from src.projects import store as projects
        try:
            return fn(*a, **kw)
        except projects.ProjectError as exc:
            raise SectionError(str(exc), exc.status)
    inner.__name__, inner.__doc__ = fn.__name__, fn.__doc__
    return inner


def _read(owner: Optional[str], pid: str):
    from src.projects import store as projects
    db = projects._db()
    try:
        row = _row_of(db, owner, pid, write=False)
        return _load(row.sections), row.code, row.name
    finally:
        db.close()


def build_totals(build: Dict[str, Any]) -> Dict[str, Any]:
    planned = sum((p.get("price") or 0) * (p.get("qty") or 0) for p in build.get("parts") or [])
    spent = sum(p.get("cost") or 0 for p in build.get("purchases") or [])
    budget = build.get("budget")
    r = lambda x: round(x, 2) if isinstance(x, float) else x  # noqa: E731
    return {"budget": budget, "planned": r(planned), "spent": r(spent),
            "left": None if budget is None else r(budget - spent), "currency": build.get("currency") or "",
            "parts": {s: sum(1 for p in build.get("parts") or [] if p.get("state") == s)
                      for s in C.PROJECT_SECTION_PART_STATES}}


def _view(data: Dict[str, Any], code_raw: Any, owner: Optional[str], pid: str, name: str) -> Dict[str, Any]:
    on = list(data["on"]) if data["on"] is not None else derived_on(data, code_raw)
    _fresh_names(data, owner)
    return {"on": on, "chosen": data["on"] is not None, "build": data["build"], "place": data["place"],
            "media": data["media"], "totals": build_totals(data["build"]),
            "pages": {s: rel for s, rel in mirror_pages(owner, pid).items() if _has_data(data, s)}}


def _fresh_names(data: Dict[str, Any], owner: Optional[str]) -> None:
    """Entity names as they are now (renames show); a deleted entity keeps its last name."""
    refs = [r for r in ([p.get("supplier") for p in data["build"]["parts"]]
                        + [p.get("supplier") for p in data["build"]["purchases"]]
                        + [data["place"]["place"]] + [p.get("entity") for p in data["place"]["people"]]) if r]
    if not refs:
        return
    try:
        from src.entities import store as ents
        now = ents.get_entities(owner or "", [r["id"] for r in refs])
    except Exception:
        return
    for r in refs:
        hit = now.get(r.get("id"))
        r["missing"] = hit is None
        if hit:
            r["name"] = hit.get("name") or r.get("name", "")


@_wrap
def get_data(owner: Optional[str], pid: str) -> Dict[str, Any]:
    data, code_raw, name = _read(owner, pid)
    return _view(data, code_raw, owner, pid, name)


@_wrap
def sections(owner: Optional[str], pid: str) -> set:
    data, code_raw, _ = _read(owner, pid)
    return set(data["on"] if data["on"] is not None else derived_on(data, code_raw))


def _write(owner: Optional[str], pid: str, change, *, mirror: Iterable[str] = ()) -> Dict[str, Any]:
    from src.projects import store as projects
    with _LOCK:
        db = projects._db()
        try:
            row = _row_of(db, owner, pid, write=True)
            data = _load(row.sections)
            change(data, row)
            row.sections = json.dumps(data, separators=(",", ":"))
            code_raw, name = row.code, row.name
            db.commit()
        finally:
            db.close()
        for sec in mirror:  # under the lock: a later change never lands before an earlier one
            write_page(owner, pid, name, sec, data)
    try:
        from src.projects import events
        events.publish(str(owner or "").strip(), pid, "sections")
    except Exception:
        logger.debug("project ping skipped", exc_info=True)
    return _view(data, code_raw, owner, pid, name)


@_wrap
def set_sections(owner: Optional[str], pid: str, on: Any) -> Dict[str, Any]:
    keys = _on(on)

    def change(data, _db_row):
        data["on"] = keys
    return _write(owner, pid, change, mirror=[s for s in DATA_SECTIONS if s in keys])


@_wrap
def apply_template(owner: Optional[str], pid: str, name: Any) -> Dict[str, Any]:
    tpl = str(name or "").strip().lower()
    if tpl not in C.PROJECT_SECTION_TEMPLATES:
        raise SectionError(f"Template is one of {', '.join(C.PROJECT_SECTION_TEMPLATES)}.")
    return set_sections(owner, pid, C.PROJECT_SECTION_TEMPLATES[tpl])


@_wrap
def update_section(owner: Optional[str], pid: str, section: Any, *, fields: Any = None, table: Any = None,
                   rows: Any = None, remove: Any = None, by: str = "user") -> Dict[str, Any]:
    sec = str(section or "").strip().lower()
    if sec not in DATA_SECTIONS:
        raise SectionError(f"Section with data is one of {', '.join(DATA_SECTIONS)} (code: the Code section).")
    if fields is not None and not isinstance(fields, dict):
        raise SectionError("fields must be an object.")
    tbl = str(table or "").strip().lower()
    if (rows or remove) and tbl not in TABLES[sec]:
        raise SectionError(f"{sec} tables: {', '.join(TABLES[sec])}.")
    if rows is not None and not isinstance(rows, list):
        rows = [rows]
    if remove is not None and not isinstance(remove, list):
        remove = [remove]
    if not fields and not rows and not remove:
        raise SectionError("Nothing to change: give fields, or table with rows / remove.")
    staged_fields = fields or {}

    def change(data, _db_row):
        cur = data[sec]
        if staged_fields:
            data[sec] = cur = _fields(sec, staged_fields, cur, owner)
        if tbl:
            items = list(cur.get(tbl) or [])
            by_id = {r.get("id"): i for i, r in enumerate(items)}
            gone = {str(x) for x in remove or []}
            unknown = gone - set(by_id)
            if unknown:
                raise SectionError(f"{tbl}: no row {', '.join(sorted(unknown))}.")
            for r in rows or []:
                rid = str(r.get("id") or "") if isinstance(r, dict) else ""
                if rid:
                    if rid not in by_id:
                        raise SectionError(f"{tbl}: no row {rid} (leave id out to add one).")
                    items[by_id[rid]] = _row(tbl, {k: v for k, v in r.items() if k != "id"}, items[by_id[rid]], owner)
                else:
                    items.append(_row(tbl, r, None, owner))
                    by_id[items[-1]["id"]] = len(items) - 1
            items = [r for r in items if r.get("id") not in gone]
            cap = C.PROJECT_SECTION_MAX_PEOPLE if tbl == "people" else C.PROJECT_SECTION_MAX_ROWS
            if len(items) > cap:
                raise SectionError(f"{tbl}: at most {cap} rows.")
            cur[tbl] = items
        if data["on"] is not None and sec not in data["on"]:
            data["on"] = [k for k in C.PROJECT_SECTION_KEYS if k in set(data["on"]) | {sec}]
    return _write(owner, pid, change, mirror=[sec])


@_wrap
def set_target(owner: Optional[str], pid: str, day: Any) -> None:
    """Target date from the card ("" clears); Place and time shows the same one and stays on or off."""
    value = _day(day, "Target date")
    data, code_raw, _ = _read(owner, pid)

    def change(data, _db_row):
        data["place"]["dates"]["target"] = value
    shown = data["on"] if data["on"] is not None else derived_on(data, code_raw)
    _write(owner, pid, change, mirror=["place"] if "place" in shown else [])


@_wrap
def raw(owner: Optional[str], pid: str) -> Optional[str]:
    """Stored JSON (undo snapshot)."""
    from src.projects import store as projects
    db = projects._db()
    try:
        return _row_of(db, owner, pid, write=False).sections
    finally:
        db.close()


@_wrap
def restore(owner: Optional[str], pid: str, before: Optional[str], after: Optional[str]) -> None:
    """Put the ``before`` snapshot back while the data is still ``after``; mirror pages follow."""
    def change(data, db_row):
        if _load(db_row.sections) != _load(after):
            raise SectionError("The project's sections changed since.", 409)
        data.clear()
        data.update(_load(before))
    old, new = _load(before), _load(after)
    _write(owner, pid, change, mirror=[s for s in DATA_SECTIONS if old[s] != new[s]])


@_wrap
def link_album(owner: Optional[str], pid: str) -> Dict[str, Any]:
    """Media: the project's Gallery album (made, named after the project, when none is linked)."""
    view = get_data(owner, pid)
    if view["media"].get("album_id"):
        return view
    from src.projects import store as projects
    from core import database
    from src.gallery import albums
    name = projects.get(owner, pid, detail=False)["name"]
    with database.SessionLocal() as db:
        try:
            aid = albums.create_album(db, owner or None, name, f"Project {name}").id
        except albums.AlbumError as exc:
            raise SectionError(str(exc), exc.status)
    return update_section(owner, pid, "media", fields={"album_id": aid})


# ── wiki mirror ───────────────────────────────────────────────────────────

def mirror_pages(owner: Optional[str], pid: str, spot: Optional[str] = None) -> Dict[str, str]:
    """{section: path} of this project's mirror pages in its spot (by ``project_section`` / ``project_id``)."""
    from src.projects import spot as project_spot
    from src.vault import store as vs
    folder = project_spot.spot_path(owner, pid) if spot is None else spot
    if not folder or not vs.enabled():
        return {}
    from core.database import VaultPage, startswith
    from core.jsonutil import loads_or
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage.path, VaultPage.frontmatter), VaultPage.owner, owner or None) \
            .filter(startswith(VaultPage.path, folder + "/"), VaultPage.frontmatter.like('%"project_section"%')).all()
    except Exception:
        rows = []
    finally:
        sess.close()
    out: Dict[str, str] = {}
    for path, fm in sorted(rows, key=lambda r: r[0] or ""):
        fm = loads_or(fm, {}) or {}
        sec = str(fm.get("project_section") or "")
        if sec in DATA_SECTIONS and str(fm.get("project_id") or "") == pid and sec not in out \
                and "/" not in path[len(folder) + 1:]:
            out[sec] = path
    return out


def _money(x: Any, cur: str) -> str:
    if x is None:
        return ""
    return f"{x:,.2f}".rstrip("0").rstrip(".") + (f" {cur}" if cur else "") if isinstance(x, float) \
        else f"{x}" + (f" {cur}" if cur else "")


def _cell(text: Any) -> str:
    return str(text if text is not None else "").replace("|", "/").replace("\n", " ").strip()


def _ent(ref: Optional[Dict[str, str]]) -> str:
    return f"[[{ref['name']}]]" if ref and ref.get("name") else ""


def _link_md(link: Dict[str, str]) -> str:
    label = link.get("label") or ""
    if link["kind"] == "wiki":
        return f"[[{link['path'].removesuffix('.md')}{'|' + label if label else ''}]]"
    if link["kind"] == "url":
        return f"[{label or link['url']}]({link['url']})"
    return f"email {link.get('folder', '')} #{link.get('uid', '')}" + (f" ({label})" if label else "")


def render_page(sec: str, data: Dict[str, Any], name: str) -> str:
    """Readable Markdown of one data section."""
    lines = [f"Section data of project {name}, kept by Outis: edit it in the project; this page is rewritten "
             "on each change and stays when the project is removed.", ""]
    d = data[sec]
    if sec == "build":
        t, cur = build_totals(d), d.get("currency") or ""
        lines += ["## Budget", f"- Budget: {_money(t['budget'], cur) or 'not set'}",
                  f"- Planned (parts): {_money(t['planned'], cur)}", f"- Spent (purchases): {_money(t['spent'], cur)}"]
        if t["left"] is not None:
            lines.append(f"- Left: {_money(t['left'], cur)}")
        lines += ["", "## Parts"]
        if d["parts"]:
            lines += ["| Part | Qty | State | Supplier | Price | Link | Note |", "|---|---|---|---|---|---|---|"]
            lines += [f"| {_cell(p['part'])} | {_cell(p['qty'])} | {p['state']} | {_ent(p.get('supplier'))} | "
                      f"{_money(p.get('price'), cur)} | {p.get('link') or ''} | {_cell(p.get('note'))} |"
                      for p in d["parts"]]
        else:
            lines.append("(none)")
        lines += ["", "## Purchases"]
        if d["purchases"]:
            lines += ["| Order | Cost | Supplier | Date | Delivery | Links | Note |", "|---|---|---|---|---|---|---|"]
            lines += [f"| {_cell(p['order'])} | {_money(p.get('cost'), cur)} | {_ent(p.get('supplier'))} | "
                      f"{p.get('date') or ''} | {(p.get('delivery') or '') + (' (delivered)' if p.get('delivered') else '')} | "
                      f"{_cell(', '.join(_link_md(x) for x in p.get('links') or []))} | {_cell(p.get('note'))} |"
                      for p in d["purchases"]]
        else:
            lines.append("(none)")
    elif sec == "place":
        dates = d.get("dates") or {}
        lines += ["## Where", f"- Place: {_ent(d.get('place')) or 'not set'}", "", "## When"]
        lines += [f"- {k.title()}: {dates.get(k) or '-'}" for k in C.PROJECT_SECTION_DATE_KEYS]
        lines += ["", "## People"]
        lines += [f"- {_ent(p['entity'])}" + (f" - {p['role']}" if p.get("role") else "") for p in d["people"]] \
            or ["(none)"]
    elif sec == "media":
        lines += ["## Photos", f"- Gallery album: {d['album_id'] or 'none'}", "", "## Measurements"]
        if d["measurements"]:
            lines += ["| Name | Value | Unit | Date | Note |", "|---|---|---|---|---|"]
            lines += [f"| {_cell(m['name'])} | {_cell(m['value'])} | {_cell(m['unit'])} | {m.get('date') or ''} | "
                      f"{_cell(m.get('note'))} |" for m in d["measurements"]]
        else:
            lines.append("(none)")
        lines += ["", "## Specs", d.get("specs") or "(none)", "", "## Datasheets"]
        lines += [f"- [[{x['path'].removesuffix('.md')}|{x['title']}]]" for x in d["datasheets"]] or ["(none)"]
    return "\n".join(lines).rstrip() + "\n"


def _free_rel(root, folder: str, title: str) -> str:
    """``<folder>/<title>.md``, else ``<title> 2.md`` ... (a page of the user's holds the name)."""
    from src.vault import store as vs
    return vs.rel_path(root, vs._unique(vs.confine(root, f"{folder}/{title}.md")))


def write_page(owner: Optional[str], pid: str, name: str, sec: str, data: Dict[str, Any]) -> Optional[str]:
    """Mirror one data section into the project's wiki spot (best effort; never raises). Writes only its own
    page (``project_section`` / ``project_id``); a page of that name that isn't one = a free name. A mirror edited
    by hand keeps its text in a sibling page, named in a note on top. Empty and no page: skip."""
    if sec not in DATA_SECTIONS:
        return None
    try:
        from src.projects import spot as project_spot
        from src.vault import editor, history as vault_history, store as vs, trust as vault_trust
        if not vs.enabled():
            return None
        folder = project_spot.spot_path(owner, pid)
        rel = mirror_pages(owner, pid, folder).get(sec) if folder else None
        if not rel and not _has_data(data, sec):
            return None
        if not folder:
            folder = project_spot.ensure_spot(owner, pid, name)
            if not folder:
                return None
        root = vs.owner_root(owner or None, create=True)
        body = render_page(sec, data, name)
        title = C.PROJECT_SECTION_PAGES[sec]
        with vault_history.actor("system", reason="project", trust=vault_trust.APP):
            if rel:
                raw = (root / rel).read_bytes()
                old = vs.split_frontmatter(raw.decode("utf-8", errors="replace"))[1]
                if old.strip() == body.strip():
                    return rel
                if vault_trust.level_of_path(owner or None, rel) != vault_trust.APP:
                    from core.timefmt import user_today
                    keep = _free_rel(root, folder, f"{title} - edits {user_today()}")
                    with vault_history.actor("system", reason="project", trust=vault_trust.level_of_path(
                            owner or None, rel)):
                        editor.create_page(owner or None, folder, keep.rsplit("/", 1)[-1][:-3], old, {})
                    body = (f"Edits made here by hand on this page were kept in [[{keep[:-3]}]] (the page is "
                            "rewritten from the project's data).\n\n") + body
                editor.save_page(owner or None, rel, body=body, base_hash=vs._hash(raw), view=False)
            else:
                rel = _free_rel(root, folder, title)
                editor.create_page(owner or None, folder, rel.rsplit("/", 1)[-1][:-3], body,
                                   {"project_section": sec, "project_id": pid})
        return rel
    except Exception:
        logger.warning("project %s: %s page not written", pid, sec, exc_info=True)
        return None


# ── agent context ─────────────────────────────────────────────────────────

def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def context_lines(owner: Optional[str], pid: str, raw: Any, code_raw: Any = None) -> List[str]:
    """Compact Sections block for the project context."""
    data = _load(raw)
    on = data["on"] if data["on"] is not None else derived_on(data, code_raw)
    words = [C.PROJECT_SECTION_WORDS[k] for k in on]
    lines = [f"Sections on: {', '.join(words) or 'none'} (+ Log); data: manage_project sections / update_section."]
    if "build" in on and _has_data(data, "build"):
        t, cur = build_totals(data["build"]), data["build"].get("currency") or ""
        n = t["parts"]
        lines.append(f"- Build: {_count(len(data['build']['parts']), 'part')} ({n['need']} need, {n['ordered']} ordered, "
                     f"{n['have']} have); spent {_money(t['spent'], cur) or 0}"
                     + (f" of {_money(t['budget'], cur)}" if t["budget"] is not None else ""))
    if "place" in on and _has_data(data, "place"):
        p, dates = data["place"], data["place"]["dates"]
        bits = ([f"at {p['place']['name']}"] if p.get("place") else []) + \
            [f"{k} {dates[k]}" for k in C.PROJECT_SECTION_DATE_KEYS if dates.get(k)] + \
            ([f"{len(p['people'])} {'person' if len(p['people']) == 1 else 'people'}"] if p["people"] else [])
        lines.append("- Place and time: " + ", ".join(bits))
    if "media" in on and _has_data(data, "media"):
        m = data["media"]
        lines.append(f"- Media: {_count(len(m['measurements']), 'measurement')}, "
                     f"{_count(len(m['datasheets']), 'datasheet')}"
                     + (", album linked" if m.get("album_id") else "") + (", specs written" if m.get("specs") else ""))
    return lines
