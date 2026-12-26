"""Chat lifecycle (archive, restore, Trash side effects, purge).

The one writer of ``sessions.archived`` / ``archived_at`` for archive and restore; Trash and project
archive set their own fields and call ``park`` / ``unpark``. Core paths reach it through hooks
(``session.archived``, ``session.unarchived``, ``session.deleting``; src/app/core_hooks.py).

Park = an archived / trashed chat's work is held, not dropped: turn and helpers stop, plan check ends,
wakeups pause for the lifecycle reason, goal and queue items wait (runners see the hold reason).
Unpark = restore: those wakeups come back, the goal clock skips the archived time, the queue runs.
Owner ``None`` / ``""`` = no owner filter (callers that need scoping check first).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set

from src import constants as C

logger = logging.getLogger(__name__)

LIVE, ARCHIVED, TRASHED, GONE = "live", "archived", "trashed", "gone"


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _session_manager():
    try:
        from src.data import trash
        if trash._SESSION_MANAGER is not None:
            return trash._SESSION_MANAGER
    except Exception:
        pass
    try:
        from core.models import get_session_manager_instance
        return get_session_manager_instance()
    except Exception:
        return None


def _mem_session(sid: str):
    sm = _session_manager()
    return getattr(sm, "sessions", {}).get(sid) if sm is not None else None


def _owner_q(q, column, owner: Optional[str]):
    return q.filter(column == owner) if owner else q


def _owner_eq(column, owner: Optional[str]):
    """``column`` belongs to ``owner`` ("" / None also matches legacy NULL)."""
    return column == owner if owner else ((column.is_(None)) | (column == ""))


def _guard(what: str, fn, *args, **kwargs):
    """Call a runner function; a missing one (other package not landed) or a failure is logged, not raised."""
    try:
        return fn(*args, **kwargs)
    except (ImportError, AttributeError):
        logger.debug("lifecycle: %s not available", what, exc_info=True)
    except Exception:
        logger.warning("lifecycle: %s failed", what, exc_info=True)
    return None


# ── state ─────────────────────────────────────────────────────────────────

def _state_of(row) -> str:
    if row is None:
        return GONE
    if getattr(row, "trashed_at", None) is not None:
        return TRASHED
    return ARCHIVED if row.archived else LIVE


def chat_state(session_id: str) -> str:
    """"live" | "archived" | "trashed" | "gone"."""
    from core.database import Session as DbSession
    if not session_id:
        return GONE
    db = _db()
    try:
        row = (db.query(DbSession.archived, DbSession.trashed_at)
               .filter(DbSession.id == str(session_id)).first())
    finally:
        db.close()
    return _state_of(row)


def hidden_chat_ids(owner: Optional[str], ids: Optional[Iterable[str]] = None) -> Set[str]:
    """Archived, trashed or gone chats among ``ids`` (any owner: the ids are the caller's); all of
    ``owner``'s archived / trashed chats when ``ids`` is None."""
    from core.database import Session as DbSession
    db = _db()
    try:
        if ids is None:
            rows = (db.query(DbSession.id)
                    .filter(_owner_eq(DbSession.owner, owner), DbSession.archived == True)  # noqa: E712
                    .all())
            return {r[0] for r in rows}
        want = {str(i) for i in ids if i}
        if not want:
            return set()
        live = (db.query(DbSession.id)
                .filter(DbSession.id.in_(want), DbSession.archived == False,  # noqa: E712
                        DbSession.trashed_at.is_(None)).all())
        return want - {r[0] for r in live}
    finally:
        db.close()


def hidden_project_ids(owner: Optional[str]) -> Set[str]:
    """Projects of ``owner`` that are archived or trashed."""
    from core.database import Project
    db = _db()
    try:
        q = db.query(Project.id).filter(Project.status != "active")
        if owner:
            q = q.filter(Project.owner == owner)
        return {r[0] for r in q.all()}
    finally:
        db.close()


def live_chats(db, owner: Optional[str], ids: Iterable[str]) -> Dict[str, str]:
    """{session id: name} of ``owner``'s live chats (not archived, not trashed) among ``ids``."""
    from core.database import Session as DbSession
    ids = [i for i in set(ids) if i]
    if not ids:
        return {}
    rows = (db.query(DbSession.id, DbSession.name)
            .filter(DbSession.id.in_(ids), _owner_eq(DbSession.owner, owner),
                    DbSession.archived == False, DbSession.trashed_at.is_(None))  # noqa: E712
            .all())
    return {r[0]: r[1] or "Chat" for r in rows}


def _refs(item: Any) -> tuple:
    """(session ids, project ids) an item names: ``scope``, ``link``, the item, its ``question``."""
    sids, pids = set(), set()
    if not isinstance(item, dict):
        return sids, pids
    for part in (item.get("scope"), item.get("link"), item, item.get("question")):
        if isinstance(part, dict):
            if part.get("session_id"):
                sids.add(str(part["session_id"]))
            if part.get("project_id"):
                pids.add(str(part["project_id"]))
    return sids, pids


def visible_items(owner: Optional[str], source_key: str, items: List[Any]) -> List[Any]:
    """Needs-you filter: drop work items of archived / trashed / gone chats and archived / trashed projects;
    knowledge sources (``LIFECYCLE_KEEP_SOURCES``) pass whole."""
    items = list(items or [])
    if not items or source_key in C.LIFECYCLE_KEEP_SOURCES:
        return items
    refs = [_refs(i) for i in items]
    all_sids = set().union(*(r[0] for r in refs))
    any_pid = any(r[1] for r in refs)
    hidden_s = hidden_chat_ids(owner, all_sids) if all_sids else set()
    hidden_p = hidden_project_ids(owner) if any_pid else set()
    if not hidden_s and not hidden_p:
        return items
    return [i for i, (s, p) in zip(items, refs) if not (s & hidden_s) and not (p & hidden_p)]


# ── park / unpark ─────────────────────────────────────────────────────────

def _stop_turn(sid: str) -> None:
    """Stop the chat's live turn; thread-safe (sync routes run in worker threads)."""
    from src.agent import runs
    if not runs.is_busy(sid):
        return
    rid = runs.get_run_id(sid)
    if not rid:
        return
    run = getattr(runs, "_RUNS", {}).get(sid)
    task = getattr(run, "task", None)
    loop = task.get_loop() if task is not None else None
    try:
        here = asyncio.get_running_loop()
    except RuntimeError:
        here = None
    if loop is not None and loop is not here and loop.is_running():
        loop.call_soon_threadsafe(runs.stop, sid, rid)
    else:
        runs.stop(sid, rid)


def _changed(owner: Any, sid: str) -> None:
    try:
        from src.app import status
        status.changed(owner, session_id=sid)
    except Exception:
        logger.debug("lifecycle: status ping for %s failed", sid, exc_info=True)


def park(sid: str, owner: Any = None, *, why: str = C.CHAT_ARCHIVED_REASON, stop_turn: bool = True,
         stop_goal: bool = False) -> None:
    """Hold the chat's work (archive, Trash, project archive). ``stop_goal`` (Trash): the goal ends too;
    wakeups and queue stay held so a Trash restore keeps scheduled work. Idempotent; never raises."""
    if stop_turn:
        _guard("turn stop", _stop_turn, sid)

    def _verify():
        from src.plans import verify as plan_verify
        return plan_verify.stop(sid, owner, by="server")

    def _helpers():
        from src.agent import subagents
        return subagents.stop_all(sid, owner, by="server", reason=why)

    def _wakeups():
        from src.agent import wakeups
        return wakeups.pause_where(sid, reason=why)

    def _goal():
        from src.agent import goals
        return goals.stop(sid, owner, by="server", reason=why)

    _guard("plan check stop", _verify)
    _guard("helpers stop", _helpers)
    if stop_goal:
        _guard("goal stop", _goal)
    _guard("wakeups pause", _wakeups)
    _changed(owner, sid)


def _project_active(sid: str, owner: Any) -> bool:
    try:
        from src.projects import store as projects
        info = projects.project_of_session(sid, owner or None)
        return info is None or info.get("status") == projects.ACTIVE
    except Exception:
        return True


def unpark(sid: str, owner: Any = None, *, since: Optional[datetime] = None) -> None:
    """Bring held work back (restore to live). ``since`` = when the chat was archived (goal clock and timed
    approval cards skip it).
    Idempotent; never raises."""
    reasons = [r for r in C.LIFECYCLE_HOLD_REASONS
               if r != C.PROJECT_ARCHIVED_REASON or _project_active(sid, owner)]

    def _wakeups():
        from src.agent import wakeups
        for r in reasons:
            wakeups.unpause_where(sid, reason=r)
        wakeups.kick()

    _guard("wakeups unpause", _wakeups)
    since = _naive(since)
    if since is not None:
        seconds = max(0.0, (_now() - since).total_seconds())

        def _goal():
            from src.agent import goals
            return goals.shift_clock(sid, seconds)

        def _cards():
            from src.tools.approvals import tool_approval_store
            return tool_approval_store.shift_timers(sid, seconds)

        if seconds:
            _guard("goal clock shift", _goal)
            _guard("approval timer shift", _cards)

    def _queue():
        from src.agent import chat_queue
        chat_queue.kick()

    _guard("queue kick", _queue)
    _changed(owner, sid)


def _chat_owner(sid: str) -> Optional[str]:
    from core.database import Session as DbSession
    db = _db()
    try:
        row = db.query(DbSession.owner).filter(DbSession.id == str(sid)).first()
        return row[0] if row else None
    finally:
        db.close()


def _end_lead_work(sid: str) -> None:
    """A purged lead chat ends its active run (workers stop); a purged worker chat stops its worker."""
    from core.database import LeadRun, LeadWorker
    from src.agent import lead
    db = _db()
    try:
        runs = [r[0] for r in db.query(LeadRun.id).filter(LeadRun.session_id == sid, LeadRun.status == "active")]
        workers = [r[0] for r in db.query(LeadWorker.id).filter(LeadWorker.session_id == sid,
                                                                 LeadWorker.status.in_(lead.LIVE))]
    finally:
        db.close()
    for run_id in runs:
        lead.end_run(run_id, "stopped", C.PURGED_CHAT_REASON, by="server", report=False)
    for wid in workers:
        lead.stop_worker(wid, by="server", reason=C.PURGED_CHAT_REASON)


def _discard_rows(sid: str) -> None:
    """Waiting drafts and page rewrites of the chat end discarded (no chat left to answer them)."""
    import time
    from core.database import PendingDraft, WikiRewrite
    db = _db()
    try:
        (db.query(PendingDraft).filter(PendingDraft.session_id == sid,
                                       PendingDraft.status.in_(("pending", "saving")))
         .update({"status": "discarded", "resolved_at": _now()}, synchronize_session=False))
        (db.query(WikiRewrite).filter(WikiRewrite.session_id == sid, WikiRewrite.status == "waiting")
         .update({"status": "discarded", "decided_at": time.time()}, synchronize_session=False))
        db.commit()
    finally:
        db.close()


def _kill_jobs(sid: str, owner: Optional[str]) -> None:
    from src.agent import autonomy
    from src.sandbox import bg_jobs
    for job in bg_jobs.list_for_chat(sid, owner):
        if job["status"] == "running":
            autonomy.stop_job(sid, owner, job["id"])


def on_purge(sid: str, _db_session=None) -> None:
    """``session.deleting`` (before the delete): the chat's work ends for good. Lead run / worker ended, goal
    stopped, open question cards closed, open plans dropped (the plan note stays as history, status Dropped),
    waiting drafts and page rewrites discarded, running shell jobs killed, memories from it keep its title,
    its chat-only targets go to the memory Trash. Helpers and wakeups:
    ``autonomy.forget_session`` (same hook); tool approvals: ``session.deleted``; rows with a session foreign
    key (goals, queue items, wakeups, helpers, plans, lead rows, bg job rows) go with the chat. Never raises."""
    sid = str(sid)
    owner = _guard("owner lookup", _chat_owner, sid)

    def _goal():
        from src.agent import goals
        return goals.stop(sid, owner, by="server", reason=C.PURGED_CHAT_REASON)

    def _questions():
        from src.questions import store as questions
        return questions.close_chat(sid, C.PURGED_CHAT_REASON)

    def _plans():
        from src.plans import store as plans_store
        return plans_store.drop_for_chat(sid, reason=C.PURGED_CHAT_REASON)

    _guard("lead work end", _end_lead_work, sid)
    _guard("goal stop", _goal)
    _guard("question cards close", _questions)
    _guard("plan drop", _plans)
    _guard("drafts discard", _discard_rows, sid)
    _guard("shell jobs stop", _kill_jobs, sid, owner)
    _guard("memory chat titles", _keep_memory_titles, sid)
    _guard("chat-only targets", _trash_chat_targets, owner, sid)


def _keep_memory_titles(sid: str) -> int:
    """Memories from the chat keep its name after it goes (src/memory/sources.py)."""
    from src.memory import sources
    return sources.keep_chat_title(sid)


def _trash_chat_targets(owner: Optional[str], sid: str) -> int:
    """Its chat-only targets go to the memory Trash (src/memory/targets.py)."""
    from src.memory import targets
    return targets.on_chat_purged(owner, sid)


def _chat_atoms(owner: Optional[str], sid: str) -> List[Any]:
    """Index rows of atoms captured in chat ``sid`` (live, folded, placed rules / preferences, Trash)."""
    from core.database import MemoryIndex
    from src.vault import memories as vault_memories
    from src.vault.memories import _owner_key
    vo = _owner_key(owner)
    sess = vault_memories._session()
    try:
        q = sess.query(MemoryIndex.id, MemoryIndex.removed).filter(
            MemoryIndex.root == vault_memories._root_key(), MemoryIndex.session_id == str(sid))
        q = q.filter(MemoryIndex.owner.is_(None)) if not vo else q.filter(MemoryIndex.owner == vo)
        return q.all()
    finally:
        sess.close()


def chat_knowledge(owner: Optional[str], sid: str) -> Dict[str, Any]:
    """What chat ``sid`` left in knowledge, for the purge confirmation: ``{memories, skills: [names]}``
    (memories = atoms with its session id: facts, lifted / placed rules and preferences)."""
    from src.skills import history as skill_history
    atoms = _guard("chat atoms", _chat_atoms, owner, sid) or []
    skills = _guard("chat skills", skill_history.made_in, owner, sid) or []
    return {"memories": len(atoms), "skills": list(skills)}


def remove_chat_knowledge(owner: Optional[str], sid: str) -> Dict[str, int]:
    """Purge option "also remove knowledge that came from this chat": its atoms forgotten (folded lines and
    history too), skills first written in it binned. -> ``{memories, skills}``. Never raises."""
    from src.memory import dedupe as memory_dedupe
    from src.memory.store import MEMORY_STORE_LOCK
    from src.organise import fold
    from src.skills import history as skill_history
    rows = _guard("chat atoms", _chat_atoms, owner, sid) or []
    live = {r[0] for r in rows if not r[1]}
    if live:
        def _drop_live():
            from src.organise.harvest import _memory_manager
            manager, vector = _memory_manager()
            with MEMORY_STORE_LOCK:
                entries = manager.load_all_for_update()
                manager.save([e for e in entries if e.get("id") not in live])
            for mid in live:
                memory_dedupe._vector_put(vector, mid, None)
        _guard("chat atoms drop", _drop_live)
    gone = 0
    for mid, _removed in rows:
        if _guard("atom forget", fold.forget, owner, mid) is not None:
            gone += 1
    binned = 0
    sm = fold._skills()
    for name in _guard("chat skills", skill_history.made_in, owner, sid) or []:
        if _guard("skill bin", sm.archive_skill, name, owner):
            binned += 1
    return {"memories": gone, "skills": binned}


def end_project_lead(pid: str, reason: str) -> int:
    """The project's active lead run ends, silently (Trash / purge): workers stop, no report. Never raises."""
    def _end():
        from core.database import LeadRun
        from src.agent import lead
        db = _db()
        try:
            runs = [r[0] for r in db.query(LeadRun.id).filter(LeadRun.project_id == pid,
                                                                LeadRun.status == "active")]
        finally:
            db.close()
        for run_id in runs:
            lead.end_run(run_id, "stopped", reason, by="server", report=False)
        return len(runs)

    return _guard("project lead end", _end) or 0


def lead_project(sid: str) -> Optional[Dict[str, Any]]:
    """{id, name, chats} of the project whose lead chat ``sid`` is (any run, ended too), else None."""
    from core.database import LeadRun, Project, ProjectChat
    db = _db()
    try:
        hit = (db.query(Project.id, Project.name).join(LeadRun, LeadRun.project_id == Project.id)
               .filter(LeadRun.session_id == str(sid)).first())
        if hit is None:
            return None
        n = db.query(ProjectChat.session_id).filter(ProjectChat.project_id == hit[0]).count()
        return {"id": hit[0], "name": hit[1] or "Project", "chats": int(n)}
    finally:
        db.close()


def on_project_purge(owner: Optional[str], pid: str) -> None:
    """Project purge, before its chats go: its active lead run ends (silently), its open question cards close,
    its Activity events and notification entries go."""
    def _questions():
        from src.questions import store as questions
        ids = [c["id"] for c in questions.cards(project_id=pid, status=("open",), any_owner=True)]
        return questions.close(ids, C.PURGED_PROJECT_REASON)

    def _activity():
        from core import activity_log
        return activity_log.forget_project(pid)

    def _feed():
        from src.notify import feed
        return feed.forget_project(pid)

    def _issue_links():
        from src.integrations import forge_issues_sync
        return forge_issues_sync.forget_project(pid)

    end_project_lead(pid, C.PURGED_PROJECT_REASON)
    _guard("project question cards close", _questions)
    _guard("project issue links", _issue_links)
    _guard("project activity events", _activity)
    _guard("project notification entries", _feed)


# ── transitions ───────────────────────────────────────────────────────────

def archive_chat(owner: Optional[str], sid: str, *, by: str = "user", stop_turn: bool = True,
                 db=None) -> Dict[str, Any]:
    """Archive a live chat and park its work. ``db`` = caller's session (committed, not closed).
    -> {"status": "archived" | "not_found" | "trashed", "changed": bool}."""
    from core.database import Session as DbSession
    own = db is None
    db = db if db is not None else _db()
    try:
        row = _owner_q(db.query(DbSession).filter(DbSession.id == str(sid)), DbSession.owner, owner).first()
        if row is None:
            return {"status": "not_found", "changed": False}
        if row.trashed_at is not None:
            return {"status": "trashed", "changed": False}
        if row.archived:
            return {"status": "archived", "changed": False}
        now = _now()
        row.archived, row.archived_at, row.updated_at = True, now, now
        chat_owner = row.owner
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        if own:
            db.close()
    mem = _mem_session(sid)
    if mem is not None:
        mem.archived = True
    park(sid, chat_owner, why=C.CHAT_ARCHIVED_REASON, stop_turn=stop_turn)
    logger.info("Archived chat %s (by %s)", sid, by)
    return {"status": "archived", "changed": True}


def unarchive_chat(owner: Optional[str], sid: str, *, by: str = "user") -> Dict[str, Any]:
    """Archived (or trashed) chat back to live; held work resumes.
    -> {"status": "unarchived" | "not_found", "changed": bool}."""
    from core.database import Session as DbSession
    db = _db()
    try:
        row = _owner_q(db.query(DbSession).filter(DbSession.id == str(sid)), DbSession.owner, owner).first()
        if row is None:
            return {"status": "not_found", "changed": False}
        was = bool(row.archived) or row.trashed_at is not None
        since = row.archived_at or row.trashed_at
        row.archived, row.archived_at = False, None
        row.trashed_at, row.trashed_from_archive = None, None
        row.updated_at = _now()
        chat_owner = row.owner
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    mem = _mem_session(sid)
    if mem is not None:
        mem.archived = False
    else:
        sm = _session_manager()
        if sm is not None:
            try:
                sm._load_session_from_db(sid)
            except Exception:
                pass
    from src.workspace import files as workspace_files
    workspace_files.restore_chat_folder(owner or chat_owner, sid)
    if was:
        unpark(sid, chat_owner, since=since)
        logger.info("Restored chat %s (by %s)", sid, by)
    return {"status": "unarchived", "changed": was}


def restore_for_turn(owner: Optional[str], sid: str) -> bool:
    """A message in an archived (not trashed) chat restores it first. True = restored."""
    if chat_state(sid) != ARCHIVED:
        return False
    return bool(unarchive_chat(owner, sid, by="user")["changed"])
