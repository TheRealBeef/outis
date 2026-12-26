"""Entities for a chat turn: @-picked ones (full card, "entities mentioned") and ones the search finds for the
conversation query (one-line possible matches, "entities: possible matches").

Matches: wiki search over the entity pages (words + meaning, title / alias names), strong hits only
(``src/vault/recall.strong``), latest message and earlier turns fused (weighted RRF); no hit cap.
Setting ``entity_recall``."""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Optional

from core.lru import LRU
from src.constants import ENTITY_CONTEXT_FACTS, ENTITY_CONTEXT_TEXT_CHARS, WIKI_RECALL_CACHE
from src.settings.read import setting_bool

logger = logging.getLogger(__name__)

LABEL = "entities mentioned"
RECALL_LABEL = "entities: possible matches"
RECALL_LEAD = ("Entity cards found by search for this conversation, best last; any may be someone or "
               "something else with a similar name or topic. find_entities {\"id\": <id>} for the full card.")
_VIA_TEXT = {"name": "name", "meaning": "meaning", "terms": "words"}
_RECALL_CACHE = LRU(WIKI_RECALL_CACHE)
MENTION_TOKEN = re.compile(r"@\[([^\]\n]{1,200})\]\(entity:([A-Za-z0-9_.:%-]{1,240})\)")


def enabled() -> bool:
    return setting_bool("entity_context")


def recall_enabled() -> bool:
    return setting_bool("entity_recall")


def strip_tokens(text: str) -> str:
    """Replace entity tokens with plain name."""
    return MENTION_TOKEN.sub(lambda m: m.group(1), text or "")


def explicit_ids(text: str) -> list[str]:
    from urllib.parse import unquote
    seen, out = set(), []
    for m in MENTION_TOKEN.finditer(text or ""):
        entity_id = unquote(m.group(2))
        if entity_id and entity_id not in seen:
            seen.add(entity_id)
            out.append(entity_id)
    return out


def _short(text: Any, limit: int = ENTITY_CONTEXT_TEXT_CHARS) -> str:
    """One line, max ``limit`` chars."""
    from core.text_clip import clip
    return clip(text, limit, flat=True)


# ── context block ─────────────────────────────────────────────────────────

def _entity_lines(owner: str, entity: dict) -> list[str]:
    from src.entities import store as entity_store, vault_entities
    head = f"- {_short(entity['name'], 120)} ({entity.get('kind') or 'entity'})"
    if entity.get("summary"):
        head += f": {_short(entity['summary'])}"
    if entity.get("id"):
        head += f" · id {entity['id']}"
    lines = [head]
    if entity.get("aliases"):
        lines.append("  also known as: " + _short(", ".join(entity["aliases"][:6])))
    card = [x for x in (entity.get("title"), entity.get("org")) if x]
    if card:
        lines.append("  " + _short(" at ".join(card)))
    for fact in (entity.get("facts") or [])[-ENTITY_CONTEXT_FACTS:]:
        text = fact.get("text") if isinstance(fact, dict) else str(fact)
        day = vault_entities.as_of(fact.get("at")) if isinstance(fact, dict) else ""
        if text:
            lines.append(f"  fact: {_short(text)}" + (f" (as of {day})" if day else ""))
    try:
        rels = entity_store.relations_of(owner, entity["id"])[:6]
    except Exception:
        rels = []
    shown_rels = []
    for rel in rels:
        other = rel.get("other_name") or ""
        if other:
            lines.append(f"  {_short(rel.get('type') or 'related to', 60)}: {_short(other, 120)}")
            shown_rels.append(rel)
    entity["_shown_relations"] = shown_rels
    from src.vault import library
    for rule in library.entity_rules(entity, trusted=trusted_source(entity.get("text_source") or entity.get("origin"))):
        lines.append("  rule (the user's, when working on it): " + _short(_ITEM_MARK.sub("", rule, count=1)))
    return lines


_ITEM_MARK = re.compile(r"^\s{0,3}(?:[-*+]|\d+[.)])\s+")


_HUMAN_SOURCES = ("user", "contacts")


def trusted_source(source, human: tuple = _HUMAN_SOURCES, *, own_unrecorded: bool = True) -> bool:
    """Person's source, or clean harvest write (``ENTITY_CLEAN_SOURCE_PREFIX``)."""
    from src.constants import ENTITY_CLEAN_SOURCE_PREFIX
    source = str(source or "user")
    return (source in human or (own_unrecorded and source in _OWN_UNRECORDED_SOURCES)
            or source.startswith(ENTITY_CLEAN_SOURCE_PREFIX))


_OWN_UNRECORDED_SOURCES = frozenset({"agent", "system", "restored"})


def _arms_gate(entities: list[dict]) -> bool:
    """Any shown text not person-written (nor clean harvest)."""
    for entity in entities:
        if not trusted_source(entity.get("origin")):
            return True
        if not trusted_source(entity.get("text_source") or entity.get("origin")):
            return True
        for fact in entity.get("facts") or []:
            if isinstance(fact, dict) and not trusted_source(fact.get("source"), ("user",)):
                return True
        for rel in entity.get("_shown_relations") or []:
            if not trusted_source(rel.get("source"), ("user",)):
                return True
            if not trusted_source(rel.get("other_origin")):
                return True
            if not trusted_source(rel.get("other_text_source")):
                return True
    return False


def render(owner: str, winners: list[dict]) -> tuple[str, list[dict]]:
    """(block text, entities shown). No block cap; picked = shown."""
    out, shown = [], []
    for entity in winners:
        out.extend(_entity_lines(owner, entity))
        shown.append(entity)
    return "\n".join(out), shown


def message_for(owner: str, entities: list[dict]) -> Optional[dict]:
    """Late "entities mentioned" message for ``entities`` (given best first, shown best last), or None."""
    body, shown = render(owner, list(reversed(entities)))
    if not body:
        return None
    from src.trust.prompt_security import HEADER_ENTITIES, untrusted_context_message
    msg = untrusted_context_message(LABEL, body, arm_tool_gate=_arms_gate(shown), header=HEADER_ENTITIES)
    msg["_placement"] = "late"
    msg["_entity_ids"] = [e["id"] for e in shown]
    return msg


async def build(owner: Any, message: str) -> tuple[Optional[dict], list[dict]]:
    """(per-turn "entities mentioned" message or None, entities shown best first). ``message``:
    conversation query (picks in the latest and previous user messages, latest first)."""
    if not message or not enabled():
        return None, []
    ids = explicit_ids(message)
    if not ids:
        return None, []
    from src.entities import store as entity_store
    owner = entity_store.norm_owner(owner)

    def _explicit() -> list[dict]:
        found = []
        for entity_id in ids:
            try:
                entity = entity_store.get_entity(owner, entity_id)
            except Exception:
                continue
            if entity and entity.get("status") != "archived":
                found.append(entity)
        return found

    winners = await asyncio.to_thread(_explicit)
    if not winners:
        return None, []
    msg = await asyncio.to_thread(message_for, owner, winners)
    if msg is None:
        return None, []
    try:
        await asyncio.to_thread(entity_store.touch, owner, msg["_entity_ids"])
    except Exception as exc:
        logger.debug("entity touch failed: %s", exc)
    return msg, winners


async def build_message(owner: Any, message: str) -> Optional[dict]:
    """Per-turn "entities mentioned" message, or None."""
    return (await build(owner, message))[0]


# ── recall: possible matches ──────────────────────────────────────────────

def _vault_owners(e_owner: str) -> list:
    """Vaults holding entity pages ``e_owner`` sees: own, plus shared when allowed."""
    from src.entities import store as entity_store
    from src.entities.vault_entities import vault_owner
    owners = [vault_owner(e_owner)]
    if e_owner and entity_store.shared_access(e_owner):
        owners.append(None)
    return owners


def _strong_entity_hits(v_owner, query: str) -> list[dict]:
    from src.constants import VAULT_ENTITIES_FOLDER
    from src.vault import recall as vault_recall, search as vault_search, store as vs
    if not query or not vs.owner_root(v_owner).is_dir():
        return []
    found = vault_search.search_pages(v_owner, query, folder=VAULT_ENTITIES_FOLDER, limit=None)
    return [h for h in found.get("hits") or [] if vault_recall.relevant(h)]


def _hit_id(hit: dict) -> str:
    return str((hit.get("frontmatter") or {}).get("id") or hit.get("id") or "")


def _search(e_owner: str, latest: str, previous: str) -> dict:
    from src.constants import RECALL_LATEST_WEIGHT, RECALL_PREVIOUS_WEIGHT, VAULT_SEARCH_RRF_K
    from src.entities import store as entity_store
    from src.memory.context import cap_earlier_only, fuse_ranked
    from src.vault import store as vs
    if not vs.enabled():
        return {"items": [], "untrusted": 0}
    lists, via = [], {}
    for part, weight, key in ((latest, RECALL_LATEST_WEIGHT, "latest"), (previous, RECALL_PREVIOUS_WEIGHT, "earlier")):
        for v_owner in _vault_owners(e_owner) if part else ():
            hits = [h for h in _strong_entity_hits(v_owner, part) if _hit_id(h)]
            for rank, hit in enumerate(hits, 1):
                seen = via.setdefault(_hit_id(hit), {"via": set(), "latest": None, "earlier": None})
                seen["via"].update(hit.get("via") or ())
                if seen[key] is None:
                    seen[key] = rank
            lists.append((hits, weight))
    fused = cap_earlier_only([h for h, _score in fuse_ranked(lists, key=_hit_id, k=VAULT_SEARCH_RRF_K)],
                             {k for k, v in via.items() if v["latest"] is not None}, _hit_id)
    if not fused:
        return {"items": [], "untrusted": 0}
    by_id = {e["id"]: e for e in entity_store.list_entities(e_owner, ids=[_hit_id(h) for h in fused])}
    items, untrusted = [], 0
    for hit in fused:
        entity = by_id.get(_hit_id(hit))
        if not entity:
            continue
        if not (trusted_source(entity.get("origin"))
                and trusted_source(entity.get("text_source") or entity.get("origin"))):
            untrusted += 1
            continue
        seen = via[entity["id"]]
        items.append({"entity": entity, "via": sorted(seen["via"], key=list(_VIA_TEXT).index),
                      "latest": seen["latest"], "earlier": seen["earlier"]})
    return {"items": items, "untrusted": untrusted}


def recall(owner: Any, latest: str, previous: str = "", *, exclude: Any = ()) -> dict:
    """``{"items": [{entity, via, latest, earlier}] best first, "untrusted": n}``: entities the search
    finds strongly for the latest message ``latest`` and this chat's earlier turns ``previous``
    (weighted lower); ``exclude``: ids already shown (@-picks). Cached per query and index state."""
    latest = " ".join(str(latest or "").split())
    previous = " ".join(str(previous or "").split())
    empty = {"items": [], "untrusted": 0}
    if not (latest or previous) or not recall_enabled():
        return empty
    try:
        from src.entities import resolve, store as entity_store
        from src.vault import recall as vault_recall, search as vault_search
        e_owner = entity_store.norm_owner(owner)
        key = (e_owner, latest, previous, vault_search.generation(), resolve._version(e_owner),
               vault_recall.word_only_floor())
    except Exception as exc:
        logger.debug("entity recall skipped: %s", exc)
        return empty
    out = _RECALL_CACHE.get(key)
    if out is None:
        try:
            out = _search(e_owner, latest, previous)
        except Exception as exc:
            logger.debug("entity recall skipped: %s", exc)
            return empty
        _RECALL_CACHE.put(key, out)
    skip = {str(i) for i in exclude or ()}
    return {"items": [i for i in out["items"] if i["entity"]["id"] not in skip], "untrusted": out["untrusted"]}


def how_matched(item: dict) -> str:
    """"name, meaning" (+ "earlier messages" when only the earlier turns found it)."""
    via = ", ".join(_VIA_TEXT.get(v, v) for v in item.get("via") or ()) or "search"
    return via + ("; earlier messages only" if item.get("latest") is None else "")


def match_card(item: dict) -> str:
    """One line: name (kind): summary · id · how matched."""
    from src.constants import RELATED_SUMMARY_CHARS
    from src.trust.prompt_security import neutralize_text
    entity = item["entity"]
    line = f"- {_short(neutralize_text(entity.get('name')), 120)} ({entity.get('kind') or 'entity'})"
    summary = _short(neutralize_text(entity.get("summary") or entity.get("title") or ""), RELATED_SUMMARY_CHARS)
    if summary:
        line += f": {summary}"
    return line + f" · id {entity['id']} · matched by {how_matched(item)}"


def recall_message_for(items: list[dict], untrusted: int = 0) -> Optional[dict]:
    """Late "possible matches" message (items best first, shown best last), or None."""
    if not items:
        return None
    from src.trust.prompt_security import HEADER_ENTITY_MATCHES, untrusted_context_message
    lines = [RECALL_LEAD]
    if untrusted:
        lines.append(f"{untrusted} more possible match(es) hold outside content: find_entities search shows them.")
    lines.extend(match_card(i) for i in reversed(items))
    msg = untrusted_context_message(RECALL_LABEL, "\n".join(lines), arm_tool_gate=False, header=HEADER_ENTITY_MATCHES)
    msg["_placement"] = "late"
    msg["_entity_ids"] = [i["entity"]["id"] for i in items]
    return msg
