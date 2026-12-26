import asyncio
import hashlib
import json
import logging
import os
from typing import Optional

from src.memory.store import MemoryStoreUnreadable

logger = logging.getLogger(__name__)


def _tidy_state_path(memory_manager) -> str:
    """Last audited fingerprint per owner."""
    return os.path.join(memory_manager.data_dir, "memory_tidy_state.json")


def _fingerprint_entries(entries) -> str:
    """Order-independent hash of owner's memories (id+text+kind)."""
    items = sorted(
        (str(e.get("id", "")), e.get("text", ""), e.get("kind", ""))
        for e in _memory_dicts(entries)
    )
    h = hashlib.sha256()
    for triple in items:
        h.update(("\x1f".join(triple) + "\x1e").encode("utf-8"))
    return h.hexdigest()


def _memory_dicts(entries):
    for entry in entries or []:
        if isinstance(entry, dict):
            yield entry


def _load_tidy_state(memory_manager) -> dict:
    from core.json_store import read_json
    return read_json(_tidy_state_path(memory_manager), dict, on_corrupt="default")


def _save_tidy_state(memory_manager, owner: Optional[str], fingerprint: str) -> None:
    from core.json_store import write_json
    path = _tidy_state_path(memory_manager)
    state = _load_tidy_state(memory_manager)
    state[owner or ""] = {"fingerprint": fingerprint}
    try:
        write_json(path, state, backup=False, indent=2)
    except OSError as e:
        logger.warning(f"Could not persist tidy fingerprint: {e}")

from src.constants import MEMORY_EXTRACT_MAX_PER_CHAT, TIMELINE_EXTRACT_MAX_PER_CHAT  # noqa: E402

from src.constants import KNOWLEDGE_CAPTURE_FOUND, KNOWLEDGE_CAPTURE_SCOPE, KNOWLEDGE_KINDS_LINE  # noqa: E402
from src.constants import KNOWLEDGE_ABOUT_LINE, KNOWLEDGE_NO_SELF_CLAIMS, KNOWLEDGE_TARGET_SCOPE_LINE  # noqa: E402
from src.constants import KNOWLEDGE_PREF_WANTS_ONLY  # noqa: E402

_MEMORY_RULES = (
    KNOWLEDGE_CAPTURE_SCOPE + "\n"
    + KNOWLEDGE_KINDS_LINE + " Preferences and rules are one directive line (\"Use metric units\"); facts and "
    "targets stay phrased as facts. " + KNOWLEDGE_CAPTURE_FOUND + " " + KNOWLEDGE_PREF_WANTS_ONLY + "\n"
    + KNOWLEDGE_TARGET_SCOPE_LINE + " " + KNOWLEDGE_NO_SELF_CLAIMS + "\n"
    + KNOWLEDGE_ABOUT_LINE + "\n"
    "subject = the page it belongs on (\"Boiler\", \"Home network\", a project's name); omit for the user "
    "themself or when unsure. Only one-line items: other people / orgs (entities), multi-line topic "
    "knowledge (wiki) and procedures (skills) are filed elsewhere.\n"
)
EXTRACT_SYSTEM_PROMPT = (
    "Extract memories: one-line atoms (facts, preferences, rules, targets) worth having later.\n"
    f"Return a JSON array, at most {MEMORY_EXTRACT_MAX_PER_CHAT}, most important first, [] if none: "
    "{\"text\",\"kind\",\"about\",\"subject\"?,\"scope\"?}; text = one short self-contained line.\n"
    + _MEMORY_RULES + "JSON only."
)

CONTEXT_WINDOW = 6

AUDIT_SYSTEM_PROMPT = (
    "You are a memory database curator. Be CONSERVATIVE: remove only TRUE "
    "duplicates and clearly useless entries. Every distinct fact must survive. "
    "When in doubt, KEEP the entry. Return the cleaned list.\n\n"
    "Rules:\n"
    "1. MERGE only entries that state the SAME fact in different words. If you "
    "are not sure two entries are the same fact, KEEP BOTH.\n"
    "   Merge: 'User's name is Sam' + 'The user is called Sam' -> one.\n"
    "   Do NOT merge related-but-distinct facts: 'Likes Python' and 'Uses "
    "Python at work' are DIFFERENT — keep both.\n"
    "2. REMOVE only entries that are genuinely worthless: empty, meaningless, "
    "or a one-off thing the AI did. Rules and preferences (kind rule / pref) and facts about Outis "
    "(setup, lessons) are worth keeping. Do NOT drop "
    "a real fact just because it seems minor or niche.\n"
    "3. Keep the original wording. Only lightly trim obvious redundancy — do "
    "NOT aggressively rewrite or shorten.\n"
    "4. Preserve the 'id' of the entry you keep when merging.\n"
    "5. Never invent facts. When unsure, KEEP.\n\n"
    "Return a JSON array of objects with fields: id, text, kind (fact, pref, rule or target, unchanged unless "
    "wrong).\n"
    "Return ONLY valid JSON, no markdown fences."
)

AUDIT_INTERVAL = 5
from src.constants import AUDIT_LLM_MAX_RETRIES, AUDIT_LLM_TIMEOUT_SECONDS  # noqa: E402


_extractions_since_audit = 0


def _is_text_duplicate(new_text: str, existing: list, threshold: float = 0.6) -> bool:
    """Jaccard-similar to existing memory?

    memory_dedupe rule-outs never count.
    """
    from src.memory import dedupe as memory_dedupe
    new_sig = memory_dedupe.signature(new_text)
    new_tokens = new_sig.words
    if not new_tokens:
        return False
    for entry in _memory_dicts(existing):
        old_sig = memory_dedupe.signature(entry.get("text", ""))
        old_tokens = old_sig.words
        if not old_tokens:
            continue
        intersection = new_tokens & old_tokens
        union = new_tokens | old_tokens
        if len(intersection) / len(union) >= threshold:
            if memory_dedupe.never_duplicates(new_sig, old_sig):
                continue
            return True
    return False


def _parse_extraction_json(raw: str) -> list:
    """Extraction reply -> list of facts. Pure; [] on parse failure."""
    from src.models.reply_json import reply_json
    facts = reply_json(raw, kind=list, prose=True)
    if facts is None:
        logger.debug("Memory extraction returned non-JSON: %r", (raw or "")[:120])
        return []
    return facts


async def extract_and_store(
    session,
    memory_manager,
    memory_vector,
    endpoint_url: str,
    model: str,
    headers: Optional[dict] = None,
):
    """Extract facts from recent chat and store. Never raises.

    False when model call failed (caller re-queues).
    """
    if not endpoint_url or not model:
        logger.debug("[memory-extract] No model or URL provided, skipping")
        return

    try:
        from src.constants import MEMORY_EXTRACT_ANSWER_TOKENS, UI_HELPER_TIMEOUT_SECONDS
        from src.models.llm_core import helper_call_kwargs, llm_call_async
        from src.models.text_helpers import strip_helper_reply

        from src.agent.stopped_turn import extraction_messages as _extraction_view
        messages = _extraction_view(await asyncio.to_thread(session.get_context_messages))
        recent = messages[-CONTEXT_WINDOW:] if len(messages) > CONTEXT_WINDOW else messages

        if len(recent) < 2:
            return

        stripped_recent = []
        for msg in recent:
            role = msg.get("role")
            content = msg.get("content", "")
            if isinstance(content, list):
                text_only = [b for b in content if isinstance(b, dict) and b.get("type") == "text"]
                if not text_only and content:
                    continue
                content = text_only
            stripped_recent.append({"role": role, "content": content})

        if not stripped_recent:
            return

        def _flatten_msg(m):
            c = m.get("content", "")
            if isinstance(c, list):
                c = " ".join(
                    b.get("text", "") for b in c
                    if isinstance(b, dict) and b.get("type") == "text"
                )
            return f"{m.get('role', '?')}: {c}"

        transcript = "\n\n".join(_flatten_msg(m) for m in stripped_recent)
        extraction_messages = [
            {"role": "system", "content": EXTRACT_SYSTEM_PROMPT},
            {"role": "user", "content": (
                "Conversation to analyze:\n\n" + transcript
                + "\n\nReturn the JSON array now."
            )},
        ]

        facts = []
        try:
            raw = await llm_call_async(
                endpoint_url,
                model,
                extraction_messages,
                temperature=0.1,
                headers=headers,
                timeout=UI_HELPER_TIMEOUT_SECONDS,
                **helper_call_kwargs(MEMORY_EXTRACT_ANSWER_TOKENS),
            )
            raw = strip_helper_reply(raw)

            facts = _parse_extraction_json(raw)
        except Exception as e:
            logger.warning(f"LLM memory extraction failed: {e}")
            return False

        from src.items import backing
        said = backing.user_messages(stripped_recent) if _extract_source(session) == "auto" else []
        with backing.user_said(said):
            await _store_facts(session, memory_manager, memory_vector, facts, endpoint_url, model, headers,
                               window=recent)
        return True

    except Exception as e:
        logger.error(f"Memory extraction failed: {e}")
        return False


def _valid_facts(facts: list) -> list:
    """Model entries -> [(text, kind, subject, chat_only, about)]; an unknown kind drops the entry; ``chat_only`` =
    a target with ``scope: chat``; ``about: task`` (this chat's work in progress) drops it; a pref / rule
    about capability is a fact. Text is stripped of rendered memory metadata. Pure."""
    from src.constants import MEMORY_ABOUT_CAPABILITY, MEMORY_ABOUT_TASK
    from src.memory.context import clean_about, clean_kind, clean_subject, strip_rendered
    out = []
    for fact in facts:
        subject = ""
        chat_only = False
        about = ""
        if isinstance(fact, str):
            fact_text, kind = fact.strip(), "fact"
        elif isinstance(fact, dict):
            fact_text = fact.get("text") if isinstance(fact.get("text"), str) else ""
            fact_text = fact_text.strip()
            kind = clean_kind(fact.get("kind") or "fact")
            subject = clean_subject(fact.get("subject")) if isinstance(fact.get("subject"), str) else ""
            chat_only = kind == "target" and str(fact.get("scope") or "").strip().lower() == "chat"
            about = clean_about(fact.get("about"))
        else:
            continue
        fact_text = strip_rendered(fact_text)
        if kind is None or len(fact_text) < 5 or about == MEMORY_ABOUT_TASK:
            continue
        if about == MEMORY_ABOUT_CAPABILITY and kind in ("pref", "rule"):
            kind = "fact"
        out.append((fact_text, kind, subject, chat_only, about))
    return out


def _epoch(value) -> Optional[float]:
    """ISO time (``Z`` / offset / naive UTC) or epoch number -> epoch seconds; None when unreadable."""
    from datetime import datetime, timezone
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    try:
        dt = datetime.fromisoformat(str(value or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()


def turn_evidence(owner, session_id, window) -> list:
    """Ids of this chat's evidence records made since the first message of ``window`` (the analysed messages),
    newest first; [] without a chat or a dated message."""
    from src.constants import MEMORY_PROVENANCE_EVIDENCE_MAX
    times = [t for t in (_epoch(((m.get("metadata") or {}) if isinstance(m, dict) else {}).get("timestamp"))
                         for m in window or ()) if t is not None]
    if not session_id or not times:
        return []
    from core import hooks
    rows = next((r for r in hooks.run("chat.evidence_rows", owner, str(session_id)) if isinstance(r, list)), [])
    since = min(times)
    return [r["id"] for r in rows if (_epoch(r.get("at")) or 0) >= since][:MEMORY_PROVENANCE_EVIDENCE_MAX]


def _extract_source(session) -> str:
    """Memory source ``auto`` or ``auto_outside`` (untrusted read).

    Fails closed to ``auto_outside``.
    """
    from src.memory.context import AUTO_OUTSIDE_SOURCE
    try:
        from src.trust import taint
        from src.trust.capabilities import messages_hold_firsthand_outside
        sid = getattr(session, "session_id", None) or getattr(session, "id", None)
        if sid and taint.is_tainted(sid):
            return AUTO_OUTSIDE_SOURCE
        history = [m for m in (getattr(session, "history", None) or []) if isinstance(m, dict)]
        return AUTO_OUTSIDE_SOURCE if messages_hold_firsthand_outside(history) else "auto"
    except Exception:
        return AUTO_OUTSIDE_SOURCE


async def _store_facts(session, memory_manager, memory_vector, facts, endpoint_url: str, model: str,
                       headers: Optional[dict] = None, *, window=None) -> int:
    """Validate, dedupe, save facts. Returns count added; never raises. ``window``: the analysed messages (their
    turn's evidence ids go into provenance). A capability fact (``about: capability``) is kept only when the
    user's own message states it or the turn has evidence records (never the assistant's word)."""
    try:
        if not isinstance(facts, list):
            facts = []
        facts = _valid_facts(facts)[:MEMORY_EXTRACT_MAX_PER_CHAT]
        if facts:
            from src.trust.keyvault import guard as vault_guard
            _sid = getattr(session, "session_id", None) or getattr(session, "id", None)
            _kept = await vault_guard.screen(getattr(session, "owner", None), [f[0] for f in facts], source={
                "type": "memory_write", "label": "new memory", "session_id": str(_sid or "")})
            facts = [(t, *f[1:]) for t, f in zip(_kept, facts) if t]

        if not facts:
            logger.info("Auto memory extraction ran: 0 candidates")
            return 0
        _auto_source = _extract_source(session)

        _owner = getattr(session, 'owner', None)
        _evidence = turn_evidence(_owner, getattr(session, "session_id", None) or getattr(session, "id", None),
                                  window)

        # strict load: [] would drop whole store
        try:
            existing = memory_manager.load_all_for_update()
        except MemoryStoreUnreadable as e:
            logger.error("Skipping auto memory extraction, store unreadable: %s", e)
            return 0
        added = 0

        rules = []
        for fact_text, kind, subject, chat_only, about in facts:
            from src.memory import dedupe as memory_dedupe
            user_existing = [e for e in existing if e.get("owner") == _owner or e.get("owner") is None] if _owner else existing
            _kind, _match = None, None
            try:
                _kind, _match = memory_dedupe.find_match(
                    fact_text, [e for e in _memory_dicts(user_existing) if not e.get("archived")])
            except Exception:
                logger.debug("Memory conflict check failed", exc_info=True)
            conflict_id = _match.get("id") if _kind == "conflict" and _match is not None else None
            if conflict_id:
                logger.debug(f"Memory conflict: '{fact_text[:50]}' contradicts {conflict_id}")

            if not conflict_id and memory_vector and memory_vector.healthy:
                try:
                    existing_id = memory_vector.find_similar(fact_text, threshold=0.72)
                except Exception as e:
                    logger.warning(f"Memory dedup (vector) unavailable, using text fallback: {e}")
                    existing_id = None
                if existing_id:
                    _vmatch = next((e for e in existing if e.get("id") == existing_id), None)
                    if _vmatch is not None and (_vmatch.get("owner") == _owner or _vmatch.get("owner") is None) \
                            and not memory_dedupe.never_duplicates(memory_dedupe.signature(fact_text),
                                                                   memory_dedupe.signature(_vmatch.get("text", ""))):
                        logger.debug(f"Memory dedup (vector): '{fact_text[:50]}' matches {existing_id}")
                        continue

            if not conflict_id:
                if memory_manager.find_duplicates(fact_text, user_existing):
                    continue
                if _is_text_duplicate(fact_text, user_existing):
                    logger.debug(f"Memory dedup (fuzzy): '{fact_text[:50]}' too similar to existing")
                    continue

            source = _auto_source
            if source == "auto":
                from src.items import backing
                said = backing.current()
                if said is not None and said.line(fact_text):
                    from src.constants import MEMORY_USER_STATED_SOURCE
                    source = MEMORY_USER_STATED_SOURCE
            from src.constants import MEMORY_ABOUT_CAPABILITY, MEMORY_USER_STATED_SOURCE
            if about == MEMORY_ABOUT_CAPABILITY and source != MEMORY_USER_STATED_SOURCE and not _evidence:
                logger.debug("Capability memory skipped (no user statement, no evidence): %s", fact_text[:60])
                continue
            _sid = getattr(session, "session_id", None) or getattr(session, "id", None)
            from src.constants import MEMORY_OPERATOR_KINDS
            from src.memory.context import default_scope
            scope = (default_scope(str(_sid), _owner) if _sid and kind in MEMORY_OPERATOR_KINDS
                     else f"chat:{_sid}" if _sid and chat_only else None)
            entry = memory_manager.add_entry(
                fact_text, source=source, kind=kind, owner=_owner, subject=subject or None, scope=scope,
                about=about, evidence=_evidence if about == MEMORY_ABOUT_CAPABILITY else ())
            if conflict_id:
                entry[memory_dedupe.CONFLICT_KEY] = [conflict_id]
            if _sid:
                entry["session_id"] = str(_sid)
            elif hasattr(session, "name"):
                entry["session_id"] = session.name
            from src.memory import sources as memory_sources
            memory_sources.stamp(entry, origin={"kind": "chat", "title": getattr(session, "name", "")})

            existing.append(entry)
            if kind in ("rule", "pref"):
                rules.append(entry)

            if memory_vector and memory_vector.healthy:
                try:
                    memory_vector.add(entry["id"], fact_text)
                except Exception as e:
                    logger.warning(f"Memory vector add failed for {entry['id']}: {e}")

            added += 1
            try:
                from core import run_steps
                run_steps.step("write", f"memory added: {fact_text}",
                               detail=f"{kind or 'fact'}{' · conflicts with an existing memory' if conflict_id else ''}",
                               ref={"type": "memory", "id": entry.get("id")})
            except Exception:
                logger.debug("memory write step not recorded", exc_info=True)

        if added > 0:
            rule_ids = {e.get("id") for e in rules}
            memory_manager.save([e for e in existing if e.get("id") not in rule_ids] if rules else existing)
            if rules:
                _place_rules(_owner, rules, existing, memory_manager)
            try:
                from src.automations.event_bus import fire_event
                for _ in range(added):
                    fire_event("memory_added", _owner)
            except Exception:
                logger.debug("memory_added event dispatch failed", exc_info=True)
            logger.info(f"Auto-extracted {added} memories from session")

            global _extractions_since_audit
            _extractions_since_audit += added
            if _extractions_since_audit >= AUDIT_INTERVAL:
                _extractions_since_audit = 0
                logger.info("Audit threshold reached, running memory audit")
                await audit_memories(
                    memory_manager, memory_vector, endpoint_url, model, headers, owner=_owner
                )
        else:
            logger.info("Auto memory extraction ran: 0 added")
        return added
    except Exception as e:
        logger.error(f"Memory extraction failed: {e}")
        return 0


def _place_rules(owner, rules: list, existing: list, memory_manager) -> None:
    """Rules / preferences this pass found: each saved and placed under its own vault job (over the always-on
    target: still placed, nudge only); a pass that placed one records a "Memory: Extraction" Activity run
    with an Undo per rule."""
    import uuid
    from src.data import housekeeping_runs as hr
    from src.vault import history as vault_history, library
    saved = [e for e in existing if e.get("id") not in {r.get("id") for r in rules}]
    items, undo = [], []
    for entry in rules:
        job = f"extract-{uuid.uuid4().hex[:10]}"
        saved.append(entry)
        try:
            with vault_history.actor("system", job=job, reason="chat extractor: rule"):
                memory_manager.save(list(saved))
                placed = library.capture_rule(owner, entry, memory_manager, job=job)
        except Exception:
            logger.warning("Extracted rule %s not placed", entry.get("id"), exc_info=True)
            continue
        if not placed:
            continue  # untrusted or no page: stays an atom
        saved.remove(entry)  # left Facts.md; later saves must not bring it back
        undo.append(library.rule_undo_step(entry, placed.get("path") or ""))
        item = hr.item("preference inferred" if entry.get("kind") == "pref" else "rule inferred",
                       entry.get("text") or "", after=placed.get("path") or "", kind="memory")
        item["step"] = len(undo) - 1
        items.append(item)
    if not items:
        return
    try:
        hr.record_run(owner, "memory_extract", hr.new_record("memory", items, undo),
                      result=f"Chat extractor placed {len(items)} rule{'s' if len(items) != 1 else ''} "
                             "(inferred by chat extractor)")
    except Exception:
        logger.warning("Extracted rules placed; Activity run not recorded", exc_info=True)


# ── one call for memories + entities ──────────────────────────────────────

def _combined_prompt() -> str:
    """Memory rules + Entities rules, one JSON object out."""
    from src.entities import extraction as ee
    entity_rules = ee.EXTRACT_SYSTEM_PROMPT.rsplit("\nReturn ONLY", 1)[0].replace(
        "If none, return [].", "If none, [].")
    return (
        "Read the transcript. Return ONE JSON object {\"memories\":[...],\"entities\":[...],\"timeline\":[...]}; "
        "any list may be [].\n\n"
        "memories: one-line atoms (facts, rules, targets) worth having later; at most "
        f"{MEMORY_EXTRACT_MAX_PER_CHAT}, most important first: "
        "{\"text\",\"kind\",\"about\",\"subject\"?,\"scope\"?}; text = one short self-contained line.\n"
        + _MEMORY_RULES
        + "\nentities: " + entity_rules
        + "\n\n" + TIMELINE_EXTRACT_RULES
        + "\n\nJSON object only, no markdown fences, no commentary."
    )


_COMBINED_KEYS = ("memories", "entities", "timeline")


def _parse_extraction_object(raw: str) -> dict:
    """Combined reply -> {"memories": list, "entities": list, "timeline": list}; empty on failure."""
    from src.models.reply_json import reply_json
    data = reply_json(raw, keys=_COMBINED_KEYS, prose=True)
    if not isinstance(data, dict):
        logger.warning("Combined extraction reply not JSON: %r", (raw or "")[:120])
        return {**{k: [] for k in _COMBINED_KEYS}, "ok": False}
    out = {k: (data.get(k) if isinstance(data.get(k), list) else []) for k in _COMBINED_KEYS}
    out["ok"] = True
    return out


async def extract_memories_and_entities(
    session,
    memory_manager,
    memory_vector,
    endpoint_url: str,
    model: str,
    headers: Optional[dict] = None,
    *,
    owner=None,
) -> dict:
    """One model call for memories and entities. Never raises.

    ``ok`` False when call failed or no JSON (caller re-queues).
    """
    result = {"memories": 0, "entities_created": 0, "entities_merged": 0, "timeline": 0, "ok": True}
    if not endpoint_url or not model:
        return result
    try:
        import asyncio
        from src.entities import extraction as ee
        from src.constants import ENTITY_EXTRACT_CONTEXT_MESSAGES, ENTITY_EXTRACT_MAX_TOKENS
        from src.constants import UI_HELPER_TIMEOUT_SECONDS
        from src.models.llm_core import helper_call_kwargs, llm_call_async
        from src.agent.stopped_turn import extraction_messages
        from src.models.text_helpers import strip_helper_reply
        messages = extraction_messages(await asyncio.to_thread(session.get_context_messages))
        recent = messages[-max(CONTEXT_WINDOW, ENTITY_EXTRACT_CONTEXT_MESSAGES):]
        sid = str(getattr(session, "session_id", "") or getattr(session, "id", "") or getattr(session, "name", "") or "")
        owner = owner if owner is not None else getattr(session, "owner", None)
        old, new = split_seen(session, recent)
        text = ee.transcript_of(new)
        if len(recent) < 2 or not text or not any(ee._message_role(m) == "user" for m in new):
            return result
        earlier = ee.transcript_of(old)
        known = await asyncio.to_thread(known_names_block, owner, ee.transcript_of(recent))
        prompt = ("Earlier messages (already read: context only, extract nothing from them):\n\n" + earlier
                  + "\n\nNew messages to analyze:\n\n" if earlier else "Transcript to analyze:\n\n") + text
        try:
            raw = await llm_call_async(
                endpoint_url, model,
                [{"role": "system", "content": _combined_prompt()},
                 {"role": "user", "content": (known + "\n\n" if known else "") + prompt
                  + "\n\nReturn the JSON object now."}],
                temperature=0.1, headers=headers, timeout=UI_HELPER_TIMEOUT_SECONDS,
                **helper_call_kwargs(ENTITY_EXTRACT_MAX_TOKENS),
            )
            raw = strip_helper_reply(raw)
        except Exception as e:
            logger.warning("Combined memory/entity extraction call failed: %s", e)
            result["ok"] = False
            return result
        parsed = _parse_extraction_object(raw if isinstance(raw, str) else "")
        if not parsed["ok"]:
            result["ok"] = False
            return result
        mark_seen(session, new)
        from src.items import backing
        clean = _extract_source(session) == "auto"
        said = backing.user_messages(new) if clean else []
        with backing.user_said(said):
            result["memories"] = await _store_facts(
                session, memory_manager, memory_vector, parsed["memories"], endpoint_url, model, headers,
                window=new) or 0
        if ee.extraction_enabled():
            items = await _screen_entities(owner, ee.normalize_items(parsed["entities"]), sid)
            if items:
                stored = await asyncio.to_thread(ee.store_items, owner, items, source=f"chat:{sid}"[:80],
                                                 trusted=clean, user_texts=said,
                                                 context={"title": str(getattr(session, "name", "") or "")})
                result["entities_created"] = len(stored["created"])
                result["entities_merged"] = len(stored["merged"])
                ee.notify_new(owner, result["entities_created"], "chat")
                if stored["created"] or stored["merged"]:
                    logger.info("Entity extraction: %d new, %d updated",
                                result["entities_created"], result["entities_merged"])
        timeline = await _screen_timeline(owner, parsed["timeline"], sid) if parsed["timeline"] else []
        if timeline:
            result["timeline"] = await asyncio.to_thread(_store_timeline, session, timeline, owner, said)
    except Exception as e:
        logger.error("Combined memory/entity extraction failed: %s", e)
        result["ok"] = False
    return result


async def _screen_entities(owner, items: list, sid: str) -> list:
    """Credentials out of extracted entity summaries / facts, as for memories (``vault_guard``): a secret the chat
    holds never leaves it through an entity page."""
    texts = [(n, "summary", i.get("summary") or "") for n, i in enumerate(items)] + [
        (n, k, f) for n, i in enumerate(items) for k, f in enumerate(i.get("facts") or [])]
    if not texts:
        return items
    from src.trust.keyvault import guard as vault_guard
    kept = await vault_guard.screen(owner, [t for _n, _k, t in texts],
                                    source={"type": "entity_write", "label": "extracted entity", "session_id": sid})
    out = [dict(i, facts=list(i.get("facts") or [])) for i in items]
    for (n, k, _t), new in zip(texts, kept):
        if k == "summary":
            out[n]["summary"] = new or ""
        else:
            out[n]["facts"][k] = new
    for i in out:
        i["facts"] = [f for f in i["facts"] if f]
    return out


async def _screen_timeline(owner, items: list, sid: str) -> list:
    """The same check for extracted timeline entries (their ``text``); a withheld one is dropped."""
    rows = [i for i in items or () if isinstance(i, dict)]
    if not rows:
        return []
    from src.trust.keyvault import guard as vault_guard
    kept = await vault_guard.screen(owner, [str(i.get("text") or "") for i in rows],
                                    source={"type": "timeline_write", "label": "extracted timeline entry",
                                            "session_id": sid})
    return [dict(i, text=t) for i, t in zip(rows, kept) if t]


_SEEN_ATTR = "_extract_seen"


def _msg_hash(m) -> str:
    from src.entities import extraction as ee
    return hashlib.sha256(f"{ee._message_role(m)}\x1f{ee._message_text(m)}".encode("utf-8")).hexdigest()[:16]


def split_seen(session, messages: list) -> tuple:
    """(already read, new) messages of the session's window; new starts at the first unread one."""
    seen = getattr(session, _SEEN_ATTR, None) or ()
    for i, m in enumerate(messages):
        if _msg_hash(m) not in seen:
            return messages[:i], messages[i:]
    return messages, []


def mark_seen(session, messages: list) -> None:
    from src.constants import EXTRACT_SEEN_MESSAGES
    seen = list(getattr(session, _SEEN_ATTR, None) or ())
    seen += [h for h in (_msg_hash(m) for m in messages) if h not in seen]
    try:
        setattr(session, _SEEN_ATTR, seen[-EXTRACT_SEEN_MESSAGES:])
    except (AttributeError, TypeError):
        logger.debug("extraction window not remembered on the session")


def known_names_block(owner, text: str) -> str:
    """Known entities the transcript names (capitalised word runs looked up by name / alias), so the extractor
    resolves to them instead of making a new one or asking whether it is the same."""
    import re
    from src.constants import EXTRACT_KNOWN_NAME_WORDS, EXTRACT_KNOWN_NAMES_MAX
    try:
        from src.entities import store as es
        words = re.findall(r"[^\W\d_][\w'.-]*", text or "")
        names: list = []
        for i, w in enumerate(words):
            if not w[:1].isupper():
                continue
            for n in range(1, EXTRACT_KNOWN_NAME_WORDS + 1):
                cand = " ".join(words[i:i + n])
                if len(cand) >= 2 and cand not in names:
                    names.append(cand)
        if not names:
            return ""
        found = es.find_by_names(es.norm_owner(owner), names[:400])
        lines, seen = [], set()
        for ents in found.values():
            for e in ents:
                if e.get("id") in seen or e.get("status") == "archived":
                    continue
                seen.add(e.get("id"))
                aka = ", ".join(str(a) for a in (e.get("aliases") or [])[:4])
                lines.append(f"- {e.get('name')} ({e.get('kind')})" + (f"; also {aka}" if aka else "")
                             + (f": {str(e.get('summary') or '')[:100]}" if e.get("summary") else ""))
                if len(lines) >= EXTRACT_KNOWN_NAMES_MAX:
                    break
        if not lines:
            return ""
        from src.trust.prompt_security import untrusted_context_message
        body = "\n".join(lines)
        return ("Known entities named here (use these exact names; a mention that fits one is that one: no "
                "unsure 'same?' question unless two fit):\n" + untrusted_context_message(
                    "known entities", body, arm_tool_gate=False)["content"])
    except Exception:
        logger.debug("known entity names not read", exc_info=True)
        return ""


TIMELINE_EXTRACT_RULES = (
    "timeline: real-world dated events, changes, deadlines and goals the chat states (not to-dos, appointments or "
    "chat events), with the date as written, made fuzzy; at most " + str(TIMELINE_EXTRACT_MAX_PER_CHAT) + ": "
    "{\"subject\":{\"type\":\"entity|project|page\",\"ref\":\"exact name, id or wiki path\"},"
    "\"kind\":\"event|change|deadline|goal\",\"when\":\"YYYY|YYYY-Qn|YYYY-MM|YYYY-MM-DD\",\"end\"?,"
    "\"approx\"?:true,\"rel\"?:\"at|by|from|until\",\"text\":\"one short line\"}. No date stated = no item; "
    "a subject not already known or in entities above = no item.")


def _store_timeline(session, items: list, owner=None, said=()) -> int:
    """Checked timeline items -> unconfirmed entries (confirmed when ``said``, the user's own clean-chat messages,
    state them); dropped ones counted on the run steps. A date due within QUESTION_URGENT_DAYS is asked at
    once (src/items/homework.py ask_urgent)."""
    import uuid
    from src.items import backing
    from src.tools.impl import timeline as tl_tool
    owner = owner if owner is not None else getattr(session, "owner", None)
    sid = str(getattr(session, "session_id", "") or getattr(session, "id", "") or getattr(session, "name", "") or "")
    items = [i for i in items if not (isinstance(i, dict) and isinstance(i.get("subject"), dict)
                                      and i["subject"].get("type") == "memory")]
    trusted = _extract_source(session) == "auto"
    user = backing.Backing(said or [])
    got = tl_tool.write_items(owner, items, source=f"chat:{sid}"[:80], trusted=trusted,
                              limit=TIMELINE_EXTRACT_MAX_PER_CHAT, job=f"extract-{uuid.uuid4().hex[:10]}",
                              reason="chat extractor: timeline", backed=user.line if trusted and user else None)
    if got.get("entries"):
        try:
            from src.items import homework
            homework.ask_urgent(owner, got["entries"], source=f"chat:{sid}"[:80], trusted=trusted)
        except Exception:
            logger.debug("urgent timeline question not asked", exc_info=True)
    try:
        from core import run_steps
        if got["added"]:
            run_steps.step("write", f"timeline entries added: {got['added']}", detail="unconfirmed")
        if got["dropped"]:
            run_steps.step("note", f"timeline items dropped: {got['dropped']}",
                           detail="; ".join(dict.fromkeys(got["reasons"]))[:300])
    except Exception:
        logger.debug("timeline extraction step not recorded", exc_info=True)
    if got["dropped"]:
        logger.info("Timeline extraction: %d added, %d dropped", got["added"], got["dropped"])
    return got["added"]


async def audit_memories(
    memory_manager,
    memory_vector,
    endpoint_url: str,
    model: str,
    headers: Optional[dict] = None,
    owner: Optional[str] = None,
):
    """LLM dedupe / consolidate owner memories, rebuild vector index. Never raises."""
    try:
        from src.models.llm_core import llm_call_async

        existing = memory_manager.load(owner=owner)
        if not existing:
            logger.info("Memory audit: nothing to audit")
            return {"before": 0, "after": 0}

        before_count = len(existing)

        current_fp = _fingerprint_entries(existing)
        last_state = _load_tidy_state(memory_manager).get(owner or "") or {}
        if last_state.get("fingerprint") == current_fp:
            logger.info("Memory audit: state unchanged since last tidy — skipping LLM")
            return {
                "before": before_count,
                "after": before_count,
                "already_tidy": True,
            }

        memory_payload = [
            {"id": m["id"], "text": m["text"], "kind": m.get("kind", "fact")}
            for m in existing
        ]

        audit_messages = [
            {"role": "system", "content": AUDIT_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(memory_payload, ensure_ascii=False)},
        ]

        raw = await llm_call_async(
            endpoint_url,
            model,
            audit_messages,
            temperature=0.1,
            max_tokens=16384,
            headers=headers,
            # bounded so Tidy can't spin forever
            timeout=AUDIT_LLM_TIMEOUT_SECONDS,
            max_retries=AUDIT_LLM_MAX_RETRIES,
            reasoning_fallback=False,
        )

        from src.models.reply_json import reply_json
        text = (raw or "").strip()
        cleaned = reply_json(text, kind=list)
        if cleaned is None:
            logger.error(f"Memory audit returned non-JSON: {text[:300]}")
            return {"before": before_count, "after": before_count, "error": "bad_json"}

        originals = {m["id"]: m for m in existing}

        final_entries = []
        for item in cleaned:
            if not isinstance(item, dict):
                continue
            mid = item.get("id", "")
            new_text = item.get("text", "").strip()
            if not new_text:
                continue

            if mid in originals:
                entry = originals[mid].copy()
                entry["text"] = new_text
                from src.memory.context import clean_kind
                if clean_kind(item.get("kind")):
                    entry["kind"] = clean_kind(item.get("kind"))
            else:
                # unknown ID: skip, never invent
                logger.debug(f"Audit returned unknown id {mid}, skipping")
                continue

            final_entries.append(entry)

        after_count = len(final_entries)

        if not after_count or (before_count >= 8 and after_count < before_count * 0.5):
            logger.warning(
                f"Memory audit would cut {before_count} -> {after_count} "
                f"— refusing as unsafe, keeping originals"
            )
            return {"before": before_count, "after": before_count, "error": "unsafe_removal"}

        if owner:
            # strict load: [] would destroy other tenants
            try:
                all_entries = memory_manager.load_all_for_update()
            except MemoryStoreUnreadable as e:
                logger.error("Aborting memory audit save, store unreadable: %s", e)
                return {
                    "before": before_count,
                    "after": before_count,
                    "error": "store_unreadable",
                }
            audited_ids = {e["id"] for e in final_entries}
            other_entries = [e for e in all_entries if e.get("owner") != owner and (e.get("owner") is not None)]
            for e in all_entries:
                if e.get("owner") is None and e["id"] not in audited_ids and e["id"] not in {o["id"] for o in other_entries}:
                    other_entries.append(e)
            saved_entries = final_entries + other_entries
        else:
            saved_entries = final_entries
        memory_manager.save(saved_entries)
        logger.info(
            f"Memory audit complete: {before_count} -> {after_count} entries "
            f"({before_count - after_count} removed/merged)"
        )

        if memory_vector and memory_vector.healthy:
            memory_vector.rebuild(saved_entries)

        _save_tidy_state(memory_manager, owner, _fingerprint_entries(final_entries))

        return {"before": before_count, "after": after_count}

    except Exception as e:
        logger.error(f"Memory audit failed: {e}")
        return {"error": str(e)}
