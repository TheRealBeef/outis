"""Entities as vault pages ``Entities/<Name>.md``. Page is truth."""
from __future__ import annotations

import hashlib
from src.constants import ENTITY_EXTRA_FIELDS, ENTITY_KIND_SPEC, LEGACY_ENTITY_FM_KEY
import os
import json
import logging
import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.vault import store as vs
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

PAGE_TYPE = "entity"
HUMAN_SOURCES = ("user", "contacts")
PROMPT_FIELDS = ("name", "aliases", "summary", "notes", "context_words", "org", "title")
CARD_FIELDS = ("emails", "phones", "address", "birthday")
LIST_FIELDS = ("aliases", "context_words", "emails", "phones")
TEXT_FIELDS = ("summary", "address", "birthday", "org", "title")
# never relations
RESERVED = frozenset({
    "id", "type", "name", "kind", "aliases", "summary", "status", "origin", "emails", "phones", "address",
    "birthday", "org", "title", "context_words", "created", "updated", "archived", "last_seen", "tags",
    "relation_notes", "relation_dates", "source", "source_url", "related", "entities", "trust", "session",
    "reviewed", "review_every", "review", "review_note", "todo", "reviewed_hash", "expects",
    LEGACY_ENTITY_FM_KEY, "entity", "cssclasses", "publish", "cssclass", *ENTITY_EXTRA_FIELDS,
})
MULTI_EXTRA = frozenset(f["key"] for k in ENTITY_KIND_SPEC for f in k["fields"] if f["multi"] and not f["core"])
_WIKILINK = re.compile(r"^\s*\[\[([^\[\]|#\n]+)(?:[#|][^\[\]\n]*)?\]\]\s*$")
_FACT_LINE = re.compile(r"^\s*[-*+]\s+(.*?)\s*$")
_FACT_META = re.compile(r"\s*<!--\s*(.*?)\s*-->\s*$")
FACT_DATE_KEYS = ("date", "date_kind", "repeat")
_AS_OF = re.compile(r"\s*\(as of (\d{4}-\d{2}-\d{2})\)$")
_REL_NOTE = re.compile(r"^\s*([\w.-]+)\s+\[\[([^\[\]|#\n]+)(?:\|[^\[\]\n]*)?\]\]\s*:\s*(.*)$")
_PARTIAL_DATE = r"\d{4}(?:-(?:0[1-9]|1[0-2])(?:-(?:0[1-9]|[12]\d|3[01]))?)?"
_REL_DATES = re.compile(rf"^({_PARTIAL_DATE})?\s*\.\.\s*({_PARTIAL_DATE})?$")


def partial_date(value: Any) -> Optional[str]:
    """``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD``; "" / None = None; else ValueError."""
    text = str(value or "").strip()
    if not text:
        return None
    if not re.fullmatch(_PARTIAL_DATE, text):
        raise ValueError("dates are YYYY, YYYY-MM or YYYY-MM-DD")
    return text


def relation_current(until: Any, today: Optional[str] = None) -> bool:
    """Still holds: no end, or the end (a year / month / day) not before today."""
    end = str(until or "").strip()
    if not end:
        return True
    day = today or _utcnow().strftime("%Y-%m-%d")
    return day[:len(end)] <= end


class EntityPageError(Exception):
    """Entity page write failed."""


# ── owners and places ─────────────────────────────────────────────────────

def folder_name() -> str:
    from src.constants import VAULT_ENTITIES_FOLDER
    return VAULT_ENTITIES_FOLDER


def vault_owner(entity_owner: Any) -> Optional[str]:
    """Entity owner ("" = shared) -> vault owner (None = shared)."""
    text = str(entity_owner or "").strip()
    return text or None


def entity_owner(v_owner: Any) -> str:
    return str(v_owner or "").strip()


_SOLE_CACHE: Dict[str, Any] = {"key": None, "value": None}


def sole_owner() -> Optional[str]:
    """Sole non-``sft_`` user when auth on and set up, else None."""
    try:
        from core.owner_identity import auth_disabled
        if auth_disabled():
            return None
        from core.auth import DEFAULT_AUTH_PATH, AuthManager
        try:
            st = os.stat(DEFAULT_AUTH_PATH)
            key = (DEFAULT_AUTH_PATH, st.st_mtime_ns, st.st_size)
        except OSError:
            return None
        if _SOLE_CACHE["key"] == key:
            return _SOLE_CACHE["value"]
        auth = AuthManager(DEFAULT_AUTH_PATH)
        value = None
        if auth.is_configured:
            names = [u for u in (auth.users or {}) if u and not str(u).startswith("sft_")]
            value = names[0] if len(names) == 1 else None
        _SOLE_CACHE.update(key=key, value=value)
        return value
    except Exception as exc:
        logger.debug("sole_owner: %s", exc)
        return None


def home_owner(e_owner: Any) -> str:
    """Owner-less -> sole user if any."""
    owner = entity_owner(e_owner)
    return owner or (sole_owner() or "")


def is_entity_page(frontmatter: Dict[str, Any]) -> bool:
    return str((frontmatter or {}).get("type") or "").strip().lower() == PAGE_TYPE


def is_mirror(frontmatter: Dict[str, Any]) -> bool:
    """Always False."""
    return False


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(value: Optional[datetime]) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(value)


def _parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _key(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def _list(value: Any) -> List[str]:
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple)):
        out = []
        for v in value:
            text = str(v if v is not None else "").strip()
            if text:
                out.append(text)
        return out
    text = str(value).strip()
    return [text] if text else []


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return str(value).strip()


# ── page format ───────────────────────────────────────────────────────────

def _relation_keys(fm: Dict[str, Any]) -> List[str]:
    """Relation keys: ``rel_*`` or non-reserved all-``[[link]]`` keys."""
    out = []
    for key, value in (fm or {}).items():
        key = str(key)
        if key in RESERVED and not key.startswith("rel_"):
            continue
        values = value if isinstance(value, list) else [value]
        if not values or not all(isinstance(v, str) and _WIKILINK.match(v) for v in values):
            continue
        out.append(key)
    return out


def _rel_type(key: str) -> str:
    t = key[4:] if key.startswith("rel_") else key
    return str(t or "related_to").strip().lower().replace(" ", "_")[:60] or "related_to"


def _rel_key(rel_type: str) -> str:
    return f"rel_{rel_type}" if rel_type in RESERVED else rel_type


def parse_relations(fm: Dict[str, Any]) -> List[Dict[str, str]]:
    """[{type, stem, note}] from frontmatter."""
    notes: Dict[Tuple[str, str], str] = {}
    for line in _list(fm.get("relation_notes")):
        m = _REL_NOTE.match(line)
        if m:
            stem = m.group(2).strip().removesuffix(".md").rsplit("/", 1)[-1]
            notes[(m.group(1).lower(), stem.lower())] = m.group(3).strip()
    dates: Dict[Tuple[str, str], Tuple[Optional[str], Optional[str]]] = {}
    for line in _list(fm.get("relation_dates")):
        m = _REL_NOTE.match(line)
        d = _REL_DATES.match(m.group(3).strip()) if m else None
        if d:
            stem = m.group(2).strip().removesuffix(".md").rsplit("/", 1)[-1]
            dates[(m.group(1).lower(), stem.lower())] = (d.group(1), d.group(2))
    out, seen = [], set()
    for key in _relation_keys(fm):
        rel_type = _rel_type(key)
        values = fm[key] if isinstance(fm[key], list) else [fm[key]]
        for v in values:
            stem = _WIKILINK.match(v).group(1).strip()
            if stem.lower().endswith(".md"):
                stem = stem[:-3]
            stem = stem.rsplit("/", 1)[-1]
            sig = (rel_type, stem.lower())
            if not stem or sig in seen:
                continue
            seen.add(sig)
            since, until = dates.get(sig, (None, None))
            rel = {"type": rel_type, "stem": stem, "note": notes.get(sig, "")}
            rel.update({k: v for k, v in (("since", since), ("until", until)) if v})
            out.append(rel)
    return out


def _sections(body: str) -> List[Tuple[Optional[str], List[str]]]:
    """Split body at top-level ``## `` headings."""
    out: List[Tuple[Optional[str], List[str]]] = [(None, [])]
    in_fence = False
    for line in (body or "").split("\n"):
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
        if not in_fence and re.match(r"^## \S", line):
            out.append((line[3:].strip(), []))
            continue
        out[-1][1].append(line)
    return out


def parse_body(body: str) -> Tuple[List[Dict[str, Any]], str]:
    """(facts, notes) from page body."""
    facts: List[Dict[str, Any]] = []
    notes_parts: List[str] = []
    first_other = True
    from src.constants import TIMELINE_SECTION
    for heading, lines in _sections(body):
        if heading is not None and heading.lower() == TIMELINE_SECTION.lower():
            continue
        if heading is not None and heading.lower() == "facts":
            for line in lines:
                m = _FACT_LINE.match(line)
                if not m:
                    continue
                text, meta = m.group(1), {}
                mm = _FACT_META.search(text)
                if mm:
                    text = text[:mm.start()].rstrip()
                    for part in mm.group(1).split():
                        if "=" in part:
                            k, v = part.split("=", 1)
                            meta[k.strip()] = v.strip()
                        elif part.startswith("from:"):
                            meta["from"] = part[len("from:"):]
                ma = _AS_OF.search(text)
                if ma:
                    text = text[:ma.start()].rstrip()
                    meta.setdefault("at", ma.group(1))
                if text:
                    fact = {"text": text, "source": meta.get("source") or "user", "at": meta.get("at")}
                    if meta.get("from"):
                        fact["ref"] = meta["from"]
                    for k in FACT_DATE_KEYS:
                        if meta.get(k):
                            fact[k] = meta[k]
                    facts.append(fact)
            continue
        chunk = "\n".join(lines)
        if heading is not None:
            if first_other and heading.lower() == "notes" and not "\n".join(notes_parts).strip():
                notes_parts.append(chunk)
            else:
                notes_parts.append(f"## {heading}\n{chunk}")
            first_other = False
        else:
            notes_parts.append(chunk)
    notes = "\n".join(p.strip("\n") for p in notes_parts if p.strip()).strip()
    return facts, notes


def parse_page(fm: Dict[str, Any], body: str, rel: str) -> Dict[str, Any]:
    """Entity dict from page."""
    from src.constants import ENTITY_KINDS, ENTITY_STATUSES, LEGACY_ENTITY_KINDS
    stem = Path(rel).stem
    name = _text(fm.get("name")) or stem
    kind = str(fm.get("kind") or "person").strip().lower()
    if kind not in ENTITY_KINDS and kind not in LEGACY_ENTITY_KINDS:
        kind = ""
    status = str(fm.get("status") or "confirmed").strip().lower()
    if status not in ENTITY_STATUSES:
        status = "confirmed"
    facts, notes = parse_body(body)
    out: Dict[str, Any] = {
        "id": str(fm.get("id") or "").strip(), "kind": kind, "name": name, "status": status,
        "origin": _text(fm.get("origin")), "facts": facts, "notes": notes,
        "created": _iso(_parse_dt(fm.get("created"))), "updated": _iso(_parse_dt(fm.get("updated"))),
        "archived": _iso(_parse_dt(fm.get("archived"))),
    }
    for f in LIST_FIELDS:
        out[f] = _list(fm.get(f))
    for f in TEXT_FIELDS:
        out[f] = _text(fm.get(f))
    out["fields"] = read_fields(fm)
    return out


def read_fields(fm: Dict[str, Any]) -> Dict[str, Any]:
    """per-kind extra fields present in frontmatter."""
    out: Dict[str, Any] = {}
    for key in ENTITY_EXTRA_FIELDS:
        value = _list(fm.get(key)) if key in MULTI_EXTRA else _text(fm.get(key))
        if value:
            out[key] = value
    return out


def as_of(at: Any) -> str:
    """``YYYY-MM-DD`` of a fact's ``at``, or ""."""
    day = str(at or "").strip()[:10]
    return day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else ""


def fact_line(fact: Dict[str, Any]) -> str:
    """``- <text> (as of YYYY-MM-DD) <!-- source=.. at=.. from:m:<id> -->`` (date / meta when known)."""
    text = " ".join(str(fact.get("text") or "").replace("<!--", "").replace("-->", "").split())
    meta = []
    src = re.sub(r"\s+", "_", str(fact.get("source") or "").strip())
    if src:
        meta.append(f"source={src}")
    if fact.get("at"):
        meta.append(f"at={str(fact['at']).strip()}")
    ref = re.sub(r"[^\w:.-]", "", str(fact.get("ref") or ""))
    if ref:
        meta.append(f"from:{ref}")
    for k in FACT_DATE_KEYS:
        v = re.sub(r"[^\w-]", "", str(fact.get(k) or ""))
        if v:
            meta.append(f"{k}={v}")
    day = as_of(fact.get("at"))
    return f"- {text}" + (f" (as of {day})" if day else "") + (f" <!-- {' '.join(meta)} -->" if meta else "")


def render(entity: Dict[str, Any], relations: List[Dict[str, str]], *, stem: str,
           existing_text: Optional[str] = None) -> str:
    """Page text for ``entity``; unmanaged keys kept byte-for-byte."""
    fm_text, _old_body = vs.split_frontmatter(existing_text) if existing_text else (None, "")
    old_fm = vs.parse_frontmatter(fm_text)
    kind = entity.get("kind") or "person"
    updates: Dict[str, Any] = {"id": entity["id"], "type": PAGE_TYPE, "kind": kind}
    remove = set(_relation_keys(old_fm)) | {"relation_notes", "relation_dates", LEGACY_ENTITY_FM_KEY, "entity"}
    name = str(entity.get("name") or "").strip()
    if vs.safe_filename(name) != name or stem.lower() != name.lower():
        updates["name"] = name
    else:
        remove.add("name")
    for f in ("aliases", "context_words", "emails", "phones"):
        if entity.get(f):
            updates[f] = list(entity[f])
        else:
            remove.add(f)
    for f in ("summary", "org", "title", "address", "birthday"):
        if entity.get(f):
            updates[f] = str(entity[f])
        else:
            remove.add(f)
    extra = entity.get("fields") or {}
    for f in ENTITY_EXTRA_FIELDS:
        value = extra.get(f)
        if value:
            updates[f] = list(value) if isinstance(value, (list, tuple)) else str(value)
        else:
            remove.add(f)
    updates["status"] = entity.get("status") or "confirmed"
    if entity.get("origin"):
        updates["origin"] = entity["origin"]
    if entity.get("status") == "archived":
        updates["archived"] = entity.get("archived") or _iso(_utcnow())
    else:
        remove.add("archived")
    tags = [t for t in _list(old_fm.get("tags")) if not str(t).startswith("entity/")]
    updates["tags"] = [f"entity/{kind}"] + tags
    if entity.get("created"):
        updates["created"] = entity["created"]
    if entity.get("updated"):
        updates["updated"] = entity["updated"]
    by_type: Dict[str, List[str]] = {}
    rel_notes = []
    rel_dates = []
    for r in relations:
        stem_r = r.get("stem")
        if not stem_r:
            continue
        by_type.setdefault(r["type"], []).append(f"[[{stem_r}]]")
        if r.get("note"):
            rel_notes.append(f"{r['type']} [[{stem_r}]]: {' '.join(str(r['note']).split())}")
        if r.get("since") or r.get("until"):
            rel_dates.append(f"{r['type']} [[{stem_r}]]: {r.get('since') or ''}..{r.get('until') or ''}")
    for rel_type, links in by_type.items():
        key = _rel_key(rel_type)
        remove.discard(key)
        updates[key] = links
    if rel_notes:
        updates["relation_notes"] = rel_notes
        remove.discard("relation_notes")
    if rel_dates:
        updates["relation_dates"] = rel_dates
        remove.discard("relation_dates")
    new_fm = vs.edit_frontmatter(fm_text, updates, remove=remove - set(updates))
    parts = []
    facts = [f for f in entity.get("facts") or [] if isinstance(f, dict) and str(f.get("text") or "").strip()]
    if facts:
        parts.append("## Facts\n" + "\n".join(fact_line(f) for f in facts))
    notes = str(entity.get("notes") or "").strip()
    if notes:
        parts.append("## Notes\n" + notes)
    from src.timeline import page as tl_page
    timeline = tl_page.without_section(_old_body)[1]
    if timeline:
        parts.append(timeline)
    return vs.join_frontmatter(new_fm, "\n\n".join(parts) + ("\n" if parts else ""))


# ── trust ─────────────────────────────────────────────────────────────────

def _history():
    from src.vault import history as vault_history
    return vault_history


@contextmanager
def writing(source: str):
    """Attribute page writes in block to current author."""
    vh = _history()
    cur = vh.current()
    with vh.actor(cur.get("author") or "system", session=cur.get("session"), job=cur.get("job"),
                  reason=f"entity:{str(source or 'user')[:80]}", op=cur.get("op"), trust=cur.get("trust")):
        yield


def _source_now() -> str:
    """Current writer as entity source."""
    cur = _history().current()
    author = cur.get("author") or "system"
    reason = str(cur.get("reason") or "")
    from src.vault import trust as vault_trust
    who = vault_trust.author_source(author, cur.get("op"))
    if who == "restored":
        return "restored"
    src = reason[len("entity:"):] if reason.startswith("entity:") else ""
    if who == "agent":
        if src and src not in HUMAN_SOURCES:
            return src
        if vault_trust.run_taint() is not False:
            from src.constants import ENTITY_AGENT_OUTSIDE_SOURCE
            return ENTITY_AGENT_OUTSIDE_SOURCE
        return "agent"
    if author == "external":
        return "user"
    if who == "user":
        return src or "user"
    return src or "system"


def least_trusted(sources: Iterable[Optional[str]]) -> Optional[str]:
    """Merge sources: non-person wins, "agent" first."""
    sources = [s for s in sources if s]
    other = [s for s in sources if s not in HUMAN_SOURCES]
    # Clean source never covers untrusted one.
    from src.constants import ENTITY_CLEAN_SOURCE_PREFIX
    tainted = [s for s in other if not s.startswith(ENTITY_CLEAN_SOURCE_PREFIX)]
    if tainted:
        outside = [s for s in tainted if s not in ("agent", "system", "restored")]
        if outside:
            return outside[0]
        return "agent" if "agent" in tainted else tainted[0]
    if other:
        return "agent" if "agent" in other else other[0]
    if "user" in sources:
        return "user"
    return "contacts" if "contacts" in sources else None


def _trust(sess, entity_id: str, ent: Dict[str, Any], rels: List[Dict[str, Any]],
           prev: Optional[Dict[str, Any]], prev_trust: Dict[str, Any], prev_origin: Optional[str]) -> Dict[str, Any]:
    now_src = _source_now()
    def new_src(kind: str, key: Any = None) -> str:
        return now_src
    fields_prev = prev_trust.get("fields") or {}
    fields: Dict[str, str] = {}
    for f in PROMPT_FIELDS + CARD_FIELDS:
        value = ent.get(f)
        if not value:
            continue
        if prev is not None and prev.get(f) == value and f in fields_prev:
            fields[f] = fields_prev[f]
        elif prev is not None and prev.get(f) == value and f in CARD_FIELDS and prev_origin:
            fields[f] = prev_origin
        else:
            fields[f] = new_src("field")
    facts_prev = prev_trust.get("facts") or {}
    facts: Dict[str, str] = {}
    for fact in ent.get("facts") or []:
        k = str(fact.get("text") or "").lower()
        facts[k] = facts_prev.get(k) or new_src("fact", k)
    rels_prev = prev_trust.get("relations") or {}
    rel_src: Dict[str, str] = {}
    for r in rels:
        rel_src[r["id"]] = rels_prev.get(r["id"]) or new_src("rel", f"{r['type']}|{(r.get('stem') or '').lower()}")
    origin = prev_origin if prev is not None and prev_origin else new_src("origin")
    return {"fields": fields, "facts": facts, "relations": rel_src, "origin": origin}


# ── index ─────────────────────────────────────────────────────────────────

def _rel_id(from_id: str, rel_type: str, stem: str) -> str:
    return hashlib.sha1(f"{from_id}|{rel_type}|{stem.lower()}".encode("utf-8")).hexdigest()[:32]


def _stem_map(sess, e_owner: str, only: Optional[Iterable[str]] = None) -> Dict[str, List[Tuple[str, str]]]:
    """Lower stem -> [(entity id, owner)], owner's + shared. ``only`` = just these stems (a page's relations), not
    every entity per indexed page."""
    from core.database import EntityIndex, endswith
    from sqlalchemy import func, or_
    q = sess.query(EntityIndex.id, EntityIndex.owner, EntityIndex.path)
    q = q.filter(or_(EntityIndex.owner == e_owner, EntityIndex.owner == "", EntityIndex.owner.is_(None)))
    if only is not None:
        wanted = sorted({str(x or "").lower() for x in only if str(x or "").strip()})
        if not wanted:
            return {}
        conds = []
        for st in wanted:
            conds += [func.lower(EntityIndex.path) == f"{st}.md",
                      endswith(func.lower(EntityIndex.path), f"/{st}.md", ci=False)]
        q = q.filter(or_(*conds))
    out: Dict[str, List[Tuple[str, str]]] = {}
    for eid, owner, path in q.all():
        out.setdefault(Path(path or "").stem.lower(), []).append((eid, owner or ""))
    return out


def _resolve(stems: Dict[str, List[Tuple[str, str]]], stem: str, e_owner: str) -> Optional[str]:
    cands = stems.get(str(stem or "").lower()) or []
    for eid, owner in cands:
        if owner == e_owner:
            return eid
    return cands[0][0] if cands else None


def on_indexed(sess, v_owner, page_id: str, rel: str, fm: Dict[str, Any], body: str, file_hash: str) -> None:
    """Sync index row and relations to entity page."""
    from core.database import EntityIndex, EntityRelIndex
    e_owner = entity_owner(v_owner)
    if not page_id:
        return
    row = sess.get(EntityIndex, page_id)
    if row is not None and (row.owner or "") != e_owner:
        logger.warning("Entity page %s in %s has the id of another owner's entity; not indexed",
                       rel, vs.owner_dir_name(v_owner))
        return
    if row is not None and row.hash == file_hash and row.path == rel:
        return
    ent = parse_page(fm, body, rel)
    ent["id"] = page_id
    if not ent["kind"]:
        if row is not None:
            on_page_removed(sess, v_owner, page_id)
        return
    prev = None
    prev_trust: Dict[str, Any] = {}
    if row is not None:
        try:
            prev = loads_or(row.data, {})
            prev_trust = loads_or(row.trust, {})
        except ValueError:
            prev, prev_trust = None, {}
    parsed = parse_relations(fm)
    stems = _stem_map(sess, e_owner, [r["stem"] for r in parsed])
    rels = []
    for r in parsed:
        to_id = _resolve(stems, r["stem"], e_owner)
        if to_id == page_id:
            continue
        rels.append({"id": _rel_id(page_id, r["type"], r["stem"]), "type": r["type"], "stem": r["stem"],
                     "to_id": to_id, "note": r.get("note") or "", "since": r.get("since"), "until": r.get("until")})
    trust = _trust(sess, page_id, ent, rels, prev, prev_trust, row.origin if row is not None else None)
    for fact in ent["facts"]:
        fact["source"] = trust["facts"].get(str(fact.get("text") or "").lower()) or "system"
    text_source = least_trusted(v for k, v in trust["fields"].items() if k in PROMPT_FIELDS) or trust["origin"]
    now = _utcnow()
    old_stem = Path(row.path).stem if row is not None and row.path else None
    is_new = row is None
    if row is None:
        row = EntityIndex(id=page_id, owner=e_owner)
        sess.add(row)
    row.owner = e_owner
    row.path = rel
    row.kind = ent["kind"]
    row.name = ent["name"]
    row.status = ent["status"]
    row.origin = trust["origin"]
    row.text_source = text_source
    row.name_key = _key(ent["name"])
    keys = [_key(a) for a in ent["aliases"] if _key(a)]
    row.alias_keys = ("\n" + "\n".join(keys) + "\n") if keys else ""
    row.emails = json.dumps([e.lower() for e in ent["emails"]])
    row.phones = json.dumps(list(ent["phones"]))
    row.created_at = row.created_at or _parse_dt(ent.get("created")) or now
    row.updated_at = now if prev is not None else (_parse_dt(ent.get("updated")) or now)
    row.archived_at = (_parse_dt(ent.get("archived")) or now) if ent["status"] == "archived" else None
    data = {k: ent[k] for k in ("kind", "name", "aliases", "summary", "context_words", "facts", "emails",
                                 "phones", "address", "birthday", "org", "title", "notes", "status", "fields")}
    row.data = json.dumps(data, ensure_ascii=False)
    row.trust = json.dumps(trust, ensure_ascii=False)
    row.hash = file_hash
    prev_rels = [{"id": o.id, "type": o.type, "to_id": o.to_id, "stem": o.to_stem, "since": o.since,
                  "until": o.until} for o in sess.query(
        EntityRelIndex.id, EntityRelIndex.type, EntityRelIndex.to_id, EntityRelIndex.to_stem, EntityRelIndex.since,
        EntityRelIndex.until).filter(EntityRelIndex.from_id == page_id).all()] if prev is not None else []
    sess.query(EntityRelIndex).filter(EntityRelIndex.from_id == page_id).delete(synchronize_session=False)
    for r in rels:
        sess.add(EntityRelIndex(id=r["id"], owner=e_owner, from_id=page_id, to_id=r["to_id"],
                                to_stem=r["stem"], type=r["type"], note=r["note"] or None,
                                source=trust["relations"].get(r["id"]) or "system",
                                since=r.get("since"), until=r.get("until")))
    from src.entities import provenance, shared
    shared.index_entity(sess, page_id, e_owner, ent)
    try:
        provenance.record(sess, page_id, e_owner, prev, ent, prev_rels, rels)
    except Exception:
        logger.warning("Entity %s: change sources not recorded", page_id, exc_info=True)
    sess.flush()
    new_stem = Path(rel).stem
    for pending in sess.query(EntityRelIndex).filter(EntityRelIndex.to_id.is_(None)).all():
        if (pending.to_stem or "").lower() == new_stem.lower() and pending.from_id != page_id \
                and (pending.owner or "") in (e_owner, ""):
            pending.to_id = page_id
    if old_stem is not None and old_stem != new_stem:
        _retarget(sess, page_id, old_stem, new_stem)
    if is_new:
        restore_links(sess, page_id, e_owner)


def _retarget(sess, entity_id: str, old_stem: str, new_stem: str) -> None:
    """Rewrite links to renamed entity page."""
    from core.database import EntityIndex, EntityRelIndex
    for src in {r.from_id for r in sess.query(EntityRelIndex).filter(EntityRelIndex.to_id == entity_id).all()}:
        row = sess.get(EntityIndex, src)
        if row is None:
            continue
        rewrite_relations(sess, row, lambda rels: [
            {**r, "stem": new_stem} if r.get("to_id") == entity_id or (r.get("stem") or "").lower() == old_stem.lower()
            else r for r in rels])


def on_page_removed(sess, v_owner, page_id: str, *, keep_links: bool = True) -> None:
    """Drop page from index; app links stashed for restore."""
    from core.database import EntityIndex, EntityRelIndex
    row = sess.get(EntityIndex, page_id)
    if row is None or (row.owner or "") != entity_owner(v_owner):
        return
    if keep_links:
        stash_links(sess, page_id)
    else:
        drop_trashed_links(sess, [page_id], live=True)
    sess.query(EntityRelIndex).filter(EntityRelIndex.from_id == page_id).delete(synchronize_session=False)
    for r in sess.query(EntityRelIndex).filter(EntityRelIndex.to_id == page_id).all():
        r.to_id = None
    from src.entities import shared
    shared.drop_entity(sess, page_id)
    sess.delete(row)
    sess.flush()


def stash_links(sess, entity_id: str) -> int:
    """Move EntityLink rows to EntityTrashedLink, ids kept. Returns count."""
    from core.database import EntityLink, EntityTrashedLink
    moved = 0
    for ln in sess.query(EntityLink).filter(EntityLink.entity_id == entity_id).all():
        if sess.get(EntityTrashedLink, ln.id) is None:
            sess.add(EntityTrashedLink(id=ln.id, owner=ln.owner, entity_id=entity_id, target_type=ln.target_type,
                                       target_id=ln.target_id, note=ln.note))
            moved += 1
        sess.delete(ln)
    sess.flush()
    return moved


def restore_links(sess, entity_id: str, e_owner: str) -> int:
    """Restore kept links on re-index. Returns count."""
    from core.database import EntityLink, EntityTrashedLink
    kept = sess.query(EntityTrashedLink).filter(EntityTrashedLink.entity_id == entity_id).all()
    if not kept:
        return 0
    from src.entities import store as entity_store
    have = {(ln.owner or "", ln.target_type, ln.target_id)
            for ln in sess.query(EntityLink).filter(EntityLink.entity_id == entity_id).all()}
    back = 0
    for ln in kept:
        sig = (ln.owner or "", ln.target_type, ln.target_id)
        ok = (ln.owner or "") == (e_owner or "") and sig not in have and sess.get(EntityLink, ln.id) is None
        if ok:
            try:
                ok = entity_store._target_exists(sess, ln.owner or "", ln.target_type, ln.target_id)
            except Exception as exc:
                logger.warning("Entity link %s not restored: %s", ln.id, exc)
                ok = False
        if ok:
            sess.add(EntityLink(id=ln.id, owner=ln.owner, entity_id=entity_id, target_type=ln.target_type,
                                target_id=ln.target_id, note=ln.note))
            have.add(sig)
            back += 1
        sess.delete(ln)
    sess.flush()
    return back


def drop_trashed_links(sess, entity_ids: Iterable[str], *, live: bool = False) -> None:
    """Drop kept links on trash purge."""
    from core.database import EntityLink, EntityTrashedLink
    ids = [str(i) for i in entity_ids if i]
    if not ids:
        return
    sess.query(EntityTrashedLink).filter(EntityTrashedLink.entity_id.in_(ids)).delete(synchronize_session=False)
    if live:
        sess.query(EntityLink).filter(EntityLink.entity_id.in_(ids)).delete(synchronize_session=False)
    sess.flush()


def forget_trashed_links(page_ids: Iterable[str]) -> None:
    """``drop_trashed_links`` in own session."""
    sess = vs._default_session()
    try:
        drop_trashed_links(sess, page_ids)
        sess.commit()
    except Exception as exc:
        sess.rollback()
        logger.warning("Kept entity links not dropped: %s", exc)
    finally:
        sess.close()


def relations_on_page(sess, entity_id: str) -> List[Dict[str, Any]]:
    from core.database import EntityIndex, EntityRelIndex
    out = []
    for r in sess.query(EntityRelIndex.type, EntityRelIndex.to_id, EntityRelIndex.to_stem, EntityRelIndex.note,
                        EntityRelIndex.since, EntityRelIndex.until).filter(EntityRelIndex.from_id == entity_id).all():
        stem = r.to_stem or ""
        if r.to_id:
            target = sess.get(EntityIndex, r.to_id)
            if target is not None and target.path:
                stem = Path(target.path).stem
        out.append({"type": r.type, "to_id": r.to_id, "stem": stem, "note": r.note or "", "since": r.since,
                    "until": r.until})
    return out


# ── writes ────────────────────────────────────────────────────────────────

def _page_file(row) -> Optional[Path]:
    if row is None or not row.path:
        return None
    try:
        path = vs.confine(vs.owner_root(vault_owner(row.owner)), row.path)
    except vs.VaultError:
        return None
    return path if path.is_file() else None


def refresh(sess, row) -> bool:
    """Re-read page changed on disk since indexing. True if done."""
    path = _page_file(row)
    if path is None:
        return False
    data = path.read_bytes()
    if row.hash == vs._hash(data):
        return False
    v_owner = vault_owner(row.owner)
    root = vs.owner_root(v_owner)
    with _history().actor("external", reason="changed outside Outis"):
        vs._ingest(sess, v_owner, root, path, data.decode("utf-8", errors="replace"), data, page_id=row.id)
    _history().record_external(path, data, row.id)
    return True


def _target_path(root: Path, row, name: str) -> Path:
    stem = vs.safe_filename(name) or "Entity"
    cur = _page_file(row)
    if cur is not None and cur.stem == stem:
        return cur
    base = cur.parent if cur is not None else root / folder_name()
    return vs._unique(base / f"{stem}.md")


def write_page(sess, e_owner: str, entity: Dict[str, Any], relations: List[Dict[str, str]],
               *, row=None, touch: bool = True) -> Optional[Dict[str, Any]]:
    """Write and index entity page; caller holds ``vs._LOCK``, commits. Returns {path, hash} or None."""
    v_owner = vault_owner(e_owner)
    root = vs.owner_root(v_owner, create=True)
    cur = _page_file(row)
    existing = cur.read_text(encoding="utf-8", errors="replace") if cur is not None else None
    target = _target_path(root, row, entity.get("name") or "")
    entity = dict(entity)
    if entity.get("created") is None:
        entity["created"] = _iso((row.created_at if row is not None else None) or _utcnow())
    if existing is not None:
        old_updated = vs.parse_frontmatter(vs.split_frontmatter(existing)[0]).get("updated")
        same = render({**entity, "updated": old_updated}, relations, stem=target.stem, existing_text=existing)
        if target == cur and same == existing:
            return None
    entity["updated"] = _iso(_utcnow()) if touch else entity.get("updated")
    text = render(entity, relations, stem=target.stem, existing_text=existing)

    if cur is not None and target != cur:
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(cur, target)
        _history().record_move(cur, target)
    vs._atomic_write(target, text)
    data = target.read_bytes()
    _, body = vs._index_page(sess, v_owner, entity["id"], root, target, data.decode("utf-8", errors="replace"), data)
    vs._store_links(sess, v_owner, entity["id"], body)
    sess.flush()
    if cur is not None and target != cur:
        vs._rename_links(sess, v_owner, root, entity["id"], cur.stem, target.stem)
    vs.relink_owner(sess, v_owner)
    return {"path": vs.rel_path(root, target), "hash": vs._hash(data)}


def rewrite_relations(sess, row, change) -> None:
    """Re-render page via ``change(relations)``."""
    current = relations_on_page(sess, row.id)
    new = change([dict(r) for r in current])
    sig = lambda rs: [(r["type"], (r.get("stem") or "").lower(), r.get("note") or "", r.get("since") or "",  # noqa: E731
                       r.get("until") or "") for r in rs]
    if sig(new) == sig(current):
        return
    entity = entity_from_row(row)
    write_page(sess, row.owner or "", entity, new, row=row)


def entity_from_row(row) -> Dict[str, Any]:
    data = loads_or(row.data, {})
    data["id"] = row.id
    data["origin"] = row.origin or ""
    data["created"] = _iso(row.created_at)
    data["archived"] = _iso(row.archived_at)
    return data


def trash_page(sess, row) -> None:
    """Trash entity page (restorable) and unindex."""
    v_owner = vault_owner(row.owner)
    vs.delete_note_file(sess, row.id, v_owner)
    on_page_removed(sess, v_owner, row.id)


def purge_page(sess, row) -> None:
    """Forget entity page: file deleted, history too."""
    from core.database import VaultLink, VaultPage
    v_owner = vault_owner(row.owner)
    path = _page_file(row)
    if path is not None:
        try:
            path.unlink()
        except OSError:
            pass
    page = sess.get(VaultPage, row.id)
    if page is not None:
        sess.query(VaultLink).filter(VaultLink.src_id == row.id).delete(synchronize_session=False)
        sess.delete(page)
    on_page_removed(sess, v_owner, row.id, keep_links=False)
    from src.entities import provenance, shared
    provenance.forget(sess, [row.id])
    shared.drop_not_same(sess, [row.id])
    from src.entities import meters
    meters.forget_entities(sess, [row.id])
    _history().purge_page(v_owner, row.id)
    vs.relink_owner(sess, v_owner)


def _resolve_pending(sess) -> int:
    from core.database import EntityRelIndex
    fixed = 0
    maps: Dict[str, Dict[str, List[Tuple[str, str]]]] = {}
    for r in sess.query(EntityRelIndex).filter(EntityRelIndex.to_id.is_(None)).all():
        owner = r.owner or ""
        stems = maps.setdefault(owner, _stem_map(sess, owner))
        to_id = _resolve(stems, r.to_stem or "", owner)
        if to_id and to_id != r.from_id:
            r.to_id = to_id
            fixed += 1
    sess.flush()
    return fixed


def move_shared_entities(*, bind=None, target: Optional[str] = None) -> int:
    """Move owner-less pages into sole user's vault. Idempotent."""
    sole = (str(target).strip() if target else "") or sole_owner()
    if not sole:
        return 0
    from sqlalchemy import or_
    from core.database import (EntityIndex, EntityLink, EntityRelIndex, VaultChunk,
                               VaultLink, VaultPage)
    hist = _history()
    moved: List[str] = []
    with vs._LOCK, hist.actor("system", reason="move shared entities"):
        sess = vs._session_for(bind) if bind is not None else vs._default_session()
        try:
            rows = sess.query(EntityIndex).filter(
                or_(EntityIndex.owner == "", EntityIndex.owner.is_(None))).all()
            if not rows:
                return 0
            root = vs.owner_root(sole, create=True)
            for row in rows:
                src = _page_file(row)
                if src is None:
                    row.owner = sole
                    moved.append(row.id)
                    continue
                dest = vs._unique(root / folder_name() / src.name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                hist.rekey_page(None, sole, row.id)
                os.replace(src, dest)
                hist.record_move(src, dest)
                rel = vs.rel_path(root, dest)
                row.owner = sole
                row.path = rel
                page = sess.get(VaultPage, row.id)
                if page is not None:
                    page.owner = sole
                    page.path = rel
                moved.append(row.id)
            if moved:
                for model, col in ((VaultLink, VaultLink.src_id), (VaultChunk, VaultChunk.page_id),
                                   (EntityRelIndex, EntityRelIndex.from_id),
                                   (EntityLink, EntityLink.entity_id)):
                    sess.query(model).filter(col.in_(moved), or_(model.owner == "", model.owner.is_(None))) \
                        .update({model.owner: sole}, synchronize_session=False)
                sess.flush()
                vs.relink_owner(sess, None)
                vs.relink_owner(sess, sole)
                _resolve_pending(sess)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    if moved:
        logger.info("Entities: %d shared entities moved into %s's vault", len(moved), sole)
    return len(moved)


def new_id() -> str:
    return uuid.uuid4().hex
