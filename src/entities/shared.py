"""shared-detail links. Entities that share a normalised phone, email, address (or coordinates) or domain are
linked on the map and in the detail view; derived from ``entity_detail_index`` (one row per detail, written
with the entity's index row), never stored as relations. Same kind + same email / phone = merge suggestion
until the user says "Not the same" (``entity_not_same``).
"""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

from src.constants import (
    ENTITY_PHONE_MATCH_DIGITS, ENTITY_PHONE_MIN_DIGITS, ENTITY_PUBLIC_MAIL_DOMAINS, ENTITY_SHARED_GEO_DEGREES,
    ENTITY_SHARED_GROUP_MAX, ENTITY_SHARED_LABELS, ENTITY_SHARED_STRONG,
)
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

_HOST = re.compile(r"^(?=.{4,253}$)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")
_EMAIL = re.compile(r"^[^@\s]+@([^@\s]+\.[^@\s]+)$")
_COORDS = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,; ]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
_PUNCT = re.compile(r"[^\w]+", re.UNICODE)
_SITE_KINDS = ("org", "place", "service", "domain", "group")


# ── normalisers ───────────────────────────────────────────────────────────

def phone_key(value: Any) -> Optional[str]:
    """E.164-ish: digits only, ``00`` = ``+``; national and international forms match on the last digits."""
    text = str(value or "").strip()
    if text.startswith("00"):
        text = text[2:]
    digits = re.sub(r"\D", "", text)
    if len(digits) < ENTITY_PHONE_MIN_DIGITS:
        return None
    return digits[-ENTITY_PHONE_MATCH_DIGITS:]


def email_key(value: Any) -> Optional[str]:
    text = str(value or "").strip().casefold()
    return text if _EMAIL.match(text) else None


def _registrable(host: str) -> Optional[str]:
    host = host.strip(".").casefold()
    if host.startswith("www."):
        host = host[4:]
    if not _HOST.match(host):
        return None
    labels = host.split(".")
    keep = 3 if len(labels) >= 3 and len(labels[-1]) == 2 and len(labels[-2]) <= 3 else 2
    return ".".join(labels[-keep:])


def domain_of_email(value: Any) -> Optional[str]:
    key = email_key(value)
    if not key:
        return None
    dom = _registrable(key.rsplit("@", 1)[1])
    return dom if dom and dom not in ENTITY_PUBLIC_MAIL_DOMAINS else None


def domain_of_url(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text or " " in text:
        return None
    try:
        host = urlparse(text if "://" in text else f"http://{text}").hostname or ""
    except ValueError:
        return None
    dom = _registrable(host)
    return dom if dom and dom not in ENTITY_PUBLIC_MAIL_DOMAINS else None


def address_key(value: Any) -> Optional[str]:
    text = " ".join(_PUNCT.sub(" ", str(value or "").casefold()).split())
    return text if len(text) >= 6 else None


def coords(value: Any) -> Optional[Tuple[float, float]]:
    m = _COORDS.match(str(value or ""))
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def details_of(ent: Dict[str, Any]) -> List[Tuple[str, str, str, Optional[float], Optional[float]]]:
    """(detail, key, shown, lat, lon) of one entity dict; each (detail, key) once."""
    fields = ent.get("fields") if isinstance(ent.get("fields"), dict) else {}
    kind = str(ent.get("kind") or "")
    out: Dict[Tuple[str, str], Tuple[str, str, str, Optional[float], Optional[float]]] = {}

    def add(detail: str, key: Optional[str], shown: Any, lat=None, lon=None) -> None:
        if key is not None and (detail, key) not in out:
            out[(detail, key)] = (detail, key, str(shown or "")[:200], lat, lon)

    emails = list(ent.get("emails") or [])
    account = fields.get("account")
    if isinstance(account, str) and email_key(account):
        emails.append(account)
    for e in emails:
        add("email", email_key(e), e)
        add("domain", domain_of_email(e), domain_of_email(e))
    phones = list(ent.get("phones") or [])
    extra_phones = fields.get("phones")
    phones += extra_phones if isinstance(extra_phones, list) else []
    for p in phones:
        add("phone", phone_key(p), p)
    add("address", address_key(ent.get("address")), ent.get("address"))
    if kind in _SITE_KINDS:
        add("domain", domain_of_url(fields.get("url")), domain_of_url(fields.get("url")))
    if kind == "domain":
        add("domain", domain_of_url(ent.get("name")), domain_of_url(ent.get("name")))
    geo = coords(fields.get("coordinates"))
    if geo:
        add("geo", f"{geo[0]:.5f},{geo[1]:.5f}", fields.get("coordinates"), geo[0], geo[1])
    return list(out.values())


# ── index (caller's session; written with the entity's index row) ─────────

def index_entity(sess, entity_id: str, owner: str, ent: Dict[str, Any]) -> None:
    from core.database import EntityDetail
    sess.query(EntityDetail).filter(EntityDetail.entity_id == entity_id).delete(synchronize_session=False)
    for detail, key, shown, lat, lon in details_of(ent):
        sess.add(EntityDetail(owner=owner or "", entity_id=entity_id, detail=detail, value=key, shown=shown,
                              lat=lat, lon=lon))


def drop_entity(sess, entity_id: str) -> None:
    from core.database import EntityDetail
    sess.query(EntityDetail).filter(EntityDetail.entity_id == entity_id).delete(synchronize_session=False)


_FILLED: set = set()
_FILL_LOCK = threading.Lock()


def _ensure_filled() -> None:
    """Rows indexed before this table existed get their details once per process."""
    import json
    from core import database
    from core.database import EntityDetail, EntityIndex
    key = id(database.engine)
    if key in _FILLED:
        return
    with _FILL_LOCK:
        if key in _FILLED:
            return
        with database.SessionLocal() as sess:
            try:
                have = {i for (i,) in sess.query(EntityDetail.entity_id).distinct().all()}
                n = 0
                for row in sess.query(EntityIndex).all():
                    if row.id in have:
                        continue
                    try:
                        data = loads_or(row.data, {})
                    except ValueError:
                        continue
                    index_entity(sess, row.id, row.owner or "", {**data, "name": row.name, "kind": row.kind})
                    n += 1
                sess.commit()
                _FILLED.add(key)
                if n:
                    logger.debug("Entity details indexed for %d entities", n)
            except Exception:
                sess.rollback()
                logger.warning("Entity detail index not filled", exc_info=True)


# ── reads ─────────────────────────────────────────────────────────────────

def _label(detail: str) -> str:
    return ENTITY_SHARED_LABELS.get("address" if detail == "geo" else detail, f"same {detail}")


def _detail_name(detail: str) -> str:
    return "address" if detail == "geo" else detail


def _groups(db, owner: str, *, entity_ids: Optional[Iterable[str]] = None) -> List[Tuple[str, str, List[Tuple[str, str]]]]:
    """[(detail, shown, [(entity id, shown)])] for values 2..GROUP_MAX visible entities share."""
    from sqlalchemy import func, tuple_
    from core.database import EntityDetail, EntityIndex
    from src.entities import store as es
    base = es._visible(db.query(EntityDetail.detail, EntityDetail.value), EntityDetail, owner).join(
        EntityIndex, EntityIndex.id == EntityDetail.entity_id).filter(
        EntityDetail.detail != "geo", EntityIndex.status != "archived")
    if entity_ids is not None:
        mine = es._visible(db.query(EntityDetail.detail, EntityDetail.value), EntityDetail, owner).filter(
            EntityDetail.entity_id.in_(list(entity_ids)), EntityDetail.detail != "geo").all()
        if not mine:
            return []
        base = base.filter(tuple_(EntityDetail.detail, EntityDetail.value).in_([tuple(m) for m in mine]))
    groups = base.group_by(EntityDetail.detail, EntityDetail.value).having(
        func.count(func.distinct(EntityDetail.entity_id)).between(2, ENTITY_SHARED_GROUP_MAX)).all()
    if not groups:
        return []
    rows = es._visible(db.query(EntityDetail.entity_id, EntityDetail.detail, EntityDetail.value, EntityDetail.shown),
                       EntityDetail, owner).join(EntityIndex, EntityIndex.id == EntityDetail.entity_id).filter(
        EntityIndex.status != "archived",
        tuple_(EntityDetail.detail, EntityDetail.value).in_([tuple(g) for g in groups])).all()
    by: Dict[Tuple[str, str], List[Tuple[str, str]]] = {}
    for eid, detail, value, shown in rows:
        members = by.setdefault((detail, value), [])
        if eid not in {m[0] for m in members}:
            members.append((eid, shown or value))
    return [(d, (members[0][1] if members else v), members) for (d, v), members in by.items()]


def _geo_pairs(db, owner: str, *, entity_ids: Optional[Iterable[str]] = None) -> List[Tuple[str, str, str]]:
    """(a, b, shown) for coordinates within ENTITY_SHARED_GEO_DEGREES; SQL self-join."""
    from sqlalchemy.orm import aliased
    from core.database import EntityDetail, EntityIndex
    from src.entities import store as es
    a, b = aliased(EntityDetail), aliased(EntityDetail)
    ia, ib = aliased(EntityIndex), aliased(EntityIndex)
    r = ENTITY_SHARED_GEO_DEGREES
    q = db.query(a.entity_id, b.entity_id, a.shown).join(
        b, (b.detail == "geo") & (b.entity_id != a.entity_id) & (b.lat.between(a.lat - r, a.lat + r))
        & (b.lon.between(a.lon - r, a.lon + r))).join(ia, ia.id == a.entity_id).join(ib, ib.id == b.entity_id).filter(
        a.detail == "geo", ia.status != "archived", ib.status != "archived")
    q = es._visible(es._visible(q, a, owner), b, owner)
    if entity_ids is not None:
        q = q.filter(a.entity_id.in_(list(entity_ids)))
    else:
        q = q.filter(a.entity_id < b.entity_id)
    return [(x, y, s or "") for x, y, s in q.limit(ENTITY_SHARED_GROUP_MAX * 50).all()]


def pairs(owner: Any, ids: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """Shared-detail pairs among visible entities: [{a, b, detail, label, value}] (a < b)."""
    from src.entities import store as es
    _ensure_filled()
    owner = es.norm_owner(owner)
    keep = set(ids) if ids is not None else None
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    with es._session() as db:
        found = [(d, shown, [m[0] for m in members]) for d, shown, members in _groups(db, owner)]
        found += [("geo", s, [x, y]) for x, y, s in _geo_pairs(db, owner)]
    for detail, shown, members in found:
        members = sorted(m for m in members if keep is None or m in keep)
        for i, x in enumerate(members):
            for y in members[i + 1:]:
                pair = out.setdefault((x, y), {"a": x, "b": y, "details": []})
                if not any(d["detail"] == _detail_name(detail) for d in pair["details"]):
                    pair["details"].append({"detail": _detail_name(detail), "label": _label(detail), "value": shown})
    res = []
    for p in out.values():
        first = p["details"][0]
        res.append({"a": p["a"], "b": p["b"], "detail": first["detail"], "label": first["label"],
                    "value": first["value"], "details": p["details"]})
    return res


def for_entity(owner: Any, entity_id: str) -> List[Dict[str, Any]]:
    """Entities sharing a detail with ``entity_id``: [{other_id, other_name, other_kind, detail, label, value}]."""
    from core.database import EntityIndex
    from src.entities import store as es
    _ensure_filled()
    owner = es.norm_owner(owner)
    hits: List[Tuple[str, str, str]] = []
    with es._session() as db:
        for detail, shown, members in _groups(db, owner, entity_ids=[entity_id]):
            if entity_id in {m[0] for m in members}:
                hits += [(m[0], detail, shown) for m in members if m[0] != entity_id]
        hits += [(y, "geo", s) for _x, y, s in _geo_pairs(db, owner, entity_ids=[entity_id])]
        others = {r.id: r for r in es._visible(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.id.in_({h[0] for h in hits})).all()} if hits else {}
    out, seen = [], set()
    for other, detail, shown in hits:
        row = others.get(other)
        sig = (other, _detail_name(detail))
        if row is None or sig in seen:
            continue
        seen.add(sig)
        out.append({"other_id": other, "other_name": row.name, "other_kind": row.kind,
                    "detail": _detail_name(detail), "label": _label(detail), "value": shown})
    out.sort(key=lambda h: (h["detail"], h["other_name"].casefold()))
    return out


# ── merge suggestions ─────────────────────────────────────────────────────

def _pair_id(a: str, b: str) -> str:
    x, y = sorted((str(a), str(b)))
    return f"{x}|{y}"


def _not_same(db, owner: str) -> set:
    from core.database import EntityNotSame
    return {r.id for r in db.query(EntityNotSame.id).filter(EntityNotSame.owner == owner).all()}


def suggestions(owner: Any, entity_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Same kind + same email / phone, not marked "Not the same": [{a, b, detail, label, value}] (a, b = {id, name,
    kind}). ``entity_id``: only pairs with it."""
    from core.database import EntityIndex
    from src.entities import store as es
    owner = es.norm_owner(owner)
    if entity_id is not None:
        found = [{"a": entity_id, "b": h["other_id"], "detail": h["detail"], "label": h["label"], "value": h["value"]}
                 for h in for_entity(owner, entity_id) if h["detail"] in ENTITY_SHARED_STRONG]
    else:
        found = []
        for p in pairs(owner):
            strong = [d for d in p["details"] if d["detail"] in ENTITY_SHARED_STRONG]
            if strong:
                found.append({"a": p["a"], "b": p["b"], **strong[0]})
    if not found:
        return []
    with es._session() as db:
        dismissed = _not_same(db, owner)
        ids = {f["a"] for f in found} | {f["b"] for f in found}
        rows = {r.id: r for r in es._visible(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.id.in_(ids)).all()}
    out, seen = [], set()
    for f in found:
        a, b = rows.get(f["a"]), rows.get(f["b"])
        pid = _pair_id(f["a"], f["b"])
        if a is None or b is None or a.kind != b.kind or pid in dismissed or pid in seen:
            continue
        seen.add(pid)
        out.append({"a": {"id": a.id, "name": a.name, "kind": a.kind}, "b": {"id": b.id, "name": b.name, "kind": b.kind},
                    "detail": f["detail"], "label": f["label"], "value": f["value"]})
    out.sort(key=lambda s: (s["a"]["name"].casefold(), s["b"]["name"].casefold()))
    return out


def mark_not_same(owner: Any, a: str, b: str) -> Dict[str, Any]:
    """Remember "Not the same" for this pair (both must be visible)."""
    from core.database import EntityNotSame
    from src.entities import store as es
    owner = es.norm_owner(owner)
    if not a or not b or a == b:
        raise es.EntityError("two different entities are needed")
    with es._session() as db:
        es._get_row(db, owner, a, write=False)
        es._get_row(db, owner, b, write=False)
        pid = _pair_id(a, b)
        if db.get(EntityNotSame, pid) is None:
            db.add(EntityNotSame(id=pid, owner=owner, at=time.time()))
            db.commit()
    return {"id": _pair_id(a, b)}


def drop_not_same(sess, entity_ids: Iterable[str]) -> None:
    """Forgotten / merged entities take their marks with them."""
    from sqlalchemy import or_
    from core.database import EntityNotSame
    conds = []
    for eid in entity_ids:
        if eid:
            conds += [EntityNotSame.id.like(f"{eid}|%"), EntityNotSame.id.like(f"%|{eid}")]
    if conds:
        sess.query(EntityNotSame).filter(or_(*conds)).delete(synchronize_session=False)


def kinds_body() -> Dict[str, Any]:
    """``GET /api/entities/kinds`` body (kinds, labels, icons, per-kind fields); the Android fixture too."""
    from src.constants import ENTITY_KIND_SPEC, LEGACY_ENTITY_KIND_SPEC
    return {"kinds": [{**k, "fields": list(k["fields"])} for k in ENTITY_KIND_SPEC],
            "legacy": [{**k, "fields": []} for k in LEGACY_ENTITY_KIND_SPEC]}
