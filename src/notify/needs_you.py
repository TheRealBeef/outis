""""needs you" registry: decisions that wait on the user.

Providers return ``(count, items)`` with **all** their items (``count`` is not used: a source's count is the
sum of its visible items' ``weight``); must be cheap and owner-isolated. Item fields: ``id`` (required),
``title``, ``detail``, ``link``, optional ``at`` (epoch / ISO / datetime it arrived or changed), ``snap`` (dict
for the seen diff; default title + detail), ``scope`` (``{session_id?, project_id?}``; filled from ``link`` /
``project_id`` and the chat's project when absent), ``lines`` (more lines under the row), ``weight`` (roll-ups; default 1), ``snooze`` (False = no
Decide later), plus kind-specific data (``question``, ``control``). A source registered with ``dismiss`` marks its
items ``dismissable``; with ``restore`` too, ``restorable`` (the Dismiss toast has Undo); with ``apply``,
``appliable`` (an Apply button).

``collect``: providers -> filters (``add_filter``) -> snoozed items to Later (core/snooze.py) -> counts ->
seen states (core/seen.py list ``needs_you``) -> first ``NEEDS_YOU_ITEMS_PER_SOURCE`` items per source.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Set, Tuple

from core import seen as seen_service
from core import snooze as snoozes
from core.exceptions import StaleDecision
from core.jsonutil import loads_or
from src.constants import NEEDS_YOU_ITEMS_PER_SOURCE, NEEDS_YOU_TITLE_CHARS, PAUSED_WORK_WORDS, PROJECT_PAGE_CALL_CHARS, STATUS_ACTIONS

logger = logging.getLogger(__name__)

Items = List[Dict[str, Any]]
Provider = Callable[[str], Tuple[int, Items]]
Dismiss = Callable[[str, str], bool]
Apply = Callable[[str, str], Awaitable[bool]]
Filter = Callable[[str, Items], Iterable[str]]

SEEN_LIST = "needs_you"
SEEN_AREA = "needs_you"


class NeedsYouError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


@dataclass(frozen=True)
class Source:
    key: str
    label: str
    target: str
    provider: Provider
    dismiss: Optional[Dismiss] = None
    restore: Optional[Dismiss] = None
    apply: Optional[Apply] = None


_SOURCES: Dict[str, Source] = {}
_FILTERS: Dict[str, Filter] = {}
_LOCK = threading.RLock()


def register(key: str, label: str, target: str, provider: Provider, *, dismiss: Optional[Dismiss] = None,
             restore: Optional[Dismiss] = None, apply: Optional[Apply] = None) -> None:
    """Add or replace source. Registration order = list order. ``dismiss(owner, item_id) -> bool`` = the item has a
    Dismiss (closes it for good); ``restore(owner, item_id) -> bool`` = its Undo; async ``apply(owner, item_id) -> bool``
    = the item has an Apply, undone by ``restore`` too."""
    _SOURCES[key] = Source(key, label, target, provider, dismiss, restore, apply)


def sources() -> List[Source]:
    return list(_SOURCES.values())


def add_filter(name: str, fn: Filter) -> None:
    """Hide items from Now and Later. ``fn(owner, items) -> item keys to hide``; items carry ``key``
    (``source:id``), ``source`` and ``scope``. Re-adding a name replaces it; a failing filter hides nothing."""
    with _LOCK:
        _FILTERS[str(name)] = fn


def remove_filter(name: str) -> None:
    with _LOCK:
        _FILTERS.pop(str(name), None)


def item_key(source: str, item_id: Any) -> str:
    return f"{source}:{item_id}"


def _clip(text: Any, limit: int = NEEDS_YOU_TITLE_CHARS) -> str:
    from core.text_clip import clip
    return clip(text, limit, flat=True)


def _epoch_of(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, datetime):
        return _epoch(value)
    try:
        return _epoch(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


# ── collect ───────────────────────────────────────────────────────────────

def _chat_projects(sids: Set[str]) -> Dict[str, str]:
    if not sids:
        return {}
    from core.database import ProjectChat
    db = _db()
    try:
        return dict(db.query(ProjectChat.session_id, ProjectChat.project_id)
                    .filter(ProjectChat.session_id.in_(list(sids))).all())
    finally:
        db.close()


def _fill_scopes(items: Items) -> None:
    for it in items:
        scope = dict(it.get("scope") or {})
        link = it.get("link") if isinstance(it.get("link"), dict) else {}
        if not scope.get("session_id") and link.get("session_id"):
            scope["session_id"] = str(link["session_id"])
        if not scope.get("project_id") and (link.get("project_id") or it.get("project_id")) and \
                link.get("kind") not in ("research",):
            scope["project_id"] = str(link.get("project_id") or it.get("project_id"))
        it["scope"] = {k: v for k, v in scope.items() if v}
    need = {it["scope"]["session_id"] for it in items
            if it["scope"].get("session_id") and not it["scope"].get("project_id")}
    try:
        projects = _chat_projects(need)
    except Exception:
        logger.debug("needs-you chat projects not read", exc_info=True)
        projects = {}
    for it in items:
        pid = projects.get(it["scope"].get("session_id") or "")
        if pid and not it["scope"].get("project_id"):
            it["scope"]["project_id"] = pid


def _item(src: Source, raw: Dict[str, Any]) -> Dict[str, Any]:
    it = dict(raw)
    it["id"] = str(it.get("id"))
    it["source"] = src.key
    it["key"] = item_key(src.key, it["id"])
    it["title"] = _clip(it.get("title"))
    it["detail"] = _clip(it.get("detail") or "")
    it["at"] = _epoch_of(it.get("at"))
    try:
        it["weight"] = max(1, int(it.get("weight") or 1))
    except (TypeError, ValueError):
        it["weight"] = 1
    it["snooze"] = it.get("snooze") is not False
    if src.dismiss is not None:
        it["dismissable"] = True
        if src.restore is not None:
            it["restorable"] = True
    if src.apply is not None:
        it["appliable"] = True
    return it


def _run(src: Source, owner: str) -> Optional[Items]:
    """Source's normalised items; None when the provider failed."""
    try:
        _count, items = src.provider(owner)
    except Exception:
        logger.warning("needs-you source %s failed", src.key, exc_info=True)
        return None
    return [_item(src, i) for i in (items or []) if isinstance(i, dict) and i.get("id") is not None]


def _hidden(owner: str, items: Items) -> Set[str]:
    out: Set[str] = set()
    with _LOCK:
        filters = list(_FILTERS.items())
    for name, fn in filters:
        try:
            out |= {str(k) for k in (fn(owner, items) or ())}
        except Exception:
            logger.warning("needs-you filter %s failed", name, exc_info=True)
    return out


def _gather(owner: str) -> Tuple[List[Tuple[Source, Items]], Items, Dict[Tuple[str, str], Dict[str, Any]]]:
    """([(source, Now items)], Later items, active snoozes) after filters and snoozes."""
    ran: List[Tuple[Source, Items]] = []
    live: Dict[str, List[str]] = {}
    for src in sources():
        items = _run(src, owner)
        if items is None:
            continue
        ran.append((src, items))
        live[src.key] = [i["id"] for i in items]
    every = [i for _src, items in ran for i in items]
    _fill_scopes(every)
    hidden = _hidden(owner, every)
    snoozes.prune(owner, live)
    held = snoozes.active(owner)
    groups, later = [], []
    for src, items in ran:
        now = []
        for it in items:
            if it["key"] in hidden:
                continue
            if it["snooze"] and (src.key, it["id"]) in held:
                later.append(it)
            else:
                now.append(it)
        groups.append((src, now))
    return groups, later, held


def _snap(it: Dict[str, Any]) -> Dict[str, Any]:
    snap = it.get("snap")
    return snap if isinstance(snap, dict) else {"title": it.get("title") or "", "detail": it.get("detail") or ""}


def _seen_provider(owner: str, since: float) -> List[Dict[str, Any]]:
    """Seen list ``needs_you``: every item in Now (``id`` = ``source:id``)."""
    groups, _later, _held = _gather(str(owner or ""))
    return [{"id": it["key"], "at": it["at"], "snap": _snap(it)} for _src, items in groups for it in items]


def _public(it: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in it.items() if k != "snap"}
    if out.get("at") is None:
        out.pop("at", None)
    return out


def collect(owner: Any, *, limit: int = NEEDS_YOU_ITEMS_PER_SOURCE) -> Dict[str, Any]:
    """``{total, sources: [{key, label, target, count, items}], later, seen: {since, count}, as_of}``."""
    owner = str(owner or "")
    as_of = time.time()
    groups, later_items, held = _gather(owner)
    now_items = [it for _src, items in groups for it in items]
    seen = {"since": None, "count": 0}
    try:
        seen_service.annotate(owner, SEEN_LIST, now_items, id_of=lambda r: r["key"], at_of=lambda r: r.get("at"),
                              snap_of=_snap)
        seen["since"] = seen_service.since(owner, SEEN_LIST)
        seen["count"] = sum(1 for it in now_items if it.get("seen_state"))
    except Exception:
        logger.debug("needs-you seen states not read", exc_info=True)
    out, total = [], 0
    for src, items in groups:
        count = sum(it["weight"] for it in items)
        total += count
        out.append({"key": src.key, "label": src.label, "target": src.target, "count": count,
                    "items": [_public(it) for it in items[: max(0, limit)]]})
    labels = {s.key: s for s in sources()}
    later = []
    for it in later_items:
        row = held.get((it["source"], it["id"])) or {}
        src = labels.get(it["source"])
        later.append({"source": it["source"], "id": it["id"], "key": it["key"], "title": it["title"],
                      "detail": it["detail"], "until": row.get("until"), "label": src.label if src else "",
                      "target": src.target if src else "", "link": it.get("link"), "scope": it["scope"]})
    later.sort(key=lambda r: r["until"] or 0)
    return {"total": total, "sources": out, "later": later, "seen": seen, "as_of": as_of}


# ── Decide later, Dismiss ─────────────────────────────────────────────────

def _find(owner: str, source: str, item_id: str) -> Tuple[Source, Dict[str, Any]]:
    """The live item, or StaleDecision."""
    src = _SOURCES.get(str(source or ""))
    if src is None:
        raise NeedsYouError("Unknown source", 404)
    items = _run(src, owner)
    if items is None:
        raise NeedsYouError("Could not read that list", 503)
    for it in items:
        if it["id"] == str(item_id):
            return src, it
    snoozes.drop(owner, src.key, str(item_id))
    raise StaleDecision(ref=item_key(src.key, item_id))


def later(owner: Any, source: str, item_id: str) -> Dict[str, Any]:
    """Decide later: off Now for ``DECIDE_LATER_SECONDS`` -> ``{source, id, key, title, until}``."""
    owner = str(owner or "")
    src, it = _find(owner, source, item_id)
    if not it["snooze"]:
        raise NeedsYouError("This one can't wait", 400)
    row = snoozes.snooze(owner, src.key, it["id"], it["title"])
    return {**row, "key": it["key"]}


def wake(owner: Any, source: str, item_id: str) -> Dict[str, Any]:
    """Bring back (or Undo of Decide later): ``{woke}``."""
    return {"woke": snoozes.wake(str(owner or ""), str(source or ""), str(item_id or ""))}


def dismiss(owner: Any, source: str, item_id: str) -> Dict[str, Any]:
    """Per-item Dismiss of a source that has one: ``{dismissed}``."""
    owner = str(owner or "")
    src = _SOURCES.get(str(source or ""))
    if src is None or src.dismiss is None:
        raise NeedsYouError("Unknown source", 404)
    src, it = _find(owner, source, item_id)
    done = bool(src.dismiss(owner, it["id"]))
    snoozes.drop(owner, src.key, it["id"])
    return {"dismissed": done, "restorable": done and src.restore is not None}


async def apply(owner: Any, source: str, item_id: str) -> Dict[str, Any]:
    """Per-item Apply of a source that has one: ``{applied, restorable}``."""
    import asyncio
    owner = str(owner or "")
    src = _SOURCES.get(str(source or ""))
    if src is None or src.apply is None:
        raise NeedsYouError("Unknown source", 404)
    src, it = await asyncio.to_thread(_find, owner, source, item_id)
    if not await src.apply(owner, it["id"]):
        raise StaleDecision(ref=it["key"])
    snoozes.drop(owner, src.key, it["id"])
    return {"applied": True, "restorable": src.restore is not None}


def restore(owner: Any, source: str, item_id: str) -> Dict[str, Any]:
    """Undo of a Dismiss or Apply (sources registered with ``restore``): ``{restored}``."""
    owner = str(owner or "")
    src = _SOURCES.get(str(source or ""))
    if src is None or src.restore is None:
        raise NeedsYouError("Unknown source", 404)
    return {"restored": bool(src.restore(owner, str(item_id or "")))}


# ── helpers ───────────────────────────────────────────────────────────────

def _owner_eq(column, owner: str):
    """``column`` belongs to ``owner`` ("" also matches legacy NULL)."""
    return column == owner if owner else ((column.is_(None)) | (column == ""))


def _live_chats(db, owner: str, ids) -> Dict[str, str]:
    """{session id: name} of owner's chats among ``ids``. Archived / trashed ones stay: the lifecycle filter
    hides their items, so a Decide later on them survives archive + restore (``_gather`` prunes gone items)."""
    from core.database import Session as ChatSession
    ids = [i for i in set(ids) if i]
    if not ids:
        return {}
    rows = (db.query(ChatSession.id, ChatSession.name)
            .filter(ChatSession.id.in_(ids), _owner_eq(ChatSession.owner, owner))
            .all())
    return {r[0]: r[1] or "Chat" for r in rows}


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _epoch(dt: Optional[datetime]) -> float:
    if dt is None:
        return 0.0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


# ── providers ─────────────────────────────────────────────────────────────

_memory_manager_ref: Dict[str, Any] = {}


def bind(*, memory_manager=None) -> None:
    """Hand in managers providers need (app.py wiring)."""
    if memory_manager is not None:
        _memory_manager_ref["memory"] = memory_manager


def tool_approvals(owner: str) -> Tuple[int, Items]:
    from src.tools.approvals import tool_approval_store
    pending = tool_approval_store.pending_for(owner)
    if not pending:
        return 0, []
    db = _db()
    try:
        chats = _live_chats(db, owner, [p.session_id for p in pending])
    finally:
        db.close()
    pending = [p for p in pending if p.session_id in chats]
    pending.sort(key=lambda p: p.created_at, reverse=True)
    from src.agent.subagents import approval_scope, get as _helper_get, label as _helper_label

    from src.tools.describe import plain_ask

    def _title(p) -> str:
        what = plain_ask(p.tool_name, p.content)
        return f"Auto-review stopped the agent: {what}" if getattr(p, "review_stop", "") else f"Allow: {what}"

    def _detail(p) -> str:
        helper = _helper_get(approval_scope(p.approval_id), steps=False) if approval_scope(p.approval_id) else None
        where = " · ".join(x for x in (_helper_label(helper) if helper else "", chats[p.session_id]) if x)
        if not p.deny_at:
            return where
        from src.agent.autonomy import _clock
        return f"{where}; denied at {_clock(p.deny_at)} if unanswered"

    def _call(p) -> Dict[str, Any]:
        # whole, so it can be read and answered in the row; {} = too long to show there
        if p.review_stop or len(p.content or "") > PROJECT_PAGE_CALL_CHARS:
            return {}
        return {"tool": p.tool_name, "content": p.content or "", "helper": approval_scope(p.approval_id)}

    items = [{"id": p.approval_id, "title": _title(p), "detail": _detail(p), "at": p.created_at, "call": _call(p),
              "link": _work_link(p.session_id, approval_scope(p.approval_id))} for p in pending]
    return len(items), items


def _work_link(session_id: str, helper_id: Any = None) -> Dict[str, Any]:
    """A chat, or one helper in it."""
    return {"kind": "chat", "session_id": session_id, **({"helper_id": str(helper_id)} if helper_id else {})}


def _continue(session_id: str, helper_id: Any = None) -> Dict[str, str]:
    where = f"helpers/{helper_id}/continue" if helper_id else f"chat/{session_id}/resume"
    return {"kind": "resume", "label": STATUS_ACTIONS["resume"], "url": f"/api/autonomy/{where}"}


def paused_work(owner: str) -> Tuple[int, Items]:
    """Paused chats and helpers that wait for the user."""
    from src.agent.autonomy import paused_for_user
    waiting = paused_for_user(owner)
    db = _db()
    try:
        chats = _live_chats(db, owner, [p["session_id"] for p in waiting])
    finally:
        db.close()
    items = [{"id": p["id"], "title": PAUSED_WORK_WORDS.get(p["kind"], PAUSED_WORK_WORDS["review"]).format(
                  who=p["label"] or chats[p["session_id"]]),
              "detail": f"{chats[p['session_id']]}: {p['reason']}" if p["label"] else p["reason"], "at": p["at"],
              "link": _work_link(p["session_id"], p["id"] if p["label"] else None),
              "action": _continue(p["session_id"], p["id"] if p["label"] else None)}
             for p in waiting if p["session_id"] in chats]
    return len(items), items


def plan_cards(owner: str) -> Tuple[int, Items]:
    """Proposed plans (src/plans/store.py) of live chats."""
    from src.plans import store as plans_store
    waiting = plans_store.proposed(owner)
    db = _db()
    try:
        chats = _live_chats(db, owner, [p["session_id"] for p in waiting])
    finally:
        db.close()
    from src.projects import guided

    def link(p):
        run = guided.of_chat(p["session_id"]) if p.get("brief") else None
        return ({"kind": "project", "project_id": run["project_id"], "tab": "work"} if run
                else {"kind": "chat", "session_id": p["session_id"]})
    items = [{"id": p["id"], "title": p["title"], "at": p.get("updated_at") or p.get("created_at"),
              "detail": ("Waits for your Start · " if p.get("brief") else "") + chats[p["session_id"]] + (f" · auto-review: {p['review']['reason']}"
                                                  if (p.get("review") or {}).get("action") == "held" else ""),
              "link": link(p)}
             for p in waiting if p["session_id"] in chats]
    return len(items), items


def plan_changes(owner: str) -> Tuple[int, Items]:
    """Plan step changes awaiting user OK."""
    from src.plans import store as plans_store
    waiting = plans_store.pending_changes(owner)
    db = _db()
    try:
        chats = _live_chats(db, owner, [p["session_id"] for p in waiting])
    finally:
        db.close()
    items = [{"id": p["pending_change"]["id"], "title": f"Plan change: {p['title']}", "detail": chats[p["session_id"]],
              "at": p["pending_change"].get("created_at"),
              "link": {"kind": "chat", "session_id": p["session_id"]}}
             for p in waiting if p["session_id"] in chats]
    return len(items), items


def _pending_drafts(owner: str, *, review: bool):
    from core.database import PendingDraft
    from src.agent.draft_cards import cards as draft_cards
    from src.automations.review_updates import SOURCE as REVIEW_SOURCE
    db = _db()
    try:
        q = db.query(PendingDraft).filter(PendingDraft.owner == (owner or ""), PendingDraft.status == "pending")
        q = q.filter(PendingDraft.source == REVIEW_SOURCE) if review else q.filter(PendingDraft.source != REVIEW_SOURCE)
        rows = [r for r in q.order_by(PendingDraft.created_at.desc()).all() if not draft_cards.overdue(r)]
        chats = {} if review else _live_chats(db, owner, [r.session_id for r in rows])
        out = []
        for r in rows:
            try:
                preview = loads_or(r.preview_json, {})
            except ValueError:
                preview = {}
            title = preview.get("title") or preview.get("name") or r.object_type
            out.append((r, title, chats.get(r.session_id)))
        return out
    finally:
        db.close()


def draft_cards(owner: str) -> Tuple[int, Items]:
    rows = [(r, t, chat) for r, t, chat in _pending_drafts(owner, review=False) if chat]
    items = [{"id": r.draft_id, "title": t, "detail": chat, "at": r.created_at,
              "link": {"kind": "chat", "session_id": r.session_id}}
             for r, t, chat in rows]
    return len(items), items


def review_proposals(owner: str) -> Tuple[int, Items]:
    from src.automations.lessons import TOOL as LESSON_TOOL
    from src.automations import suggestions
    rows = _pending_drafts(owner, review=True)
    if any(suggestions.is_suggestion(r) for r, _t, _c in rows) and not suggestions.enabled():
        rows = [x for x in rows if not suggestions.is_suggestion(x[0])]
    items = [{"id": r.draft_id, "title": t, "detail": "Suggested automation" if suggestions.is_suggestion(r)
              else "Proposed update", "at": r.created_at,
              "link": {"kind": "review", "object_type": r.object_type or "automations"}}
             if r.tool != LESSON_TOOL else
             {"id": r.draft_id, "title": t, "detail": "Proposed lesson", "at": r.created_at,
              "link": {"kind": "automation_run", "automation_id": r.target_id, "run_id": r.origin_run_id}}
             for r, t, _ in rows]
    return len(items), items


def lookout_cards(owner: str) -> Tuple[int, Items]:
    from core.database import Session as ChatSession
    from src.lookout import core as lookout, config as lookout_config
    if not lookout.enabled() or not lookout_config.needs_you():
        return 0, []
    try:
        names = {n[:-5] for n in os.listdir(lookout.LOOKOUT_DIR) if n.endswith(".json")}
    except OSError:
        return 0, []
    if not names:
        return 0, []
    db = _db()
    try:
        chats = (db.query(ChatSession.id, ChatSession.name)
                 .filter(_owner_eq(ChatSession.owner, owner)).all())
    finally:
        db.close()
    total, items = 0, []
    for sid, name in chats:
        if os.path.basename(lookout._path(sid))[:-5] not in names:
            continue
        state = lookout.load(sid)
        if state.get("muted"):
            continue
        fresh = [s for s in state.get("suggestions") or [] if s.get("status") == "new"]
        if not fresh:
            continue
        total += len(fresh)
        items.append({"id": sid, "title": f"{len(fresh)} Lookout card{'s' if len(fresh) != 1 else ''}",
                      "detail": name or "Chat", "weight": len(fresh), "link": {"kind": "chat", "session_id": sid}})
    return total, items


def memory_conflicts(owner: str) -> Tuple[int, Items]:
    """Contradicting memories (src/memory/dedupe.py, fold atom vs page) and expired chat-only targets
    (src/memory/targets.py, weight 1 for the lot) as one roll-up entry."""
    from src.memory import dedupe as memory_dedupe, targets as memory_targets
    manager = _memory_manager_ref.get("memory")
    if manager is None:
        return 0, []
    entries = manager.load_all()
    pairs = memory_dedupe.conflicts(entries, owner or None)
    from src.organise import fold as organise_fold
    folds = organise_fold.conflicts(owner or None, entries)
    n = len(pairs) + len(folds)
    expired = memory_targets.expired_count(manager, owner or None)
    if not n and not expired:
        return 0, []
    bits = [f"{n} memory conflict{'s' if n != 1 else ''} to settle"] if n else []
    if expired:
        bits.append(f"{expired} expired chat-only target{'s' if expired != 1 else ''} to review")
    first = (f"{pairs[0]['a']['text']} / {pairs[0]['b']['text']}" if pairs
             else f"{folds[0]['text']} / {folds[0]['path']}" if folds
             else "Keep lasting, keep for its chat, or move to Trash")
    weight = n + (1 if expired else 0)
    return weight, [{"id": "memory-conflicts", "title": "; ".join(bits), "detail": first, "weight": weight,
                     "link": {"kind": "memory_conflicts"}}]


def vault_proposals(owner: str) -> Tuple[int, Items]:
    """Vault entries proposed (agent, password check, Find passwords) waiting for the user."""
    from src.trust.keyvault import store as keyvault
    rows = keyvault.list_proposals(owner)
    return len(rows), [{"id": f"vault-{p['id']}", "title": f"Keys: store {p['name']}?",
                        "detail": (p.get("source") or {}).get("label") or p.get("note") or "",
                        "at": p.get("created_at") or p.get("at"),
                        "link": {"kind": "vault_proposal", "id": p["id"]}} for p in rows]


def relook_questions(owner: str) -> Tuple[int, Items]:
    """The page re-look's open question (src/organise/page_review.py; budget: one open at a time). Answered by
    changing the page (edit, Mark reviewed, archive); Dismiss closes it."""
    from src.organise import library_state
    from src.vault import store as vs
    items = []
    for a in library_state.asks(owner):
        try:
            data = vs.confine(vs.owner_root(owner or None), a["path"]).read_bytes()
        except Exception:
            library_state.close_ask(owner, a["id"], "page gone")
            continue
        if vs._hash(data) != a.get("hash") and not (
                a.get("user_hash") and vs.text_user_hash(data.decode("utf-8", "replace"), a["path"]) == a["user_hash"]):
            library_state.close_ask(owner, a["id"], "page changed")
            continue
        items.append({"id": a["id"], "title": a.get("question") or "Still right?", "detail": a.get("title") or a["path"],
                      "at": a.get("at"), "dismiss_title": "Dismiss the question",
                      "link": {"kind": "vault_page", "path": a["path"]}})
    return len(items), items


def _relook_dismiss(owner: str, ask_id: str) -> bool:
    from src.organise import library_state
    return library_state.close_ask(owner, ask_id, "dismissed")


def wiki_rewrites(owner: str) -> Tuple[int, Items]:
    """Held / manual page rewrite cards (src/vault/rewrites.py); auto-applied ones never wait."""
    from src.vault import rewrites
    return rewrites.needs_you(owner)


def _rewrite_dismiss(owner: str, rid: str) -> bool:
    from src.vault import rewrites
    return rewrites.discard(owner, rid).get("status") == "discarded"


def _rewrite_restore(owner: str, rid: str) -> bool:
    from src.vault import rewrites
    return rewrites.reopen(owner, rid)


def _answer_dismiss(owner: str, item_id: str) -> bool:
    from src.items import answer_queue
    return answer_queue.needs_dismiss(owner, item_id)


def _answer_restore(owner: str, item_id: str) -> bool:
    from src.items import answer_queue
    return answer_queue.needs_restore(owner, item_id)


def _expired(at: Any) -> bool:
    """Epoch ``at`` older than ``pending_expiry_days`` (0 = never; no ``at`` = not)."""
    from src.settings.store import pending_expiry_seconds
    seconds = pending_expiry_seconds()
    try:
        return bool(seconds and at) and float(at) + seconds < time.time()
    except (TypeError, ValueError):
        return False


def user_questions(owner: str) -> Tuple[int, Items]:
    """Every open question card (src/questions/), answered inline."""
    from src.questions import store as questions
    return questions.needs_you_items(owner)


def project_pulls(owner: str) -> Tuple[int, Items]:
    """Agent proposals to pull wiki pages into a project (src/projects/spot.py), owner decides."""
    from src.projects import spot
    return spot.needs_you(owner)


def project_purges(owner: str) -> Tuple[int, Items]:
    """Projects whose files could not be kept (push / copy / zip; src/projects/purge_sort.py): an archive that
    failed (project still active) or a delete forever that failed (still in the Trash)."""
    from src.projects import store as projects
    return projects.purge_needs_you(owner)


def _project_purge_dismiss(owner: str, pid: str) -> bool:
    from src.projects import store as projects
    return projects.purge_needs_you_dismiss(owner, pid)


def held_automation_calls(owner: str) -> Tuple[int, Items]:
    """Tool calls scheduled run held for approval (src/automations/held_calls.py)."""
    from core.database import Automation
    from src.automations import held_calls
    from src.tools.describe import plain_ask
    held = held_calls.snapshot()
    ids = [tid for tid, e in held.items()
           if isinstance(e, dict) and e.get("owner", "") == (owner or "") and not e.get("approved")
           and not _expired(e.get("held_at"))]
    if not ids:
        return 0, []
    db = _db()
    try:
        names = dict(db.query(Automation.id, Automation.name)
                     .filter(Automation.id.in_(ids), _owner_eq(Automation.owner, owner)).all())
    finally:
        db.close()
    ids = sorted((t for t in ids if t in names), key=lambda t: float(held[t].get("held_at") or 0), reverse=True)
    items = [{"id": tid, "title": f"Allow: {plain_ask(held[tid].get('tool') or 'a tool', held[tid].get('content') or '')}", "detail": names[tid] or "Automation",
              "at": held[tid].get("held_at"), "link": {"kind": "automation", "automation_id": tid}} for tid in ids]
    return len(items), items


def mcp_held_calls(owner: str) -> Tuple[int, Items]:
    """MCP calls held by trust rule R1 or by the server itself (src/mcp_host/held.py)."""
    from src.mcp_host import held
    return held.needs_you_items(owner)


def _mcp_held_dismiss(owner: str, item_id: str) -> bool:
    from src.mcp_host import held
    return held.dismiss(owner, item_id)


def _mcp_held_restore(owner: str, item_id: str) -> bool:
    from src.mcp_host import held
    return held.restore(owner, item_id)


def mail_calendar_changes(owner: str) -> Tuple[int, Items]:
    """Event changes and cancellations found in incoming mail (src/mail/calendar_changes.py)."""
    from src.mail import calendar_changes
    return calendar_changes.needs_you_items(owner)


def _mail_calendar_dismiss(owner: str, item_id: str) -> bool:
    from src.mail import calendar_changes
    return calendar_changes.dismiss(owner, item_id)


def _mail_calendar_restore(owner: str, item_id: str) -> bool:
    from src.mail import calendar_changes
    return calendar_changes.restore(owner, item_id)


async def _mail_calendar_apply(owner: str, item_id: str) -> bool:
    from src.mail import calendar_changes
    return await calendar_changes.apply(owner, item_id)


def research_waiting(owner: str) -> Tuple[int, Items]:
    """Research follow-ups to approve, projects awaiting answers."""
    from core.database import PendingDraft, ResearchProject
    from src.agent.draft_cards import cards as draft_cards
    db = _db()
    try:
        drafts = [r for r in (db.query(PendingDraft)
                              .filter(PendingDraft.owner == (owner or ""), PendingDraft.status == "pending",
                                      PendingDraft.source == "research").all())
                  if not draft_cards.overdue(r)]
        per: Dict[str, int] = {}
        for r in drafts:
            per[r.session_id] = per.get(r.session_id, 0) + 1
        asking = [p for (p,) in db.query(ResearchProject.id)
                  .filter(_owner_eq(ResearchProject.owner, owner), ResearchProject.archived.isnot(True),
                          ResearchProject.status == "awaiting_answers").all()]
        ids = set(per) | set(asking)
        titles = dict(db.query(ResearchProject.id, ResearchProject.title)
                      .filter(ResearchProject.id.in_(ids), _owner_eq(ResearchProject.owner, owner),
                              ResearchProject.archived.isnot(True)).all()) if ids else {}
    finally:
        db.close()
    items = []
    for pid in asking:
        if pid in titles:
            items.append({"id": f"ask:{pid}", "title": titles[pid] or "Research", "detail": "Waiting for your answers",
                          "link": {"kind": "research", "project_id": pid}})
    for pid, n in per.items():
        if pid in titles:
            items.append({"id": f"prop:{pid}", "title": titles[pid] or "Research", "weight": n,
                          "detail": f"{n} follow-up proposal{'s' if n != 1 else ''} to approve",
                          "link": {"kind": "research", "project_id": pid}})
    return sum(i.get("weight", 1) for i in items), items


def task_conflicts(owner: str) -> Tuple[int, Items]:
    """Tasks whose TickTick sync overwrote local change."""
    from core.database import TaskItem
    from src.tasks.store import task_owner
    key = task_owner(owner)
    db = _db()
    try:
        rows = (db.query(TaskItem.id, TaskItem.title, TaskItem.updated_at, TaskItem.conflict)
                .filter(_owner_eq(TaskItem.owner, key), TaskItem.conflict.isnot(None), TaskItem.conflict != "",
                        TaskItem.deleted_at.is_(None))
                .order_by(TaskItem.updated_at.desc()).all())
    finally:
        db.close()
    items = [{"id": tid, "title": title or "Task", "detail": _conflict_detail(conflict), "at": at,
              "link": {"kind": "todo", "id": tid}} for tid, title, at, conflict in rows]
    return len(items), items


def _conflict_detail(raw: Any) -> str:
    """One line per TickTick conflict kind (src/integrations/ticktick/sync.py entries)."""
    try:
        entry = json.loads(raw) if isinstance(raw, str) else {}
    except ValueError:
        entry = {}
    entry = entry if isinstance(entry, dict) else {}
    kept, deleted = entry.get("kept"), entry.get("deleted")
    if deleted == "local":
        return "Deleted here but changed in TickTick: TickTick's version kept"
    if deleted == "ticktick":
        if entry.get("list_deleted"):
            return "Its list was deleted in TickTick: your edit kept in the Inbox"
        return "Deleted in TickTick after your edit: your edit kept"
    if kept == "local":
        return "Changed in both: your change kept"
    return "TickTick overwrote a change"


def email_sends(owner: str) -> Tuple[int, Items]:
    """Agent emails staged for user OK (src/mail/pending.py), unexpired."""
    from src.mail import pending as mail_pending
    rows = mail_pending.waiting(owner, expire=False)
    label = {"reply": "Reply to ", "unsubscribe": "Unsubscribe mail to "}
    items = [{"id": r["id"], "title": r["subject"] or "(no subject)",
              "detail": label.get(r["kind"], "To ") + (r["to_addr"] or "?"), "at": r.get("created_at"),
              "link": {"kind": "email_pending", "id": r["id"]}} for r in rows]
    return len(items), items


def review_cards(owner: str) -> Tuple[int, Items]:
    """Undecided System Review action cards (latest review), one roll-up entry (weight = cards)."""
    from src.lookout import pane as lookout_pane
    from src.constants import SYSTEM_REVIEW_PANE
    last = lookout_pane.last_result(owner, SYSTEM_REVIEW_PANE) or {}
    cards = [c for c in last.get("suggestions") or []
             if c.get("pane") == SYSTEM_REVIEW_PANE and c.get("kind") == "action" and c.get("status") == "new"]
    if not cards:
        return 0, []
    cards.sort(key=lambda c: float(c.get("created") or 0), reverse=True)
    n = len(cards)
    return n, [{"id": "review-cards", "title": f"{n} System review suggestion{'s' if n != 1 else ''} to run",
                "detail": cards[0].get("text") or "System review", "weight": n, "at": cards[0].get("created"),
                "link": {"kind": "lookout_review"}}]


def wiki_items_overdue(owner: str) -> Tuple[int, Items]:
    """Open wiki items whose date (📅 / due:: / scheduled) is past (knowledge.md "Open items"). Not a Needs-you
    source (no decision); Home "Today" reads it."""
    from src.vault import open_items_links
    return open_items_links.overdue(owner or None, NEEDS_YOU_ITEMS_PER_SOURCE)


def entity_questions(owner: str) -> Tuple[int, Items]:
    """Extractor unsure about an entity (src/entities/questions.py); answered on the card."""
    from src.entities import questions as entity_questions_store
    return entity_questions_store.needs_you_items(owner)


def item_questions(owner: str) -> Tuple[int, Items]:
    """Questions about memories / wiki pages (src/items/questions.py); answered on the card."""
    from src.items import questions as item_questions_store
    return item_questions_store.needs_you_items(owner)


def knowledge_answers(owner: str) -> Tuple[int, Items]:
    """Answers to questions that failed or need you again (src/items/answer_queue.py)."""
    from src.items import answer_queue
    return answer_queue.needs_you_items(owner)


def trust_flagged(owner: str) -> Tuple[int, Items]:
    """Untrusted items Trust triage flagged (src/trust/triage.py), one row each (Keep untrusted / Delete / Trust in
    the Trust window)."""
    from src.trust import review as trust_review, triage
    flagged = triage.summary(owner)["flagged"]
    items = [{"id": f"{i['store']}:{i['id']}", "title": i.get("title") or "Item", "at": i.get("flagged_at"),
              "detail": f"{trust_review.STORE_LABELS.get(i['store'], i['store'])} · "
                        + ("; ".join(i.get("reasons") or []) or "flagged"),
              "link": {"kind": "trust_item", "store": i["store"], "id": i["id"]}}
             for i in flagged]
    return len(items), items


def skill_tests(owner: str) -> Tuple[int, Items]:
    """Skill test runs paused on an action that waits for the user's OK (status records, kind ``skill_test``, read
    through the ``needs_you.waiting_jobs`` hook); the skill's test log holds the Approve / Deny card."""
    from core import hooks
    from src.constants import SKILL_TEST_STATUS_KIND
    items = []
    readers = hooks.callbacks("needs_you.waiting_jobs")
    for r in (readers[0](owner, SKILL_TEST_STATUS_KIND) if readers else []):
        name = str(r.get("title") or "")
        items.append({"id": str(r.get("id")), "title": f"Skill test of {name or 'a skill'}: allow its next step?",
                      "detail": "Waiting for your approval in the skill's test", "at": r.get("since") or r.get("started_at"),
                      "link": {"kind": "skill", "name": name}})
    return len(items), items


def alerts(owner: str) -> Tuple[int, Items]:
    """Unread failure notices (src/notify/attention.py ``is_alert``); Dismiss = read, Undo = unread."""
    from src.notify import attention
    return attention.needs_you_items(owner)


def _alert_dismiss(owner: str, item_id: str) -> bool:
    from src.notify import attention
    return attention.dismiss(owner, item_id)


def _alert_restore(owner: str, item_id: str) -> bool:
    from src.notify import attention
    return attention.restore(owner, item_id)


register("alerts", "Failures to look at", "notifications", alerts, dismiss=_alert_dismiss, restore=_alert_restore)
register("memory_conflicts", "Memories to settle", "memory", memory_conflicts)
register("tool_approvals", "Approvals waiting", "chats", tool_approvals)
register("plan_cards", "Plans to approve", "chats", plan_cards)
register("plan_changes", "Plan changes waiting", "chats", plan_changes)
register("draft_cards", "Draft cards to save", "chats", draft_cards)
register("wiki_rewrites", "Page rewrites to approve", "chats", wiki_rewrites, dismiss=_rewrite_dismiss,
         restore=_rewrite_restore)
register("review_proposals", "Proposed updates", "automations", review_proposals)
register("lookout_cards", "Lookout cards", "chats", lookout_cards)
register("questions", "Questions for you", "chats", user_questions)
register("paused_work", "Paused work", "chats", paused_work)
register("project_pulls", "Pages to pull into projects", "projects", project_pulls)
register("project_purges", "Projects not archived or deleted", "projects", project_purges,
         dismiss=_project_purge_dismiss)
register("held_automation_calls", "Automation calls to approve", "automations", held_automation_calls)
register("mcp_held", "MCP actions waiting", "chats", mcp_held_calls, dismiss=_mcp_held_dismiss,
         restore=_mcp_held_restore)
register("research_waiting", "Research waiting for you", "research", research_waiting)
register("task_conflicts", "Task sync conflicts", "tasks", task_conflicts)
register("email_sends", "Emails to send", "email", email_sends)
register("mail_calendar_changes", "Calendar changes from email", "email", mail_calendar_changes,
         dismiss=_mail_calendar_dismiss, restore=_mail_calendar_restore, apply=_mail_calendar_apply)
register("review_cards", "Review suggestions to run", "lookout", review_cards)
register("relook_questions", "Pages to check", "library", relook_questions, dismiss=_relook_dismiss)
register("vault_proposals", "Keys entries to approve", "vault", vault_proposals)
register("entity_questions", "Entity questions", "entities", entity_questions)
register("item_questions", "Questions about your notes", "library", item_questions)
register("trust_flagged", "Outside content flagged", "trust", trust_flagged)
register("skill_tests", "Skill tests waiting", "skills", skill_tests)
register("knowledge_answers", "Answers that need you", "library", knowledge_answers, dismiss=_answer_dismiss,
         restore=_answer_restore)

seen_service.register_list(SEEN_LIST, _seen_provider, area=SEEN_AREA)
