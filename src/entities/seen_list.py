"""Entities "New" = seen list ``entities`` (core/seen.py).

New = an entity that arrived or changed since you looked (``at`` = ``updated_at``; snap = name, kind, summary,
aliases, key fields, facts and relation lines, so "Changed" carries a diff). Entities the assistant found and
you have not accepted (status ``new``) stay in New until accepted (they keep Accept and sort first); auto-accept
is unchanged (store.accept_stale_new).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Set

from core import seen

logger = logging.getLogger(__name__)

SEEN_LIST = "entities"
SEEN_AREA = "entities"
UNACCEPTED = "new"
SNAP_TEXT = ("name", "kind", "summary", "org", "title", "address", "birthday", "notes")
SNAP_LISTS = ("aliases", "emails", "phones", "facts")


def _naive_utc(epoch: float) -> datetime:
    return datetime.fromtimestamp(float(epoch or 0), tz=timezone.utc).replace(tzinfo=None)


def _fact_text(fact: Any) -> str:
    if isinstance(fact, dict):
        return str(fact.get("text") or "")
    return str(fact or "")


def _relation_lines(db, owner: str, ids: List[str]) -> Dict[str, List[str]]:
    """{entity id: sorted "type: other (since to until) note" lines}, both directions."""
    from core.database import EntityIndex, EntityRelIndex
    from src.entities import store as es
    if not ids:
        return {}
    out: Dict[str, List[str]] = {}
    rels = []
    for start in range(0, len(ids), 500):
        part = ids[start:start + 500]
        rels += es._visible(db.query(EntityRelIndex), EntityRelIndex, owner).filter(
            EntityRelIndex.to_id.isnot(None),
            EntityRelIndex.from_id.in_(part) | EntityRelIndex.to_id.in_(part)).all()
    other = {r.to_id for r in rels} | {r.from_id for r in rels}
    names = {}
    other_list = list(other)
    for start in range(0, len(other_list), 500):
        names.update(dict(db.query(EntityIndex.id, EntityIndex.name).filter(
            EntityIndex.id.in_(other_list[start:start + 500])).all()))
    wanted = set(ids)
    for r in rels:
        dates = " to ".join(d for d in (r.since or "", r.until or "") if d)
        for me, them, arrow in ((r.from_id, r.to_id, "→"), (r.to_id, r.from_id, "←")):
            if me not in wanted:
                continue
            line = f"{r.type} {arrow} {names.get(them) or them}"
            if dates:
                line += f" ({dates})"
            if r.note:
                line += f": {r.note}"
            out.setdefault(me, []).append(line)
    return {k: sorted(v) for k, v in out.items()}


def snap_of(entity: Dict[str, Any], relations: Iterable[str] = ()) -> Dict[str, Any]:
    """What a "Changed" diff compares (status left out: Accept is your own step)."""
    snap: Dict[str, Any] = {f: str(entity.get(f) or "") for f in SNAP_TEXT}
    for f in SNAP_LISTS:
        values = entity.get(f) or []
        snap[f] = [_fact_text(v) for v in values] if f == "facts" else [str(v) for v in values]
    fields = entity.get("fields") or {}
    if isinstance(fields, dict):
        for k in sorted(fields):
            snap[f"field_{k}"] = str(fields[k] or "")
    snap["relations"] = list(relations)
    return snap


def _rows(owner: str, since: float, ids: Iterable[str] = ()) -> List[Dict[str, Any]]:
    from core.database import EntityIndex
    from src.entities import store as es
    owner = es.norm_owner(owner)
    with es._session() as db:
        q = es._visible_read(db.query(EntityIndex), EntityIndex, owner).filter(EntityIndex.status != "archived")
        wanted = [str(i) for i in ids if i]
        if wanted:
            q = q.filter(EntityIndex.id.in_(wanted))
        else:
            q = q.filter(EntityIndex.updated_at.isnot(None), EntityIndex.updated_at > _naive_utc(since))
        rows = q.all()
        ents = [es.entity_dict(r) for r in rows]
        rel = _relation_lines(db, owner, [e["id"] for e in ents])
    return [{"id": e["id"], "at": e.get("updated_at"), "snap": snap_of(e, rel.get(e["id"], ()))} for e in ents]


def _provider(owner: str, since: float) -> List[Dict[str, Any]]:
    """Entities updated after ``since`` (not archived)."""
    return _rows(owner, since)


def _lookup(owner: Any, ids: List[str]) -> List[Dict[str, Any]]:
    """Views: these entities as they are now."""
    rows = _rows(owner, 0.0, ids) if ids else []
    return [dict(r, title=(r.get("snap") or {}).get("name") or r["id"]) for r in rows]


def mark_own(owner: Any, entity_ids: Iterable[str]) -> int:
    """Your own edit: the entity as it is now counts as seen (never "Changed" by you)."""
    ids = [str(i) for i in entity_ids if i]
    if not ids:
        return 0
    try:
        return seen.mark(owner, SEEN_LIST, _rows(owner, 0.0, ids))
    except Exception:
        logger.debug("own entity edit not marked seen", exc_info=True)
        return 0


def unaccepted_ids(owner: Any) -> Set[str]:
    from core.database import EntityIndex
    from src.entities import store as es
    owner = es.norm_owner(owner)
    with es._session() as db:
        return {r[0] for r in es._visible(db.query(EntityIndex.id), EntityIndex, owner).filter(
            EntityIndex.status == UNACCEPTED).all()}


def new_ids(owner: Any) -> Set[str]:
    """Ids in Entities > New: arrived / changed since you looked, plus every unaccepted one."""
    ids = {i["id"] for i in seen.state(owner, SEEN_LIST)["items"]}
    try:
        ids |= unaccepted_ids(owner)
    except Exception:
        logger.debug("unaccepted entities not read", exc_info=True)
    return ids


def new_rows(owner: Any, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Entity rows in New, each with ``seen_state`` ("new" / "changed" / None for an unaccepted one seen) and
    ``seen_diff``: unaccepted first, then newest change first."""
    marks = {i["id"]: i for i in seen.state(owner, SEEN_LIST)["items"]}
    out = []
    for r in rows:
        hit = marks.get(r["id"])
        if hit is None and r.get("status") != UNACCEPTED:
            continue
        r["seen_state"] = hit["state"] if hit else None
        r["seen_diff"] = hit.get("diff", []) if hit else []
        out.append(r)
    out.sort(key=lambda r: r.get("updated_at") or "", reverse=True)
    out.sort(key=lambda r: r.get("status") != UNACCEPTED)
    return out


def register() -> None:
    seen.register_list(SEEN_LIST, _provider, area=SEEN_AREA, lookup=_lookup)


register()
