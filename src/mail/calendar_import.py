"""Email invitations -> dated tasks; cancellations delete."""

import asyncio
import errno
import hashlib
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from email.utils import parseaddr
from pathlib import Path


@asynccontextmanager
async def _invitation_lock(owner, sender, source_uid):
    """Per-series file lock across pollers/workers. Never unlink: others may wait on inode."""
    from src.constants import DATA_DIR
    identity = json.dumps([str(owner or ""), parseaddr(sender)[1].strip().casefold(), str(source_uid).strip()])
    stripe = int(hashlib.sha256(identity.encode()).hexdigest(), 16) % 64
    directory = Path(DATA_DIR) / ".calendar-import-locks"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(directory / f"{stripe:02x}.lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        if os.name == "nt":
            import msvcrt
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"0")
            os.lseek(fd, 0, os.SEEK_SET)
            acquire = lambda: msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            acquire = lambda: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            try:
                acquire()
                break
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise
                await asyncio.sleep(0.025)
        yield
    finally:
        os.close(fd)


async def apply_invitation(component, method, *, owner, sender, args):
    async with _invitation_lock(owner, sender, component.get("uid") or ""):
        return await _apply_invitation(component, method, owner=owner, sender=sender, args=args)


async def pending_change(component, method, *, owner, sender, args):
    """Task change the invitation would make: add | update | delete | tombstone (no task) | None (no-op)."""
    return (await _apply_invitation(component, method, owner=owner, sender=sender, args=args,
                                    dry_run=True)).get("change")


def invitation_call(component, method, *, owner, sender, args, change, message_id=""):
    """Background task-batch call (src/tasks/batches.py) replaying the event through apply_invitation."""
    return {"action": "invitation", "change": change, "title": args.get("title") or "",
            "start": args.get("start") or "", "ics": component.to_ical().decode("utf-8", "replace"),
            "method": str(method or ""), "owner": str(owner or ""), "sender": str(sender or ""),
            "args": dict(args), "message_id": str(message_id or "")}


async def run_call(tasks_owner: str, call: dict) -> dict:
    """Apply one held/direct invitation call; ``tasks_owner`` must match its account owner."""
    from icalendar import Event
    from src.tasks.store import task_owner
    if task_owner(call.get("owner")) != tasks_owner:
        return {"error": "Invitation belongs to another owner", "exit_code": 1}
    component = Event.from_ical(str(call.get("ics") or ""))
    result = await apply_invitation(component, call.get("method") or "", owner=call.get("owner") or "",
                                    sender=call.get("sender") or "", args=dict(call.get("args") or {}))
    if result.get("exit_code", 0) == 0 and result.get("uid") and call.get("message_id"):
        from src.mail.pollers import _note_calendar_uid
        _note_calendar_uid(call["message_id"], call.get("owner") or "", str(result["uid"]))
    return result


async def invitation_targets(call: dict) -> list:
    """Existing task ids an invitation call would change (before view for Undo)."""
    from icalendar import Event
    component = Event.from_ical(str(call.get("ics") or ""))
    out = await _apply_invitation(component, call.get("method") or "", owner=call.get("owner") or "",
                                  sender=call.get("sender") or "", args=dict(call.get("args") or {}), dry_run=True)
    return [str(i) for i in out.get("item_ids") or [] if i]


def task_args_from_event(*, summary, dtstart, dtend=None, all_day=False, description="", location="",
                         rrule="", timezone=None) -> dict:
    """iCalendar event fields -> change_task args. All-day due = last day."""
    from datetime import date, timedelta
    out = {"title": (summary or "").strip() or "(untitled event)", "start": str(dtstart or "")}
    end = str(dtend or "")
    if all_day:
        first = str(dtstart)[:10]
        last = first
        if end:
            try:
                last = max(first, (date.fromisoformat(end[:10]) - timedelta(days=1)).isoformat())
            except ValueError:
                last = first
        out.update(start=first, due=last, all_day=True)
    elif end:
        out["due"] = end
    notes = (description or "").strip()
    if (location or "").strip():
        notes = (notes + "\n\n" if notes else "") + f"Location: {location.strip()}"
    out["content"] = notes
    if timezone and not all_day:
        out["timezone"] = str(timezone)
    rule = (rrule or "").strip()
    out["repeat"] = ("RRULE:" + rule if rule and not rule.upper().startswith("RRULE:") else rule) or "none"
    return out


def without_repeat(args: dict) -> dict:
    """``args`` minus repeat; rule noted in content."""
    out = dict(args)
    rule = str(out.pop("repeat", "") or "")
    note = f"Repeats ({rule.removeprefix('RRULE:')}) - not a repeat Outis supports; only the first occurrence was added."
    out["content"] = ((out.get("content") or "").rstrip() + "\n\n" + note).strip()
    return out


async def _write_task(owner: str, args: dict, item_id: str | None) -> str:
    """Create (item_id None) or update invitation task; returns id."""
    import re
    from src.tools.impl.todos import run_task_action
    if item_id:
        result = await run_task_action(json.dumps(dict(args, action="update", id=item_id)), owner=owner)
        if result.get("exit_code", 0) == 0:
            return item_id
        if "no task" not in str(result.get("error") or ""):
            raise RuntimeError(result.get("error") or "Calendar invitation write failed")
        item_id = None
    call = dict(args, action="add")
    if call.get("repeat") == "none":
        call.pop("repeat")
    result = await run_task_action(json.dumps(call), owner=owner)
    if result.get("exit_code", 0) != 0 and call.get("repeat"):
        # Refused repeat (e.g. sub-daily) keeps first occurrence.
        call = without_repeat(call)
        result = await run_task_action(json.dumps(call), owner=owner)
    if result.get("exit_code", 0) != 0:
        raise RuntimeError(result.get("error") or "Calendar invitation write failed")
    found = re.search(r"\(id: ([0-9a-f]{32})\)", str(result.get("output") or ""))
    if not found:
        raise RuntimeError("Calendar invitation write returned no task id")
    return found.group(1)


async def _delete_task(owner: str, item_id: str | None) -> None:
    from src.tools.impl.todos import run_task_action
    if item_id:
        await run_task_action(json.dumps({"action": "delete", "id": item_id}), owner=owner)


async def _apply_invitation(component, method, *, owner, sender, args, dry_run=False):
    """``args``: change_task add fields. ``dry_run``: write nothing, return ``{"change": ...}``."""
    from core.database import SessionLocal, EmailCalendarInvitation
    from src.tasks.routes.calendar import _ics_naive_dtstart
    from src.tasks.store import task_owner

    source_uid = str(component.get("uid") or "").strip()
    if not source_uid:
        raise ValueError("Calendar invitation is missing its UID")
    sender = parseaddr(sender)[1].strip().casefold()
    if not sender:
        raise ValueError("Calendar invitation is missing its sender")
    owner = str(owner or "")
    tasks_owner = task_owner(owner)
    # Untrusted ICS UIDs never address DB ids.
    identity = hashlib.sha256(json.dumps([owner, sender, source_uid]).encode()).hexdigest()
    master_identity = identity
    recurrence = component.get("recurrence-id")
    recurrence_id = ""
    if recurrence is not None:
        if str(recurrence.params.get("RANGE", "")).upper() == "THISANDFUTURE":
            raise ValueError("THISANDFUTURE invitation updates require a replacement series")
        original = _ics_naive_dtstart(recurrence.dt)
        recurrence_id = original.isoformat()[:16] if isinstance(recurrence.dt, datetime) else original.date().isoformat()
        identity = hashlib.sha256(json.dumps([owner, sender, source_uid, recurrence_id]).encode()).hexdigest()
    sequence = int(component.get("sequence", 0))
    stamp_value = component.get("dtstamp")
    stamp = getattr(stamp_value, "dt", None)
    if isinstance(stamp, datetime):
        stamp = stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp
        stamp = stamp.astimezone(timezone.utc).isoformat()
    else:
        stamp = ""
    cancelled = str(method).upper() == "CANCEL" or str(component.get("status", "")).upper() == "CANCELLED"
    if str(method).upper() not in {"", "PUBLISH", "REQUEST", "CANCEL"}:
        return {"exit_code": 0, "duplicate": True}
    with SessionLocal() as db:
        try:
            master = db.get(EmailCalendarInvitation, master_identity) if recurrence_id else None
            if master and master.cancelled and (sequence, stamp) <= (master.sequence, master.stamp):
                return {"exit_code": 0, "duplicate": True}
            state = db.get(EmailCalendarInvitation, identity)
            if state and (sequence, stamp) < (state.sequence, state.stamp):
                return {"exit_code": 0, "duplicate": True, "uid": state.item_id or ""}
            if state and (sequence, stamp) == (state.sequence, state.stamp):
                # Cancellation wins ties; replay never resurrects.
                if state.cancelled or not cancelled:
                    return {"exit_code": 0, "duplicate": True, "uid": state.item_id or ""}
            if dry_run:
                if cancelled:
                    kids = [] if recurrence_id else [
                        c for c in db.query(EmailCalendarInvitation).filter_by(owner=owner, sender=sender,
                                                                               source_uid=source_uid).all()
                        if c.recurrence_id and c.item_id]
                    live = (state and state.item_id and not state.cancelled) or any(not c.cancelled for c in kids)
                    ids = ([state.item_id] if state and state.item_id else []) + [c.item_id for c in kids]
                    return {"exit_code": 0, "change": "delete" if live else "tombstone", "item_ids": ids}
                if not args.get("start"):
                    raise ValueError("Calendar invitation is missing DTSTART")
                existing = state.item_id if state and state.item_id and not state.cancelled else None
                return {"exit_code": 0, "change": "update" if existing else "add",
                        "item_ids": [existing] if existing else []}
            if cancelled:
                children = [] if recurrence_id else [
                    c for c in db.query(EmailCalendarInvitation).filter_by(owner=owner, sender=sender,
                                                                            source_uid=source_uid).all()
                    if c.recurrence_id and (c.sequence, c.stamp) <= (sequence, stamp)]
                await _delete_task(tasks_owner, state.item_id if state else None)
                for child in children:
                    await _delete_task(tasks_owner, child.item_id)
                if state is None:
                    state = EmailCalendarInvitation(id=identity, owner=owner, sender=sender, source_uid=source_uid,
                                                    recurrence_id=recurrence_id)
                    db.add(state)
                state.sequence, state.stamp, state.cancelled = sequence, stamp, True
                for child in children:
                    child.cancelled, child.sequence, child.stamp = True, sequence, stamp
                db.commit()
                return {"exit_code": 0, "duplicate": True, "uid": state.item_id or ""}
            if not args.get("start"):
                raise ValueError("Calendar invitation is missing DTSTART")
            task_args = dict(args)
            if recurrence_id:
                task_args["repeat"] = "none"
            existing = state.item_id if state and state.item_id and not state.cancelled else None
            item_id = await _write_task(tasks_owner, task_args, existing)
            if state is None:
                state = EmailCalendarInvitation(id=identity, owner=owner, sender=sender, source_uid=source_uid,
                                                recurrence_id=recurrence_id)
                db.add(state)
            state.item_id = item_id
            state.sequence, state.stamp, state.cancelled = sequence, stamp, False
            db.commit()
            return {"exit_code": 0, "uid": item_id, "duplicate": bool(existing)}
        except Exception:
            db.rollback()
            raise
