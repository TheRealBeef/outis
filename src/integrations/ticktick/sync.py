"""Outis tasks <-> TickTick sync; pending rows never overwritten by pull."""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from src.constants import (
    TICKTICK_CLEAR_DATE_HEAL_TRIES, TICKTICK_COMPLETED_LOOKBACK_DAYS, TICKTICK_DELETE_RESENDS,
    TICKTICK_GET_CONCURRENCY, TICKTICK_NOT_SENT_PREFIX, TICKTICK_RESOLVE_GETS_PER_PULL,
)
from src.integrations.ticktick.client import INBOX, TickTickClient, TickTickError
from src.integrations.ticktick.mapping import apply_fields, has_clear_date, is_clear_date, list_from_remote, snapshot, task_from_remote

logger = logging.getLogger(__name__)

PREF_TOKEN = "ticktick_token"
PREF_PARKED = "ticktick_token_parked"
AMBIGUOUS_ERROR = "unconfirmed: "
PREF_STATE = "ticktick_sync_state"
_LOCKS: dict[str, asyncio.Lock] = {}
SEEN_LIST_KEY = "_seen_list"
DELETED_HERE_KEY = "_deleted_here"


def _base(row) -> dict:
    try:
        base = json.loads(row.base_snapshot) if row.base_snapshot else {}
    except ValueError:
        base = {}
    return base if isinstance(base, dict) else {}


def _set_base(row, **values) -> None:
    base = _base(row)
    base.update(values)
    row.base_snapshot = json.dumps(base, default=str)


def _deleted_conflict(kept: str, **extra) -> str:
    """Conflict entry: one side deleted the task, the other changed it; ``kept`` side won."""
    lost = "ticktick" if kept == "local" else "local"
    return json.dumps({"at": _now().isoformat(), "kept": kept, "deleted": lost, lost: {}, **extra})


def _keep_local_copy(row, **extra) -> None:
    """Deleted in TickTick after a local edit: keep the edit, send it back as a new task."""
    row.remote_id = row.remote_etag = row.base_snapshot = None
    row.sync_pending = "create"
    row.sync_error = None
    row.conflict = _deleted_conflict("local", **extra)


def _pushes(row, lst) -> bool:
    from src.tasks.fields import pushes
    return pushes(row, lst)


def _mirrored(row, lst) -> bool:
    from src.tasks.fields import mirrored
    return mirrored(row, lst)


def mirror_target(mirror_list: str | None, lists: dict):
    """Local list a mirrored task lives in at TickTick: its ``mirror_list`` while that list syncs, else the Inbox."""
    lst = lists.get(mirror_list) if mirror_list else None
    if lst is not None and not lst.local_only and lst.deleted_at is None and not lst.closed:
        return lst
    return next((l for l in lists.values() if l.is_inbox and l.deleted_at is None), None)


def home_list(row, lists: dict):
    """Local list whose TickTick project holds the task (the mirror target for a mirrored task)."""
    lst = lists.get(row.list_id)
    return mirror_target(getattr(row, "mirror_list", None), lists) if _mirrored(row, lst) else lst


def mirror_details(owner: str) -> str:
    """Block detail level: "ids" (default) or "names" (setting TICKTICK_MIRROR_DETAILS_PREF)."""
    from src.constants import TICKTICK_MIRROR_DETAILS, TICKTICK_MIRROR_DETAILS_PREF
    try:
        from src.settings.routes.prefs import _load_for_user
        from src.data.owner_data import prefs_user
        value = (_load_for_user(prefs_user(owner)) or {}).get(TICKTICK_MIRROR_DETAILS_PREF)
    except Exception:
        value = None
    return value if value in TICKTICK_MIRROR_DETAILS else TICKTICK_MIRROR_DETAILS[0]


def _meta(row) -> dict:
    from core.jsonutil import loads_or
    meta = loads_or(getattr(row, "outis_meta", None), {})
    return meta if isinstance(meta, dict) else {}


def _set_meta(row, meta: dict) -> None:
    row.outis_meta = json.dumps(meta, ensure_ascii=False) if meta else None


def expected_block(row, lst, details: str = "ids") -> str | None:
    """The ```outis block TickTick should hold for ``row`` (None = none): tasks that carry Outis refs
    (``outis_meta``) and mirrored tasks of Outis-only lists; ids only unless ``details`` is "names"."""
    from src.integrations.ticktick.mapping import BLOCK_NAME_KEYS, fence, render_block
    if not _pushes(row, lst):
        return None
    meta = _meta(row)
    if meta.get("_noblock"):
        return None
    if meta.get("_raw"):
        return fence(meta["_raw"])
    if not meta and not _mirrored(row, lst):
        return None
    out = {"id": row.id, "k": meta.get("k") or "user"}
    for key, value in meta.items():
        if key.startswith("_") or key in ("v", "id", "k", "h"):
            continue
        if details != "names" and key in BLOCK_NAME_KEYS:
            continue
        out[key] = value
    return render_block(out)


def _resend_blocks(owner: str) -> int:
    """Detail level changed: tasks carrying a block go out again with the new one."""
    from core.database import SessionLocal, TaskItem, TaskList
    n = 0
    with owner_lock(owner), SessionLocal() as db:
        lists = {l.id: l for l in db.query(TaskList).filter(TaskList.owner == owner).all()}
        for row in db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.remote_id.isnot(None),
                                             TaskItem.deleted_at.is_(None), TaskItem.sync_pending.is_(None)).all():
            if expected_block(row, lists.get(row.list_id)) is not None:
                row.sync_pending = "update"
                n += 1
        db.commit()
    if n:
        sync_soon(owner)
    return n


def _mirror_off(row) -> None:
    """Decision (c): a mirrored task deleted in TickTick stops mirroring; it stays here."""
    row.mirror = None
    row.remote_id = row.remote_etag = row.base_snapshot = None
    row.sync_pending = None
    row.sync_error = None


def _check_block(row, lst, raw: str | None, details: str) -> None:
    """Pulled block vs the one Outis owns: put back when edited, deleted (until OUTIS_BLOCK_RESTORE_MAX
    deletes, then left off), pasted or not wanted (a duplicated task in TickTick becomes a plain task)."""
    from src.constants import OUTIS_BLOCK_RESTORE_MAX
    from src.integrations.ticktick.mapping import block_state, raw_of
    want = expected_block(row, lst, details)
    if want is None:
        if raw is not None and _pushes(row, lst) and row.remote_id:
            row.sync_pending = "update"
        return
    want_raw = raw_of(want)
    if raw == want_raw:
        return
    state = block_state(raw, row.id)
    meta = _meta(row)
    if state == "newer":
        meta["_raw"] = raw
        _set_meta(row, meta)
        return
    if state == "missing":
        drops = int(meta.get("_drops") or 0) + 1
        meta["_drops"] = drops
        if drops >= OUTIS_BLOCK_RESTORE_MAX:
            meta["_noblock"] = True
            _set_meta(row, meta)
            return
        _set_meta(row, meta)
    row.sync_pending = "update"


def update_prefs(owner: str, fn) -> dict:
    """Load ``owner`` prefs, ``fn`` mutates, save."""
    from src.tasks.prefs import update_prefs as _update
    return _update(owner, fn)


def owner_lock(owner: str):
    from src.tasks.write import owner_lock as _lock
    return _lock(owner)


def clean_color(value):
    from src.tasks.fields import clean_color as _clean
    return _clean(value)


def _status(name: str) -> int:
    from src.tasks import fields
    return getattr(fields, name)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _new_id() -> str:
    return uuid.uuid4().hex


@dataclass
class RemoteState:
    """One pull's fetch. ``failed_lists`` not fetched: their tasks aren't gone."""
    projects: list[dict] = field(default_factory=list)
    folders: list[dict] = field(default_factory=list)
    tags: list[dict] = field(default_factory=list)
    open_tasks: dict[str, list[dict]] = field(default_factory=dict)
    columns: dict[str, list[dict]] = field(default_factory=dict)
    completed: list[dict] = field(default_factory=list)
    resolved: dict[str, dict | None] = field(default_factory=dict)
    failed_lists: set[str] = field(default_factory=set)
    projects_ok: bool = False
    folders_ok: bool = False
    completed_ok: bool = False
    inbox_id: str | None = None
    completed_since: datetime | None = None
    seen: set = field(default_factory=set)
    deferred: int = 0


# ── token / state (per-user prefs) ────────────────────────────────────────

def load_token(owner: str) -> str:
    from src.settings.routes.prefs import _load_for_user
    from src.data.owner_data import prefs_user
    raw = (_load_for_user(prefs_user(owner)) or {}).get(PREF_TOKEN) or ""
    if not raw:
        return ""
    try:
        from core.secret_storage import decrypt
        return decrypt(raw) or ""
    except Exception:
        logger.warning("TickTick token for %s could not be decrypted", owner)
        return ""


def save_token(owner: str, token: str) -> None:
    value = None
    if token:
        from core.secret_storage import encrypt
        value = encrypt(token)

    def _set(prefs):
        prefs.pop(PREF_PARKED, None)
        if value:
            prefs[PREF_TOKEN] = value
        else:
            prefs.pop(PREF_TOKEN, None)
    update_prefs(owner, _set)
    _follow_automation(owner)


def _parked_live(prefs: dict, now: float) -> dict | None:
    parked = prefs.get(PREF_PARKED)
    if isinstance(parked, dict) and parked.get("token") and float(parked.get("until") or 0) > now:
        return parked
    return None


def disconnect(owner: str) -> float | None:
    """Stop syncing; token parked until returned epoch (Undo). None if not connected."""
    import time
    from src.constants import TICKTICK_DISCONNECT_UNDO_MINUTES
    until = time.time() + TICKTICK_DISCONNECT_UNDO_MINUTES * 60
    out: dict = {}

    def _set(prefs):
        token = prefs.pop(PREF_TOKEN, None)
        if token:
            prefs[PREF_PARKED] = {"token": token, "until": until}
            out["until"] = until
    update_prefs(owner, _set)
    _follow_automation(owner)
    return out.get("until")


def undo_disconnect(owner: str) -> bool:
    """Restore parked token (False if expired / none)."""
    import time
    out = {"ok": False}

    def _set(prefs):
        parked = _parked_live(prefs, time.time())
        prefs.pop(PREF_PARKED, None)
        if parked and not prefs.get(PREF_TOKEN):
            prefs[PREF_TOKEN] = parked["token"]
            out["ok"] = True
    update_prefs(owner, _set)
    if out["ok"]:
        _follow_automation(owner)
    return out["ok"]


def parked_until(owner: str) -> float | None:
    import time
    from src.settings.routes.prefs import _load_for_user
    from src.data.owner_data import prefs_user
    parked = _parked_live(_load_for_user(prefs_user(owner)) or {}, time.time())
    return float(parked["until"]) if parked else None


def drop_expired_parked(now: float | None = None) -> int:
    """Drop expired parked tokens; returns count."""
    import time
    now = time.time() if now is None else now
    dropped = 0
    for owner in _pref_owners(lambda name, prefs: PREF_PARKED in prefs):
        def _set(prefs):
            nonlocal dropped
            if PREF_PARKED in prefs and _parked_live(prefs, now) is None:
                prefs.pop(PREF_PARKED, None)
                dropped += 1
        update_prefs(owner, _set)
    return dropped


def has_token(owner: str) -> bool:
    """Token saved for ``owner`` (not decrypted)."""
    from src.settings.routes.prefs import _load_for_user
    from src.data.owner_data import prefs_user
    return bool((_load_for_user(prefs_user(owner)) or {}).get(PREF_TOKEN))


API_DESCRIPTION = (
    "TickTick Open API v1, the user's own token. Tasks already sync into the task tools (find_tasks, change_task); use this only for what "
    "it lacks. GET /project, GET /project/{id}/data (inbox: /project/inbox/data), "
    "GET /project/{id}/task/{taskId}, POST /task, POST /task/{taskId}, "
    "POST /project/{id}/task/{taskId}/complete, POST /task/completed {startDate, endDate}, GET /tag."
)


def api_integration(owner: str) -> dict | None:
    """``owner``'s TickTick as an api_call integration row (token decrypted); None if not connected."""
    token = load_token(owner)
    if not token:
        return None
    from src.constants import TICKTICK_API_BASE, TICKTICK_API_INTEGRATION_ID
    return {"id": TICKTICK_API_INTEGRATION_ID, "name": "TickTick", "base_url": TICKTICK_API_BASE,
            "auth_type": "bearer", "auth_header": "", "auth_param": "", "api_key": token,
            "enabled": True, "description": API_DESCRIPTION, "builtin": "ticktick"}


def on_tasks_changed(owner: str) -> None:
    sync_soon(owner)


def owns_tasks(owner: str) -> bool:
    return bool(load_token(owner))


def on_tasks_tick() -> None:
    drop_expired_parked()


def _follow_automation(owner: str) -> None:
    """TickTick Sync automation follows connection and interval."""
    try:
        from src.automations.scheduler import apply_ticktick_schedule
        apply_ticktick_schedule(owner)
    except Exception:
        logger.warning("TickTick Sync automation not updated for %s", owner, exc_info=True)


def load_state(owner: str) -> dict:
    from src.settings.routes.prefs import _load_for_user
    from src.data.owner_data import prefs_user
    state = (_load_for_user(prefs_user(owner)) or {}).get(PREF_STATE)
    state = dict(state) if isinstance(state, dict) else {}
    state.update(_STAMPS.get(owner or "") or {})
    return state


_STAMP_KEYS = ("last_pull_at", "last_attempt_at", "last_completed_pull_at")
_STAMPS: dict[str, dict] = {}
_SAVED_AT: dict[str, float] = {}


def record_pull(owner: str, before: dict, **updates) -> None:
    """Save a pull's state; quiet pull only refreshes in-memory stamps."""
    import time
    from src.constants import TICKTICK_STATE_SAVE_SECONDS
    owner = owner or ""
    quiet = all(k in before and before[k] == v for k, v in updates.items() if k not in _STAMP_KEYS)
    quiet = quiet and all(k in before for k in updates)
    now = time.monotonic()
    if quiet and now - _SAVED_AT.get(owner, -TICKTICK_STATE_SAVE_SECONDS) < TICKTICK_STATE_SAVE_SECONDS:
        _STAMPS[owner] = {k: v for k, v in updates.items() if k in _STAMP_KEYS}
        return
    save_state(owner, **updates)
    _STAMPS.pop(owner, None)
    _SAVED_AT[owner] = now


def save_state(owner: str, **updates) -> dict:
    def _set(prefs):
        state = dict(prefs.get(PREF_STATE) or {})
        state.update(updates)
        prefs[PREF_STATE] = state
    return dict(update_prefs(owner, _set)[PREF_STATE])


# ── fetch ─────────────────────────────────────────────────────────────────

async def fetch_remote(client: TickTickClient, *, completed_since: datetime | None,
                       known_open: dict[str, tuple[str, bool]]) -> RemoteState:
    """``known_open``: remote task id -> (remote list id, is inbox)."""
    state = RemoteState()
    state.projects = await client.projects()
    state.projects_ok = True
    try:
        state.folders = [f for f in (await client.project_groups() or []) if isinstance(f, dict)]
        state.folders_ok = True
    except TickTickError as exc:
        logger.info("TickTick folders not fetched: %s", exc)
    try:
        state.tags = await client.tags()
    except TickTickError as exc:
        logger.info("TickTick tags not fetched: %s", exc)
    list_ids = [INBOX] + [p["id"] for p in state.projects if p.get("id") and not p.get("closed")]
    for list_id in list_ids:
        try:
            data = await client.project_data(list_id)
        except TickTickError as exc:
            logger.warning("TickTick list %s not fetched: %s", list_id, exc)
            state.failed_lists.add(list_id)
            continue
        tasks = [t for t in (data.get("tasks") or []) if isinstance(t, dict) and t.get("id")]
        if list_id == INBOX:
            state.inbox_id = (data.get("project") or {}).get("id") or next(
                (t.get("projectId") for t in tasks if t.get("projectId")), None)
        state.open_tasks[list_id] = tasks
        state.columns[list_id] = [c for c in (data.get("columns") or []) if isinstance(c, dict) and c.get("id")]
    now = _now()
    since = completed_since or now - timedelta(days=TICKTICK_COMPLETED_LOOKBACK_DAYS)
    state.completed_since = since
    try:
        from src.integrations.ticktick.mapping import format_date
        state.completed = [t for t in await client.completed_tasks(format_date(since), format_date(now))
                           if isinstance(t, dict) and t.get("id")]
        state.completed_ok = True
    except TickTickError as exc:
        logger.info("TickTick completed tasks not fetched: %s", exc)
    seen = {t["id"] for tasks in state.open_tasks.values() for t in tasks if "id" in t}
    seen |= {t["id"] for t in state.completed}
    todo = [(rid, where) for rid, (where, is_inbox) in sorted(known_open.items())
            if rid not in seen and where not in state.failed_lists and not (is_inbox and INBOX in state.failed_lists)]
    state.deferred = max(0, len(todo) - TICKTICK_RESOLVE_GETS_PER_PULL)
    gate = asyncio.Semaphore(TICKTICK_GET_CONCURRENCY)

    async def resolve(remote_id, list_remote_id):
        async with gate:
            try:
                remote = await client.get_task(list_remote_id, remote_id)
            except TickTickError as exc:
                if exc.status == 404 and not state.failed_lists:
                    state.resolved[remote_id] = None
                else:
                    logger.info("TickTick task %s not resolved: %s", remote_id, exc)
                return
        verdict = _gone_remote(state, remote)
        if verdict is not None:
            state.resolved[remote_id] = remote if verdict == "live" else None
    await asyncio.gather(*(resolve(rid, where) for rid, where in todo[:TICKTICK_RESOLVE_GETS_PER_PULL]))
    state.seen = seen
    return state


def _list_key(state: RemoteState, project_id: str | None) -> str | None:
    """``open_tasks`` key of a task's ``projectId`` (inbox under its alias)."""
    if project_id in (None, "", INBOX) or (state.inbox_id and project_id == state.inbox_id):
        return INBOX
    return project_id


def _gone_remote(state: RemoteState, remote) -> str | None:
    """GET answer for a task missing from every fetched list: "gone" / "inferred" (trashed) / "live" / None (unsure).
    TickTick still answers GET for a trashed task, so: open + its list read in full + not in it = trashed.
    """
    from src.tasks.fields import STATUS_OPEN
    if not isinstance(remote, dict) or not remote.get("id"):
        return None if state.failed_lists else "gone"
    if remote.get("deleted"):
        return "gone"
    try:
        status = int(remote.get("status") or 0)
    except (TypeError, ValueError):
        return "live"
    if status == STATUS_OPEN and _list_key(state, remote.get("projectId")) in state.open_tasks:
        return "inferred"
    return "live"


# ── apply ─────────────────────────────────────────────────────────────────

def known_open_tasks(db, owner: str) -> dict[str, tuple[str, bool]]:
    from sqlalchemy import or_
    from core.database import TaskItem, TaskList
    lists = {l.id: l for l in db.query(TaskList).filter(TaskList.owner == owner).all()}
    by_remote = {l.remote_id: l for l in lists.values() if l.remote_id}
    out = {}
    pending = []
    for item_id, remote_id, list_id, op, mirror, mirror_list in db.query(
            TaskItem.id, TaskItem.remote_id, TaskItem.list_id, TaskItem.sync_pending, TaskItem.mirror,
            TaskItem.mirror_list).filter(
            TaskItem.owner == owner, or_(TaskItem.status == 0, TaskItem.sync_pending == "update"),
            TaskItem.remote_id.isnot(None), TaskItem.deleted_at.is_(None)):
        if op:
            pending.append(item_id)
            continue
        lst = lists.get(list_id)
        if mirror and lst is not None and lst.local_only:
            lst = mirror_target(mirror_list, lists)
        if lst is not None and lst.remote_id and not lst.closed and lst.deleted_at is None:
            out[remote_id] = (lst.remote_id, bool(lst.is_inbox))
    for row in (db.query(TaskItem).filter(TaskItem.id.in_(pending)).all() if pending else ()):
        base = _base(row)
        where = base.get(SEEN_LIST_KEY) or base.get("list_remote_id")
        lst = by_remote.get(where) if where else home_list(row, lists)
        if where in (None, "", INBOX) and lst is None:
            lst = next((l for l in lists.values() if l.is_inbox and l.deleted_at is None), None)
        if lst is not None and lst.remote_id and not lst.closed and lst.deleted_at is None:
            out[row.remote_id] = (lst.remote_id, bool(lst.is_inbox))
    return out


def apply_pull(db, owner: str, state: RemoteState, edited: set | frozenset = frozenset()) -> dict:
    """Write one pull to local tables; returns counts.
    ``edited``: task ids whose local edit this cycle's push sent (TickTick answers a trashed task too).
    """
    from core.database import TaskFolder, TaskItem, TaskList, TaskTag
    counts = {"lists": 0, "tasks_new": 0, "tasks_updated": 0, "tasks_completed": 0,
              "tasks_removed": 0, "skipped_pending": 0}
    now = _now()

    folders = {f.remote_id: f for f in db.query(TaskFolder).filter(TaskFolder.owner == owner).all() if f.remote_id}
    for remote in state.folders:
        row = folders.get(remote.get("id"))
        if row is None:
            row = TaskFolder(id=_new_id(), owner=owner, remote_id=remote.get("id"))
            db.add(row)
            folders[row.remote_id] = row
        if not row.sync_pending:
            row.name = remote.get("name") or ""
            row.sort_order = int(remote.get("sortOrder") or 0)
            row.deleted_at = None
    if state.projects_ok and state.folders_ok:
        remote_folder_ids = {f.get("id") for f in state.folders}
        for rid, row in folders.items():
            if rid not in remote_folder_ids and not row.sync_pending and row.deleted_at is None:
                row.deleted_at = now

    tags = {t.name: t for t in db.query(TaskTag).filter(TaskTag.owner == owner).all()}
    for remote in state.tags:
        name = remote.get("name")
        if not name:
            continue
        row = tags.get(name)
        if row is None:
            row = TaskTag(id=_new_id(), owner=owner, name=name)
            db.add(row)
            tags[name] = row
        if not row.sync_pending:
            row.label = remote.get("label") or name
            row.color = clean_color(remote.get("color"))
            row.parent = remote.get("parent") or None
            row.sort_order = int(remote.get("sortOrder") or 0)

    all_lists = db.query(TaskList).filter(TaskList.owner == owner).all()
    lists = {l.remote_id: l for l in all_lists if l.remote_id}
    inbox = next((l for l in all_lists if l.is_inbox and l.deleted_at is None), None)
    if INBOX in state.open_tasks or state.inbox_id:
        inbox_remote = state.inbox_id or (inbox.remote_id if inbox else None) or INBOX
        if inbox is None:
            inbox = TaskList(id=_new_id(), owner=owner, name="Inbox", kind="task", is_inbox=True,
                             remote_id=inbox_remote, sort_order=-1)
            db.add(inbox)
        inbox.remote_id = inbox_remote
        lists[inbox_remote] = inbox
    seen_lists = set()
    for project in state.projects:
        pid = project.get("id")
        if not pid:
            continue
        seen_lists.add(pid)
        row = lists.get(pid)
        if row is None:
            row = TaskList(id=_new_id(), owner=owner, remote_id=pid)
            db.add(row)
            lists[pid] = row
            counts["lists"] += 1
        if row.sync_pending:
            continue
        fields = list_from_remote(project)
        folder = folders.get(fields.pop("folder_remote_id") or "")
        row.folder_id = folder.id if folder else None
        for key, value in fields.items():
            setattr(row, key, value)
        row.deleted_at = None
    if state.projects_ok:
        for pid, row in lists.items():
            if not row.is_inbox and pid not in seen_lists and not row.sync_pending and row.deleted_at is None:
                row.deleted_at = now
                for item in db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.list_id == row.id,
                                                      TaskItem.deleted_at.is_(None)).all():
                    if not item.sync_pending or inbox is None or item.sync_pending in ("delete", "purge"):
                        item.deleted_at = now
                        item.sync_pending = None
                        counts["tasks_removed"] += 1
                        continue
                    item.list_id = inbox.id
                    item.column_id = None
                    if item.remote_id:
                        _keep_local_copy(item, list_deleted=True)
                    else:
                        item.conflict = _deleted_conflict("local", list_deleted=True)
                    counts["kept_local"] = counts.get("kept_local", 0) + 1
    db.flush()

    def list_for(remote_list_id: str | None) -> TaskList | None:
        if remote_list_id in (None, "", INBOX) or (inbox is not None and remote_list_id == inbox.remote_id):
            return inbox
        return lists.get(remote_list_id)

    all_items = db.query(TaskItem).filter(TaskItem.owner == owner).all()
    items = {i.remote_id: i for i in all_items if i.remote_id}
    lists_by_id = {l.id: l for l in all_lists}
    if inbox is not None:
        lists_by_id[inbox.id] = inbox
    details = mirror_details(owner)
    unconfirmed = {(i.list_id, i.title or ""): i for i in all_items
                   if not i.remote_id and i.sync_pending == "create"
                   and (i.sync_error or "").startswith(AMBIGUOUS_ERROR)}
    pending_parents: list[tuple[TaskItem, str | None, str | None]] = []
    for row in all_items:
        if is_clear_date(row.start_at) or is_clear_date(row.due_at):
            row.start_at = None if is_clear_date(row.start_at) else row.start_at
            row.due_at = None if is_clear_date(row.due_at) else row.due_at
            if not row.sync_pending:
                row.remote_etag = None
    heals = {k: int(v) for k, v in (load_state(owner).get("clear_date_heals") or {}).items()
             if isinstance(v, (int, float))}
    heals_before = dict(heals)

    def upsert(remote: dict, *, completed: bool = False) -> None:
        rid = remote["id"]
        row = items.get(rid)
        if row is not None and row.sync_pending:
            where = remote.get("projectId")
            if where and row.base_snapshot and _base(row).get("list_remote_id") != where \
                    and _base(row).get(SEEN_LIST_KEY) != where:
                _set_base(row, **{SEEN_LIST_KEY: where})
            counts["skipped_pending"] += 1
            return
        restored_after_delete = False
        if row is not None and row.deleted_at is not None:
            same = bool(row.remote_etag) and row.remote_etag == remote.get("etag")
            if completed and same:
                return
            sent = int(_base(row).get(DELETED_HERE_KEY) or 0)
            if sent and same and sent < TICKTICK_DELETE_RESENDS:
                _set_base(row, **{SEEN_LIST_KEY: remote.get("projectId")})
                row.sync_pending = "delete"
                counts["deletes_resent"] = counts.get("deletes_resent", 0) + 1
                return
            restored_after_delete = "kept" if sent and same else ("changed" if sent else False)
        heal = has_clear_date(remote)
        if not heal:
            heals.pop(rid, None)
        elif heals.get(rid, 0) >= TICKTICK_CLEAR_DATE_HEAL_TRIES:
            heal = False
        if (row is not None and row.remote_etag and row.remote_etag == remote.get("etag")
                and not (completed and int(row.status or 0) == 0) and row.deleted_at is None and not heal):
            return
        fields = task_from_remote(remote)
        target_list = list_for(fields.get("list_remote_id"))
        if target_list is None or target_list.deleted_at is not None:
            return
        if row is None and (target_list.id, fields.get("title") or "") in unconfirmed:
            row = unconfirmed.pop((target_list.id, fields.get("title") or ""))
            row.remote_id = rid
            row.remote_etag = remote.get("etag")
            row.base_snapshot = json.dumps(snapshot(fields))
            row.sync_pending = "update"
            row.sync_error = None
            items[rid] = row
            return
        if row is None:
            row = TaskItem(id=_new_id(), owner=owner, remote_id=rid, list_id=target_list.id,
                           parent_id=None, column_id=None)
            db.add(row)
            items[rid] = row
            counts["tasks_new"] += 1
        else:
            counts["tasks_updated"] += 1
        if completed and fields["status"] == 0:
            fields["status"] = _status("STATUS_DONE")
        block_raw = fields.pop("_block", None)
        if getattr(row, "undo_at", None) and (row.due_at, row.start_at) != (fields.get("due_at"), fields.get("start_at")):
            # Rescheduled remotely: undo would restore stale dates.
            from src.tasks.write import clear_undo
            clear_undo(row)
        apply_fields(row, fields)
        if _mirrored(row, lists_by_id.get(row.list_id)):
            row.mirror_list = target_list.id
        else:
            row.list_id = target_list.id
        row.remote_etag = remote.get("etag") or row.remote_etag
        row.deleted_at = None
        row.sync_error = None
        row.base_snapshot = json.dumps(snapshot(fields))
        _check_block(row, lists_by_id.get(row.list_id), block_raw, details)
        if heal:
            row.sync_pending = "update"
            heals[rid] = heals.get(rid, 0) + 1
        if restored_after_delete == "kept":
            row.sync_error = (f"TickTick kept this task after {TICKTICK_DELETE_RESENDS} deletes from here, "
                              "so it is back. Delete it again here or in TickTick.")
        elif restored_after_delete == "changed":
            # Changed in TickTick after the delete here: TickTick's version wins, flagged.
            row.conflict = _deleted_conflict("ticktick")
        pending_parents.append((row, fields.get("parent_remote_id"), fields.get("column_remote_id")))

    for tasks in state.open_tasks.values():
        for remote in tasks:
            upsert(remote)
    for remote in state.completed:
        before = items.get(remote["id"])
        was_open = before is not None and int(before.status or 0) == 0
        upsert(remote, completed=True)
        if was_open and int(items[remote["id"]].status or 0) != 0:
            counts["tasks_completed"] += 1
    for rid, remote in state.resolved.items():
        row = items.get(rid)
        if row is None:
            continue
        if remote is not None:
            upsert(remote)
        elif row.deleted_at is None and row.sync_pending != "delete" and _mirrored(row, lists_by_id.get(row.list_id)):
            _mirror_off(row)
            counts["mirror_off"] = counts.get("mirror_off", 0) + 1
        elif not row.sync_pending and row.id not in edited:
            row.deleted_at = now
            counts["tasks_removed"] += 1
        elif (row.sync_pending == "update" or row.id in edited) and row.deleted_at is None:
            _keep_local_copy(row)
            counts["kept_local"] = counts.get("kept_local", 0) + 1
    db.flush()

    from core.database import TaskColumn
    columns = {c.remote_id: c for c in db.query(TaskColumn).filter(TaskColumn.owner == owner).all() if c.remote_id}
    local_column_order = set(load_state(owner).get("local_column_order") or [])
    for list_key, remote_columns in state.columns.items():
        lst = list_for(list_key)
        if lst is None:
            continue
        seen_columns = set()
        for remote in remote_columns:
            row = columns.get(remote["id"])
            if row is None:
                row = TaskColumn(id=_new_id(), owner=owner, list_id=lst.id, remote_id=remote["id"])
                db.add(row)
                columns[remote["id"]] = row
            seen_columns.add(remote["id"])
            if not row.sync_pending:
                row.list_id = lst.id
                row.name = remote.get("name") or ""
                # Local order wins if sortOrder ignored.
                if row.id not in local_column_order:
                    row.sort_order = int(remote.get("sortOrder") or 0)
        for rid, row in list(columns.items()):
            if row.list_id == lst.id and rid not in seen_columns and row.sync_pending in (None, "delete"):
                db.delete(row)
                columns.pop(rid)
    db.flush()

    for row, parent_rid, column_rid in pending_parents:
        parent = items.get(parent_rid) if parent_rid else None
        if parent is not None:
            row.parent_id = parent.id
        elif row.parent_id:
            local_parent = db.get(TaskItem, row.parent_id)
            if local_parent is None or _pushes(local_parent, lists_by_id.get(local_parent.list_id)):
                row.parent_id = None
        if not _mirrored(row, lists_by_id.get(row.list_id)):
            column = columns.get(column_rid) if column_rid else None
            row.column_id = column.id if column else None
    heals = {rid: n for rid, n in heals.items() if rid in items}
    if heals != heals_before:
        save_state(owner, clear_date_heals=heals)
    return counts


# ── entry points ──────────────────────────────────────────────────────────

class _SyncJob:
    """A sync as a Running record (kind ticktick_sync); no-op when untracked."""

    def __init__(self, owner: str, track: bool):
        self.owner, self.track, self.key = owner, track, None

    def start(self) -> None:
        if not self.track:
            return
        try:
            from src import constants as C
            from src.app import status as status_records
            self.key = status_records.job_start("ticktick_sync", status_id(self.owner), self.owner,
                                                title="TickTick", base=C.TICKTICK_SYNC_STATUS_LABEL, href="#open=tasks")
        except Exception:
            logger.debug("TickTick sync record not started", exc_info=True)

    def step(self, text: str) -> None:
        if self.key:
            try:
                from src.app import status as status_records
                status_records.job_step(self.key, text, count=False)
            except Exception:
                logger.debug("TickTick sync record not stepped", exc_info=True)

    def end(self, result: dict | None) -> None:
        if self.key:
            r = result if isinstance(result, dict) else {}
            state = "done" if r.get("ok") else ("stopped" if r.get("paused") else "failed")
            detail = "" if r.get("ok") else str(r.get("error") or "Sync failed")
            try:
                from src.app import status as status_records
                status_records.job_end(self.key, state, detail)
            except Exception:
                logger.debug("TickTick sync record not ended", exc_info=True)
            self.key = None
        _ping_synced(self.owner)


def status_id(owner: str) -> str:
    """Id of the owner's ticktick_sync record (one per owner)."""
    return owner or "default"


def _ping_synced(owner: str) -> None:
    """`tasks` ping (what ticktick_sync) after a sync: open Tasks windows re-read the sync status."""
    try:
        from src import constants as C
        from src.app import live_events
        live_events.publish(owner or "", "tasks", [], C.TICKTICK_SYNC_PING_WHAT)
    except Exception:
        logger.debug("TickTick sync ping not sent", exc_info=True)


async def pull(owner: str, *, client: TickTickClient | None = None, track: bool = True) -> dict:
    """One sync for ``owner``: push, then pull. Serialized per owner. ``track``: Running record (manual, interval,
    connect); edit follow-ups (sync_soon) stay quiet. Every sync ends with a `tasks` ping."""
    owner = owner or ""
    job = _SyncJob(owner, track)
    result = None
    try:
        result = await _pull(owner, client, job)
        return result
    finally:
        job.end(result)


async def _pull(owner: str, client: TickTickClient | None, job: _SyncJob) -> dict:
    lock = _LOCKS.setdefault(owner, asyncio.Lock())
    async with lock:
        from src.data import maintenance as data_maintenance
        if data_maintenance.active():
            _HELD.add(owner)
            return {"ok": False, "paused": True,
                    "error": "Paused while a data reset or import runs; it syncs right after."}
        _DIRTY.discard(owner)
        own_client = client is None
        if own_client:
            token = await asyncio.to_thread(load_token, owner)
            if not token:
                return {"ok": False, "error": "No TickTick token set"}
            client = TickTickClient(token)
        job.start()
        try:
            from core.database import SessionLocal
            state_before = await asyncio.to_thread(load_state, owner)
            since_raw = state_before.get("last_completed_pull_at")
            since = datetime.fromisoformat(since_raw) - timedelta(hours=1) if since_raw else None

            def _known():
                with SessionLocal() as db:
                    return known_open_tasks(db, owner)
            job.step("sending changes")
            try:
                push_counts = await push(owner, client)
            except Exception as exc:
                logger.warning("TickTick push for %s failed", owner, exc_info=True)
                push_counts = {"pushed": 0, "push_errors": 1, "conflicts": 0,
                               "push_error_text": (str(exc) or type(exc).__name__)[:200]}
            push_error = push_counts.pop("push_error_text", None)
            edited = push_counts.pop("edited_ids", None) or set()
            push_failed = int(push_counts.get("push_errors") or 0)
            push_line = (f"{push_failed} change{'s' if push_failed != 1 else ''} not sent to TickTick"
                         + (f": {push_error}" if push_error else "")) if push_failed else None
            known = await asyncio.to_thread(_known)
            job.step("reading TickTick")
            try:
                remote = await fetch_remote(client, completed_since=since, known_open=known)
            except TickTickError as exc:
                err = str(exc)
                await asyncio.to_thread(lambda: save_state(owner, last_error=err, last_attempt_at=_now().isoformat()))
                return {"ok": False, "error": err, "offline": exc.offline}

            def _apply():
                with owner_lock(owner):
                    with SessionLocal() as db:
                        try:
                            counts = apply_pull(db, owner, remote, edited)
                            db.commit()
                            return counts
                        except Exception:
                            db.rollback()
                            raise
            job.step("applying changes")
            counts = await asyncio.to_thread(_apply)
            counts.update(push_counts)
            if counts.get("kept_local") or counts.get("deletes_resent"):
                try:
                    again = await push(owner, client)
                except Exception:
                    logger.warning("TickTick follow-up push for %s failed", owner, exc_info=True)
                    again = {}
                again.pop("edited_ids", None)
                again.pop("push_error_text", None)
                for key, value in again.items():
                    if isinstance(value, int):
                        counts[key] = int(counts.get(key) or 0) + value
            from src.integrations.ticktick import sweep as completed_sweep
            extra = {}
            if remote.completed_ok:
                job.step("checking completed tasks")
                try:
                    swept = await completed_sweep.sweep(owner, client, state_before, seen=remote.seen, now=_now())
                except TickTickError as exc:
                    logger.info("TickTick completed sweep for %s failed: %s", owner, exc)
                    swept = {}
                extra.update(swept.get("state") or {})
                for key, value in (swept.get("counts") or {}).items():
                    counts[key] = int(counts.get(key) or 0) + value if key == "mirror_off" else value
            now = _now().isoformat()
            stamps = {"last_completed_pull_at": now} if remote.completed_ok else {}
            await asyncio.to_thread(lambda: record_pull(
                owner, state_before, last_pull_at=now, last_attempt_at=now, last_error=push_line,
                counts=counts, failed_lists=sorted(remote.failed_lists), **extra, **stamps))
            trashed = int(counts.get("tasks_removed") or 0) + int(counts.get("completed_removed") or 0)
            if trashed:
                _notify_trashed(owner, trashed)
            unmirrored = int(counts.get("mirror_off") or 0)
            if unmirrored:
                _notify_mirror_off(owner, unmirrored)
            return {"ok": True, **counts}
        finally:
            if own_client:
                await client.aclose()


def _notify_trashed(owner: str, n: int) -> None:
    """One notice per sync that moved tasks deleted in TickTick to the Trash (no action needed)."""
    from core import hooks
    hooks.run("notify.spawn", "ticktick_deletes", f"Moved {n} task{'s' if n != 1 else ''} to Trash: deleted in TickTick",
              "Restore them from the Trash if that was a mistake.", owner=owner or None,
              ref="ticktick-deletes", open="#open=trash")


def _notify_mirror_off(owner: str, n: int) -> None:
    """One notice per sync for mirrored tasks deleted in TickTick (decision c: kept here)."""
    from core import hooks
    hooks.run("notify.spawn", "ticktick_deletes",
              f"Stopped mirroring {n} task{'s' if n != 1 else ''}: deleted in TickTick",
              "They stay in Outis. Turn Mirror to TickTick on again to send them back.", owner=owner or None,
              ref="ticktick-mirror-off", open="#open=tasks")


# ── background loop ───────────────────────────────────────────────────────

PREF_INTERVAL = "ticktick_sync_minutes"


def _pref_owners(predicate, *, include_unsaved: bool = False) -> list[str]:
    from src.tasks.prefs import pref_owners
    return pref_owners(predicate, include_unsaved=include_unsaved)


def sync_owners() -> list[str]:
    """Users with TickTick token."""
    return _pref_owners(lambda name, prefs: bool(prefs.get(PREF_TOKEN)))


def sync_interval_minutes(owner: str) -> int:
    from src.settings.routes.prefs import _load_for_user
    from src.constants import DEFAULT_TICKTICK_SYNC_MINUTES
    from src.data.owner_data import prefs_user
    raw = (_load_for_user(prefs_user(owner)) or {}).get(PREF_INTERVAL, DEFAULT_TICKTICK_SYNC_MINUTES)
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return DEFAULT_TICKTICK_SYNC_MINUTES


async def shutdown_sync_tasks(timeout: float = 10.0) -> None:
    """Cancel queued follow-up syncs, wait briefly."""
    tasks = [t for t in list(_SOON.values()) if t is not None and not t.done()]
    for t in tasks:
        t.cancel()
    if tasks:
        await asyncio.wait(tasks, timeout=timeout)


def save_sync_settings(owner: str, *, interval_minutes: int | None = None, mirror_details: str | None = None) -> None:
    from src.constants import TICKTICK_MIRROR_DETAILS_PREF

    def _set(prefs):
        if interval_minutes is not None:
            prefs[PREF_INTERVAL] = int(interval_minutes)
        if mirror_details is not None:
            prefs[TICKTICK_MIRROR_DETAILS_PREF] = mirror_details
    update_prefs(owner, _set)
    if mirror_details is not None:
        _resend_blocks(owner)
    if interval_minutes is not None:
        _follow_automation(owner)


# ── push ──────────────────────────────────────────────────────────────────

def merge_fields(base: dict, local: dict, remote: dict, *, local_newer: bool = False) -> tuple[dict, dict]:
    """3-way merge of snapshots -> (merged, conflicts = losing values)."""
    from src.integrations.ticktick.mapping import TASK_FIELDS
    merged, conflicts = {}, {}
    for key in TASK_FIELDS:
        b, l, r = base.get(key), local.get(key), remote.get(key)
        if l == r or l == b:
            merged[key] = r
        elif r == b:
            merged[key] = l
        else:
            merged[key] = l if local_newer else r
            conflicts[key] = r if local_newer else l
    return merged, conflicts


def _local_is_newer(local_time, remote: dict) -> bool:
    """Local edit later than TickTick's."""
    from src.integrations.ticktick.mapping import parse_date
    remote_time = parse_date(remote.get("modifiedTime"))
    return bool(local_time and remote_time and local_time > remote_time)


def _remote_ids(db, owner):
    from core.database import TaskColumn, TaskItem, TaskList
    lists = {l.id: l for l in db.query(TaskList).filter(TaskList.owner == owner).all()}
    items = {i.id: i for i in db.query(TaskItem).filter(TaskItem.owner == owner).all()}
    columns = {c.id: c for c in db.query(TaskColumn).filter(TaskColumn.owner == owner).all()}
    return lists, items, columns


def _local_snapshot(row, lists, items, columns) -> dict:
    from src.integrations.ticktick.mapping import local_fields, snapshot
    lst = home_list(row, lists)
    row._list_remote_id = lst.remote_id if lst is not None else None
    parent = items.get(row.parent_id) if row.parent_id else None
    pushed_parent = parent is not None and _pushes(parent, lists.get(parent.list_id))
    row._parent_remote_id = parent.remote_id if pushed_parent else None
    column = columns.get(row.column_id) if row.column_id and not _mirrored(row, lists.get(row.list_id)) else None
    row._column_remote_id = column.remote_id if column is not None else None
    return snapshot(local_fields(row))


def _fields_from_snapshot(snap: dict) -> dict:
    out = dict(snap)
    for key in ("start_at", "due_at", "completed_at"):
        if isinstance(out.get(key), str):
            out[key] = datetime.fromisoformat(out[key])
    return out


def clear_local_pending(db, owner: str) -> int:
    """Outis-only lists: pending marks on tasks that never reach TickTick dropped (keeps ``pending_work``'s fast
    path fast). Caller commits."""
    from sqlalchemy import or_
    from core.database import TaskItem, TaskList
    local = {l.id: l for l in db.query(TaskList).filter(TaskList.owner == owner, TaskList.local_only.is_(True)).all()}
    n = 0
    # per-task mirror: mirrored tasks of local lists push; kept-out tasks of synced lists don't
    for row in db.query(TaskItem).filter(TaskItem.owner == owner, or_(TaskItem.list_id.in_(list(local)),
                                                                      TaskItem.mirror.is_(False)),
                                         TaskItem.sync_pending.in_(("create", "update"))).all():
        lst = local.get(row.list_id)
        if lst is not None and lst.sync_pending == "unlink":
            row.sync_pending = None
            n += 1
        elif not _pushes(row, lst) and not row.remote_id:
            row.sync_pending = None
            n += 1
    return n


def pending_work(db, owner: str) -> list[dict]:
    """Rows to push as dicts, parents first."""
    from core.database import TaskItem
    if db.query(TaskItem.id).filter(TaskItem.owner == owner, TaskItem.sync_pending.isnot(None),
                                    TaskItem.sync_pending != "").first() is None:
        return []
    lists, items, columns = _remote_ids(db, owner)
    rows = [i for i in items.values() if i.sync_pending]
    rows.sort(key=lambda r: (r.parent_id is not None, r.created_at or datetime.min))
    details = mirror_details(owner)
    work = []
    for row in rows:
        lst = lists.get(row.list_id)
        unlink = False
        if row.sync_pending != "purge" and lst is not None and lst.local_only and lst.sync_pending == "unlink":
            continue
        if row.sync_pending != "purge" and not _pushes(row, lst):
            if not row.remote_id:
                continue  # never pushed
            unlink = True
        home = home_list(row, lists)
        parent = items.get(row.parent_id) if row.parent_id else None
        if row.parent_id and (parent is None or parent.deleted_at is not None):
            row.parent_id = None
        mirrored_here = _mirrored(row, lst)
        parent_local = row.parent_id if parent is not None and _pushes(parent, lists.get(parent.list_id)) else None
        local = _local_snapshot(row, lists, items, columns)
        work.append({
            "id": row.id, "op": "delete" if row.sync_pending == "purge" or unlink else row.sync_pending,
            "purge": row.sync_pending == "purge", "unlink": unlink,
            "remote_id": row.remote_id, "remote_etag": row.remote_etag,
            "list_remote_id": (home.remote_id if home is not None else None),
            "list_waiting": bool(home is not None and not home.remote_id and not home.is_inbox),
            # section not in TickTick yet: link would be lost
            "column_waiting": bool(row.column_id and not mirrored_here and columns.get(row.column_id) is not None
                                   and not columns[row.column_id].remote_id),
            "base": json.loads(row.base_snapshot) if row.base_snapshot else None,
            "local": local,
            # Push guard: TickTick would misfile it (its Inbox / a wrong date): not sent
            "not_sendable": None if row.sync_pending == "purge" or unlink else _not_sendable(row, lst, home, local),
            "block": None if unlink else expected_block(row, lst, details),
            "parent_local_id": parent_local,
            "ambiguous": (row.sync_error or "").startswith(AMBIGUOUS_ERROR),
            "updated_at": row.updated_at,
        })
    return work


def _not_sendable(row, lst, home, local: dict) -> str | None:
    """Why a create / update must not go out (no list: TickTick would file it in its Inbox; list in the Trash;
    unusable date), else None. The row stays pending with the reason as sync_error."""
    from src.integrations.ticktick.mapping import date_problem
    if home is None and not _mirrored(row, lst):
        return "the task has no list; move it to one"
    if home is not None and home.deleted_at is not None:
        return f"its list '{home.name}' is in the Trash; move it to another list"
    return date_problem(local)


async def push_one(client: TickTickClient, job: dict) -> dict:
    """Push one pending row. Returns {id, ok, remote, conflicts, gone, error}."""
    from src.integrations.ticktick.mapping import has_clear_date, snapshot, task_from_remote, task_to_remote
    from src.tasks.fields import STATUS_ABANDONED, STATUS_OPEN
    out = {"id": job["id"], "ok": False, "remote": None, "conflicts": {}, "gone": False, "error": None,
           "op": job["op"], "unlink": bool(job.get("unlink"))}
    local = job["local"]
    try:
        if job["op"] == "delete":
            list_remote_id = _where(job)
            if job["remote_id"] and list_remote_id:
                current = None
                if (not job.get("purge") and not job.get("unlink") and job.get("remote_etag")
                        and local.get("status") in (None, STATUS_OPEN)):
                    try:
                        current = await client.get_task(list_remote_id, job["remote_id"])
                    except TickTickError as exc:
                        if exc.status != 404:
                            raise
                    if (isinstance(current, dict) and current.get("etag") and not current.get("deleted")
                            and current["etag"] != job["remote_etag"]):
                        out.update(ok=True, remote=current, kept_remote=True)
                        return out
                    if isinstance(current, dict) and current.get("projectId"):
                        list_remote_id = current["projectId"]
                tries = [list_remote_id] + [l for l in (job["list_remote_id"],) if l and l != list_remote_id]
                for where in tries:
                    try:
                        await client.delete_task(where, job["remote_id"])
                        break
                    except TickTickError as exc:
                        if exc.status != 404:
                            raise
            out.update(ok=True, gone=True)
            return out
        if job["op"] == "create" or not job["remote_id"]:
            created = await _find_unconfirmed_create(client, job) if job.get("ambiguous") else None
            if created is not None:
                out.update(ok=True, remote=created)
                return out
            created = await client.create_task(task_to_remote({**_fields_from_snapshot(local),
                                                                "_block": job.get("block")}))
            if local.get("status") == STATUS_ABANDONED and created and created.get("id"):
                # Won't do has no own endpoint; the update carries status -1
                payload = task_to_remote({**_fields_from_snapshot(local), "_block": job.get("block")},
                                         remote_id=created["id"])
                payload["status"] = STATUS_ABANDONED
                await client.update_task(created["id"], payload)
                created = await client.get_task(created.get("projectId") or job["list_remote_id"], created["id"])
            elif local.get("status") not in (None, STATUS_OPEN) and created and created.get("id"):
                await client.complete_task(created.get("projectId") or job["list_remote_id"], created["id"])
                created = await client.get_task(created.get("projectId") or job["list_remote_id"], created["id"])
            out.update(ok=True, remote=created)
            return out
        base = job["base"] or local
        try:
            current = await client.get_task(_where(job), job["remote_id"])
        except TickTickError as exc:
            if exc.status == 404:
                out.update(missing=True)
                return out
            raise
        if not isinstance(current, dict) or current.get("deleted"):
            out.update(missing=True)
            return out
        remote_fields = snapshot(task_from_remote(current))
        if current.get("etag") and current.get("etag") != job["remote_etag"]:
            local_newer = _local_is_newer(job.get("updated_at"), current)
            target, conflicts = merge_fields(base, local, remote_fields, local_newer=local_newer)
            out["conflicts"] = conflicts
            out["kept"] = "local" if local_newer else "ticktick"
        else:
            target = local
        target_fields = _fields_from_snapshot(target)
        target_fields["_block"] = job.get("block")
        remote_id = job["remote_id"]
        if target.get("list_remote_id") and target["list_remote_id"] != remote_fields.get("list_remote_id"):
            await client.move_tasks([{"fromProjectId": remote_fields.get("list_remote_id"),
                                      "toProjectId": target["list_remote_id"], "taskId": remote_id}])
        # Won't do (-1) goes in the update payload, not the complete endpoint
        abandoning = target.get("status") == STATUS_ABANDONED and remote_fields.get("status") != STATUS_ABANDONED
        completing = (target.get("status") not in (None, STATUS_OPEN, STATUS_ABANDONED)
                      and remote_fields.get("status") == STATUS_OPEN)
        if (completing and job.get("ambiguous") and target.get("rrule") and base.get("due_at")
                and remote_fields.get("due_at") and remote_fields["due_at"] != base["due_at"]):
            completing = False
        reopening = target.get("status") == STATUS_OPEN and remote_fields.get("status") not in (None, STATUS_OPEN)
        other_changes = {k for k in target if target.get(k) != remote_fields.get(k)} - {"status", "completed_at",
                                                                                          "list_remote_id"}
        if has_clear_date(current):
            other_changes.add("start_at")
        from src.integrations.ticktick.mapping import raw_of, split_block
        if split_block(current.get("content") or "")[1] != raw_of(job.get("block")):
            other_changes.add("content")
        if other_changes or reopening or abandoning:
            payload = task_to_remote(target_fields, remote_id=remote_id)
            if reopening:
                payload["status"] = STATUS_OPEN
            elif abandoning:
                payload["status"] = STATUS_ABANDONED
            await client.update_task(remote_id, payload)
        if completing:
            await client.complete_task(target.get("list_remote_id") or job["list_remote_id"], remote_id)
        final = await client.get_task(target.get("list_remote_id") or job["list_remote_id"], remote_id)
        out.update(ok=True, remote=final)
        return out
    except TickTickError as exc:
        out["error"] = str(exc)
        out["ambiguous"] = bool(getattr(exc, "ambiguous", False)) and job["op"] != "delete"
        return out


def _where(job: dict) -> str | None:
    """TickTick list to address a synced task in: where last seen, else last synced, else local."""
    base = job.get("base") or {}
    return base.get(SEEN_LIST_KEY) or base.get("list_remote_id") or job.get("list_remote_id")


async def _find_unconfirmed_create(client: TickTickClient, job: dict) -> dict | None:
    """TickTick task an unconfirmed create made (same title + list, unlinked), or None."""
    local = job["local"]
    list_id = job.get("list_remote_id") or INBOX
    data = await client.project_data(list_id)
    known = set(job.get("known_remote_ids") or ())
    for task in data.get("tasks") or []:
        if (isinstance(task, dict) and task.get("id") and task["id"] not in known
                and (task.get("title") or "") == (local.get("title") or "")):
            return task
    return None


def apply_push_result(db, owner: str, result: dict) -> dict | None:
    """Store one push result; returns orphaned TickTick task ids (caller deletes).
    Row changed mid-push: ids only, stays pending.
    """
    from core.database import TaskItem
    from src.integrations.ticktick.mapping import apply_fields, snapshot, task_from_remote
    row = db.get(TaskItem, result["id"])
    remote = result.get("remote") or {}
    if row is None:
        if remote.get("id") and not result.get("kept_remote"):
            return {"list_remote_id": remote.get("projectId"), "remote_id": remote["id"]}
        return None
    if result.get("error"):
        sticky = result.get("ambiguous") or (row.sync_error or "").startswith(AMBIGUOUS_ERROR)
        row.sync_error = ((AMBIGUOUS_ERROR if sticky else "") + result["error"])[:500]
        return None
    if result.get("missing"):
        return None
    if result.get("unlink") and result.get("gone"):
        row.remote_id = row.remote_etag = row.base_snapshot = None
        row.sync_pending = "purge" if row.sync_pending == "purge" else None
        row.sync_error = None
        return None
    if result.get("gone"):
        if row.sync_pending == "purge":
            db.delete(row)
            return None
        if result.get("op") == "delete" and row.deleted_at is None:
            row.remote_id = row.remote_etag = row.base_snapshot = None
            row.sync_pending = "create"
            row.sync_error = None
            return None
        if result.get("op") == "delete":
            _set_base(row, **{DELETED_HERE_KEY: int(_base(row).get(DELETED_HERE_KEY) or 0) + 1})
        row.deleted_at = row.deleted_at or _now()
        row.sync_pending = None
        row.sync_error = None
        return None
    if result.get("kept_remote"):
        if row.sync_pending == "purge":
            return None
        if row.deleted_at is not None:
            row.deleted_at = None
            row.conflict = _deleted_conflict("ticktick")
            result = {**result, "updated_at": None}
    fields = task_from_remote(remote)
    stamp = result.get("updated_at")
    if stamp is not None and row.updated_at != stamp:
        row.remote_id = remote.get("id") or row.remote_id
        row.remote_etag = remote.get("etag") or row.remote_etag
        row.base_snapshot = json.dumps(snapshot(fields))
        if row.sync_pending != "delete":
            row.sync_pending = "update"
        row.sync_error = None
        if result.get("conflicts"):
            row.conflict = _conflict_json(result)
        return None
    lists, items, columns = _remote_ids(db, owner)
    by_remote_list = {l.remote_id: l for l in lists.values() if l.remote_id}
    target_list = by_remote_list.get(fields.get("list_remote_id") or "")
    if target_list is not None:
        if _mirrored(row, lists.get(row.list_id)):
            row.mirror_list = target_list.id
        else:
            row.list_id = target_list.id
    apply_fields(row, fields)
    row.remote_id = remote.get("id") or row.remote_id
    row.remote_etag = remote.get("etag") or row.remote_etag
    row.base_snapshot = json.dumps(snapshot(fields))
    row.sync_pending = None
    row.sync_error = None
    if result.get("conflicts"):
        row.conflict = _conflict_json(result)
    return None


def _conflict_json(result: dict) -> str:
    """Push conflict entry: side kept and other side's values ("local" lost / "ticktick" lost)."""
    kept = result.get("kept") or "ticktick"
    lost_side = "ticktick" if kept == "local" else "local"
    return json.dumps({"at": _now().isoformat(), "kept": kept, lost_side: result["conflicts"]}, default=str)


def _settle_pushed(db, row, job: dict, result, error, *, keep_deleted: bool = False) -> None:
    """Store folder / list push result; deleted list kept as tombstone."""
    if row is None:
        return
    if job["op"] == "delete" and row.sync_pending == "purge" and not error:
        db.delete(row)
        return
    if error:
        if hasattr(row, "sync_error"):
            row.sync_error = error[:500]
        return
    if isinstance(result, dict) and result.get("id"):
        row.remote_id = result["id"]
    if hasattr(row, "sync_error"):
        row.sync_error = None
    if row.updated_at != job.get("updated_at") and job["op"] != "delete":
        if row.sync_pending != "delete":
            row.sync_pending = "update"
        return
    if job["op"] == "delete" and row.deleted_at is None and keep_deleted:
        row.remote_id = None
        row.sync_pending = "create"
        from core.database import TaskItem
        for item in db.query(TaskItem).filter(TaskItem.owner == row.owner, TaskItem.list_id == row.id,
                                              TaskItem.deleted_at.is_(None), TaskItem.remote_id.isnot(None)).all():
            item.remote_id = item.remote_etag = item.base_snapshot = None
            item.sync_pending = "create"
            item.sync_error = None
        return
    if job["op"] == "delete" and not row.remote_id and not keep_deleted:
        db.delete(row)
        return
    row.sync_pending = None


async def push_folders(owner: str, client: TickTickClient) -> dict:
    """Push folder creates / renames / deletes (before lists)."""
    from core.database import SessionLocal, TaskFolder

    def _pending():
        with SessionLocal() as db:
            return [{"id": f.id, "op": f.sync_pending, "remote_id": f.remote_id, "name": f.name,
                     "updated_at": f.updated_at}
                    for f in db.query(TaskFolder).filter(TaskFolder.owner == owner,
                                                         TaskFolder.sync_pending.isnot(None)).all()]
    counts = {"folders_pushed": 0, "folder_errors": 0}
    for job in await asyncio.to_thread(_pending):
        result, error = None, None
        try:
            if job["op"] == "delete":
                if job["remote_id"]:
                    try:
                        await client.delete_project_group(job["remote_id"])
                    except TickTickError as exc:
                        if exc.status != 404:
                            raise
            elif job["op"] == "create" or not job["remote_id"]:
                result = await client.create_project_group(job["name"])
            else:
                result = await client.update_project_group(job["remote_id"], job["name"])
        except TickTickError as exc:
            error = str(exc)

        def _apply(job=job, result=result, error=error):
            with owner_lock(owner), SessionLocal() as db:
                _settle_pushed(db, db.get(TaskFolder, job["id"]), job, result, error)
                db.commit()
        await asyncio.to_thread(_apply)
        counts["folder_errors" if error else "folders_pushed"] += 1
    return counts


async def push_tags(owner: str, client: TickTickClient) -> dict:
    """Push new tags (Open API creates; renames app-side)."""
    from core.database import SessionLocal, TaskTag

    def _pending():
        with SessionLocal() as db:
            return [{"id": t.id, "name": t.name, "label": t.label, "color": t.color}
                    for t in db.query(TaskTag).filter(TaskTag.owner == owner, TaskTag.sync_pending == "create").all()]
    counts = {"tags_pushed": 0, "tag_errors": 0}
    for job in await asyncio.to_thread(_pending):
        error = None
        try:
            await client.create_tag(job["name"], job["label"], job["color"])
        except TickTickError as exc:
            if exc.status != 409:
                error = str(exc)

        def _apply(job=job, error=error):
            with SessionLocal() as db:
                row = db.get(TaskTag, job["id"])
                if row is not None and not error:
                    row.sync_pending = None
                db.commit()
        await asyncio.to_thread(_apply)
        counts["tag_errors" if error else "tags_pushed"] += 1
    return counts


async def push_lists(owner: str, client: TickTickClient, deletes: bool | None = None) -> dict:
    """Push list changes before tasks.
    ``deletes``: None = all, False = none, True = only deletes.
    """
    from core.database import SessionLocal, TaskFolder, TaskList

    def _pending():
        with SessionLocal() as db:
            folders = {f.id: f.remote_id for f in db.query(TaskFolder).filter(TaskFolder.owner == owner).all()}
            for l in db.query(TaskList).filter(TaskList.owner == owner, TaskList.local_only.is_(True),
                                               TaskList.sync_pending.in_(("create", "update"))).all():
                l.sync_pending = None
            db.commit()
            return [{"id": l.id, "op": "delete" if l.sync_pending == "purge" else l.sync_pending,
                     "remote_id": l.remote_id, "name": l.name,
                     "color": clean_color(l.color), "kind": l.kind, "closed": bool(l.closed),
                     "view_mode": l.view_mode, "updated_at": l.updated_at,
                     "sort_order": int(l.sort_order or 0),
                     "group_id": folders.get(l.folder_id) if l.folder_id else "",
                     "waiting": bool(l.folder_id and not folders.get(l.folder_id))}
                    for l in db.query(TaskList).filter(TaskList.owner == owner, TaskList.sync_pending.isnot(None)).all()]
    counts = {"lists_pushed": 0, "list_errors": 0}
    for job in await asyncio.to_thread(_pending):
        if deletes is not None and (job["op"] in ("delete", "unlink")) != deletes:
            continue
        if job["op"] == "unlink":
            error = None
            if job["remote_id"]:
                try:
                    await client.delete_project(job["remote_id"])
                except TickTickError as exc:
                    if exc.status != 404:
                        error = str(exc)

            def _unlinked(job=job, error=error):
                from src.tasks import write as task_write
                with owner_lock(owner), SessionLocal() as db:
                    row = db.get(TaskList, job["id"])
                    if row is not None and row.sync_pending == "unlink":
                        if error:
                            row.sync_error = error[:500]
                        else:
                            task_write.unlink_list_rows(db, row)
                    db.commit()
            await asyncio.to_thread(_unlinked)
            counts["list_errors" if error else "lists_pushed"] += 1
            continue
        if job["waiting"] and job["op"] != "delete":
            counts["list_errors"] += 1
            continue
        if job["op"] == "delete" and not job["remote_id"]:
            result, error = None, None  # never reached TickTick
            def _drop(job=job):
                with owner_lock(owner), SessionLocal() as db:
                    _settle_pushed(db, db.get(TaskList, job["id"]), job, None, None, keep_deleted=True)
                    db.commit()
            await asyncio.to_thread(_drop)
            counts["lists_pushed"] += 1
            continue
        body = {"name": job["name"], "kind": "NOTE" if job["kind"] == "note" else "TASK", "closed": job["closed"],
                "groupId": job["group_id"] or "", "sortOrder": job["sort_order"]}
        if job.get("view_mode"):
            body["viewMode"] = job["view_mode"]
        if job["color"]:
            body["color"] = job["color"]
        result, error, refused = None, None, False
        try:
            if job["op"] == "delete":
                if job["remote_id"]:
                    try:
                        await client.delete_project(job["remote_id"])
                    except TickTickError as exc:
                        if exc.status != 404:
                            # 4xx (e.g. shared list): TickTick won't delete, restore here.
                            refused = 400 <= exc.status < 500 and exc.status != 429
                            raise
            elif job["op"] == "create" or not job["remote_id"]:
                result = await client.create_project(body)
            else:
                result = await client.update_project(job["remote_id"], body)
        except TickTickError as exc:
            error = str(exc)

        def _apply(job=job, result=result, error=error, refused=refused):
            with owner_lock(owner), SessionLocal() as db:
                row = db.get(TaskList, job["id"])
                if refused and row is not None:
                    _restore_list(db, owner, row, error)
                else:
                    _settle_pushed(db, row, job, result, error, keep_deleted=True)
                db.commit()
        await asyncio.to_thread(_apply)
        counts["list_errors" if error else "lists_pushed"] += 1
    return counts


async def push_columns(owner: str, client: TickTickClient) -> dict:
    """Push section creates / renames / reorders."""
    from core.database import SessionLocal, TaskColumn, TaskList

    def _pending():
        with SessionLocal() as db:
            lists = {l.id: l for l in db.query(TaskList).filter(TaskList.owner == owner).all()}
            out = []
            for c in db.query(TaskColumn).filter(TaskColumn.owner == owner, TaskColumn.sync_pending.isnot(None)).all():
                lst = lists.get(c.list_id)
                if lst is not None and lst.local_only:
                    continue
                out.append({"id": c.id, "op": c.sync_pending, "remote_id": c.remote_id, "name": c.name,
                            "sort_order": int(c.sort_order or 0), "updated_at": c.updated_at,
                            "list_remote_id": lst.remote_id if lst is not None and lst.deleted_at is None else None})
            return out
    counts = {"columns_pushed": 0, "column_errors": 0}
    for job in await asyncio.to_thread(_pending):
        if job["op"] == "delete":
            if not job["remote_id"]:
                def _drop(job=job):
                    with owner_lock(owner), SessionLocal() as db:
                        row = db.get(TaskColumn, job["id"])
                        if row is not None and row.sync_pending == "delete" and not row.remote_id:
                            db.delete(row)
                            db.commit()
                await asyncio.to_thread(_drop)
            continue
        if not job["list_remote_id"]:
            counts["column_errors"] += 1
            continue
        result, error = None, None
        try:
            if job["op"] == "create" or not job["remote_id"]:
                result = await client.create_column(job["list_remote_id"], job["name"], job["sort_order"])
            else:
                result = await client.update_column(job["list_remote_id"], job["remote_id"], job["name"],
                                                    job["sort_order"])
        except TickTickError as exc:
            error = str(exc)

        def _apply(job=job, result=result, error=error):
            with owner_lock(owner), SessionLocal() as db:
                _settle_pushed(db, db.get(TaskColumn, job["id"]), job, result, error)
                db.commit()
            if not error and job["op"] != "create" and job["remote_id"]:
                _note_column_order(owner, job["id"], job["sort_order"], result)
        await asyncio.to_thread(_apply)
        counts["column_errors" if error else "columns_pushed"] += 1
    return counts


def _note_column_order(owner: str, column_id: str, sent: int, result) -> None:
    """Keep column order local if reply lacks sortOrder."""
    echoed = result.get("sortOrder") if isinstance(result, dict) else None
    try:
        honoured = echoed is not None and int(echoed) == int(sent)
    except (TypeError, ValueError):
        honoured = False
    ids = set(load_state(owner).get("local_column_order") or [])
    if honoured and column_id in ids:
        ids.discard(column_id)
    elif not honoured and column_id not in ids:
        ids.add(column_id)
    else:
        return
    save_state(owner, local_column_order=sorted(ids))


def _restore_list(db, owner: str, row, error: str) -> None:
    """TickTick refused list delete: restore with co-deleted tasks (same deleted_at)."""
    from core.database import TaskItem
    stamp = row.deleted_at
    if stamp is not None:
        for item in db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.list_id == row.id,
                                              TaskItem.deleted_at == stamp).all():
            if item.sync_pending == "delete" and not item.remote_id:
                continue  # never in TickTick: stays deleted
            item.deleted_at = None
            item.sync_pending = None if item.remote_id else item.sync_pending
    row.deleted_at = None
    row.sync_pending = None
    row.sync_error = f"TickTick refused the delete: {error}"[:500]


async def push(owner: str, client: TickTickClient) -> dict:
    """Push all pending rows for ``owner`` (caller holds owner lock)."""
    from core.database import SessionLocal
    list_counts = await push_folders(owner, client)
    list_counts.update(await push_lists(owner, client, deletes=False))
    list_counts.update(await push_columns(owner, client))
    list_counts.update(await push_tags(owner, client))

    def _work():
        with SessionLocal() as db:
            if clear_local_pending(db, owner):
                db.commit()
            return pending_work(db, owner)
    jobs = await asyncio.to_thread(lambda: _locked(owner, _work))
    if any(j.get("ambiguous") for j in jobs):
        def _known_ids():
            from core.database import TaskItem
            with SessionLocal() as db:
                return {r for (r,) in db.query(TaskItem.remote_id).filter(TaskItem.owner == owner,
                                                                          TaskItem.remote_id.isnot(None))}
        known_ids = await asyncio.to_thread(_known_ids)
        for job in jobs:
            job["known_remote_ids"] = known_ids
    counts = {"pushed": 0, "push_errors": 0, "conflicts": 0}
    created_remote: dict[str, str] = {}
    for job in jobs:
        if job.get("parent_local_id") in created_remote:
            job["local"]["parent_remote_id"] = created_remote[job["parent_local_id"]]
        waiting = None
        if job["op"] != "delete":
            if job.get("not_sendable"):
                waiting = TICKTICK_NOT_SENT_PREFIX + job["not_sendable"]
                logger.warning("TickTick push of %s held: %s", job["id"], job["not_sendable"])
            elif job.get("list_waiting"):
                waiting = "waiting for its list to sync"
            elif job.get("column_waiting"):
                waiting = "waiting for its section to sync"
            elif job.get("parent_local_id") and not job["local"].get("parent_remote_id"):
                # without parent, subtask loses link
                waiting = "waiting for its parent task to sync"
        if waiting:
            result = {"id": job["id"], "ok": False, "error": waiting}
        else:
            try:
                result = await push_one(client, job)
            except asyncio.CancelledError:
                if job["op"] != "delete":
                    _mark_unconfirmed(owner, job["id"])
                raise
            except Exception as exc:  # One bad row mustn't block queue
                logger.warning("TickTick push of %s failed", job["id"], exc_info=True)
                result = {"id": job["id"], "ok": False, "error": str(exc)[:200]}
            result["updated_at"] = job.get("updated_at")
        if result.get("remote") and result["remote"].get("id"):
            created_remote[job["id"]] = result["remote"]["id"]

        def _apply(result=result):
            with owner_lock(owner), SessionLocal() as db:
                orphan = apply_push_result(db, owner, result)
                db.commit()
                return orphan
        orphan = await asyncio.to_thread(_apply)
        if orphan and orphan.get("list_remote_id"):
            try:
                await client.delete_task(orphan["list_remote_id"], orphan["remote_id"])
            except TickTickError as exc:
                logger.info("TickTick task %s (deleted locally) not removed: %s", orphan["remote_id"], exc)
        if result.get("error"):
            counts["push_errors"] += 1
            counts.setdefault("push_error_text", str(result["error"])[:200])
        elif result.get("missing"):
            counts["push_missing"] = counts.get("push_missing", 0) + 1
        else:
            if job["op"] == "update" and result.get("remote"):
                counts.setdefault("edited_ids", set()).add(job["id"])
            counts["pushed"] += 1
            counts["conflicts"] += bool(result.get("conflicts"))
    for key, value in (await push_lists(owner, client, deletes=True)).items():
        list_counts[key] = list_counts.get(key, 0) + value
    counts.update(list_counts)
    return counts


def _mark_unconfirmed(owner: str, item_id: str) -> None:
    """Mark push cancelled mid-call as ambiguous."""
    from core.database import SessionLocal
    try:
        with owner_lock(owner), SessionLocal() as db:
            apply_push_result(db, owner, {"id": item_id, "error": "push interrupted before TickTick confirmed",
                                          "ambiguous": True})
            db.commit()
    except Exception:
        logger.exception("Could not mark interrupted TickTick push of %s as unconfirmed", item_id)


def _locked(owner: str, fn):
    with owner_lock(owner):
        return fn()


_SOON: dict[str, asyncio.Task] = {}
_DIRTY: set[str] = set()
_FOLLOWUP_ROUNDS = 5


_HELD: set[str] = set()


def take_held() -> list[str]:
    owners = sorted(_HELD)
    _HELD.clear()
    return owners


def busy_owners() -> list[str]:
    """Owners with sync running (lock held)."""
    return [o for o, lock in list(_LOCKS.items()) if lock.locked()]


def sync_soon(owner: str) -> None:
    """Push local edit now in background; edits mid-sync queue one follow-up."""
    owner = owner or ""
    from src.data import maintenance as data_maintenance
    if data_maintenance.active():
        _HELD.add(owner)
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    current = _SOON.get(owner)
    if current is None or current.done():
        _SOON[owner] = loop.create_task(pull(owner, track=False))
        return
    _DIRTY.add(owner)
    if getattr(current, "_outis_followup", False):
        return

    async def _after(previous):
        try:
            await previous
        except Exception:
            pass
        result = None
        for _ in range(_FOLLOWUP_ROUNDS):
            result = await pull(owner, track=False)
            if owner not in _DIRTY:
                break
        return result
    follow = loop.create_task(_after(current))
    follow._outis_followup = True
    _SOON[owner] = follow
