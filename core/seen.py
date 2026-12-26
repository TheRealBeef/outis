"""Seen service ("New" since you looked).

One table (``seen_marks``), one list registry. Features register a list with a provider; this module
keeps per-owner cutoffs and per-item marks and says which items are new or changed.

Provider: ``provider(owner, since) -> [{"id", "at": epoch|None, "fp"?, "snap"?}]`` = items that may be new:
anything with ``at > since``, plus (small lists without ``at``) every current item.

Rules:
- first read of a list for an owner sets its cutoff to now and marks the items listed then (baseline);
- ``fp`` defaults to sha1(json(snap)), with no snap to str(at);
- no mark and (``at`` None or ``at > cutoff``) -> "new"; a mark with another fp -> "changed" (+ diff); else none;
- a time-only mark (fp and snap "", a view the list could not look up) -> "changed" once ``at`` passes it.

Views (``viewed``): the user opened an item. The mark becomes the item as opened (so "What changed" diffs against
the version you last opened, not the cutoff) and ``viewed_at`` keeps when; Mark all / baselines never set it.
``since_viewed`` = items changed after your last view (automation context "since you last looked").
"""
from __future__ import annotations

import difflib
import hashlib
import json
import logging
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional

from core import hooks
from core.lru import LRU
from src.constants import SEEN_DIFF_LINES, SEEN_MARK_ALL_MAX, SEEN_SNAPSHOT_CHARS, SEEN_UNDO_KEEP

logger = logging.getLogger(__name__)

NEW = "new"
CHANGED = "changed"
LIST_ROW = ""
PING_WHAT = "seen"

_LISTS: Dict[str, Dict[str, Any]] = {}
_LOCK = threading.Lock()
_UNDO = LRU(SEEN_UNDO_KEEP)


class UnknownList(KeyError):
    """No list registered under that key."""


def register_list(key: str, provider: Callable[[str, float], Iterable[dict]], *, area: str,
                  lookup: Optional[Callable[[str, List[str]], Iterable[dict]]] = None, counted: bool = True) -> None:
    """Register list ``key``; ``area`` = live-feed area pinged when its marks change. Re-register replaces.

    ``lookup(owner, ids) -> items`` (provider shape, plus ``title``) = those items as they are now (views of
    items the provider does not list); ``counted=False`` = views only, left out of ``counts``.
    """
    key = str(key or "").strip()
    if not key:
        raise ValueError("list key required")
    with _LOCK:
        _LISTS[key] = {"provider": provider, "area": str(area or key), "lookup": lookup, "counted": bool(counted)}


def unregister_list(key: str) -> None:
    with _LOCK:
        _LISTS.pop(str(key or ""), None)


def lists() -> Dict[str, str]:
    """{key: area} of registered lists."""
    with _LOCK:
        return {k: v["area"] for k, v in _LISTS.items()}


def counted(key: str) -> bool:
    with _LOCK:
        entry = _LISTS.get(str(key or ""))
    return bool(entry and entry.get("counted", True))


def known(key: str) -> bool:
    with _LOCK:
        return str(key or "") in _LISTS


def _entry(key: str) -> Dict[str, Any]:
    with _LOCK:
        entry = _LISTS.get(str(key or ""))
    if entry is None:
        raise UnknownList(key)
    return entry


def _now() -> float:
    return time.time()


def _owner(owner: Any) -> str:
    return str(owner or "")


def _epoch(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    try:
        text = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    except (TypeError, ValueError):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None


def _field_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple, set)):
        return "\n".join(_field_text(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return str(value)


def _norm_snap(snap: Any) -> Optional[Dict[str, str]]:
    """Snap as {field: text}; lists = one line per entry."""
    if not isinstance(snap, dict):
        return None
    return {str(k): _field_text(v) for k, v in snap.items()}


def _dump(snap: Dict[str, str]) -> str:
    return json.dumps(snap, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _clip_snap(snap: Dict[str, str], limit: Optional[int] = None) -> Dict[str, str]:
    """Longest fields cut first until the JSON fits ``limit`` (default SEEN_SNAPSHOT_CHARS)."""
    limit = SEEN_SNAPSHOT_CHARS if limit is None else limit
    out = dict(snap)
    for _ in range(len(out) * 4 + 4):
        over = len(_dump(out)) - limit
        if over <= 0:
            return out
        field = max(out, key=lambda k: len(out[k]), default=None)
        if field is None or not out[field]:
            break
        text = out[field]
        out[field] = text[:max(0, len(text) - over - 1)] + "…" if len(text) > 1 else ""
    while out and len(_dump(out)) > limit:
        out.pop(max(out, key=lambda k: len(k) + len(out[k])))
    return out


def _fp_of(item: dict, snap: Optional[Dict[str, str]], at: Optional[float]) -> str:
    fp = item.get("fp")
    if fp not in (None, ""):
        return str(fp)[:200]
    if snap is not None:
        return hashlib.sha1(_dump(snap).encode("utf-8")).hexdigest()
    return "" if at is None else repr(float(at))


def _normalise(item: Any) -> Optional[dict]:
    if not isinstance(item, dict) or item.get("id") in (None, ""):
        return None
    at = _epoch(item.get("at"))
    snap = _norm_snap(item.get("snap"))
    return {"id": str(item["id"])[:300], "at": at, "fp": _fp_of(item, snap, at), "snap": snap}


def _provided(key: str, owner: str, since: float) -> List[dict]:
    """Normalised provider items (deduped by id, last wins); a failing provider = none."""
    provider = _entry(key)["provider"]
    try:
        raw = list(provider(owner, since) or [])
    except Exception as exc:
        logger.warning("seen list %s provider failed: %s", key, exc)
        return []
    out: Dict[str, dict] = {}
    for item in raw:
        norm = _normalise(item)
        if norm is not None:
            out[norm["id"]] = norm
    return list(out.values())


def _diff(before: Optional[Dict[str, str]], after: Optional[Dict[str, str]]) -> List[dict]:
    """[{field, before, after, lines?}]; lines = unified diff (long / multi-line text), capped."""
    if not before or after is None:
        return []
    out = []
    for field in sorted(set(before) | set(after)):
        a, b = before.get(field, ""), after.get(field, "")
        if a == b:
            continue
        row = {"field": field, "before": a, "after": b}
        if "\n" in a or "\n" in b:
            lines = list(difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=2))[2:]
            if len(lines) > SEEN_DIFF_LINES:
                lines = lines[:SEEN_DIFF_LINES] + [f"… {len(lines) - SEEN_DIFF_LINES} more lines"]
            row["lines"] = lines
        out.append(row)
    return out


def _load_snap(text: str) -> Optional[Dict[str, str]]:
    if not text:
        return None
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _publish(owner: str, key: str) -> None:
    try:
        area = _entry(key)["area"]
    except UnknownList:
        return
    hooks.run("live.publish", owner, area, [key], PING_WHAT, phone=True)


def _db():
    from core.database import SeenMark, get_db_session
    return SeenMark, get_db_session


def _marks(session, owner: str, key: str) -> Dict[str, dict]:
    """{item_id: {item_id, fp, snap, seen_at}} (plain dicts: usable after the session closes)."""
    SeenMark, _ = _db()
    rows = session.query(SeenMark).filter(SeenMark.owner == owner, SeenMark.list_key == key).all()
    return {r.item_id: {"item_id": r.item_id, "fp": r.fp, "snap": r.snap, "seen_at": r.seen_at,
                        "viewed_at": r.viewed_at} for r in rows}


def _put(session, owner: str, key: str, item_id: str, fp: str, snap: Optional[Dict[str, str]], at: float,
         viewed: Optional[float] = None) -> None:
    """Upsert a mark; ``viewed`` sets viewed_at (else an existing one is kept)."""
    SeenMark, _ = _db()
    row = session.get(SeenMark, (owner, key, item_id))
    text = _dump(_clip_snap(snap)) if snap is not None else ""
    if row is None:
        session.add(SeenMark(owner=owner, list_key=key, item_id=item_id, fp=fp or "", snap=text, seen_at=at,
                             viewed_at=viewed))
    else:
        row.fp, row.snap, row.seen_at = fp or "", text, at
        if viewed is not None:
            row.viewed_at = viewed


def _ensure_baseline(owner: str, key: str) -> float:
    """Cutoff of ``key`` for ``owner``; the first read sets it to now and marks the items listed."""
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        row = session.get(SeenMark, (owner, key, LIST_ROW))
        if row is not None:
            return float(row.seen_at)
    now = _now()
    items = _provided(key, owner, now)
    try:
        with get_db_session() as session:
            row = session.get(SeenMark, (owner, key, LIST_ROW))
            if row is not None:
                return float(row.seen_at)
            session.add(SeenMark(owner=owner, list_key=key, item_id=LIST_ROW, fp="", snap="", seen_at=now))
            for item in _newest(items)[:SEEN_MARK_ALL_MAX]:
                _put(session, owner, key, item["id"], item["fp"], item["snap"], now)
    except Exception:
        with get_db_session() as session:
            row = session.get(SeenMark, (owner, key, LIST_ROW))
            if row is None:
                raise
            return float(row.seen_at)
    return now


def _newest(items: List[dict]) -> List[dict]:
    return sorted(items, key=lambda i: (i["at"] is not None, -(i["at"] or 0.0)))


def _time_only(mark) -> bool:
    return not mark["fp"] and not mark["snap"]


def _state_of(item: dict, mark, cutoff: float) -> Optional[dict]:
    if mark is not None:
        if _time_only(mark):
            changed = item["at"] is not None and item["at"] > float(mark["seen_at"] or 0.0)
            return {"state": CHANGED, "diff": []} if changed else None
        if mark["fp"] == item["fp"]:
            return None
        return {"state": CHANGED, "diff": _diff(_load_snap(mark["snap"]), item["snap"])}
    if item["at"] is None or item["at"] > cutoff:
        return {"state": NEW}
    return None


def since(owner: Any, key: str) -> float:
    """Cutoff of list ``key`` for ``owner`` (epoch); the first read sets the baseline."""
    owner = _owner(owner)
    _entry(key)
    return _ensure_baseline(owner, key)


def state(owner: Any, key: str) -> dict:
    """{since, count, items: [{id, state, diff?}]} (only new / changed items)."""
    owner = _owner(owner)
    _entry(key)
    cutoff = _ensure_baseline(owner, key)
    items = _provided(key, owner, cutoff)
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        marks = _marks(session, owner, key)
    out = []
    for item in _newest(items):
        st = _state_of(item, marks.get(item["id"]), cutoff)
        if st is None:
            continue
        row = {"id": item["id"], "state": st["state"]}
        if st["state"] == CHANGED:
            row["diff"] = st["diff"]
        out.append(row)
    return {"since": cutoff, "count": len(out), "items": out}


def annotate(owner: Any, key: str, rows: List[Any], *, id_of: Optional[Callable[[Any], Any]] = None,
             at_of: Optional[Callable[[Any], Any]] = None, snap_of: Optional[Callable[[Any], Any]] = None,
             fp_of: Optional[Callable[[Any], Any]] = None) -> List[Any]:
    """Rows (dicts, changed in place) gain ``seen_state`` ("new" / "changed" / None) and ``seen_diff``.

    Defaults: id = row["id"], at = row.get("at"), no snap (fp = at). Rows without an id get None.
    """
    owner = _owner(owner)
    _entry(key)
    cutoff = _ensure_baseline(owner, key)
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        marks = _marks(session, owner, key)
    id_of = id_of or (lambda r: r.get("id"))
    at_of = at_of or (lambda r: r.get("at"))
    for row in rows:
        item = {"id": id_of(row), "at": at_of(row)}
        if snap_of is not None:
            item["snap"] = snap_of(row)
        if fp_of is not None:
            item["fp"] = fp_of(row)
        norm = _normalise(item)
        st = _state_of(norm, marks.get(norm["id"]), cutoff) if norm else None
        row["seen_state"] = st["state"] if st else None
        row["seen_diff"] = st.get("diff", []) if st else []
    return rows


def mark(owner: Any, key: str, items: Iterable[Any]) -> int:
    """Mark items seen (opened). ``items``: ids, or {id, at?, fp?, snap?} when the caller knows them.

    A bare id takes fp / snap from the provider; an id it does not list (not new, not changed) is skipped.
    Returns how many were stored.
    """
    owner = _owner(owner)
    _entry(key)
    cutoff = _ensure_baseline(owner, key)
    given: Dict[str, dict] = {}
    bare: List[str] = []
    for it in items or []:
        if isinstance(it, dict):
            norm = _normalise(it)
            if norm:
                given[norm["id"]] = norm
        elif it not in (None, ""):
            bare.append(str(it)[:300])
    if bare:
        listed = {i["id"]: i for i in _provided(key, owner, cutoff)}
        for item_id in bare:
            if item_id in listed and item_id not in given:
                given[item_id] = listed[item_id]
    if not given:
        return 0
    now = _now()
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        for item in given.values():
            _put(session, owner, key, item["id"], item["fp"], item["snap"], now)
    _publish(owner, key)
    return len(given)


def mark_all(owner: Any, key: str) -> dict:
    """Cutoff = now; mark every listed item (newest SEEN_MARK_ALL_MAX); drop marks of items not listed.

    Returns {undo, marked, since}; ``undo`` restores the marks as they were.
    """
    owner = _owner(owner)
    _entry(key)
    cutoff = _ensure_baseline(owner, key)
    items = _newest(_provided(key, owner, cutoff))[:SEEN_MARK_ALL_MAX]
    now = _now()
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        before = list(_marks(session, owner, key).values())
        session.query(SeenMark).filter(SeenMark.owner == owner, SeenMark.list_key == key).delete(
            synchronize_session=False)
        session.add(SeenMark(owner=owner, list_key=key, item_id=LIST_ROW, fp="", snap="", seen_at=now))
        session.flush()
        looked = {r["item_id"]: r["viewed_at"] for r in before}
        for item in items:
            _put(session, owner, key, item["id"], item["fp"], item["snap"], now, viewed=looked.get(item["id"]))
        listed = {item["id"] for item in items}
        for r in before:
            if r["viewed_at"] is not None and r["item_id"] != LIST_ROW and r["item_id"] not in listed:
                session.add(SeenMark(owner=owner, list_key=key, item_id=r["item_id"], fp=r["fp"], snap=r["snap"],
                                     seen_at=r["seen_at"], viewed_at=r["viewed_at"]))
    token = secrets.token_urlsafe(12)
    _UNDO.put(token, {"owner": owner, "key": key, "rows": before, "ids": None})
    _publish(owner, key)
    return {"undo": token, "marked": len(items), "since": now}


def mark_undoable(owner: Any, key: str, ids: Iterable[Any]) -> dict:
    """``mark`` of ids the user picked (a row, a folder): {undo, marked}; ``undo`` restores those marks only."""
    owner = _owner(owner)
    ids = {str(i)[:300] for i in ids or [] if i not in (None, "", LIST_ROW)}
    _ensure_baseline(owner, key)
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        before = [m for i, m in _marks(session, owner, key).items() if i in ids]
    marked = mark(owner, key, ids)
    token = secrets.token_urlsafe(12)
    _UNDO.put(token, {"owner": owner, "key": key, "rows": before, "ids": sorted(ids)})
    return {"undo": token if marked else None, "marked": marked}


def undo(owner: Any, key: str, token: str) -> bool:
    """Put back the marks a mark_all / mark_undoable replaced; False when the token is unknown / not this owner's
    list."""
    owner = _owner(owner)
    _entry(key)
    saved = _UNDO.get(str(token or ""))
    if not saved or saved["owner"] != owner or saved["key"] != key:
        return False
    _UNDO.pop(str(token))
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        rows = session.query(SeenMark).filter(SeenMark.owner == owner, SeenMark.list_key == key).all()
        only = None if saved["ids"] is None else set(saved["ids"])
        for row in rows:
            if only is None or row.item_id in only:
                session.delete(row)
        session.flush()
        for r in saved["rows"]:
            session.add(SeenMark(owner=owner, list_key=key, item_id=r["item_id"], fp=r["fp"], snap=r["snap"],
                                 seen_at=r["seen_at"], viewed_at=r.get("viewed_at")))
    _publish(owner, key)
    return True


def _looked_up(key: str, owner: str, ids: List[str]) -> Dict[str, dict]:
    """{id: normalised item (+ title)} from the list's lookup; none / failing lookup = {}."""
    fn = _entry(key).get("lookup")
    if fn is None or not ids:
        return {}
    try:
        raw = list(fn(owner, list(ids)) or [])
    except Exception as exc:
        logger.warning("seen list %s lookup failed: %s", key, exc)
        return {}
    out: Dict[str, dict] = {}
    for item in raw:
        norm = _normalise(item)
        if norm is not None:
            norm["title"] = str(item.get("title") or "")[:200]
            out[norm["id"]] = norm
    return out


def viewed(owner: Any, key: str, ids: Iterable[Any]) -> int:
    """The user opened these items now. Each mark becomes the item as it is (lookup, else the provider's row) and
    ``viewed_at`` = now. Lists with a lookup skip unknown ids; without one, an unlisted id gets a time-only
    mark (or keeps its mark). Returns the count stored."""
    owner = _owner(owner)
    _entry(key)
    wanted = list(dict.fromkeys(str(i)[:300] for i in ids or [] if i not in (None, "")))
    if not wanted:
        return 0
    cutoff = _ensure_baseline(owner, key)
    has_lookup = _entry(key).get("lookup") is not None
    found = _looked_up(key, owner, wanted)
    missing = [i for i in wanted if i not in found]
    if missing:
        listed = {i["id"]: i for i in _provided(key, owner, cutoff)}
        found.update({i: listed[i] for i in missing if i in listed})
    now = _now()
    SeenMark, get_db_session = _db()
    stored = 0
    with get_db_session() as session:
        for item_id in wanted:
            item = found.get(item_id)
            if item is not None:
                _put(session, owner, key, item_id, item["fp"], item["snap"], now, viewed=now)
                stored += 1
                continue
            if has_lookup:
                continue
            stored += 1
            row = session.get(SeenMark, (owner, key, item_id))
            if row is None:
                session.add(SeenMark(owner=owner, list_key=key, item_id=item_id, fp="", snap="", seen_at=now,
                                     viewed_at=now))
            else:
                row.viewed_at = now
    if stored:
        _publish(owner, key)
    return stored


def last_viewed(owner: Any, key: str, ids: Optional[Iterable[Any]] = None) -> Dict[str, float]:
    """{item id: when the user last opened it} (only items opened at least once)."""
    owner = _owner(owner)
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        q = session.query(SeenMark.item_id, SeenMark.viewed_at).filter(
            SeenMark.owner == owner, SeenMark.list_key == str(key or ""), SeenMark.viewed_at.isnot(None))
        if ids is not None:
            wanted = [str(i)[:300] for i in ids if i not in (None, "")]
            if not wanted:
                return {}
            q = q.filter(SeenMark.item_id.in_(wanted))
        return {i: float(v) for i, v in q.all()}


def since_viewed(owner: Any, keys: Optional[Iterable[str]] = None, *, limit: Optional[int] = None,
                 viewed_after: Optional[float] = None) -> List[dict]:
    """Items the user opened that changed after their last view, newest change first.

    Row: {list, id, title, viewed_at, at, diff}; ``diff`` (as in ``state``) against the version last marked
    seen (the view, or a later Mark all); [] when only the time is known. Lists without a lookup are skipped.
    ``viewed_after``: only items viewed after this epoch (followed lately).
    """
    from src.constants import SEEN_SINCE_VIEWED_MAX, SEEN_SINCE_VIEWED_SCAN
    owner = _owner(owner)
    limit = SEEN_SINCE_VIEWED_MAX if limit is None else max(0, int(limit))
    keys = [k for k in (keys if keys is not None else lists()) if known(k) and _entry(k).get("lookup")]
    SeenMark, get_db_session = _db()
    out: List[dict] = []
    for key in keys:
        with get_db_session() as session:
            q = session.query(SeenMark).filter(SeenMark.owner == owner, SeenMark.list_key == key,
                                               SeenMark.viewed_at.isnot(None))
            if viewed_after is not None:
                q = q.filter(SeenMark.viewed_at > float(viewed_after))
            rows = q.order_by(SeenMark.viewed_at.desc()).limit(SEEN_SINCE_VIEWED_SCAN).all()
            marks = {r.item_id: {"fp": r.fp, "snap": r.snap, "seen_at": float(r.seen_at or 0.0),
                                 "viewed_at": float(r.viewed_at)} for r in rows}
        if not marks:
            continue
        current = _looked_up(key, owner, list(marks))
        for item_id, mark in marks.items():
            item = current.get(item_id)
            if item is None:
                continue
            by_time = item["at"] is not None and item["at"] > mark["viewed_at"]
            by_content = not _time_only(mark) and mark["fp"] != item["fp"]
            if not (by_time or by_content):
                continue
            diff = [] if _time_only(mark) else _diff(_load_snap(mark["snap"]), item["snap"])
            out.append({"list": key, "id": item_id, "title": item.get("title") or item_id,
                        "viewed_at": mark["viewed_at"], "at": item["at"], "diff": diff})
    out.sort(key=lambda r: -(r["at"] or r["viewed_at"]))
    return out[:limit]


def counts(owner: Any) -> Dict[str, int]:
    """{list key: new + changed count} for every registered list."""
    owner = _owner(owner)
    out = {}
    for key in lists():
        if not counted(key):
            continue
        try:
            out[key] = state(owner, key)["count"]
        except UnknownList:
            continue
        except Exception as exc:
            logger.warning("seen count for %s failed: %s", key, exc)
            out[key] = 0
    return out


def marks_of(owner: Any, key: str) -> Dict[str, dict]:
    """{item_id: {fp, seen_at}} of ``owner``'s marks on ``key`` (providers: what was seen, and when)."""
    owner = _owner(owner)
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        return {i: {"fp": m["fp"], "seen_at": float(m["seen_at"] or 0.0)}
                for i, m in _marks(session, owner, key).items() if i != LIST_ROW}


def put_marks(owner: Any, key: str, items: Iterable[Any], *, since: Optional[float] = None) -> int:
    """Providers only: store {id, at?, fp?, snap?} as seen now, no ping, no baseline read.

    For your own writes (the item as it now is) and history baselines (the item as it was when you looked).
    A mark already holding that fp is kept. ``since`` = the cutoff the provider was given: stored only while
    the list's cutoff is still that (a read racing Mark all / Undo stores nothing). Returns how many were stored.
    """
    owner = _owner(owner)
    given: Dict[str, dict] = {}
    for it in items or []:
        norm = _normalise(it)
        if norm:
            given[norm["id"]] = norm
    if not given:
        return 0
    now = _now()
    stored = 0
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        have = _marks(session, owner, key)
        if since is not None:
            cut = have.get(LIST_ROW)
            if cut is None or float(cut["seen_at"]) != float(since):
                return 0
        for item in given.values():
            prior = have.get(item["id"])
            if prior is not None and prior["fp"] == item["fp"]:
                continue
            _put(session, owner, key, item["id"], item["fp"], item["snap"], now)
            stored += 1
    return stored


def move_marks(owner: Any, key: str, moved: Dict[str, tuple]) -> None:
    """Providers only: items whose id changed ({old id: (new id, since when)}) keep their mark; no ping."""
    owner = _owner(owner)
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        rows = {r.item_id: r for r in session.query(SeenMark).filter(
            SeenMark.owner == owner, SeenMark.list_key == key,
            SeenMark.item_id.in_([*moved, *(new for new, _ in moved.values())])).all()}
        carried = [{"item_id": new, "fp": rows[old].fp, "snap": rows[old].snap,
                    "seen_at": max(float(rows[old].seen_at or 0.0), at), "viewed_at": rows[old].viewed_at}
                   for old, (new, at) in moved.items() if old in rows]
        for row in rows.values():
            session.delete(row)
        session.flush()
        for r in carried:
            session.add(SeenMark(owner=owner, list_key=key, **r))


def forget(owner: Any, key: Optional[str] = None) -> None:
    """Drop an owner's marks (one list or all); next read sets a new baseline."""
    owner = _owner(owner)
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        q = session.query(SeenMark).filter(SeenMark.owner == owner)
        if key is not None:
            q = q.filter(SeenMark.list_key == key)
        q.delete(synchronize_session=False)


def forget_items(keys: Iterable[str], item_ids: Iterable[Any], owner: Any = None) -> int:
    """Drop marks of purged items on lists ``keys`` (any owner when ``owner`` is None). Returns rows gone."""
    keys = [str(k) for k in keys or [] if k]
    ids = [str(i)[:300] for i in item_ids or [] if i not in (None, "")]
    if not keys or not ids:
        return 0
    SeenMark, get_db_session = _db()
    with get_db_session() as session:
        q = session.query(SeenMark).filter(SeenMark.list_key.in_(keys), SeenMark.item_id.in_(ids))
        if owner is not None:
            q = q.filter(SeenMark.owner == _owner(owner))
        return int(q.delete(synchronize_session=False) or 0)
