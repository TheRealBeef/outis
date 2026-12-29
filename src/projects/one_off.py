"""One-off projects: short work (a review, a restructure, a single job) that keeps no wiki folder.

``projects.one_off``: 1 / 0, NULL = by kind (reviews and Restructure are one-off). Goals and Log live in the row's
``state["local"]`` = ``{goals, goals_level, log: [[entry, level], ...], page, page_hash}`` instead of wiki pages; a
one-off made before that keeps the wiki folder it has. Finished + ``PROJECT_ONE_OFF_ARCHIVE_DAYS`` without activity =
archived by the projects lifecycle; ``keep`` makes it a normal project.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

KINDS = C.REVIEW_PROJECT_KIND_SET | {C.PROJECT_KIND_WIKI_STRUCTURE}


def of_row(row) -> bool:
    flag = getattr(row, "one_off", None)
    return bool(flag) if flag is not None else (getattr(row, "kind", None) or "") in KINDS


def is_one_off(owner: Optional[str], pid: Optional[str]) -> bool:
    from core.database import Project
    from src.projects import store as projects
    if not pid:
        return False
    db = projects._db()
    try:
        row = db.get(Project, pid)
        return row is not None and (row.owner or "") == projects._owner(owner) and of_row(row)
    finally:
        db.close()


def is_local(owner: Optional[str], pid: Optional[str]) -> bool:
    """Goals and Log live on the row: one-off, and no wiki page."""
    from src.projects import spot
    return is_one_off(owner, pid) and not spot.page_path(owner, pid)


# ── goals and Log on the row ──────────────────────────────────────────────

def _load(pid: str) -> Dict[str, Any]:
    from core.database import Project
    from src.projects import store as projects
    db = projects._db()
    try:
        row = db.get(Project, pid)
        got = loads_or(row.state if row is not None else None, {}).get("local")
    finally:
        db.close()
    got = dict(got) if isinstance(got, dict) else {}
    got["log"] = [list(e) for e in got.get("log") or [] if isinstance(e, (list, tuple)) and len(e) == 2]
    return got


def _save(pid: str, local: Dict[str, Any]) -> None:
    from src.projects import store as projects
    projects._state_update(pid, {"local": local})


def _level(trust: Optional[str]) -> str:
    """Trust level of a write: ``trust``, else the active vault actor's."""
    from src.vault import history as vault_history, trust as vault_trust
    who = vault_history.current()
    return trust or who.get("trust") or {"user": vault_trust.USER, "agent": vault_trust.AGENT}.get(
        who.get("author"), vault_trust.APP)


def entries(owner: Optional[str], pid: str) -> List[str]:
    return [e for e, _lv in _load(pid)["log"]]


def worst_level(local: Dict[str, Any]) -> Optional[str]:
    """The first untrusted level among goals and entries, None when all are trusted."""
    from src.vault import trust as vault_trust
    levels = [lv for _e, lv in local["log"]] + ([local.get("goals_level")] if local.get("goals") else [])
    return next((lv or vault_trust.UNKNOWN for lv in levels if not vault_trust.is_trusted(lv)), None)


def add_lines(owner: Optional[str], pid: str, lines: List[str], *, trust: Optional[str] = None, skip_known: bool = False,
              place: Optional[Dict[str, Any]] = None) -> List[str]:
    from src.projects import spot, store as projects
    level = _level(trust)
    with projects._LOCK:
        local = _load(pid)
        if skip_known:
            known, fresh = {spot._norm(spot.dated(e)[1]) for e, _lv in local["log"]}, []
            for ln in lines:
                key = spot._norm(spot.dated(ln)[1])
                if key and key not in known:
                    known.add(key)
                    fresh.append(ln)
            lines = fresh
        if not lines:
            return []
        at = (place or {}).get("at")
        at = min(at, len(local["log"])) if isinstance(at, int) and at >= 0 else len(local["log"])
        local["log"][at:at] = [[ln, level] for ln in lines]
        _save(pid, local)
    projects.touch(pid)
    return lines


def replace_line(owner: Optional[str], pid: str, line: str, new: str, *,
                 place: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """As ``spot.replace_line``. A reworded entry keeps its level."""
    from src.projects import store as projects
    with projects._LOCK:
        local = _load(pid)
        log = local["log"]
        same = [n for n, (e, _lv) in enumerate(log) if e == line]
        if not same:
            return None
        n = same[-1]
        _old, level = log.pop(n)
        if new:
            at = (place or {}).get("at")
            log.insert(at if isinstance(at, int) and 0 <= at <= len(log) else n, [new, level])
        _save(pid, local)
    return {"at": n, "prev": log[n - 1][0] if n else "", "count": len(same)}


def set_goals(owner: Optional[str], pid: str, goals: str, *, base_hash: Optional[str] = None,
              trust: Optional[str] = None) -> None:
    from src.projects import store as projects
    with projects._LOCK:
        local = _load(pid)
        if base_hash and base_hash != _hash(local.get("goals")):
            raise projects.ProjectError("The goals changed meanwhile; reload the project.", 409)
        local.update(goals=str(goals or "").strip(), goals_level=_level(trust))
        _save(pid, local)


def _hash(text: Any) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def state(owner: Optional[str], pid: str) -> Dict[str, Any]:
    """``library.project_state`` of a project without a page."""
    from src.projects import spot
    local = _load(pid)
    log = spot.in_order([e for e, _lv in local["log"]])
    return {"path": "", "page": "", "spot": "", "category": "", "goals": local.get("goals") or "", "rules": "",
            "preferences": "", "related": "", "status": "", "summary": "", "hash": _hash(local.get("goals")),
            "updated": None, "log": "\n".join(log[-C.PROJECT_LOG_CONTEXT_LINES:]), "log_path": "", "local": True}


# ── end of life ───────────────────────────────────────────────────────────

def archive_on(db, row, activity: Optional[datetime]) -> Optional[datetime]:
    """When a finished one-off is archived; None = not finished. Finished = set to Done, its newest goal was
    met, or the user's own walk ended; a goal at work or stopped early is not."""
    from core.database import ChatGoal, ProjectChat
    if not of_row(row) or row.status != "active":
        return None
    goals = db.query(ChatGoal.status, ChatGoal.ended_at).join(
        ProjectChat, ProjectChat.session_id == ChatGoal.session_id).filter(ProjectChat.project_id == row.id)
    run = goals.order_by(ChatGoal.started_at.desc()).first()
    if goals.filter(ChatGoal.status == "active").first():
        return None
    times = [activity] if activity else []
    done = (row.stage or "") == "done"
    if run is not None and run[0] == "met":
        done = True
        times += [run[1]] if run[1] else []
    walk = loads_or(getattr(row, "review_walk", None), None)
    if run is None and isinstance(walk, dict) and walk.get("done"):
        done = True
    return max(times) + timedelta(days=C.PROJECT_ONE_OFF_ARCHIVE_DAYS) if done and times else None


def due(now: datetime) -> List[Tuple[str, str]]:
    """(owner, id) of the finished one-offs to archive now; one whose archive failed waits for the user."""
    from core.database import Project
    from src.projects import store as projects
    db = projects._db()
    try:
        out = []
        for row in db.query(Project).filter(Project.status == projects.ACTIVE).all():
            if not of_row(row) or loads_or(row.state, {}).get("archive_failed"):
                continue
            on = archive_on(db, row, projects.effective_activity(db, row))
            if on and now >= on:
                out.append((row.owner or "", row.id))
        return out
    finally:
        db.close()


def files_folder(row) -> str:
    """Wiki folder for the knowledge files of an archived one-off ('' = they are zipped); Organise sorts Inbox."""
    from src.vault import store as vs
    if not of_row(row) or (row.kind or "") in KINDS or not vs.enabled():
        return ""
    return f"{C.VAULT_INBOX_FOLDER}/{vs.safe_filename(row.name)}"


def _last_answer(session_id: str) -> str:
    """Newest answer of the chat; server notices (the goal's end card) skipped."""
    from core.database import ChatMessage, SessionLocal
    with SessionLocal() as db:
        rows = (db.query(ChatMessage.content, ChatMessage.meta_data)
                .filter(ChatMessage.session_id == session_id, ChatMessage.role == "assistant")
                .order_by(ChatMessage.timestamp.desc()).limit(8).all())
    return next((str(text) for text, meta in rows
                 if str(text or "").strip() and '"autonomy_notice"' not in str(meta or "")), "")


def save_result(owner: Optional[str], pid: str, name: str, kind: str) -> str:
    """Archived one-off: its goal, last answer and Log as one Inbox page (a review's results are on the pages it
    reviewed). A page the user edited since is left alone. -> its path."""
    from core.database import ChatGoal, ProjectChat
    from src.projects import spot, store as projects
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    if kind in KINDS or not vs.enabled() or not is_local(owner, pid):
        return ""
    local = _load(pid)
    db = projects._db()
    try:
        run = db.query(ChatGoal.session_id).join(ProjectChat, ProjectChat.session_id == ChatGoal.session_id).filter(
            ProjectChat.project_id == pid, ChatGoal.status == "met").order_by(ChatGoal.ended_at.desc()).first()
    finally:
        db.close()
    result = _last_answer(run[0]) if run else ""
    log = "\n".join(spot.in_order([e for e, _lv in local["log"]]))
    if not result and not log:
        return ""
    parts = [("Goal", local.get("goals") or ""), ("Result", result), ("Log", log)]
    body = "\n\n".join(f"## {head}\n\n{text.strip()}" for head, text in parts if text.strip()) + "\n"
    level = worst_level(local) or (projects._chat_level("agent", run[0]) if result else None) or vault_trust.AGENT
    root = vs.owner_root(owner or None, create=True)
    had = local.get("page") or ""
    with vault_history.actor("agent", reason="one-off project", trust=level):
        if had:
            path = vs.confine(root, had)
            data = path.read_bytes() if path.is_file() else None
            if data is not None and vs._hash(data) != local.get("page_hash"):
                return had
            if data is not None:
                vault_editor.save_page(owner or None, had, body=body, base_hash=vs._hash(data), view=False)
        if not had or data is None:
            had = vault_editor.create_page(owner or None, C.VAULT_INBOX_FOLDER, vs.safe_filename(name), body,
                                           {"source": "project"})["path"]
    with projects._LOCK:
        _save(pid, {**_load(pid), "page": had, "page_hash": vs._hash(vs.confine(root, had).read_bytes())})
    return had


def keep(owner: Optional[str], pid: str, category: Optional[str] = None) -> Dict[str, Any]:
    """Becomes a normal project: wiki folder made, goals and Log moved onto its pages (levels kept)."""
    from core.database import Project
    from src.projects import spot, store as projects
    from src.vault import history as vault_history, library, trust as vault_trust
    projects.active_row_for_write(owner, pid)

    def flag(on: bool) -> str:
        db = projects._db()
        try:
            row = db.get(Project, pid)
            row.one_off = on
            db.commit()
            return row.name
        finally:
            db.close()
    with projects._LOCK:
        if not is_one_off(owner, pid):
            raise projects.ProjectError("This is a normal project already.", 409)
        local = _load(pid)
        name = flag(False)
    try:
        if not spot.ensure_spot(owner, pid, name, category) and (local.get("goals") or local["log"]):
            raise projects.ProjectError("The wiki is off; a project keeps its goals and Log there.", 409)
        if local.get("goals"):
            level = local.get("goals_level") or vault_trust.UNKNOWN
            with vault_history.actor("system", reason="project kept", trust=level):
                library.set_project_state(owner, pid, name, goals=local["goals"], author="system", trust=level)
        by_level: Dict[str, List[str]] = {}
        for entry, level in local["log"]:
            by_level.setdefault(level if not vault_trust.is_trusted(level) else vault_trust.APP, []).append(entry)
        for level in sorted(by_level, key=lambda lv: lv != vault_trust.APP):
            spot.append_lines(owner, pid, by_level[level], trust=level, skip_known=True)
    except BaseException:
        flag(True)
        raise
    projects._state_update(pid, {}, drop=("local",))
    projects._events.publish(owner, pid, "project")
    return projects.get(owner, pid, detail=False)
