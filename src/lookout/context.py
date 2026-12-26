"""Lookout pre-loaded context: relevant memories, wiki pages, manual sections. Read-only."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from src.constants import (
    LOOKOUT_CONTEXT_QUERY_CHARS, LOOKOUT_CONTEXT_SECONDS,
    LOOKOUT_FIRST_CONTEXT_SECONDS, LOOKOUT_FIRST_MEMORY_CHARS, LOOKOUT_FIRST_WIKI_CHARS, LOOKOUT_FIRST_WIKI_HITS,
    LOOKOUT_MANUAL_CHARS, LOOKOUT_MANUAL_SECTIONS, LOOKOUT_MEMORY_CHARS, LOOKOUT_MEMORY_FLOOR_SCALE, LOOKOUT_MEMORY_LINE_CHARS,
    LOOKOUT_MEMORY_PROFILE_SHARE, LOOKOUT_TASK_LISTS_MAX, LOOKOUT_TASKS_CHARS, LOOKOUT_TASKS_DAYS, LOOKOUT_TASKS_MIN_SCORE,
    LOOKOUT_VECTOR_CACHE, LOOKOUT_WIKI_CHARS, LOOKOUT_WIKI_HIT_CHARS, LOOKOUT_WIKI_HITS,
)

logger = logging.getLogger(__name__)

MEMORY_HEAD = ("KNOWN MEMORIES (always-on first: the user's summary and standing rules; then the ones relevant to "
               "this conversation; more with manage_memory search):")
WIKI_HEAD = ("WIKI PAGES MATCHING THIS CONVERSATION (best section each; read the page with find_wiki for more; "
             "cite as [[Page]]):")
MANUAL_HEAD = ("APP MANUAL SECTIONS SHARING WORDS WITH THIS CONVERSATION (search rank, best first; matched words only, "
               "may be loosely related; how Outis works; trust over your own guesses):")
TASKS_HEAD = ("OPEN TASKS AND UPCOMING EVENTS CLOSEST IN MEANING TO THIS CONVERSATION (best first; their own; "
              "tasks open with \"open\": {\"kind\": \"task\", \"id\": ...}; subscribed events read-only; "
              "more with find_tasks):")
TASKS_HEAD_BY_DATE = ("OPEN TASKS AND UPCOMING EVENTS, SOONEST FIRST (not ranked for this conversation; their own; "
                      "tasks open with \"open\": {\"kind\": \"task\", \"id\": ...}; subscribed events read-only; "
                      "more with find_tasks):")
_VIA_TAGS = (("meaning", "matched by meaning"), ("name", "matched the page name"), ("terms", "matched every word"))
WORDS_ONLY_TAG = "matched words only"


def _text(msg) -> str:
    content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", "")
    if isinstance(content, list):
        content = " ".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
    return str(content or "")


def _role(msg) -> str:
    return str((msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", "")) or "")


def query_text(messages: Iterable[Any], *, extra: str = "", limit: int = LOOKOUT_CONTEXT_QUERY_CHARS) -> str:
    """Search query: ``extra`` + newest user messages first, then last answer head."""
    msgs = list(messages or [])
    users = [_text(m) for m in msgs if _role(m) == "user"]
    answers = [_text(m) for m in msgs if _role(m) == "assistant"]
    parts = [str(extra or "").strip()] + [u.strip() for u in reversed(users[-2:])]
    if answers:
        parts.append(answers[-1].strip()[:200])
    out = " ".join(" ".join(p.split()) for p in parts if p)
    return out[:limit]


# ── memories ──────────────────────────────────────────────────────────────

def _clip(line: str) -> str:
    from core.text_clip import clip
    return clip(line, LOOKOUT_MEMORY_LINE_CHARS, ellipsis="...")


def _line(memory: Dict[str, Any]) -> str:
    from src.memory.context import format_memory_line
    return _clip(format_memory_line(memory))


def memories_for(rows: List[Dict[str, Any]], query: str, *, chars: int = LOOKOUT_MEMORY_CHARS,
                 memory_vector=None, picked: Optional[list] = None, always: Optional[List[str]] = None) -> List[str]:
    """Always-on lines (``always``: user summary + rules, src/vault/library.py), then atoms by main-turn
    relevance ranking; lines within ``chars``. ``picked`` gets the rows."""
    from src.memory import context as memory_context
    rows = [m for m in rows or [] if isinstance(m, dict) and m.get("text") and not m.get("archived")]
    if (not rows and not always) or chars <= 0:
        return []
    out: List[str] = []
    used = 0
    profile_cap = int(chars * LOOKOUT_MEMORY_PROFILE_SHARE)
    for text in always or ():
        line = _clip("- " + text)
        if used + len(line) + 1 > profile_cap:
            continue
        out.append(line)
        used += len(line) + 1
    if not rows or not str(query or "").strip():
        return out
    if memory_vector is None:
        memory_vector = memory_context._memory_backend()[1]
    settings = dict(memory_context.retrieval_settings())
    settings["memory_min_vector_score"] *= LOOKOUT_MEMORY_FLOOR_SCALE
    settings.update(memory_dedupe_turns=0)
    plan = memory_context.plan_injection(query, rows, memory_vector=memory_vector, record=False,
                                         settings=settings)
    for item in plan["retrieved"]:
        line = _line(item["memory"])
        if used + len(line) + 1 > chars:
            break
        out.append(line)
        used += len(line) + 1
        if picked is not None:
            picked.append(item["memory"])
    return out


# ── wiki ──────────────────────────────────────────────────────────────────

def wiki_for(owner, query: str, *, hits: int = LOOKOUT_WIKI_HITS, chars: int = LOOKOUT_WIKI_CHARS) -> Dict[str, Any]:
    """Top wiki hits by search rank -> {"text", "untrusted", "pages"}; each tagged with how it matched
    (meaning / page name / every word / words only) for the model to weigh."""
    from src.trust.prompt_security import neutralize_text
    from src.vault import recall as vault_recall, search as vault_search, store as vs, trust as vault_trust
    empty = {"text": "", "untrusted": False, "pages": []}
    if not str(query or "").strip() or hits <= 0 or chars <= 0 or not vs.enabled():
        return empty
    # rules arrive always on in KNOWN MEMORIES, never as wiki hits; skills only via how-to
    found = vault_search.search_pages(owner, query, limit=hits * 2, exclude_folders=vault_recall.EXCLUDED_FOLDERS,
                                      skip_section=vault_recall.rules_section(owner))
    lines, pages, untrusted = [], [], False
    budget = chars
    for hit in found.get("hits") or []:
        if len(pages) >= hits or budget <= 200:
            break
        if vault_recall.rules_page(owner, hit.get("path")):
            continue
        body = str(hit.get("section") or hit.get("snippet") or "")
        via = set(hit.get("via") or ())
        tag = ", ".join(t for v, t in _VIA_TAGS if v in via) or WORDS_ONLY_TAG
        level = hit.get("trust") or vault_trust.UNKNOWN
        trusted = vault_trust.is_trusted(level)
        untrusted = untrusted or not trusted
        body = neutralize_text(body, untrusted=not trusted).strip()
        if hit.get("summary"):
            body = str(hit["summary"]).strip() + ("\n" + body if body else "")
        body = body[:min(LOOKOUT_WIKI_HIT_CHARS, budget)]
        head = f"- {hit.get('citation') or '[[' + str(hit.get('title') or '') + ']]'} (path {hit['path']}; {tag}" \
               + ("" if trusted else "; outside content") + ")"
        entry = head + ("\n" + "\n".join("  " + x for x in body.split("\n")) if body else "")
        budget -= len(entry)
        lines.append(entry)
        pages.append(hit["path"])
    if not lines:
        return empty
    return {"text": WIKI_HEAD + "\n" + "\n".join(lines), "untrusted": untrusted, "pages": pages}


# ── manual ────────────────────────────────────────────────────────────────

def manual_for(query: str, *, sections: int = LOOKOUT_MANUAL_SECTIONS, chars: int = LOOKOUT_MANUAL_CHARS,
               skip: Iterable[str] = ()) -> List[Dict[str, str]]:
    """Shipped manual sections in search rank order for ``query`` (any area) -> [{"id", "text"}]."""
    from src.vault.manual import map as manual_map
    if not str(query or "").strip() or sections <= 0 or chars <= 0:
        return []
    found = manual_map.query(query=query, limit=sections * 3)
    seen = set(skip)
    out: List[Dict[str, str]] = []
    budget = chars
    for e in found.get("entries") or []:
        if len(out) >= sections or budget <= 200:
            break
        if e.get("link") in seen:
            continue
        seen.add(e["link"])
        text = manual_map.section_text(e["page"], e["heading"], limit=budget) if e.get("heading") else ""
        if not text:
            continue
        budget -= len(text)
        out.append({"id": e["link"], "text": text})
    return out


# ── tasks and calendar ────────────────────────────────────────────────────

def _task_line(t: Dict[str, Any]) -> str:
    bits = [f"task id {t['id']}"]
    if t.get("day"):
        bits.append("due " + (t["day"] if t.get("all_day") or not t.get("due") else t["due"][:16].replace("T", " ")))
    if t.get("list"):
        bits.append("list " + str(t["list"]))
    if t.get("priority") not in (None, "none"):
        bits.append(f"{t['priority']} priority")
    if t.get("repeat"):
        bits.append("repeats " + str(t["repeat"]).removeprefix("RRULE:"))
    return f"- {t.get('title') or '(untitled)'} ({'; '.join(bits)})"


def _event_line(ev: Dict[str, Any]) -> str:
    when = ev.get("day") if ev.get("all_day") else str(ev.get("dtstart") or "")[:16].replace("T", " ")
    where = f" @ {ev['location']}" if ev.get("location") else ""
    return f"- {when}: {ev.get('summary') or '(untitled)'}{where} ({ev.get('calendar') or 'subscribed'}, read-only)"


_TASK_VECS: Dict[tuple, Any] = {}


def _rank_by_meaning(query: str, items: List[tuple]) -> Optional[List[Any]]:
    """``items`` = [(text, payload)] -> payloads over the calibrated floor, best first; None = no embedder
    (caller falls back to date order)."""
    from src.vault import search as vault_search
    client = vault_search._ready_embedder() if vault_search.vectors_on() else None
    if client is None:
        return None
    if not items:
        return []
    try:
        from src.models.embeddings import raw_floor
        model = vault_search._model_name(client)
        texts = list(dict.fromkeys(t for t, _p in items))
        vecs = {t: _TASK_VECS[(model, t)] for t in texts if (model, t) in _TASK_VECS}
        todo = [t for t in texts if t not in vecs]
        if todo:
            vecs.update(zip(todo, vault_search._encode(client, todo)))
            for t in todo:
                _TASK_VECS[(model, t)] = vecs[t]
            while len(_TASK_VECS) > LOOKOUT_VECTOR_CACHE:
                _TASK_VECS.pop(next(iter(_TASK_VECS)))
        qv = vault_search._encode(client, [query], query=True)[0]
        floor = raw_floor(LOOKOUT_TASKS_MIN_SCORE, getattr(client, "model", ""))
        scored = [(float(vecs[t] @ qv), i, payload) for i, (t, payload) in enumerate(items)]
    except Exception as exc:
        logger.debug("Lookout tasks: no vectors, date order: %s", exc)
        return None
    return [payload for score, _i, payload in sorted(scored, key=lambda x: (-x[0], x[1])) if score >= floor]


def tasks_for(owner, query: str, *, chars: int = LOOKOUT_TASKS_CHARS, days: int = LOOKOUT_TASKS_DAYS,
              now: Optional[datetime] = None) -> Dict[str, Any]:
    """Owner's open tasks (any date) and subscribed events in the next ``days`` closest in meaning to
    ``query`` (embedder, calibrated floor, best first); no embedder: soonest first, unranked.
    -> {"text", "untrusted"}; trust per source (Settings > Security > Sources)."""
    from core.database import SessionLocal
    from src.settings.user_time import user_timezone
    from src.tasks import store as task_store
    from src.tools.impl.calendar import subscribed_occurrences
    from src.trust import source_trust
    from src.trust.prompt_security import neutralize_text
    empty = {"text": "", "untrusted": False}
    if not str(query or "").strip() or chars <= 0:
        return empty
    tz = user_timezone()
    now = now or datetime.now(timezone.utc)
    start = now.astimezone(timezone.utc).replace(tzinfo=None)
    with SessionLocal() as db:
        tasks_owner = task_store.task_owner(owner)
        rows = task_store.query_items(db, tasks_owner, "all", viewer_tz=tz, now=now, limit=None)
        tasks = task_store.serialize(rows, task_store.lists_by_id(db, tasks_owner), tz) if rows else []
        texts = [" ".join(x for x in (r.title or "", r.content or "") if x).strip() for r in rows]
        events = subscribed_occurrences(db, owner, start, start + timedelta(days=days), viewer_tz=tz)
        list_names = [l.name for l in task_store.load_lists(db, tasks_owner) if l.name]
    task_outside = not source_trust.is_trusted("ticktick")
    event_outside = not source_trust.is_trusted("caldav")
    from src.integrations.forge_issues_sync import is_synced_list
    items = [(text, (_task_line(t), task_outside or is_synced_list(r.list_id)),
              str(t.get("due") or t.get("day") or "~"))
             for text, t, r in zip(texts, tasks, rows) if text]
    items += [(" ".join(str(ev.get(k) or "") for k in ("summary", "description", "location")).strip(),
               (_event_line(ev), event_outside), str(ev.get("dtstart") or ev.get("day") or "~")) for ev in events]
    items = [i for i in items if i[0]]
    ranked = _rank_by_meaning(query, [(t, p) for t, p, _d in items])
    head = TASKS_HEAD
    if ranked is None:
        head = TASKS_HEAD_BY_DATE
        ranked = [p for _t, p, _d in sorted(items, key=lambda i: i[2])]
    lines, untrusted, budget = [], False, chars
    for line, outside in ranked:
        line = neutralize_text(line, untrusted=outside)
        if len(line) + 1 > budget:
            break
        budget -= len(line) + 1
        lines.append(line)
        untrusted = untrusted or outside
    names = [neutralize_text(n, untrusted=task_outside) for n in list_names[:LOOKOUT_TASK_LISTS_MAX]]
    lists = f"TASK LISTS (a task card's payload \"list\"): {', '.join(names)}" if names else ""
    if not lines and not lists:
        return empty
    text = (head + "\n" + "\n".join(lines)) if lines else ""
    return {"text": "\n".join(x for x in (text, lists) if x), "untrusted": untrusted or (bool(names) and task_outside)}


# ── one load ──────────────────────────────────────────────────────────────

def load(owner, query: str, *, rows: Optional[List[Dict[str, Any]]] = None, quick: bool = False,
         manual: bool = True, skip_manual: Iterable[str] = (), tasks: bool = False,
         scale: float = 1.0, session_id: Optional[str] = None) -> Dict[str, Any]:
    """{"memories", "memories_untrusted", "wiki", "untrusted", "manual", "wiki_pages", "tasks"}; each part fails alone.
    ``untrusted`` = an outside wiki page or task / event shown; ``memories_untrusted`` = an outside memory shown.
    ``tasks``: also open tasks + upcoming subscribed events (never on the quick pass). ``scale`` shrinks
    each block's char budget (model window)."""
    scale = max(0.0, min(1.0, float(scale)))

    def _fit(chars: int) -> int:
        return max(1, int(chars * scale))
    out: Dict[str, Any] = {"memories": [], "memories_untrusted": False, "wiki": "", "untrusted": False,
                           "manual": [], "wiki_pages": [], "tasks": ""}
    try:
        from src.memory.context import arms_tool_gate
        picked: list = []
        try:
            from src.vault import library
            always = library.context_lines(owner, session_id or None)
        except Exception as exc:
            logger.warning("Lookout always-on set not read: %s", exc)
            always = []
        out["memories"] = memories_for(rows or [], query, picked=picked, always=always,
                                       chars=LOOKOUT_FIRST_MEMORY_CHARS if quick else _fit(LOOKOUT_MEMORY_CHARS))
        out["memories_untrusted"] = arms_tool_gate(picked)
    except Exception as exc:
        logger.warning("Lookout memories not ranked: %s", exc)
    try:
        wiki = wiki_for(owner, query, hits=LOOKOUT_FIRST_WIKI_HITS if quick else LOOKOUT_WIKI_HITS,
                        chars=LOOKOUT_FIRST_WIKI_CHARS if quick else _fit(LOOKOUT_WIKI_CHARS))
        out.update(wiki=wiki["text"], untrusted=wiki["untrusted"], wiki_pages=wiki["pages"])
    except Exception as exc:
        logger.warning("Lookout wiki context failed: %s", exc)
    if manual and not quick:
        try:
            out["manual"] = manual_for(query, skip=skip_manual, chars=_fit(LOOKOUT_MANUAL_CHARS))
        except Exception as exc:
            logger.warning("Lookout manual context failed: %s", exc)
    if tasks and not quick:
        try:
            found = tasks_for(owner, query, chars=_fit(LOOKOUT_TASKS_CHARS))
            out.update(tasks=found["text"], tasks_untrusted=found["untrusted"], wiki_untrusted=out["untrusted"],
                       untrusted=out["untrusted"] or found["untrusted"])
        except Exception as exc:
            logger.warning("Lookout tasks context failed: %s", exc)
    return out


async def gather(owner, query: str, *, rows: Optional[List[Dict[str, Any]]] = None, quick: bool = False,
                 manual: bool = True, skip_manual: Iterable[str] = (), tasks: bool = False,
                 scale: float = 1.0, session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """``load`` off the event loop, time-capped; None when it ran out of time."""
    cap = LOOKOUT_FIRST_CONTEXT_SECONDS if quick else LOOKOUT_CONTEXT_SECONDS
    try:
        return await asyncio.wait_for(asyncio.to_thread(load, owner, query, rows=rows, quick=quick, manual=manual,
                                                        skip_manual=tuple(skip_manual), tasks=tasks,
                                                        scale=scale, session_id=session_id), cap)
    except (TimeoutError, asyncio.TimeoutError):
        logger.info("Lookout context load passed %.1f s; reviewing without it", cap)
        return None


def messages(ctx: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Wiki (untrusted-wrapped, gate armed by outside pages) and manual messages."""
    from src.trust.prompt_security import untrusted_context_message
    if not ctx:
        return []
    out = []
    if ctx.get("wiki"):
        out.append(untrusted_context_message("wiki pages: lookout", ctx["wiki"],
                                             arm_tool_gate=bool(ctx.get("wiki_untrusted", ctx.get("untrusted")))))
    if ctx.get("tasks"):
        out.append(untrusted_context_message("tasks and calendar: lookout", ctx["tasks"],
                                             arm_tool_gate=bool(ctx.get("tasks_untrusted"))))
    if ctx.get("manual"):
        out.append({"role": "user", "content": MANUAL_HEAD + "\n\n" + "\n\n".join(
            f"MANUAL ({m['id']}):\n{m['text']}" for m in ctx["manual"])})
    return out
