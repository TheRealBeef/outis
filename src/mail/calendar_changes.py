"""Changes and cancellations of events found in incoming mail while polling.

``email_calendar_changes`` = "ask": each waits as a Needs-you card (source ``mail_calendar_changes``: Apply / Dismiss,
Undo of both); "auto": applied with the poll's task batch and a notice. New events never come here. One waiting change
per event: a newer mail replaces it, an older one is ignored. Rows live in ``email_calendar_changes`` (SCHEDULED_DB).
"""
from __future__ import annotations

import json
import logging
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Tuple

from core.jsonutil import loads_or
from core.text_clip import clip
from src.constants import (
    EMAIL_CALENDAR_CHANGES_KEEP_DAYS, EMAIL_CALENDAR_LINE_CHARS, EMAIL_CALENDAR_MAX_TRIES, TASK_RUN_UNDO_HINT,
)
from src.mail.route_helpers import SCHEDULED_DB

logger = logging.getLogger(__name__)

SOURCE = "mail_calendar_changes"
WAITING, APPLYING, APPLIED, DISMISSED, REPLACED, EXPIRED = (
    "waiting", "applying", "applied", "dismissed", "replaced", "expired")
_COLUMNS = ("id", "owner", "item_id", "call", "message_id", "uid", "folder", "account_id", "sender", "subject", "why",
            "mail_at", "state", "run_id", "invitations", "at", "decided_at")
_INVITATION = ("id", "item_id", "sequence", "stamp", "cancelled")


def _connect():
    conn = sqlite3.connect(SCHEDULED_DB, timeout=10)
    conn.row_factory = sqlite3.Row
    return closing(conn)


def _query(sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
    with _connect() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _get(owner: str, cid: str) -> Optional[Dict[str, Any]]:
    rows = _query("SELECT * FROM email_calendar_changes WHERE id = ? AND owner = ?", (str(cid), owner or ""))
    return rows[0] if rows else None


def _move(owner: str, cid: str, was: str, state: str, **extra: Any) -> bool:
    """State change, only from ``was`` (one of two callers wins)."""
    values = {"state": state, "decided_at": time.time(), **extra}
    with _connect() as conn:
        done = conn.execute(
            f"UPDATE email_calendar_changes SET {', '.join(f'{k} = ?' for k in values)} "
            "WHERE id = ? AND owner = ? AND state = ?", (*values.values(), str(cid), owner or "", was)).rowcount
        conn.commit()
    return bool(done)


def _ping(owner: str) -> None:
    try:
        from core import hooks
        hooks.run("live.publish", owner or "", "needs_you")
    except Exception:
        logger.debug("needs-you ping for mail calendar changes failed", exc_info=True)


def _ref(cid: str) -> str:
    return f"mail-calendar:{cid}"


def _settle(owner: str, cid: str) -> None:
    from src.notify import notifications
    notifications.settle(owner or None, _ref(cid))


# ── what a call would change ──────────────────────────────────────────────

def _is_delete(call: Dict[str, Any]) -> bool:
    return (call.get("change") or call.get("action")) == "delete"


async def _targets(call: Dict[str, Any]) -> List[str]:
    if call.get("action") == "invitation":
        from src.mail.calendar_import import invitation_targets
        return await invitation_targets(call)
    return [str(call["id"])] if call.get("id") else []


def _items(tasks_owner: str, ids: List[str]) -> Dict[str, Any]:
    """Open tasks among ``ids``, detached."""
    from core.database import SessionLocal, TaskItem
    with SessionLocal() as db:
        rows = db.query(TaskItem).filter(TaskItem.id.in_(ids), TaskItem.owner == tasks_owner, TaskItem.status == 0,
                                         TaskItem.deleted_at.is_(None)).all() if ids else []
        for r in rows:
            db.expunge(r)
    return {r.id: r for r in rows}


def _task_args(call: Dict[str, Any], item) -> Dict[str, Any]:
    """The update as task args: the mail's note goes below the notes already there."""
    if call.get("action") == "invitation":
        return dict(call.get("args") or {})
    args = {k: call[k] for k in ("start", "due", "new_title") if call.get(k)}
    if args.get("start") and not args.get("due") and item.start_at is None:
        args["due"] = args.pop("start")
    note = str(call.get("note") or "").strip()
    if note and note not in (item.content or ""):
        args["content"] = f"{(item.content or '').rstrip()}\n\n{note}".strip()
    return args


def _after(item, args: Dict[str, Any]) -> Dict[str, Any]:
    """The item's shown fields once ``args`` are applied."""
    from src.tools.impl.todos import _fields, _schedule
    fields = _fields(args, bool(item.all_day))
    _schedule(fields, args, item)
    out = {k: fields.get(k, getattr(item, k)) for k in ("start_at", "due_at", "all_day", "title", "content", "rrule")}
    if args.get("new_title"):
        out["title"] = args["new_title"]
    return {**out, "all_day": bool(out["all_day"]), "title": str(out["title"] or "").strip(),
            "content": str(out["content"] or "").strip()}


def _now_view(item) -> Dict[str, Any]:
    return _after(item, {})


def _when(view: Dict[str, Any]) -> str:
    from core.timefmt import label_date, label_date_short, label_time, to_user
    start, due = view["start_at"] or view["due_at"], view["due_at"]
    if start is None:
        return "no date"
    day = f"{label_date(start)[:3]} {label_date_short(start, year=True)}"
    last = due if due and due > start else None
    if view["all_day"]:
        return f"{day} to {label_date_short(last, year=True)}" if last else day
    text = f"{day}, {label_time(start)}"
    if last is None:
        return text
    same = to_user(last).date() == to_user(start).date()
    return f"{text} to {label_time(last) if same else f'{label_date_short(last, year=True)}, {label_time(last)}'}"


def _lines(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    """"When: a → b" per field that changes."""
    out = []
    if _when(before) != _when(after):
        out.append(f"When: {_when(before)} → {_when(after)}")
    if before["title"] != after["title"]:
        out.append(f"Title: {before['title']} → {after['title']}")
    if (before["rrule"] or "") != (after["rrule"] or ""):
        out.append("Repeats: " + " → ".join((v["rrule"] or "never").removeprefix("RRULE:") for v in (before, after)))
    if before["content"] != after["content"]:
        old = {line.strip() for line in before["content"].splitlines()}
        new = " ".join(s for line in after["content"].splitlines() if (s := line.strip()) and s not in old)
        out.append(f"Notes: adds {new}" if new else "Notes: some lines go")
    return [clip(line, EMAIL_CALENDAR_LINE_CHARS, flat=True) for line in out]


def _over(item, *views: Dict[str, Any]) -> bool:
    if item.rrule:
        return False
    ends = [end + timedelta(days=1 if v["all_day"] else 0) for v in (_now_view(item), *views)
            if (end := v["due_at"] or v["start_at"])]
    return bool(ends) and max(ends) < datetime.now(timezone.utc).replace(tzinfo=None)


def _view(call: Dict[str, Any], item) -> Optional[Tuple[str, List[str]]]:
    """(title, lines) of the change; None when the event is over or nothing would change."""
    name = (item.title or "").strip() or "event"
    if _is_delete(call):
        return None if _over(item) else (f"Cancel: {name}", [f"When: {_when(_now_view(item))}"])
    after = _after(item, _task_args(call, item))
    lines = _lines(_now_view(item), after)
    return (f"Change: {name}", lines) if lines and not _over(item, after) else None


def _same(call: Dict[str, Any], item) -> bool:
    return not _is_delete(call) and not _lines(_now_view(item), _after(item, _task_args(call, item)))


def runnable(call: Dict[str, Any], item) -> Dict[str, Any]:
    """The task-batch call (src/tasks/batches.py) for the event as it is now."""
    if call.get("action") == "invitation" or _is_delete(call):
        return dict(call)
    return {"action": "update", "id": item.id, **_task_args(call, item)}


# ── finding ───────────────────────────────────────────────────────────────

def mail_facts(msg, *, message_id: str, uid: str, folder: str, account_id: Any, sender: str, subject: str) -> Dict:
    now = time.time()
    try:
        sent = parsedate_to_datetime(str(msg.get("Date") or "")).timestamp()
    except (TypeError, ValueError, OverflowError):
        sent = now
    return {"message_id": message_id, "uid": str(uid), "folder": folder, "account_id": str(account_id or ""),
            "sender": sender or "", "subject": subject or "", "mail_at": min(sent, now)}


async def take(calls: List[Dict[str, Any]], mail: Dict[str, Any], *, owner: str, ask: bool) -> Tuple[List, List]:
    """Split one mail's calls -> (calls to run now, changes). ``ask``: each change is stored as a card and is not among
    the calls. Else its call is, and change["call_index"] says where."""
    run: List[Dict[str, Any]] = []
    changes: List[Dict[str, Any]] = []
    for call in calls:
        if (call.get("change") or call.get("action")) == "add":
            run.append(call)
            continue
        try:
            change, item = await _prepare(call, mail, owner or "")
        except ValueError as exc:  # a date the model made up
            logger.warning("Calendar change from an email not readable: %s", exc)
            continue
        if change is None:
            if item is not None and call.get("action") == "invitation" and _same(call, item):
                run.append(call)  # only its revision number moves on
            continue
        if ask:
            _store(change)
            _tell(change)
        else:
            change["call_index"] = len(run)
            run.append(runnable(change["call"], item))
        changes.append(change)
    return run, changes


async def _prepare(call: Dict[str, Any], mail: Dict[str, Any], owner: str) -> Tuple[Optional[Dict], Any]:
    """(change to store | None, its event when it still stands and this mail may speak for it)."""
    from src.tasks.store import task_owner
    call = dict(call)
    why = str(call.pop("why", "") or "").strip()
    ids = await _targets(call)
    items = _items(task_owner(owner), ids)
    item = next((items[i] for i in ids if i in items), None)
    if item is None:
        return None, None
    known = _query("SELECT * FROM email_calendar_changes WHERE owner = ? AND item_id = ? AND state IN (?, ?, ?, ?)",
                   (owner, item.id, WAITING, APPLYING, APPLIED, DISMISSED))
    for row in known:
        if row["mail_at"] > mail["mail_at"] or (row["message_id"] == mail["message_id"] and row["state"] != WAITING):
            return None, None
    open_row = next((r for r in known if r["state"] == WAITING), None)
    if open_row and call.get("action") == "update":
        earlier = loads_or(open_row["call"], {})
        if earlier.get("action") == "update" and open_row["message_id"] != mail["message_id"]:
            notes = [n for n in (earlier.get("note"), call.get("note")) if n]
            if call.get("start"):
                earlier.pop("due", None)
            call = {**earlier, **call, **({"note": "\n\n".join(dict.fromkeys(notes))} if notes else {})}
    view = _view(call, item)
    if view is None:
        if open_row:
            _close(open_row, REPLACED)
        return None, item
    return {"id": "ecc_" + uuid.uuid4().hex[:16], "owner": owner, "item_id": item.id, "call": call, "why": why,
            "title": view[0], "lines": view[1], "invitations": _invitation_rows(ids), "at": time.time(), **mail}, item


def _store(change: Dict[str, Any], *, state: str = WAITING, run_id: str = "") -> None:
    row = {**change, "state": state, "run_id": run_id, "decided_at": None if state == WAITING else time.time(),
           "call": json.dumps(change["call"], ensure_ascii=False), "invitations": json.dumps(change["invitations"])}
    for old in _query("SELECT * FROM email_calendar_changes WHERE owner = ? AND item_id = ? AND state = ?",
                      (change["owner"], change["item_id"], WAITING)):
        _close(old, REPLACED)
    with _connect() as conn:
        conn.execute(f"INSERT INTO email_calendar_changes ({', '.join(_COLUMNS)}) "
                     f"VALUES ({', '.join('?' * len(_COLUMNS))})", tuple(row[c] for c in _COLUMNS))
        conn.execute("DELETE FROM email_calendar_changes WHERE state != ? AND at < ?",
                     (WAITING, time.time() - EMAIL_CALENDAR_CHANGES_KEEP_DAYS * 86400))
        conn.commit()


def _close(row: Dict[str, Any], state: str) -> None:
    if _move(row["owner"], row["id"], WAITING, state):
        _settle(row["owner"], row["id"])
        _ping(row["owner"])


def _from(row: Dict[str, Any]) -> str:
    return f"{row['sender'] or 'unknown sender'}: {row['subject'] or '(no subject)'}"


def _tell(change: Dict[str, Any], *, applied: bool = False) -> None:
    from src.notify import notifications
    lines = [*change["lines"], f"Mail from {_from(change)}"]
    if applied:
        lines.append(TASK_RUN_UNDO_HINT)
    notifications.spawn(
        "mail_calendar", f"Done from an email: {change['title']}" if applied else f"{change['title']}?",
        "\n".join(lines), owner=change["owner"] or None, ref=_ref(change["id"]), open=_mail_link(change),
        kind="" if applied else "card")
    if not applied:
        _ping(change["owner"])


def _mail_link(row: Dict[str, Any]) -> str:
    from urllib.parse import quote
    return f"#email={quote(str(row['folder']), safe='')}:{row['uid']}"


def applied(change: Dict[str, Any], run_id: str) -> None:
    """An "auto" change went through with the poll's batch."""
    _store(change, state=APPLIED, run_id=run_id)
    _tell(change, applied=True)


# ── tries per mail ────────────────────────────────────────────────────────

def note_failure(owner: str, message_id: str, error: Any) -> None:
    """One more failed try to read this mail's events. A model that could not be reached is not the mail's fault."""
    if getattr(error, "status_code", None) in (429, 503):
        return
    try:
        with _connect() as conn:
            conn.execute(
                "INSERT INTO email_calendar_tries (message_id, owner, tries, error, created_at) VALUES (?, ?, 1, ?, ?) "
                "ON CONFLICT(message_id, owner) DO UPDATE SET tries = tries + 1, error = excluded.error",
                (message_id, owner or "", clip(str(error), EMAIL_CALENDAR_LINE_CHARS, flat=True),
                 datetime.now(timezone.utc).isoformat()))
            conn.commit()
    except sqlite3.Error:
        logger.warning("Calendar extraction try not counted", exc_info=True)


def given_up(owner: str) -> set:
    """Message ids that used up their tries."""
    return {r["message_id"] for r in _query("SELECT message_id FROM email_calendar_tries WHERE owner = ? AND tries >= ?",
                                            (owner or "", EMAIL_CALENDAR_MAX_TRIES))}


# ── invitation revisions (Undo gives the organiser's update back its turn) ─

def _invitation_rows(ids: List[str]) -> List[Dict[str, Any]]:
    from core.database import EmailCalendarInvitation, SessionLocal
    with SessionLocal() as db:
        rows = db.query(EmailCalendarInvitation).filter(EmailCalendarInvitation.item_id.in_(ids)).all()
        return [{k: getattr(r, k) for k in _INVITATION} for r in rows]


def _invitations_back(rows: List[Dict[str, Any]]) -> None:
    from core.database import EmailCalendarInvitation, SessionLocal
    with SessionLocal() as db:
        for old in rows:
            row = db.get(EmailCalendarInvitation, old["id"])
            if row is not None:
                for k in _INVITATION[1:]:
                    setattr(row, k, old[k])
        db.commit()


# ── Needs you ─────────────────────────────────────────────────────────────

def _live(row: Dict[str, Any], items: Dict[str, Any]):
    """(title, lines) while the change still stands, else None."""
    item = items.get(row["item_id"])
    if item is None:
        return None
    try:
        return _view(loads_or(row["call"], {}), item)
    except Exception:
        logger.debug("mail calendar change %s not readable", row["id"], exc_info=True)
        return None


def needs_you_items(owner: str) -> Tuple[int, List[Dict[str, Any]]]:
    from src.tasks.store import task_owner
    rows = _query("SELECT * FROM email_calendar_changes WHERE owner = ? AND (state = ? OR (state = ? AND decided_at < ?)) "
                  "ORDER BY at DESC", (owner or "", WAITING, APPLYING, time.time() - 600))
    if not rows:
        return 0, []
    items = _items(task_owner(owner), [r["item_id"] for r in rows])
    out = []
    for r in rows:
        live = _live(r, items)
        if live is None:
            _move(owner, r["id"], r["state"], EXPIRED)
            _settle(owner, r["id"])
            continue
        if r["state"] == APPLYING:  # the app stopped halfway
            _move(owner, r["id"], APPLYING, WAITING)
        title, lines = live
        said = [f"The mail says: {clip(r['why'], EMAIL_CALENDAR_LINE_CHARS, flat=True)}"] if r["why"] else []
        out.append({"id": r["id"], "title": title, "detail": _from(r), "lines": lines + said, "at": r["at"],
                    "link": {"kind": "email_message", "folder": r["folder"], "uid": r["uid"],
                             "account_id": r["account_id"]}})
    return len(out), out


def dismiss(owner: str, cid: str) -> bool:
    done = _move(owner, cid, WAITING, DISMISSED)
    if done:
        _settle(owner, cid)
    return done


async def apply(owner: str, cid: str) -> bool:
    """Apply on the card. Raises NeedsYouError with the reason when the event refuses it."""
    from src.notify.needs_you import NeedsYouError
    from src.tasks import batches
    from src.tasks.store import task_owner
    if not _move(owner, cid, WAITING, APPLYING):
        return False
    row, run, error = _get(owner, cid), None, "the event is gone"
    try:
        tasks_owner = task_owner(owner)
        item = _items(tasks_owner, [row["item_id"]]).get(row["item_id"])
        if item is not None:
            call = loads_or(row["call"], {})
            out = await batches.apply(tasks_owner, [runnable(call, item)], job="email_calendar",
                                      label="Email calendar", untrusted=True)
            run, error = out["run"], (out["results"][0].get("error") or "nothing changed")
    finally:
        _move(owner, cid, APPLYING, APPLIED if run else WAITING, run_id=(run or {}).get("id") or "")
    if not run:
        raise NeedsYouError(f"Not applied: {error}")
    _settle(owner, cid)
    if not _is_delete(call):
        from src.mail.pollers import _note_calendar_uid
        _note_calendar_uid(row["message_id"], owner, row["item_id"])
    return True


def restore(owner: str, cid: str) -> bool:
    """Undo of Apply or Dismiss: the card waits again."""
    from src.notify.needs_you import NeedsYouError
    from src.tasks import batches
    from src.tasks.store import task_owner
    row = _get(owner, cid)
    if row is None:
        return False
    if row["state"] != APPLIED:
        return _move(owner, cid, DISMISSED, WAITING)
    try:
        run = batches.undo(task_owner(owner), row["run_id"])
    except batches.BatchError as exc:
        raise NeedsYouError(str(exc), exc.status)
    if not run.get("undone"):
        raise NeedsYouError("The event was changed since, so it was left as it is.", 409)
    _invitations_back(loads_or(row["invitations"], []))
    return _move(owner, cid, APPLIED, WAITING, run_id="")
