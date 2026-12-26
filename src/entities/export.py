"""Entity export (JSON, vCard), import and forget.

Import merges, never overwrites; ``owner`` never exported.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from src.constants import (
    ENTITY_FACTS_MAX, ENTITY_IMPORT_MAX, ENTITY_IMPORT_MAX_LINKS, ENTITY_IMPORT_MAX_RELATIONS,
    ENTITY_EXTRA_FIELDS, ENTITY_KINDS, ENTITY_STATUSES,
)
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

EXPORT_VERSION = 1
LIST_KEYS = ("aliases", "context_words", "emails", "phones")
TEXT_KEYS = ("summary", "address", "birthday", "org", "title", "notes")


class ImportError_(ValueError):
    """Unreadable import body."""


# ── JSON export ───────────────────────────────────────────────────────────

def export_data(owner: Any) -> dict:
    from core.database import EntityLink, EntityRelIndex
    from src.entities import store as es
    owner = es.norm_owner(owner)
    entities = es.list_entities(owner, include_archived=True)
    ids = {e["id"] for e in entities}
    with es._session() as db:
        rels = es._visible(db.query(EntityRelIndex), EntityRelIndex, owner).filter(
            EntityRelIndex.to_id.isnot(None),
            EntityRelIndex.from_id.in_(ids) | EntityRelIndex.to_id.in_(ids)).all() if ids else []
        links = es._visible(db.query(EntityLink), EntityLink, owner).filter(
            EntityLink.entity_id.in_(ids)).all() if ids else []
        relations = [{"from_id": r.from_id, "to_id": r.to_id, "type": r.type, "note": r.note or "",
                      **({"since": r.since} if r.since else {}), **({"until": r.until} if r.until else {})}
                     for r in rels if r.from_id in ids and r.to_id in ids and r.type != "possible_duplicate"]
        link_rows = [{"entity_id": ln.entity_id, "target_type": ln.target_type,
                      "target_id": ln.target_id, "note": ln.note or ""} for ln in links]
    out_entities = []
    for e in entities:
        item = {k: v for k, v in e.items() if k not in ("owner", "name_key", "alias_keys")}
        out_entities.append(item)
    return {"format": "outis-entities", "version": EXPORT_VERSION,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "entities": out_entities, "relations": relations, "links": link_rows}


# ── vCard 4.0 ─────────────────────────────────────────────────────────────

def _vc_escape(value: Any) -> str:
    text = str(value or "")
    text = text.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")
    return text.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def _fold(line: str) -> str:
    """Fold at 75 octets, never inside UTF-8 sequence (RFC 6350 3.2)."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts, current, size = [], "", 0
    limit = 75
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > limit:
            parts.append(current)
            current, size, limit = "", 0, 74
        current += ch
        size += n
    parts.append(current)
    return "\r\n ".join(parts)


def _name_parts(name: str) -> tuple[str, str]:
    words = (name or "").split()
    if len(words) < 2:
        return "", name or ""
    return words[-1], " ".join(words[:-1])


NOTE_MARK = "-- Outis --"
SUMMARY_PREFIX = "Summary: "
UNCHECKED_MARK = " (unchecked)"
UNCHECKED_LINE = "Not checked by you (assistant or outside content): "
DERIVED_PARAM = ";X-OUTIS-DERIVED=1"
_BDAY_YEARLESS = re.compile(r"--(\d{2})-?(\d{2})")
_BDAY_OMIT_YEAR = "1604"


def _bday_line(value: Any, v3: bool) -> str:
    """BDAY for YYYY-MM-DD or --MM-DD."""
    text = str(value or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return f"BDAY:{text if v3 else text.replace('-', '')}"
    match = _BDAY_YEARLESS.fullmatch(text)
    if not match:
        return ""
    mm, dd = match.groups()
    if v3:
        return f"BDAY;X-APPLE-OMIT-YEAR={_BDAY_OMIT_YEAR}:{_BDAY_OMIT_YEAR}-{mm}-{dd}"
    return f"BDAY:--{mm}{dd}"


def _parse_bday(head: str, value: str) -> str:
    """BDAY -> YYYY-MM-DD / --MM-DD ('' if unreadable)."""
    text = value.strip()
    match = _BDAY_YEARLESS.match(text)
    if match:
        return f"--{match.group(1)}-{match.group(2)}"
    digits = re.sub(r"\D", "", text.split("T", 1)[0])
    if len(digits) != 8:
        return ""
    omit = re.search(r"X-APPLE-OMIT-YEAR=(\d{4})", head, re.I)
    if omit and digits[:4] == omit.group(1):
        return f"--{digits[4:6]}-{digits[6:]}"
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"
_RELATED_TYPES = {"contact", "acquaintance", "friend", "met", "co-worker", "colleague", "co-resident",
                  "neighbor", "child", "parent", "sibling", "spouse", "kin", "muse", "crush", "date",
                  "sweetheart", "agent", "emergency"}
_RELATED_MAP = {"family": "kin", "knows": "acquaintance", "related_to": "contact", "coworker": "co-worker",
                "neighbour": "neighbor"}
_RELATED_SYMMETRIC = {"contact", "acquaintance", "friend", "met", "co-worker", "colleague", "co-resident",
                      "neighbor", "sibling", "spouse", "kin", "date", "sweetheart"}
_RELATED_INVERSE = {"parent": "child", "child": "parent"}
_PROP_FIELDS = (("FN", ("name",)), ("NICKNAME", ("aliases",)), ("NOTE", ("summary", "notes")),
                ("ORG", ("org",)), ("TITLE", ("title",)), ("EMAIL", ("emails",)), ("TEL", ("phones",)),
                ("ADR", ("address",)), ("BDAY", ("birthday",)))


def _outside(source: Any, human: tuple = ("user", "contacts")) -> bool:
    from src.entities.context import trusted_source
    return not trusted_source(source, human, own_unrecorded=False)


def card_context(owner: Any, people: list[dict]) -> dict[str, dict]:
    """Per person id: ``relations`` (both directions) and ``trust`` (field sources)."""
    from core.database import EntityIndex, EntityRelIndex
    from src.entities import store as es
    owner = es.norm_owner(owner)
    ids = [p["id"] for p in people]
    out: dict[str, dict] = {i: {"relations": [], "trust": {}} for i in ids}
    if not ids:
        return out
    with es._session() as db:
        for row in es._visible_read(db.query(EntityIndex), EntityIndex, owner).filter(EntityIndex.id.in_(ids)).all():
            try:
                out[row.id]["trust"] = loads_or(row.trust, {}) or {}
            except (TypeError, ValueError):
                out[row.id]["trust"] = {}
        rels = es._visible(db.query(EntityRelIndex), EntityRelIndex, owner).filter(
            EntityRelIndex.to_id.isnot(None),
            EntityRelIndex.from_id.in_(ids) | EntityRelIndex.to_id.in_(ids)).all()
        other_ids = {r.to_id for r in rels} | {r.from_id for r in rels}
        others = {e.id: e for e in es._visible_read(db.query(EntityIndex), EntityIndex, owner).filter(
            EntityIndex.id.in_(other_ids)).all()} if other_ids else {}
        for r in rels:
            if r.type == "possible_duplicate":
                continue
            for me, other_id, direction in ((r.from_id, r.to_id, "out"), (r.to_id, r.from_id, "in")):
                other = others.get(other_id)
                if me in out and other is not None and other_id != me:
                    out[me]["relations"].append({
                        "type": r.type, "direction": direction, "other_name": other.name or "",
                        "other_kind": other.kind or "", "note": r.note or "", "source": r.source or "system"})
    for item in out.values():
        item["relations"].sort(key=lambda r: (r["direction"] != "out", r["type"], r["other_name"].lower()))
    return out


def _rel_label(rel_type: str) -> str:
    return str(rel_type or "related_to").replace("_", " ")


def _outside_props(entity: dict, trust: dict) -> list[str]:
    fields = (trust or {}).get("fields") or {}
    origin = (trust or {}).get("origin") or entity.get("origin") or "system"
    props = []
    for prop, keys in _PROP_FIELDS:
        if any(entity.get(k) and _outside(fields.get(k) or origin) for k in keys):
            props.append(prop)
    return props


def vcard_for(entity: dict, *, version: str = "4.0", context: Optional[dict] = None) -> str:
    """Person as vCard (4.0 download, 3.0 CardDAV)."""
    v3 = version == "3.0"
    context = context or {}
    relations = context.get("relations") or []
    family, given = _name_parts(entity.get("name") or "")
    lines = ["BEGIN:VCARD", f"VERSION:{'3.0' if v3 else '4.0'}",
             f"UID:{_vc_escape('urn:outis:entity:' + str(entity.get('id') or ''))}",
             f"FN:{_vc_escape(entity.get('name'))}",
             f"N:{_vc_escape(family)};{_vc_escape(given)};;;"]
    for alias in entity.get("aliases") or []:
        lines.append(f"NICKNAME:{_vc_escape(alias)}")
    for i, email in enumerate(entity.get("emails") or []):
        pref = (";TYPE=INTERNET" + (",PREF" if i == 0 else "")) if v3 else (";PREF=1" if i == 0 else "")
        lines.append(f"EMAIL{pref}:{_vc_escape(email)}")
    for i, phone in enumerate(entity.get("phones") or []):
        pref = (";TYPE=VOICE" + (",PREF" if i == 0 else "")) if v3 else ((";PREF=1" if i == 0 else "") + ";VALUE=text")
        lines.append(f"TEL{pref}:{_vc_escape(phone)}")
    if entity.get("address"):
        lines.append(f"ADR:;;{_vc_escape(entity['address'])};;;;")
    bday = _bday_line(entity.get("birthday"), v3)
    if bday:
        lines.append(bday)
    org = entity.get("org") or ""
    org_rel = None if org else next((r for r in relations if r["direction"] == "out"
                                     and r["type"] in ("works_at", "member_of") and r["other_kind"] == "org"), None)
    if org_rel is not None:
        org = org_rel["other_name"]
    if org:
        lines.append(f"ORG{DERIVED_PARAM if org_rel is not None else ''}:{_vc_escape(org)}")
    if entity.get("title"):
        lines.append(f"TITLE:{_vc_escape(entity['title'])}")
    note_rels, item = [], 0
    for rel in relations:
        if rel is org_rel:
            continue
        mark = UNCHECKED_MARK if _outside(rel["source"], ("user",)) else ""
        rtype = str(rel["type"] or "").lower()
        rtype = _RELATED_MAP.get(rtype, rtype)
        label = _rel_label(rel["type"])
        if rel["direction"] == "in" and rtype not in _RELATED_SYMMETRIC:
            rtype = _RELATED_INVERSE.get(rtype, "")
            label = rtype
        if rel["other_kind"] == "person" and not mark and rtype:
            if v3:
                item += 1
                lines.append(f"item{item}.X-ABRELATEDNAMES:{_vc_escape(rel['other_name'])}")
                lines.append(f"item{item}.X-ABLabel:{_vc_escape(label)}")
            else:
                type_param = f";TYPE={rtype}" if rtype in _RELATED_TYPES else ""
                lines.append(f"RELATED;VALUE=text{type_param}:{_vc_escape(rel['other_name'])}")
            continue
        text = (f"{_rel_label(rel['type'])}: {rel['other_name']}" if rel["direction"] == "out"
                else f"this person is {rel['other_name']}'s {_rel_label(rel['type'])}")
        note_rels.append(text + (f" ({rel['note']})" if rel["note"] else "") + mark)
    head = entity.get("notes") or ""
    summary = " ".join(str(entity.get("summary") or "").split())
    tail = [SUMMARY_PREFIX + summary] if summary else []
    facts = [f for f in entity.get("facts") or [] if isinstance(f, dict) and str(f.get("text") or "").strip()]
    if facts:
        tail.append("Facts:")
        tail += [f"- {f['text']}" + (UNCHECKED_MARK if _outside(f.get("source"), ("user",)) else "") for f in facts]
    if note_rels:
        tail.append("Relations:")
        tail += [f"- {r}" for r in note_rels]
    props = _outside_props(entity, context.get("trust") or {})
    if org_rel is not None and _outside(org_rel["source"], ("user",)) and "ORG" not in props:
        props.append("ORG")
    n_facts = sum(1 for f in facts if _outside(f.get("source"), ("user",)))
    n_rels = sum(1 for r in relations if _outside(r["source"], ("user",)))
    flagged = props + ([f"{n_facts} fact{'s' if n_facts != 1 else ''}"] if n_facts else []) \
        + ([f"{n_rels} relation{'s' if n_rels != 1 else ''}"] if n_rels else [])
    if flagged:
        tail.append(UNCHECKED_LINE + ", ".join(flagged))
    note = head + (("\n" if head else "") + NOTE_MARK + "\n" + "\n".join(tail) if tail else "")
    if note:
        lines.append(f"NOTE:{_vc_escape(note)}")
    lines.append("END:VCARD")
    return "".join(_fold(line) + "\r\n" for line in lines)


def people_for_export(owner: Any, entity_id: Optional[str] = None) -> list[dict]:
    from src.entities import store as es
    if entity_id:
        entity = es.get_entity(owner, entity_id)
        if entity["kind"] != "person":
            raise es.EntityError("only people export as vCards")
        return [entity]
    return es.list_entities(owner, kind="person")


def export_vcards(owner: Any, entity_id: Optional[str] = None, *, version: str = "4.0") -> str:
    people = people_for_export(owner, entity_id)
    ctx = card_context(owner, people)
    return "".join(vcard_for(p, version=version, context=ctx.get(p["id"])) for p in people)


def _vc_unescape(value: str) -> str:
    out, i = [], 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            out.append("\n" if nxt in "nN" else nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _split_unescaped(value: str, sep: str) -> list[str]:
    parts, current, i = [], "", 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            current += value[i:i + 2]
            i += 2
            continue
        if ch == sep:
            parts.append(current)
            current = ""
        else:
            current += ch
        i += 1
    parts.append(current)
    return parts


_QP = re.compile(r"ENCODING=QUOTED-PRINTABLE", re.I)
_CHARSET = re.compile(r"CHARSET=([A-Za-z0-9_-]+)", re.I)


def _qp_decode(head: str, value: str) -> str:
    """vCard 2.1 QUOTED-PRINTABLE (optional CHARSET)."""
    import quopri
    match = _CHARSET.search(head)
    charset = match.group(1) if match else "utf-8"
    raw = quopri.decodestring(value.encode("latin-1", errors="replace"))
    try:
        return raw.decode(charset, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _vcard_lines(text: str) -> list[str]:
    """Logical lines: any line end, unfolded, QP soft breaks joined."""
    normal = re.sub(r"\r\n?|\n", "\n", str(text or ""))
    unfolded = re.sub(r"\n[ \t]", "", normal)
    out: list[str] = []
    for line in unfolded.split("\n"):
        if out and _QP.search(out[-1].split(":", 1)[0]) and out[-1].endswith("="):
            out[-1] = out[-1][:-1] + line
        else:
            out.append(line)
    return out


def parse_vcards(text: str) -> list[dict]:
    """vCards (2.1/3.0/4.0) -> person dicts."""
    cards, card = [], None
    for raw in _vcard_lines(text):
        if not raw.strip():
            continue
        if ":" not in raw:
            continue
        head, value = raw.split(":", 1)
        if _QP.search(head):
            value = _qp_decode(head, value)
        prop = head.split(";", 1)[0].split(".")[-1].upper()
        if prop == "BEGIN" and value.strip().upper() == "VCARD":
            card = {"kind": "person", "aliases": [], "emails": [], "phones": []}
            continue
        if card is None:
            continue
        if prop == "END":
            if card.get("name"):
                cards.append(card)
            card = None
            if len(cards) > ENTITY_IMPORT_MAX:
                break  # one past limit: import refuses
            continue
        if prop == "FN":
            card["name"] = _vc_unescape(value).strip()
        elif prop == "N" and not card.get("name"):
            family, given = (_split_unescaped(value, ";") + ["", ""])[:2]
            card["name"] = " ".join(x for x in [_vc_unescape(given), _vc_unescape(family)] if x).strip()
        elif prop == "NICKNAME":
            card["aliases"] += [_vc_unescape(x).strip() for x in _split_unescaped(value, ",") if x.strip()]
        elif prop == "EMAIL":
            card["emails"].append(_vc_unescape(value).strip())
        elif prop == "TEL":
            card["phones"].append(_vc_unescape(value).strip().removeprefix("tel:"))
        elif prop == "ADR":
            parts = [_vc_unescape(x).strip() for x in _split_unescaped(value, ";")]
            card["address"] = ", ".join(p for p in parts if p)
        elif prop == "BDAY":
            bday = _parse_bday(head, value)
            if bday:
                card["birthday"] = bday
        elif prop == "ORG":
            if DERIVED_PARAM[1:].upper() in head.upper():
                continue
            card["org"] = _vc_unescape(_split_unescaped(value, ";")[0]).strip()
        elif prop == "TITLE":
            card["title"] = _vc_unescape(value).strip()
        elif prop == "NOTE":
            note = _vc_unescape(value)
            head, mark, tail = note.partition(NOTE_MARK)
            card["notes"] = head.strip()
            if mark:
                section = ""
                for line in tail.splitlines():
                    if not section and line.startswith(SUMMARY_PREFIX):
                        card["summary"] = line[len(SUMMARY_PREFIX):].strip()
                    elif line.endswith(":") and not line.startswith("- "):
                        section = line
                    elif section == "Facts:" and line.startswith("- "):
                        card.setdefault("facts", []).append(line[2:].removesuffix(UNCHECKED_MARK).strip())
        elif prop == "UID":
            uid = _vc_unescape(value).strip()
            card["id"] = uid.removeprefix("urn:outis:entity:").removeprefix("urn:odysseus:entity:")
    return cards


# ── import ────────────────────────────────────────────────────────────────

def _merge_fields(current: dict, item: dict) -> dict:
    """Patch adding ``item`` data to ``current``, no overwrite."""
    patch: dict = {}
    for key in LIST_KEYS:
        mine = list(current.get(key) or [])
        lower = {str(x).lower() for x in mine}
        extra = [x for x in item.get(key) or [] if str(x).strip() and str(x).lower() not in lower]
        if extra:
            patch[key] = mine + extra
    for key in TEXT_KEYS:
        if not (current.get(key) or "").strip() and str(item.get(key) or "").strip():
            patch[key] = str(item[key])
    have = current.get("fields") or {}
    extra_fields = {k: v for k, v in (item.get("fields") or {}).items() if not have.get(k)}
    if extra_fields:
        patch["fields"] = extra_fields
    return patch


def _clean_item(raw: Any) -> Optional[dict]:
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("name") or "").strip()
    if not name:
        return None
    kind = str(raw.get("kind") or "person").strip().lower()
    if kind not in ENTITY_KINDS:
        return None
    item = {"name": name, "kind": kind}
    for key in LIST_KEYS:
        values = raw.get(key)
        item[key] = [str(v) for v in values if isinstance(v, (str, int, float))] if isinstance(values, list) else []
    for key in TEXT_KEYS:
        if isinstance(raw.get(key), str):
            item[key] = raw[key]
    fields = raw.get("fields") if isinstance(raw.get("fields"), dict) else {}
    item["fields"] = {k: v for k, v in fields.items() if k in ENTITY_EXTRA_FIELDS
                      and isinstance(v, (str, list)) and v}
    status = str(raw.get("status") or "confirmed").lower()
    item["status"] = status if status in ENTITY_STATUSES else "confirmed"
    facts = []
    raw_facts = raw.get("facts") if isinstance(raw.get("facts"), list) else []
    for fact in raw_facts[-ENTITY_FACTS_MAX:]:
        if isinstance(fact, dict) and str(fact.get("text") or "").strip():
            facts.append({"text": str(fact["text"]), "source": "import"})
        elif isinstance(fact, str) and fact.strip():
            facts.append({"text": fact, "source": "import"})
    item["facts"] = facts
    item["ref"] = str(raw.get("id") or "").strip() or None
    from src.entities import store as es
    item["id"] = es.keepable_id(item["ref"])
    return item


def import_data(owner: Any, data: Any) -> dict:
    """JSON export dict or vCard text -> caller's entities."""
    from src.entities import store as es
    owner = es.norm_owner(owner)
    if isinstance(data, str):
        if "BEGIN:VCARD" not in data.upper():
            raise ImportError_("not a vCard or entities export")
        raw_entities, raw_relations, raw_links = parse_vcards(data), [], []
    elif isinstance(data, dict) and isinstance(data.get("entities"), list):
        raw_entities = data["entities"]
        raw_relations = data.get("relations") if isinstance(data.get("relations"), list) else []
        raw_links = data.get("links") if isinstance(data.get("links"), list) else []
    else:
        raise ImportError_("expected an entities export (JSON with an \"entities\" list) or vCards")
    if len(raw_entities) > ENTITY_IMPORT_MAX:
        raise ImportError_(f"at most {ENTITY_IMPORT_MAX} entities per import")

    id_map: dict[str, str] = {}
    created = merged = skipped = 0
    for raw in raw_entities:
        item = _clean_item(raw)
        if item is None:
            skipped += 1
            continue
        target = None
        if item["id"]:
            try:
                found = es.get_entity(owner, item["id"])
                if es.norm_owner(found.get("owner")) == owner:
                    target = found
            except es.EntityError:
                target = None
        if target is None:
            same = [e for e in es.find_by_name(owner, item["name"])
                    if e["kind"] == item["kind"] and es.norm_owner(e.get("owner")) == owner]
            if len(same) == 1:
                target = same[0]
        try:
            if target is not None:
                patch = _merge_fields(target, item)
                if patch:
                    es.update_entity(owner, target["id"], patch, source="import")
                entity_id = target["id"]
                merged += 1
            else:
                data_in = {k: item[k] for k in (*LIST_KEYS, *TEXT_KEYS, "name", "kind", "fields") if k in item}
                data_in["status"] = item["status"]
                entity_id = es.create_entity(owner, data_in, origin="import", entity_id=item["id"])["id"]
                created += 1
            if item["facts"]:
                es.add_facts(owner, entity_id, [(f["text"], f["source"]) for f in item["facts"]])
        except es.EntityError as e:
            logger.info("entity import skipped %r: %s", item["name"], e)
            skipped += 1
            continue
        if item["ref"]:
            id_map[item["ref"]] = entity_id
        id_map.setdefault(f"name:{item['kind']}:{item['name'].lower()}", entity_id)

    if len(raw_relations) > ENTITY_IMPORT_MAX_RELATIONS:
        raise ImportError_(f"at most {ENTITY_IMPORT_MAX_RELATIONS} relations per import")
    if len(raw_links) > ENTITY_IMPORT_MAX_LINKS:
        raise ImportError_(f"at most {ENTITY_IMPORT_MAX_LINKS} links per import")
    rel_rows = []
    for rel in raw_relations:
        if not isinstance(rel, dict):
            continue
        a, b = id_map.get(str(rel.get("from_id") or "")), id_map.get(str(rel.get("to_id") or ""))
        if not a or not b or a == b:
            continue
        rel_rows.append((a, b, str(rel.get("type") or "related_to"), str(rel.get("note") or ""),
                         str(rel.get("since") or ""), str(rel.get("until") or "")))
    link_rows = []
    for ln in raw_links:
        if not isinstance(ln, dict):
            continue
        entity_id = id_map.get(str(ln.get("entity_id") or ""))
        if entity_id:
            link_rows.append((entity_id, ln.get("target_type"), ln.get("target_id"), str(ln.get("note") or "")))
    relations = es.relate_many(owner, rel_rows) if rel_rows else 0
    links = es.link_many(owner, link_rows) if link_rows else 0
    return {"created": created, "merged": merged, "skipped": skipped,
            "relations": relations, "links": links}


# ── forget ────────────────────────────────────────────────────────────────

def _memory_ids_of(owner: str, entity: dict) -> list[str]:
    from src.entities import store as es
    ids = []
    for fact in entity.get("facts") or []:
        source = str(fact.get("source") or "") if isinstance(fact, dict) else ""
        if source.startswith("memory:") and source[7:]:
            ids.append(source[7:])
    ids += es.target_ids(owner, entity["id"], "memory")
    seen, out = set(), []
    for mid in ids:
        if mid not in seen:
            seen.add(mid)
            out.append(mid)
    return out


def _own_memory_map(memory_manager, owner: str) -> dict[str, dict]:
    from src.entities import store as es
    entries = memory_manager.load_all() if memory_manager is not None else []
    return {str(e["id"]): e for e in entries
            if isinstance(e, dict) and e.get("id") and es.norm_owner(e.get("owner")) == owner}


def forget_preview(owner: Any, entity_id: str, memory_manager=None) -> dict:
    """Forget preview: counts plus removable memories."""
    from src.entities import store as es
    owner = es.norm_owner(owner)
    entity = es.get_entity(owner, entity_id, with_graph=True)
    own = _own_memory_map(memory_manager, owner)
    memories = [{"id": mid, "text": str(own[mid].get("text") or "")[:200]}
                for mid in _memory_ids_of(owner, entity) if mid in own]
    return {"id": entity["id"], "name": entity["name"], "facts": len(entity.get("facts") or []),
            "relations": len(entity.get("relations") or []), "links": len(entity.get("links") or []),
            "memories": memories}


def _delete_memories(memory_manager, owner: str, ids: Iterable[str], memory_vector=None) -> int:
    from src.entities import store as es
    wanted = set(ids)
    if not wanted or memory_manager is None:
        return 0
    from src.memory.store import MEMORY_STORE_LOCK
    with MEMORY_STORE_LOCK:
        entries = memory_manager.load_all_for_update()
        keep, gone = [], []
        for entry in entries:
            if (isinstance(entry, dict) and str(entry.get("id")) in wanted
                    and es.norm_owner(entry.get("owner")) == owner):
                gone.append(str(entry["id"]))
            else:
                keep.append(entry)
        if gone:
            memory_manager.save(keep)
    if gone:
        if memory_vector is not None and getattr(memory_vector, "healthy", False):
            for mid in gone:
                try:
                    memory_vector.remove(mid)
                except Exception:
                    logger.debug("forget: vector entry %s not removed", mid, exc_info=True)
    return len(gone)


def forget(owner: Any, entity_id: str, memory_manager=None, *, also_memories: bool = False,
           memory_vector=None) -> dict:
    from src.entities import resolve as entity_resolve, store as es
    owner = es.norm_owner(owner)
    preview = forget_preview(owner, entity_id, memory_manager)
    es.delete_entity(owner, entity_id, purge=True)
    entity_resolve.forget_owner_cache(owner)
    removed = 0
    if also_memories and preview["memories"]:
        removed = _delete_memories(memory_manager, owner, [m["id"] for m in preview["memories"]], memory_vector)
    return {"forgotten": preview["name"], "relations": preview["relations"], "links": preview["links"],
            "facts": preview["facts"], "memories_deleted": removed}
