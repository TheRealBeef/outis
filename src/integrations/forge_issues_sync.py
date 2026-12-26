"""Forgejo issues <-> project task list, two-way.

Per project with ``code.issues_sync.enabled`` (src/projects/code.py): one task list. Open issue -> task (title,
body summary + link, labels -> tags, due / milestone due -> due date); closed / reopened, title: both ways, the
newer edit wins when both sides changed; a new task in the list -> new issue; a deleted task unlinks (the issue
stays; neither side is made again).

Link rows (``forge_issue_links``) keep the values as last synced (``base``): a side changed when it differs from
base, so values this sync wrote never echo back. Task writes go through src/tasks/write.py, so TickTick (own
stamps on the task row) follows them like any edit.

When: every FORGE_ISSUES_SYNC_SECONDS (``tasks.tick``), FORGE_ISSUES_SOON_SECONDS after a task edit in a synced
list (``tasks.changed``), and Sync now. Conflicts and failed syncs go to Activity; FORGE_ISSUES_ALERT_AFTER
failed syncs in a row -> one "failures" notice (Needs you).
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from core.database import naive_utc
from core.timefmt import iso_utc, parse_iso
from src.constants import (FORGE_ISSUES_ALERT_AFTER, FORGE_ISSUES_BODY_CHARS, FORGE_ISSUES_LISTS_CACHE_SECONDS,
                           FORGE_ISSUES_PREFS_KEY,
                           FORGE_ISSUES_SINCE_SLACK_SECONDS, FORGE_ISSUES_SOON_SECONDS, FORGE_ISSUES_SYNC_SECONDS)
from src.integrations.forge_issues import (ForgeIssuesClient, ForgeIssuesError, clean_repo, due_of, issue_url,
                                           label_names)

logger = logging.getLogger(__name__)

ACTIVITY_KIND = "issues"
_LOCKS: Dict[tuple, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()
_DIRTY: Dict[str, float] = {}
_LOCAL = threading.local()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso_z(dt: datetime) -> str:
    return iso_utc(dt, timespec="seconds")


def _parse(text: Any) -> Optional[datetime]:
    """ISO text -> naive UTC (DB columns); None when empty / unreadable."""
    return naive_utc(parse_iso(text))


def _hash(text: Any) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()[:16]


def _task_owner(owner: Any) -> str:
    from src.tasks.store import task_owner
    return task_owner(str(owner or ""))


def _lock(owner: str, pid: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault((owner, pid), threading.Lock())


def _code(owner: str, pid: str) -> dict:
    from src.projects import code as project_code
    return project_code.get_code(owner, pid) or {}


def _set_sync(owner: str, pid: str, **values: Any) -> dict:
    """Merge ``values`` (enabled / task_list_id / last_sync) into ``code.issues_sync``."""
    from src.projects import code as project_code
    return dict(project_code.set_issues_sync(owner, pid, **values).get("issues_sync") or {})


def _repo_of(code: dict) -> str:
    return clean_repo(((code.get("repo") or {}).get("full_name")) or "")


def body_summary(issue: dict) -> str:
    """Task content for an issue: clipped body, then the link."""
    body = str(issue.get("body") or "").strip()
    if len(body) > FORGE_ISSUES_BODY_CHARS:
        body = body[:FORGE_ISSUES_BODY_CHARS - 1].rstrip() + "…"
    url = issue_url(issue)
    return "\n\n".join(p for p in (body, url) if p)


def _remote_values(issue: dict) -> dict:
    return {"title": str(issue.get("title") or "").strip(), "open": str(issue.get("state") or "open") != "closed",
            "labels": label_names(issue), "due": due_of(issue)[:10], "body": _hash(body_summary(issue))}


def _local_values(task) -> dict:
    from src.tasks.fields import STATUS_OPEN
    return {"title": str(task.title or "").strip(), "open": int(task.status or 0) == STATUS_OPEN,
            "content": _hash(task.content)}


def _tags(task) -> List[str]:
    try:
        tags = json.loads(task.tags) if task.tags else []
    except ValueError:
        tags = []
    return [str(t) for t in tags] if isinstance(tags, list) else []


_SYNCED: Dict[str, Any] = {"at": 0.0, "ids": frozenset()}
_SYNCED_LOCK = threading.Lock()


def forget_synced_lists() -> None:
    with _SYNCED_LOCK:
        _SYNCED["at"] = 0.0


def synced_list_ids() -> frozenset:
    """Every project's issue list id (sync on or off: its tasks still came from issues). Empty on any error."""
    now = time.monotonic()
    try:
        from core import database
        bind = (getattr(database.SessionLocal, "kw", None) or {}).get("bind")
        key = (id(database.SessionLocal), str(getattr(bind, "url", "")))
    except Exception:
        return frozenset()
    with _SYNCED_LOCK:
        if _SYNCED["at"] and _SYNCED.get("key") == key and now - _SYNCED["at"] < FORGE_ISSUES_LISTS_CACHE_SECONDS:
            return _SYNCED["ids"]
    ids = set()
    try:
        from core.database import Project
        with database.SessionLocal() as db:
            for (raw,) in db.query(Project.code).filter(Project.code.like('%"task_list_id"%')):
                try:
                    lid = ((json.loads(raw or "{}") or {}).get("issues_sync") or {}).get("task_list_id")
                except (ValueError, AttributeError):
                    continue
                if lid:
                    ids.add(str(lid))
    except Exception:
        logger.debug("synced issue lists not read", exc_info=True)
        return frozenset()
    out = frozenset(ids)
    with _SYNCED_LOCK:
        _SYNCED.update(at=now, ids=out, key=key)
    return out


def is_synced_list(list_id: Any) -> bool:
    return bool(list_id) and str(list_id) in synced_list_ids()


_LIST_KEYS = ("list", "to_list", "list_id", "task_list")
_CHILD_KEYS = ("items", "subtasks", "tasks", "projects", "steps")
_ID_KEYS = ("id", "parent")


def agent_write_publishes(tool_name: str, payload: Any) -> bool:
    """Would this change_task / organise_tasks call reach a synced issue list (or a linked task)? Fails high
    when one exists and the call can't be read."""
    synced = synced_list_ids()
    if not synced:
        return False
    if not isinstance(payload, dict):
        return True
    action = str(payload.get("action") or "").strip().lower()
    if tool_name == "organise_tasks":
        if action in ("create_list", "save_template", "delete_template", "update_folder", "delete_folder", "save_filter",
                      "delete_filter"):
            return False
        if action == "bulk_update" and payload.get("dry_run") is True:
            return False
    lists, ids, titles = set(), set(), set()
    todo, calls = [payload], []
    while todo:
        calls.append(todo.pop())
        todo += [i for key in _CHILD_KEYS for i in (calls[-1].get(key) if isinstance(calls[-1].get(key), list) else [])
                 if isinstance(i, dict)]
    for one in calls:
        for key in _LIST_KEYS:
            if one.get(key) not in (None, ""):
                lists.add(str(one[key]).strip())
        for key in _ID_KEYS:
            if one.get(key) not in (None, ""):
                ids.add(str(one[key]).strip())
        if isinstance(one.get("ids"), list):
            ids.update(str(x).strip() for x in one["ids"] if x)
        if one.get("title") and not one.get("id") and action not in ("add", "create"):
            titles.add(str(one["title"]).strip())
    if payload.get("undo"):
        return True
    if tool_name == "organise_tasks" and action == "bulk_update" and not payload.get("ids") and not lists:
        return True
    try:
        from core.database import ForgeIssueLink, SessionLocal, TaskItem, TaskList
        with SessionLocal() as db:
            if lists:
                rows = db.query(TaskList.id, TaskList.name).filter(TaskList.id.in_(list(synced))).all()
                names = {str(n or "").strip().casefold() for _i, n in rows}
                if any(x in synced or x.casefold() in names for x in lists):
                    return True
            if ids or titles:
                q = db.query(TaskItem.id).filter(TaskItem.list_id.in_(list(synced)))
                cond = TaskItem.id.in_(list(ids)) if ids else None
                if titles:
                    tcond = TaskItem.title.in_(list(titles))
                    cond = tcond if cond is None else (cond | tcond)
                if q.filter(cond).first() is not None:
                    return True
                if ids and db.query(ForgeIssueLink.id).filter(ForgeIssueLink.task_id.in_(list(ids)),
                                                             ForgeIssueLink.unlinked_at.is_(None)).first():
                    return True
    except Exception:
        logger.debug("synced list check failed; treated as reaching one", exc_info=True)
        return True
    return False


def load_state(owner: str, pid: str) -> dict:
    from src.tasks.prefs import load_prefs
    all_state = load_prefs(owner).get(FORGE_ISSUES_PREFS_KEY)
    one = all_state.get(pid) if isinstance(all_state, dict) else None
    return dict(one) if isinstance(one, dict) else {}


def _save_state(owner: str, pid: str, **values: Any) -> dict:
    from src.tasks.prefs import update_prefs
    out: dict = {}

    def fn(prefs):
        box = prefs.get(FORGE_ISSUES_PREFS_KEY)
        if not isinstance(box, dict):
            box = prefs[FORGE_ISSUES_PREFS_KEY] = {}
        one = box.get(pid) if isinstance(box.get(pid), dict) else {}
        one.update(values)
        box[pid] = one
        out.update(one)
    update_prefs(owner, fn)
    return out


def _activity(owner: str, pid: str, state: str, title: str, detail: str = "", ref: str = "") -> None:
    from core import activity_log
    activity_log.record(owner, ACTIVITY_KIND, state, ref=ref or f"issues:{pid}", project_id=pid, title=title,
                        detail=detail, href=f"#open=project:{pid}")


def _failed(owner: str, pid: str, exc: ForgeIssuesError, repo: str) -> dict:
    state = load_state(owner, pid)
    failures = int(state.get("failures") or 0) + 1
    alerted = bool(state.get("alerted"))
    _activity(owner, pid, "skipped" if exc.offline else "failed", f"Issue sync {repo or 'project'}", exc.message)
    if failures >= FORGE_ISSUES_ALERT_AFTER and not alerted:
        alerted = True
        try:
            from src.notify.notifications import spawn
            spawn("failures", f"Issue sync failing: {repo or pid}",
                  f"{failures} syncs in a row failed. Last: {exc.message}", owner=owner or None,
                  ref=f"forge-issues:{pid}", open=f"#open=project:{pid}")
        except Exception:
            logger.debug("issue sync alert not sent", exc_info=True)
    _save_state(owner, pid, failures=failures, alerted=alerted, last_error=exc.message,
                last_attempt=_iso_z(_now()))
    return {"ok": False, "error": exc.message, "offline": exc.offline, "failures": failures}


def enable(owner: str, pid: str, *, name: str = "") -> dict:
    """Turn the sync on: makes the project's task list when it has none (or it was deleted)."""
    code = _code(owner, pid)
    _repo_of(code)
    list_id = _ensure_list(owner, pid, dict(code.get("issues_sync") or {}), name=name)
    return _set_sync(owner, pid, enabled=True, task_list_id=list_id)


def _ensure_list(owner: str, pid: str, sync: dict, *, name: str = "") -> str:
    """The project's issue list id; made (named after the project) when missing or deleted."""
    from core.database import Project, SessionLocal, TaskList
    from src.tasks import write as task_write
    towner = _task_owner(owner)
    with SessionLocal() as db:
        lst = db.get(TaskList, sync.get("task_list_id") or "") if sync.get("task_list_id") else None
        if lst is not None and lst.deleted_at is None and (lst.owner or "") == towner:
            return lst.id
        if not name:
            row = db.get(Project, pid)
            name = (row.name if row is not None else "") or "Project"
        lst = task_write.create_list(db, towner, name, local_only=True)
        db.commit()
        return lst.id


def disable(owner: str, pid: str) -> dict:
    """Turn the sync off; list, tasks and links stay (on again carries on)."""
    return _set_sync(owner, pid, enabled=False)


def forget_project(pid: str) -> int:
    """Project purge: its links go (issues and tasks stay)."""
    from core.database import ForgeIssueLink, SessionLocal
    with SessionLocal() as db:
        n = db.query(ForgeIssueLink).filter(ForgeIssueLink.project_id == str(pid)).delete()
        db.commit()
    return int(n or 0)


class _Run:
    def __init__(self, owner: str, pid: str, repo: str, client: ForgeIssuesClient):
        self.owner, self.pid, self.repo, self.client = owner, pid, repo, client
        self.towner = _task_owner(owner)
        self.counts = {"tasks_made": 0, "issues_made": 0, "tasks_changed": 0, "issues_changed": 0,
                       "unlinked": 0, "conflicts": 0}
        self.touched = False


def _newer_local(task, issue: Optional[dict]) -> bool:
    remote_at = _parse((issue or {}).get("updated_at"))
    local_at = task.updated_at
    if remote_at is None:
        return True
    if local_at is None:
        return False
    return local_at >= remote_at


def _apply_remote_extras(run: _Run, db, task, base: dict, remote: dict, issue: dict) -> dict:
    """One-way fields (issue -> task) when the issue changed them since the last sync."""
    from src.tasks import write as task_write
    changes: Dict[str, Any] = {}
    if remote["labels"] != base.get("labels"):
        own = [t for t in _tags(task) if t not in set(base.get("labels") or ())]
        changes["tags"] = sorted(set(own) | set(remote["labels"]))
    if remote["due"] != base.get("due"):
        due = _parse(remote["due"]) if remote["due"] else None
        changes["due_at"] = due
        if due is not None:
            changes["all_day"] = True
    if remote["body"] != base.get("body") and _hash(task.content) == base.get("content"):
        changes["content"] = body_summary(issue)
    if changes:
        task_write.update_item(db, run.towner, task.id, changes)
        run.touched = True
    return changes


def _reconcile(run: _Run, db, link, issue: Optional[dict]) -> None:
    from core.database import TaskItem
    from src.tasks import write as task_write
    task = db.get(TaskItem, link.task_id) if link.task_id else None
    if task is None or (task.owner or "") != run.towner or task.deleted_at is not None:
        link.unlinked_at = _now()
        run.counts["unlinked"] += 1
        return
    base = json.loads(link.base) if link.base else {}
    local = _local_values(task)
    remote = _remote_values(issue) if issue is not None else {k: base.get(k) for k in
                                                                ("title", "open", "labels", "due", "body")}
    patch: Dict[str, Any] = {}
    task_changes: Dict[str, Any] = {}
    for field in ("title", "open"):
        lc, rc = local[field] != base.get(field), remote[field] != base.get(field)
        if lc and rc and local[field] != remote[field]:
            local_wins = _newer_local(task, issue)
            run.counts["conflicts"] += 1
            kept = "Outis" if local_wins else "Forgejo"
            _activity(run.owner, run.pid, "conflict", f"#{link.number} {local['title'] or remote['title']}",
                      f"{field} changed on both sides: the newer edit ({kept}) kept",
                      ref=f"issue:{run.pid}:{link.number}:{field}")
            (patch if local_wins else task_changes)[field] = local[field] if local_wins else remote[field]
        elif lc:
            patch[field] = local[field]
        elif rc:
            task_changes[field] = remote[field]
    if "title" in task_changes:
        task_write.update_item(db, run.towner, task.id, {"title": task_changes["title"]})
    if "open" in task_changes:
        task_write.set_done(db, run.towner, task.id, not task_changes["open"])
    if task_changes:
        run.counts["tasks_changed"] += 1
        run.touched = True
    if issue is not None:
        _apply_remote_extras(run, db, task, base, remote, issue)
    if patch:
        body: Dict[str, Any] = {}
        if "title" in patch:
            body["title"] = patch["title"]
        if "open" in patch:
            body["state"] = "open" if patch["open"] else "closed"
        issue = run.client.edit_issue(run.repo, link.number, **body) or issue
        run.counts["issues_changed"] += 1
        remote = _remote_values(issue) if issue else {**remote, **patch}
    final = _local_values(task)
    link.base = json.dumps({"title": final["title"], "open": final["open"], "labels": remote["labels"],
                            "due": remote["due"], "body": remote["body"], "content": final["content"]})
    if issue:
        link.issue_updated = str(issue.get("updated_at") or link.issue_updated or "")


def _new_task(run: _Run, db, list_id: str, issue: dict) -> None:
    from core.database import ForgeIssueLink
    from src.tasks import write as task_write
    remote = _remote_values(issue)
    fields: Dict[str, Any] = {"content": body_summary(issue)}
    if remote["labels"]:
        fields["tags"] = remote["labels"]
    due = _parse(remote["due"]) if remote["due"] else None
    if due is not None:
        fields["due_at"], fields["all_day"] = due, True
    task = task_write.create_item(db, run.towner, list_id=list_id, title=remote["title"] or f"Issue #{issue['number']}",
                                  **fields)
    db.add(ForgeIssueLink(id=uuid.uuid4().hex, owner=run.towner, project_id=run.pid, task_id=task.id,
                          repo=run.repo, number=int(issue["number"]), issue_updated=str(issue.get("updated_at") or ""),
                          base=json.dumps({**{k: remote[k] for k in ("title", "open", "labels", "due", "body")},
                                           "title": task.title, "content": _hash(task.content)})))
    db.flush()
    run.counts["tasks_made"] += 1
    run.touched = True


def _new_issue(run: _Run, db, task) -> None:
    from core.database import ForgeIssueLink
    issue = run.client.create_issue(run.repo, str(task.title or "").strip() or "Task", str(task.content or ""))
    if not isinstance(issue, dict) or not issue.get("number"):
        raise ForgeIssuesError("issue create: no number in the answer")
    remote = _remote_values(issue)
    db.add(ForgeIssueLink(id=uuid.uuid4().hex, owner=run.towner, project_id=run.pid, task_id=task.id,
                          repo=run.repo, number=int(issue["number"]), issue_updated=str(issue.get("updated_at") or ""),
                          base=json.dumps({**{k: remote[k] for k in ("title", "open", "labels", "due", "body")},
                                           "content": _hash(task.content)})))
    db.flush()
    run.counts["issues_made"] += 1


def sync_project(owner: Any, pid: str, *, client: Optional[ForgeIssuesClient] = None,
                 client_factory: Optional[Callable[[str], ForgeIssuesClient]] = None) -> dict:
    """One sync of one project. Never raises; {"ok", ...counts} or {"ok": False, "error"} / {"skipped"}."""
    owner = str(owner or "")
    lock = _lock(owner, pid)
    if not lock.acquire(blocking=False):
        return {"ok": True, "skipped": "running"}
    from src.projects.code import CodeError
    try:
        return _sync_locked(owner, pid, client, client_factory)
    except ForgeIssuesError as exc:
        return {"ok": False, "error": exc.message}
    except CodeError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        logger.warning("issue sync %s failed", pid, exc_info=True)
        return {"ok": False, "error": f"sync failed ({type(exc).__name__})"}
    finally:
        lock.release()


def _sync_locked(owner: str, pid: str, client, client_factory) -> dict:
    from core.database import ForgeIssueLink, SessionLocal, TaskItem
    code = _code(owner, pid)
    sync = dict(code.get("issues_sync") or {})
    if not sync.get("enabled"):
        return {"ok": True, "skipped": "off"}
    try:
        repo = _repo_of(code)
    except ForgeIssuesError as exc:
        return _failed(owner, pid, exc, "")
    started = _now()
    _save_state(owner, pid, last_attempt=_iso_z(started))  # a crash still waits the interval
    own_client = client is None
    try:
        if client is None:
            from src.integrations import forge
            client = (client_factory or forge.client_for)(owner)
        since_at = _parse(sync.get("last_sync"))
        if since_at is not None and load_state(owner, pid).get("repo") == repo:
            since = _iso_z(since_at - timedelta(seconds=FORGE_ISSUES_SINCE_SLACK_SECONDS))
            issues = client.list_issues(repo, state="all", since=since)
        else:
            issues = client.list_issues(repo, state="open")
        towner = _task_owner(owner)
        run = _Run(owner, pid, repo, client)
        list_id = _ensure_list(owner, pid, sync)
        if list_id != sync.get("task_list_id"):
            _set_sync(owner, pid, task_list_id=list_id)
        with SessionLocal() as db:
            links = {l.number: l for l in db.query(ForgeIssueLink).filter(
                ForgeIssueLink.owner == towner, ForgeIssueLink.project_id == pid, ForgeIssueLink.repo == repo)}
            seen = set()
            try:
                for issue in issues:
                    number = int(issue.get("number") or 0)
                    if not number or number in seen:
                        continue
                    seen.add(number)
                    link = links.get(number)
                    if link is None:
                        if str(issue.get("state") or "open") == "open":
                            _new_task(run, db, list_id, issue)
                    elif link.unlinked_at is None:
                        _reconcile(run, db, link, issue)
                for number, link in links.items():
                    if number not in seen and link.unlinked_at is None:
                        _reconcile(run, db, link, None)
                db.flush()
                linked = {l.task_id for l in db.query(ForgeIssueLink.task_id).filter(
                    ForgeIssueLink.owner == towner, ForgeIssueLink.task_id.isnot(None))}
                from src.tasks.fields import STATUS_OPEN
                fresh = (db.query(TaskItem).filter(TaskItem.owner == towner, TaskItem.list_id == list_id,
                                                   TaskItem.deleted_at.is_(None), TaskItem.draft_at.is_(None),
                                                   TaskItem.parent_id.is_(None), TaskItem.status == STATUS_OPEN,
                                                   TaskItem.kind != "note")
                         .order_by(TaskItem.created_at).all())
                for task in fresh:
                    if task.id not in linked:
                        _new_issue(run, db, task)
            finally:
                db.commit()
    except ForgeIssuesError as exc:
        return _failed(owner, pid, exc, repo)
    finally:
        if own_client and client is not None:
            client.close()
    _set_sync(owner, pid, last_sync=_iso_z(started))
    _save_state(owner, pid, repo=repo, failures=0, alerted=False, last_error="", last_attempt=_iso_z(_now()),
                settled_at=time.time(), last_counts=run.counts)
    if run.touched:
        _quiet_changed(run.towner)
    return {"ok": True, **run.counts}


def _quiet_changed(towner: str) -> None:
    """Other syncs (TickTick) hear about our task writes; we don't."""
    from src.tasks import external
    _LOCAL.quiet = True
    try:
        external.changed(towner)
    finally:
        _LOCAL.quiet = False


def enabled_projects() -> List[tuple]:
    """(owner, pid, issues_sync) of active projects with the sync on."""
    from core.database import Project, SessionLocal
    out = []
    with SessionLocal() as db:
        rows = (db.query(Project.owner, Project.id, Project.code)
                .filter(Project.status == "active", Project.code.isnot(None)).all())
    for owner, pid, raw in rows:
        try:
            code = json.loads(raw) if raw else {}
        except ValueError:
            continue
        sync = code.get("issues_sync") if isinstance(code, dict) else None
        if isinstance(sync, dict) and sync.get("enabled"):
            out.append((owner or "", pid, sync))
    return out


def _local_edits_since(towner: str, list_id: str, pid: str, since: float) -> bool:
    from core.database import ForgeIssueLink, SessionLocal, TaskItem
    stamp = datetime.fromtimestamp(since, tz=timezone.utc).replace(tzinfo=None)
    with SessionLocal() as db:
        linked = [t for (t,) in db.query(ForgeIssueLink.task_id).filter(
            ForgeIssueLink.owner == towner, ForgeIssueLink.project_id == pid, ForgeIssueLink.unlinked_at.is_(None),
            ForgeIssueLink.task_id.isnot(None))]
        q = db.query(TaskItem.id).filter(TaskItem.owner == towner, TaskItem.updated_at > stamp,
                                         (TaskItem.list_id == list_id) | TaskItem.id.in_(linked))
        return q.first() is not None


def due_projects(now: Optional[float] = None) -> List[tuple]:
    """(owner, pid) to sync now: the interval passed, or a task edit in their list settled."""
    now = time.time() if now is None else now
    out = []
    for owner, pid, sync in enabled_projects():
        state = load_state(owner, pid)
        last = _parse(state.get("last_attempt"))
        last_epoch = last.replace(tzinfo=timezone.utc).timestamp() if last else 0.0
        if now - last_epoch >= FORGE_ISSUES_SYNC_SECONDS:
            out.append((owner, pid))
            continue
        towner = _task_owner(owner)
        dirty = _DIRTY.get(towner)
        if dirty is not None and now - dirty >= FORGE_ISSUES_SOON_SECONDS:
            since = float(state.get("settled_at") or last_epoch)
            if _local_edits_since(towner, str(sync.get("task_list_id") or ""), pid, since):
                out.append((owner, pid))
    return out


def on_tasks_changed(owner: Any) -> None:
    """``tasks.changed``: a local edit; synced lists follow after FORGE_ISSUES_SOON_SECONDS."""
    if getattr(_LOCAL, "quiet", False):
        return
    _DIRTY.setdefault(_task_owner(owner), time.time())


def tick() -> None:
    """``tasks.tick``: due projects sync, each in its own thread."""
    try:
        due = due_projects()
    except Exception:
        logger.debug("issue sync: due check failed", exc_info=True)
        return
    for owner, _pid in due:
        _DIRTY.pop(_task_owner(owner), None)
    for owner, pid in due:  # own thread: forge calls never hold up the reminder loop
        if _lock(owner, pid).locked():
            continue
        threading.Thread(target=sync_project, args=(owner, pid), name=f"issue-sync-{pid}", daemon=True).start()


def status(owner: Any, pid: str) -> dict:
    """Sync line for the project's Code section."""
    owner = str(owner or "")
    code = _code(owner, pid)
    sync = dict(code.get("issues_sync") or {})
    state = load_state(owner, pid)
    from core.database import ForgeIssueLink, SessionLocal
    with SessionLocal() as db:
        n = db.query(ForgeIssueLink).filter(ForgeIssueLink.owner == _task_owner(owner),
                                            ForgeIssueLink.project_id == pid,
                                            ForgeIssueLink.unlinked_at.is_(None)).count()
    return {"enabled": bool(sync.get("enabled")), "task_list_id": sync.get("task_list_id") or None,
            "last_sync": sync.get("last_sync") or None, "repo": ((code.get("repo") or {}).get("full_name")) or "",
            "linked": int(n), "failures": int(state.get("failures") or 0), "last_error": state.get("last_error") or "",
            "last_counts": state.get("last_counts") or {}, "running": _lock(owner, pid).locked()}
