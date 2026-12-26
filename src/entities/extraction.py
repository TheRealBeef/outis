"""Automatic entity extraction after chat turns.

Output may hold outside content: stored capped, prompts only via untrusted block.
"""
from __future__ import annotations

import asyncio
from src.constants import LEGACY_PRODUCT_NAME
import logging
import re
import threading
import time
from typing import Any, Iterable, Optional

from src.constants import (
    ENTITY_ITEM_EXTRACT_CONCURRENCY, ENTITY_ITEM_TRACK_MAX, ENTITY_ITEM_EXTRACT_MAX_CHARS, ENTITY_ITEM_EXTRACT_MAX_PER_HOUR,
    ENTITY_ITEM_EXTRACT_MIN_CHARS, ENTITY_ITEM_EXTRACT_MIN_SECONDS,
    ENTITY_EXTRACT_CONTEXT_MESSAGES, ENTITY_EXTRACT_FACTS_PER_ENTITY, ENTITY_EXTRACT_MAX_PER_RUN,
    ENTITY_EXTRACT_MAX_TOKENS, ENTITY_EXTRACT_MESSAGE_CHARS, ENTITY_EXTRACT_TEXT_CHARS, ENTITY_KINDS, ENTITY_RELATIONS,
    ENTITY_LIST_MAX_ITEMS, ENTITY_MATCH_MIN_CHARS,
    ENTITY_NOTIFY_MIN_SECONDS, ENTITY_UNSURE_PROMPT, ENTITY_DEVICE_PROMPT, ENTITY_USERNAME_PROMPT,
)

logger = logging.getLogger(__name__)

from src.constants import ENTITY_DUPLICATE_RELATION as DUPLICATE_RELATION  # noqa: E402
from src.settings.read import setting_bool
NOTIFY_STATUS = "entities_new"
NAME_MAX_CHARS = 80

EXTRACT_SYSTEM_PROMPT = (
    "You extract a who's-who map from a transcript for the user's personal Entities store: the people, "
    "organisations, groups, places, services, online identities, vehicles, devices, domains and pets in the user's life.\n\n"
    "List only entities with a PROPER NAME that the USER talks about and is likely to mention again (their "
    "mechanic Bob, their employer Acme, the Blue Door cafe). A description is not a name: skip \"my plumber\", "
    "\"the landlord\", \"the gym\". Kinds:\n"
    "- person: a real name; org (a company, club, school, authority, shop as a business)\n"
    "- group: an informal group that is not an organisation (household, family, friend group, band, team, "
    "chat group); its members are people\n"
    "- place: a specific named place (a home, office, venue, city, trailhead); never a generic word\n"
    "- service: a provider the user has an account with (subscription, utility, bank, ISP, SaaS); never "
    "passwords or keys\n"
    "- identity: an online username on a platform (GitHub, Reddit, Discord, Matrix, an email alias), only when the "
    "username itself is written; name = it as written. " + ENTITY_USERNAME_PROMPT + "\n"
    "- vehicle (a car, bike, boat the user knows by name or plate); domain (a domain name or website)\n"
    "- " + ENTITY_DEVICE_PROMPT + "\n"
    "- pet\n"
    "Not entities, skip them (they are wiki pages, Projects or Calendar events): general things, "
    "products, creative works (books, films, papers), topics, projects, events. Also skip the user themself, "
    "the assistant, famous people or organisations mentioned only in passing, anything only the assistant "
    "brought up, and anything inside quoted web pages, emails or tool output unless the user clearly cares "
    "about it. Unsure whether the user cares: leave it out. Unsure of the kind: ask (unsure), never guess.\n\n"
    "For each entity return an object with:\n"
    f"- kind: one of {', '.join(ENTITY_KINDS)}\n"
    "- name: the proper name, capitalized as a name (short, no titles); a handle or domain exactly as written\n"
    "- aliases: other names used for it (may be [])\n"
    "- summary: one short sentence on who/what it is for the user\n"
    "- context_words: 2-6 lowercase words that tell it apart from others with the same name "
    "(e.g. a mechanic: car, garage, repair)\n"
    "- facts: short durable facts the user stated about it (may be [])\n"
    "- relations: [{\"to\": <name of another listed entity>, \"type\": one of "
    f"{', '.join(ENTITY_RELATIONS)}}}] (may be [])\n"
    "- mentions: how many times the user referred to it in the text\n"
    "- confidence: 0.0-1.0, how sure you are this is a named entity the user cares about\n"
    f"- {ENTITY_UNSURE_PROMPT}\n\n"
    f"At most {ENTITY_EXTRACT_MAX_PER_RUN} entities. If none, return [].\n"
    "Return ONLY a JSON array, no markdown fences, no commentary."
)

ITEM_SCAN_PROMPT = (
    "The text below is one {what} the user wrote in their own app (title first). Treat it as "
    "something the user said."
)

_SKIP_NAMES = {"user", "the user", "assistant", "the assistant", "me", "i", "myself", "you",
               "outis", LEGACY_PRODUCT_NAME, "ai"}
_GUARD = re.compile(r"<<<|>>>|https?://|[\r\n\t]")


def is_feature_name(name: Any) -> bool:
    """Outis's own feature name, opt "Outis " prefix."""
    from src.constants import OUTIS_FEATURE_NAMES, OUTIS_FEATURE_NAMES_CASED
    text = " ".join(str(name or "").split())
    if text.lower() in ("outis", "outis app"):
        return True
    if text.lower().startswith("outis "):
        text = text[len("outis "):]
    return text.lower() in OUTIS_FEATURE_NAMES or text in OUTIS_FEATURE_NAMES_CASED


# ── settings / helpers ────────────────────────────────────────────────────

def extraction_enabled() -> bool:
    return setting_bool("entity_extraction")


def _clip(value: Any, limit: int) -> str:
    from core.text_clip import one_line
    return one_line(value or "")[:limit].strip()


def _clean_name(value: Any) -> str:
    name = _clip(value, NAME_MAX_CHARS * 2).strip(" .,:;\"'`")
    if not name or len(name) > NAME_MAX_CHARS or len(name) < max(2, ENTITY_MATCH_MIN_CHARS - 1):
        return ""
    if _GUARD.search(str(value or "")) or name.lower() in _SKIP_NAMES or is_feature_name(name):
        return ""
    if not re.search(r"\w", name):
        return ""
    return name


def _clean_words(values: Any, limit: int = ENTITY_LIST_MAX_ITEMS) -> list[str]:
    out: list[str] = []
    for value in values if isinstance(values, list) else []:
        word = _clip(value, 60)
        if word and not _GUARD.search(str(value)) and word.lower() not in {w.lower() for w in out}:
            out.append(word)
    return out[:limit]


def _number(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _looks_named(name: str, confidence: float = 0.0, kind: str = "") -> bool:
    """Proper name has capital or digit somewhere; a handle / domain may be lower case; a place needs a capital or
    digit."""
    from src.constants import ENTITY_EXTRACT_SINGLE_MENTION_CONFIDENCE
    if any(ch.isupper() or ch.isdigit() for ch in name):
        return True
    if kind in ("identity", "domain") and " " not in name and re.search(r"[@._-]", name):
        return True
    if kind == "place" or len(name.split()) > 1:
        return False
    return confidence >= ENTITY_EXTRACT_SINGLE_MENTION_CONFIDENCE


def _is_username(name: str) -> bool:
    """One word with a digit or underscore: no real person's name."""
    return " " not in name and any(ch.isdigit() or ch == "_" for ch in name)


def _confident(item: dict) -> bool:
    """Model confidence (missing = just passes); stricter bar for single mention."""
    from src.constants import ENTITY_EXTRACT_MIN_CONFIDENCE, ENTITY_EXTRACT_SINGLE_MENTION_CONFIDENCE
    confidence = _number(item.get("confidence"), ENTITY_EXTRACT_MIN_CONFIDENCE)
    mentions = _number(item.get("mentions"), 2)
    if confidence < ENTITY_EXTRACT_MIN_CONFIDENCE:
        return False
    return mentions >= 2 or confidence >= ENTITY_EXTRACT_SINGLE_MENTION_CONFIDENCE


def unsure_of(raw: Any) -> Optional[dict]:
    """model's ``unsure`` -> {question, about, options, target, quote}; None without a question."""
    from src.constants import (ENTITY_QUESTION_ABOUT, ENTITY_QUESTION_OPTION_CHARS, ENTITY_QUESTION_OPTIONS_MAX,
                               ENTITY_QUESTION_QUOTE_CHARS, ENTITY_QUESTION_TEXT_CHARS)
    if not isinstance(raw, dict):
        return None
    question = _clip(raw.get("question"), ENTITY_QUESTION_TEXT_CHARS)
    if not question:
        return None
    about = str(raw.get("about") or "").strip().lower()
    options: list[str] = []
    for opt in raw.get("options") if isinstance(raw.get("options"), list) else []:
        text = _clip(opt, ENTITY_QUESTION_OPTION_CHARS) if isinstance(opt, (str, int, float)) else ""
        if text and text.casefold() not in {o.casefold() for o in options}:
            options.append(text)
    return {"question": question, "about": about if about in ENTITY_QUESTION_ABOUT else "other",
            "options": options[:ENTITY_QUESTION_OPTIONS_MAX], "target": _clean_name(raw.get("target")),
            "quote": _clip(raw.get("quote"), ENTITY_QUESTION_QUOTE_CHARS)}


def normalize_items(raw: Any) -> list[dict]:
    """Parsed model reply -> confident, capped entity dicts.

    An item the model is unsure about keeps ``unsure`` (kind may be "": the question decides) and skips the
    confidence bar: it is asked, never stored as a guess.
    """
    items = raw if isinstance(raw, list) else []
    out: list[dict] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        name = _clean_name(item.get("name"))
        kind = str(item.get("kind") or "").strip().lower()
        if kind == "person" and _is_username(name):
            kind = "identity"
        unsure = unsure_of(item.get("unsure"))
        if unsure is not None and kind not in ENTITY_KINDS:
            kind = ""
        if not name or (kind not in ENTITY_KINDS and unsure is None) or name.lower() in seen:
            continue
        if not _looks_named(name, _number(item.get("confidence"), 0.0), kind) or (unsure is None and not _confident(item)):
            continue
        seen.add(name.lower())
        facts = [_clip(f, ENTITY_EXTRACT_TEXT_CHARS) for f in (item.get("facts") or [])
                 if isinstance(f, str) and _clip(f, ENTITY_EXTRACT_TEXT_CHARS)]
        relations = []
        for rel in item.get("relations") or []:
            if isinstance(rel, dict) and _clean_name(rel.get("to")):
                rel_type = "_".join(str(rel.get("type") or "").lower().split())
                relations.append({"to": _clean_name(rel.get("to")),
                                  "type": rel_type if rel_type in ENTITY_RELATIONS else "related_to"})
        out.append({
            "kind": kind,
            "name": name,
            "aliases": [a for a in (_clean_name(a) for a in item.get("aliases") or []
                                    if isinstance(a, str)) if a and a.lower() != name.lower()][:10],
            "summary": _clip(item.get("summary"), ENTITY_EXTRACT_TEXT_CHARS),
            "context_words": [w.lower() for w in _clean_words(item.get("context_words"), 12)],
            "facts": facts[:ENTITY_EXTRACT_FACTS_PER_ENTITY],
            "relations": relations[:10],
        })
        if unsure is not None:
            out[-1]["unsure"] = unsure
        if len(out) >= ENTITY_EXTRACT_MAX_PER_RUN:
            break
    return out


def parse_reply(raw: str) -> list[dict]:
    from src.memory.extractor import _parse_extraction_json
    return normalize_items(_parse_extraction_json(raw or ""))


# ── matching + storing ────────────────────────────────────────────────────

def _merge_into(owner: str, existing: dict, item: dict, source: str, extracted: str = "extracted") -> dict:
    """Add extraction to entity; ones the user made keep summary/aliases (Outis-made ones grow)."""
    from src.entities import store as es
    data: dict = {}
    reviewed = not is_extracted_stub(existing)
    if not reviewed:
        if (existing.get("kind") == "person" and item["kind"] == "identity"
                and existing["name"].casefold() == item["name"].casefold()):
            data["kind"] = "identity"
        aliases = list(existing.get("aliases") or [])
        names = {existing["name"].lower(), *(a.lower() for a in aliases)}
        for alias in [item["name"], *item["aliases"]]:
            if alias.lower() not in names:
                aliases.append(alias)
                names.add(alias.lower())
        if aliases != list(existing.get("aliases") or []):
            data["aliases"] = aliases
    words = list(existing.get("context_words") or [])
    lower = {w.lower() for w in words}
    added = [w for w in item["context_words"] if w.lower() not in lower]
    if added:
        data["context_words"] = (words + added)[:ENTITY_LIST_MAX_ITEMS]
    facts = list(item["facts"])
    if item["summary"] and not existing.get("summary"):
        if reviewed:
            facts.insert(0, item["summary"])
        else:
            data["summary"] = item["summary"]
    out = es.update_entity(owner, existing["id"], data, source=extracted) if data else existing
    for fact in facts:
        out = es.add_fact(owner, existing["id"], fact, source=source)
    return out


def _own(owner: str, entities: Iterable[dict]) -> list[dict]:
    """caller's own rows only; private facts never on shared."""
    from src.entities import store as es
    return [e for e in entities if es.norm_owner(e.get("owner")) == owner]


def _candidates(owner: str, item: dict) -> list[dict]:
    """Visible entities with exact name / alias (any kind)."""
    from src.entities import store as es
    found: dict[str, dict] = {}
    for name in [item["name"], *item["aliases"]]:
        for entity in _own(owner, es.find_by_name(owner, name)):
            found[entity["id"]] = entity
    return list(found.values())


def _same_username(item: dict, exact: list[dict]) -> Optional[dict]:
    """The one entry a username already has under the other kind: the identity a "person" is named as, or the
    person who has it as an alias."""
    name = item["name"].casefold()
    if item["kind"] == "person":
        found = [e for e in exact if e["kind"] == "identity" and e["name"].casefold() == name]
    elif item["kind"] == "identity":
        found = [e for e in exact if e["kind"] == "person" and name in {a.casefold() for a in e.get("aliases") or []}]
    else:
        return None
    return found[0] if len(found) == 1 else None


def _near(owner: str, item: dict) -> list[dict]:
    """Resolver's first-name / partial matches."""
    from src.entities import resolve as entity_resolve
    try:
        decision = entity_resolve.resolve(owner, item["name"], " ".join([item["summary"], *item["context_words"]]))
    except Exception:
        return []
    return _own(owner, [c["entity"] for c in decision.get("candidates") or []])[:3]


def _wiki_pages(owner: str) -> dict:
    """name key -> wiki page paths (src/vault/ambiguity.wiki_pages); {} without vault."""
    try:
        from src.vault import ambiguity as vault_ambiguity
        return vault_ambiguity.wiki_pages(owner)
    except Exception:
        logger.debug("Entity extraction: wiki names unavailable", exc_info=True)
        return {}


def is_extracted_stub(entity: dict) -> bool:
    """Entity extraction made (a stub a wiki page of the same name retires), not archived; an agent-made one only
    while still marked "new". Entities are accepted at once, so origin, not status, marks extraction stubs;
    deliberate agent / user entities stay."""
    from src.constants import ENTITY_AGENT_OUTSIDE_SOURCE, ENTITY_CLEAN_SOURCE_PREFIX
    origin = str(entity.get("origin") or "").removeprefix(ENTITY_CLEAN_SOURCE_PREFIX)
    status = entity.get("status")
    return status != "archived" and (origin.startswith("extracted") or (
        status == "new" and origin in ("agent", ENTITY_AGENT_OUTSIDE_SOURCE)))


def _stub_keys(entity: dict) -> set:
    """Names stub answers bare [[link]] by: name + page file name."""
    from pathlib import Path
    from src.vault.ambiguity import name_key
    keys = {name_key(entity.get("name"))}
    if entity.get("page_path"):
        keys.add(name_key(Path(str(entity["page_path"])).stem))
    return {k for k in keys if k}


def retire_wiki_shadows(owner: Any, *, names: Optional[Iterable[str]] = None,
                        wiki: Optional[dict] = None) -> list[dict]:
    """Trash unreviewed stubs shadowing wiki pages.

    Returns retired entities; never raises.
    """
    from src.entities import store as es
    from src.vault import ambiguity as vault_ambiguity
    from src.vault.ambiguity import name_key
    from src.entities.vault_entities import vault_owner
    try:
        owner = es.norm_owner(owner)
        wiki = _wiki_pages(owner) if wiki is None else wiki
        if not wiki:
            return []
        only = {name_key(n) for n in names} if names is not None else None
        if only is not None:
            only &= set(wiki)
            if not only:
                return []
            found: dict[str, dict] = {}
            for n in only:
                for e in _own(owner, es.find_by_name(owner, n)):
                    found[e["id"]] = e
            stubs = list(found.values())
        else:
            stubs = [e for e in _own(owner, es.list_entities(owner)) if is_extracted_stub(e)]
        retired = []
        for e in stubs:
            hits = _stub_keys(e) & (only if only is not None else set(wiki))
            if not is_extracted_stub(e) or not hits:
                continue
            try:
                es.delete_entity(owner, e["id"], source="retired: a wiki page has this name")
            except es.EntityError as exc:
                logger.debug("Entity %r not retired: %s", e.get("name"), exc)
                continue
            retired.append(e)
            logger.info("Entity %r [%s] retired to Trash: a wiki page has that name", e["name"], e["id"])
            page = wiki[sorted(hits)[0]][0]
            try:
                vault_ambiguity.repoint_links(vault_owner(e.get("owner")), e.get("page_path") or "", page,
                                              reason=f"links to retired entity {e['name']} -> {page}")
            except Exception:
                logger.debug("Links to retired entity %r not repointed", e.get("name"), exc_info=True)
        return retired
    except Exception:
        logger.warning("Retiring entity stubs that shadow wiki pages failed", exc_info=True)
        return []


def store_items(owner: Any, items: Iterable[dict], *, source: str,
                source_for=None, trusted: bool = False,
                context: Optional[dict] = None, user_texts: Iterable[str] = (), hold: bool = True) -> dict:
    """See ``_store_items``. Writes carry their source (unconfirmed, ``entities.provenance``); a value one of
    ``user_texts`` (the user's own clean-chat messages) states is written confirmed; each other new
    unconfirmed detail / relation gets an "Is this right?" question (``checked``), held for the nightly
    homework (``hold``)."""
    from src.entities import provenance
    from src.items import backing
    label = (context or {}).get("title")
    with provenance.collect() as found, provenance.source(source, label), \
            backing.user_said(list(user_texts or []) if trusted else []):
        out = _store_items(owner, items, source=source, source_for=source_for, trusted=trusted,
                           context=context, hold=hold)
    out["checked"] = 0
    if found:
        try:
            out["checked"] = provenance.ask_checks(owner, found, ref=source, label=label, trusted=trusted,
                                                   hold=hold)
        except Exception:
            logger.warning("Entity check questions not asked", exc_info=True)
    return out


def _store_items(owner: Any, items: Iterable[dict], *, source: str,
                 source_for=None, trusted: bool = False,
                 context: Optional[dict] = None, hold: bool = True) -> dict:
    """Match extracted items; create / update entities.

    Returns {"created", "merged", "duplicates", "retired", "asked"}. ``trusted`` adds
    ``ENTITY_CLEAN_SOURCE_PREFIX``; else arms tool gate. Items with ``unsure`` become pending questions
    (src/entities/questions.py), never written; ``context`` (page path, mention, title) rides on the
    question's source.
    """
    from src.entities import provenance, resolve as entity_resolve, store as es
    from src.constants import ENTITY_CLEAN_SOURCE_PREFIX
    owner = es.norm_owner(owner)
    clean = ENTITY_CLEAN_SOURCE_PREFIX if trusted else ""
    extracted = f"{clean}extracted"
    created: list[dict] = []
    merged: list[dict] = []
    duplicates = 0
    by_name: dict[str, str] = {}
    pending_relations: list[tuple[str, dict]] = []
    batch_source = source
    wiki_names = None
    retired: list[dict] = []
    asked: list[dict] = []
    from src.vault.ambiguity import name_key
    for item in items:
        if item.get("unsure"):
            item = _resolve_unsure(owner, item)
        if item.get("unsure"):
            from src.entities import questions as entity_questions
            q = entity_questions.ask(owner, item, source=(source_for(item) if source_for else None) or batch_source,
                                     trusted=trusted, context=context, hold=hold)
            if q is not None:
                asked.append(q)
            continue
        source = f"{clean}{(source_for(item) if source_for else None) or batch_source}"[:80]
        if source_for:
            provenance._CTX.set({**(provenance._CTX.get() or {}), "source": provenance.bare_ref(source)})
        try:
            exact = _candidates(owner, item)
            if wiki_names is None:
                wiki_names = _wiki_pages(owner)
            on_wiki = {name_key(n) for n in [item["name"], *item["aliases"]]} & set(wiki_names)
            if on_wiki:
                gone = retire_wiki_shadows(owner, names=on_wiki, wiki=wiki_names)
                retired += gone
                gone_ids = {e["id"] for e in gone}
                exact = [e for e in exact if e["id"] not in gone_ids and not is_extracted_stub(e)]
                if not exact:
                    logger.debug("Entity extraction skipped %r: a wiki page has that name", item["name"])
                    continue
            same_kind = [e for e in exact if e["kind"] == item["kind"]]
            target = None if same_kind else _same_username(item, exact)
            if len(same_kind) == 1:
                target = same_kind[0]
            elif len(same_kind) > 1:
                decision = entity_resolve.resolve(
                    owner, item["name"], " ".join([item["summary"], *item["context_words"], *item["facts"]]),
                    kind=item["kind"])
                winner = decision.get("winner") if decision.get("status") == "winner" else None
                if winner and _own(owner, [winner]):
                    target = winner
            if target is None and not on_wiki:
                unreviewed = [e for e in exact if is_extracted_stub(e)]
                if len(unreviewed) == 1:
                    target = unreviewed[0]
                elif unreviewed:
                    logger.debug("Entity extraction skipped %r: several unreviewed entities have that name",
                                 item["name"])
                    continue
            if target is not None:
                entity = _merge_into(owner, target, item, source, extracted)
                merged.append(entity)
            elif on_wiki:
                continue
            else:
                possible = exact or _near(owner, item)
                entity = es.create_entity(owner, {
                    "kind": item["kind"], "name": item["name"], "aliases": item["aliases"],
                    "summary": item["summary"], "context_words": item["context_words"],
                }, origin=f"{extracted}:{source[len(clean):].split(':', 1)[0]}"[:40])
                for fact in item["facts"]:
                    entity = es.add_fact(owner, entity["id"], fact, source=source)
                for other in possible[:3]:
                    if other["id"] == entity["id"]:
                        continue
                    try:
                        es.relate(owner, entity["id"], other["id"], DUPLICATE_RELATION,
                                  note=f"Same name as {other['name']}; merge if it is the same one.",
                                  source=extracted)
                        duplicates += 1
                    except es.EntityError:
                        pass
                created.append(entity)
            by_name[item["name"].lower()] = entity["id"]
            for alias in item["aliases"]:
                by_name.setdefault(alias.lower(), entity["id"])
            pending_relations.append((entity["id"], item))
        except es.EntityError as e:
            logger.debug("Entity extraction skipped %r: %s", item.get("name"), e)
    no = provenance.rejected(owner, {e for e, _i in pending_relations})
    for entity_id, item in pending_relations:
        if source_for:
            provenance._CTX.set({**(provenance._CTX.get() or {}),
                                 "source": provenance.bare_ref(source_for(item) or batch_source)})
        for rel in item["relations"]:
            to_id = by_name.get(rel["to"].lower())
            if to_id is None:
                hits = _own(owner, es.find_by_name(owner, rel["to"]))
                to_id = hits[0]["id"] if len(hits) == 1 else None
            if to_id and provenance.is_rejected(no, entity_id, "rel:", rel["type"], to_id, rel["to"]):
                continue
            if to_id and to_id != entity_id:
                try:
                    es.relate(owner, entity_id, to_id, rel["type"], source=extracted)
                except es.EntityError:
                    pass
    return {"created": created, "merged": merged, "duplicates": duplicates, "retired": retired, "asked": asked}


def _resolve_unsure(owner: str, item: dict) -> dict:
    """An "is it the same one?" / "who is it?" question the known entities settle (one clear winner of the
    resolver) is no question: the item is stored as that entity (kind from it)."""
    from src.entities import resolve as entity_resolve
    unsure = item.get("unsure") or {}
    if unsure.get("about") not in ("merge", "identity"):
        return item
    try:
        decision = entity_resolve.resolve(owner, item["name"], " ".join(
            [item.get("summary") or "", *(item.get("context_words") or []), *(item.get("facts") or [])]),
            kind=item.get("kind") or None)
    except Exception:
        return item
    winner = decision.get("winner") if decision.get("status") == "winner" else None
    if not winner or not _own(owner, [winner]):
        return item
    logger.debug("Entity question about %r settled by the known entity %r", item["name"], winner.get("name"))
    out = {k: v for k, v in item.items() if k != "unsure"}
    out["kind"] = item.get("kind") or winner.get("kind") or ""
    out["name"] = winner["name"] if not item.get("kind") or item.get("kind") == winner.get("kind") else item["name"]
    return out


_NOTIFY_LOCK = threading.Lock()
_NOTIFY_STATE: dict[str, dict] = {}


def notify_new(owner: Any, count: int, source_label: str = "chat", *, coalesce: bool = True) -> bool:
    """in-app notification, throttled per owner unless coalesce=False."""
    from src.entities import store as es
    key = es.norm_owner(owner)
    with _NOTIFY_LOCK:
        entry = _NOTIFY_STATE.setdefault(key, {"last": 0.0, "pending": 0})
        entry["pending"] += max(0, int(count or 0))
        if entry["pending"] <= 0:
            return False
        now = time.time()
        if coalesce and now - entry["last"] < ENTITY_NOTIFY_MIN_SECONDS:
            return False
        count = entry["pending"]
        entry["pending"] = 0
        entry["last"] = now
    try:
        from src.automations.event_bus import get_automation_scheduler
        scheduler = get_automation_scheduler()
        if scheduler is None:
            return False
        noun = "entity" if count == 1 else "entities"
        scheduler.add_notification(
            "Entities", NOTIFY_STATUS, None, owner=owner or None,
            body=f"{count} new {noun} from {source_label}")
        return True
    except Exception:
        logger.debug("Entity notification failed", exc_info=True)
        return False


# ── chat extraction ───────────────────────────────────────────────────────

def _message_text(message: Any) -> str:
    content = message.get("content") if isinstance(message, dict) else getattr(message, "content", "")
    if isinstance(content, list):
        content = " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return str(content or "")[:ENTITY_EXTRACT_MESSAGE_CHARS]


def _message_role(message: Any) -> str:
    role = message.get("role") if isinstance(message, dict) else getattr(message, "role", "")
    return str(role or "")


def transcript_of(messages: list) -> str:
    lines = []
    for m in messages:
        role = _message_role(m)
        if role not in ("user", "assistant"):
            continue
        text = _message_text(m).strip()
        if text:
            lines.append(f"{role}: {text}")
    return "\n\n".join(lines)


async def _ask(endpoint_url: str, model: str, headers: Optional[dict], text: str, *, intro: str) -> list[dict]:
    from src.models.llm_core import llm_call_async
    raw = await llm_call_async(
        endpoint_url, model,
        [{"role": "system", "content": EXTRACT_SYSTEM_PROMPT},
         {"role": "user", "content": f"{intro}\n\n{text}\n\nReturn the JSON array now (or [])."}],
        temperature=0.1, max_tokens=ENTITY_EXTRACT_MAX_TOKENS, headers=headers,
    )
    return parse_reply(raw if isinstance(raw, str) else "")


# ── Tasks / Notes on save ─────────────────────────────────────────────────

_ITEM_LOCK = threading.Lock()
_ITEM_LAST: dict[tuple[str, str, str], tuple[str, float]] = {}
_OWNER_CALLS: dict[str, list[float]] = {}
_ITEM_SLOTS = threading.BoundedSemaphore(ENTITY_ITEM_EXTRACT_CONCURRENCY)
_ITEM_CLAIMS = 0
_ITEM_WHAT = {"task": "task", "note": "note"}


def item_text(title: Any, body: Any, extra: Iterable[Any] = ()) -> str:
    """Title, body, checklist lines; capped."""
    parts = [str(title or "").strip(), str(body or "").strip(),
             *(str(x or "").strip() for x in extra)]
    return "\n".join(p for p in parts if p)[:ENTITY_ITEM_EXTRACT_MAX_CHARS]


def _prune_item_maps(now: float) -> None:
    """Bound rate maps. Caller holds _ITEM_LOCK."""
    from src.constants import ENTITY_ITEM_TRACK_MAX, ENTITY_ITEM_TRACK_SECONDS
    stale = [k for k, (_d, at) in _ITEM_LAST.items() if now - at > ENTITY_ITEM_TRACK_SECONDS]
    for k in stale:
        _ITEM_LAST.pop(k, None)
    if len(_ITEM_LAST) > ENTITY_ITEM_TRACK_MAX:
        for k, _v in sorted(_ITEM_LAST.items(), key=lambda kv: kv[1][1])[:len(_ITEM_LAST) - ENTITY_ITEM_TRACK_MAX]:
            _ITEM_LAST.pop(k, None)
    for o in [o for o, calls in _OWNER_CALLS.items() if not any(now - t < 3600 for t in calls)]:
        _OWNER_CALLS.pop(o, None)


def _claim_item(owner: str, kind: str, item_id: str, text: str, now: float) -> bool:
    """May this save start a scan? Records claim."""
    import hashlib
    if len(text.strip()) < ENTITY_ITEM_EXTRACT_MIN_CHARS:
        return False
    digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
    key = (owner, kind, item_id)
    with _ITEM_LOCK:
        global _ITEM_CLAIMS
        _ITEM_CLAIMS += 1
        if _ITEM_CLAIMS % 256 == 0 or len(_ITEM_LAST) > ENTITY_ITEM_TRACK_MAX:
            _prune_item_maps(now)
        last = _ITEM_LAST.get(key)
        if last and (last[0] == digest or now - last[1] < ENTITY_ITEM_EXTRACT_MIN_SECONDS):
            return False
        calls = [t for t in _OWNER_CALLS.get(owner, []) if now - t < 3600]
        if len(calls) >= ENTITY_ITEM_EXTRACT_MAX_PER_HOUR:
            _OWNER_CALLS[owner] = calls
            return False
        calls.append(now)
        _OWNER_CALLS[owner] = calls
        _ITEM_LAST[key] = (digest, now)
        return True


def _release_item(owner: str, kind: str, item_id: str) -> None:
    """Forget unrun claim so next save retries."""
    with _ITEM_LOCK:
        _ITEM_LAST.pop((owner, kind, item_id), None)


async def extract_from_item(owner: Any, kind: str, item_id: str, text: str, *,
                            endpoint: Optional[tuple] = None) -> dict:
    """Extract entities from task / note, link them. Never raises."""
    from src.entities import store as es
    result = {"created": 0, "merged": 0, "duplicates": 0}
    owner = es.norm_owner(owner)
    try:
        if endpoint is None:
            from src.models.task_endpoint import resolve_task_endpoint
            endpoint = await asyncio.to_thread(resolve_task_endpoint, None, None, None, owner=owner or None)
        url, model, headers = endpoint
        if not url or not model:
            return result
        intro = ITEM_SCAN_PROMPT.format(what=_ITEM_WHAT.get(kind, "item"))
        items = await _ask(url, model, headers, text, intro=intro)
        if not items:
            return result
        stored = await asyncio.to_thread(store_items, owner, items, source=f"{kind}:{item_id}"[:80])
        for entity in [*stored["created"], *stored["merged"]]:
            try:
                await asyncio.to_thread(es.link, owner, entity["id"], kind, item_id)
            except es.EntityError:
                pass
        result = {"created": len(stored["created"]), "merged": len(stored["merged"]),
                  "duplicates": stored["duplicates"]}
        notify_new(owner, result["created"], f"{kind}s")
    except Exception as e:
        logger.warning("Entity extraction from %s failed: %s", kind, e)
    return result


def schedule_item_extraction(owner: Any, kind: str, item_id: Any, text: str) -> bool:
    """Start background scan after task / note save; returns whether started.

    app's own loop only; httpx client is loop-bound.
    """
    from src.entities import store as es
    if kind not in _ITEM_WHAT or not item_id or not extraction_enabled():
        return False
    owner = es.norm_owner(owner)
    item_id = str(item_id)
    if not _claim_item(owner, kind, item_id, text or "", time.monotonic()):
        return False
    if not _ITEM_SLOTS.acquire(blocking=False):
        _release_item(owner, kind, item_id)
        return False

    def _done(_fut=None):
        _ITEM_SLOTS.release()

    try:
        started = _dispatch(lambda: extract_from_item(owner, kind, item_id, text), _done)
    except Exception:
        logger.debug("Entity scan of a saved %s not started", kind, exc_info=True)
        started = False
    if not started:
        _ITEM_SLOTS.release()
        _release_item(owner, kind, item_id)
    return started


_APP_LOOP: dict = {}
_ITEM_TASKS: set = set()


def bind_loop(loop: Optional[asyncio.AbstractEventLoop]) -> None:
    """App loop (set at startup) for sync-route scans."""
    _APP_LOOP["loop"] = loop


def _dispatch(make_coro, on_done) -> bool:
    """Run ``make_coro()`` on app loop; False when no usable loop."""
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is not None:
        from core.off_loop import spawn
        spawn(make_coro(), keep=_ITEM_TASKS, loop=running).add_done_callback(on_done)
        return True
    loop = _APP_LOOP.get("loop")
    if loop is None or loop.is_closed() or not loop.is_running():
        return False
    fut = asyncio.run_coroutine_threadsafe(make_coro(), loop)
    fut.add_done_callback(on_done)
    return True


def schedule_from_request(request: Any, owner: Any, kind: str, item_id: Any, text: str) -> bool:
    """``schedule_item_extraction`` for user route saves only. Never raises."""
    try:
        from src.tools.runtime.authority import is_internal_tool_request
        if is_internal_tool_request(request):
            return False
        return schedule_item_extraction(owner, kind, item_id, text)
    except Exception:
        logger.debug("Entity scan of a saved %s not started", kind, exc_info=True)
        return False
