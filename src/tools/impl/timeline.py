"""``manage_timeline`` tool and the shared Timeline write path for model writers.

Writers: this tool, the chat extractor (``timeline`` key of the combined extraction, src/memory/extractor.py) and
the Organise stage ``timeline_from_pages`` (src/organise/timeline_pages.py). Each model item is checked by code
(``clean_item``: subject resolves, kind known, date grammar, text length); nothing reads prose. Model writes are
unconfirmed; untrusted when the run read outside content. Each tool change = one vault job + one undo run.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.tools.utils import invalid_args, tool_args, tool_ok

logger = logging.getLogger(__name__)

TOOL = "manage_timeline"
READ_ACTIONS = frozenset({"list"})
WRITE_ACTIONS = frozenset({"add", "update", "remove", "set_status", "schedule", "unschedule"})
ACTIONS = READ_ACTIONS | WRITE_ACTIONS
SUBJECT_TYPES = C.TIMELINE_SUBJECT_TYPES
_EDIT_FIELDS = ("kind", "when", "end", "approx", "rel", "text")


class TimelineInputError(ValueError):
    """A model item or call that fails the checks; message is model-ready."""


class TimelineArgsError(TimelineInputError):
    """Bad field in the call itself (shape, enum, format); raised before anything is read or written."""


# ── checks (shared by every model writer) ─────────────────────────────────

def _flat(value: Any) -> str:
    return " ".join(str(value or "").split())


def _date(value: Any, what: str) -> str:
    from src.timeline import dates
    text = _flat(value)
    norm = dates.normalise(text)
    if norm is None:
        raise TimelineArgsError(f"{what} {text!r} is not a date: YYYY, YYYY-Qn, YYYY-MM or YYYY-MM-DD.")
    return norm


def resolve_subject(owner, raw: Any, *, write: bool = False):
    """``{type, ref}`` -> the store's Subject (``write``: one ``owner`` may change); raises TimelineInputError
    when it names nothing, several things or something read-only. Names match exactly (structural)."""
    from src.timeline import store as tl
    if isinstance(raw, tl.Subject):
        return raw
    if not isinstance(raw, dict):
        raise TimelineArgsError("subject must be {type, ref}.")
    kind = _flat(raw.get("type")).lower()
    ref = _flat(raw.get("ref") or raw.get("id")).strip("[]").removeprefix("id=").strip()
    if kind not in SUBJECT_TYPES:
        raise TimelineArgsError(f"subject type must be one of {', '.join(SUBJECT_TYPES)}.")
    if not ref:
        raise TimelineArgsError("subject needs ref.")
    if kind == "page":
        try:
            return tl.resolve(owner, {"type": kind, "id": ref}, write=write)
        except tl.TimelineError:
            pass
    sid = _entity_id(owner, ref) if kind == "entity" else _page_id(owner, ref) if kind == "page" else ref
    try:
        return tl.resolve(owner, {"type": kind, "id": sid}, write=write)
    except tl.TimelineError as exc:
        raise TimelineInputError(f"{kind} {ref!r}: {exc}")


def _entity_id(owner, ref: str) -> str:
    from src.entities import store as es
    try:
        return es.get_entity(owner, ref)["id"]
    except Exception:
        pass
    matches = es.find_by_name(owner, ref)
    if len(matches) == 1:
        return matches[0]["id"]
    if matches:
        listed = "; ".join(f"{m.get('name')} [id={m['id']}]" for m in matches[:6])
        raise TimelineInputError(f"several entities are named {ref!r}: {listed}; pass the id.")
    raise TimelineInputError(f"no entity {ref!r} (pass its id or exact name).")


def _page_id(owner, ref: str) -> str:
    from src.vault import knowledge as vk, store as vs
    key = {"target": ref}
    try:
        located = vk.locate(owner, key, required=False)
    except vs.VaultError as exc:
        raise TimelineInputError(f"page {ref!r}: {exc}")
    if not located or not located[1]:
        raise TimelineInputError(f"no wiki page {ref!r}.")
    return located[1]


def clean_entry(raw: Dict[str, Any], *, partial: bool = False) -> Dict[str, Any]:
    """Model fields -> entry fields; ``partial`` (update) checks only the fields given."""
    out: Dict[str, Any] = {}
    if not partial or "kind" in raw:
        kind = _flat(raw.get("kind") or "event").lower()
        if kind not in C.TIMELINE_KINDS:
            raise TimelineArgsError(f"kind must be one of {', '.join(C.TIMELINE_KINDS)}.")
        out["kind"] = kind
    if not partial or "when" in raw:
        out["when"] = _date(raw.get("when"), "when")
    if raw.get("end") not in (None, ""):
        out["end"] = _date(raw.get("end"), "end")
    elif partial and "end" in raw:
        out["end"] = ""
    if "approx" in raw:
        out["approx"] = raw.get("approx") is True
    if not partial or "rel" in raw:
        rel = _flat(raw.get("rel") or "at").lower()
        if rel not in C.TIMELINE_RELS:
            raise TimelineArgsError(f"rel must be one of {', '.join(C.TIMELINE_RELS)}.")
        out["rel"] = rel
    if not partial or "text" in raw:
        text = _flat(raw.get("text")).replace("<!--", "").replace("-->", "")
        if len(text) < 3:
            raise TimelineArgsError("text must be one short line.")
        if len(text) > C.TIMELINE_TEXT_CHARS:
            raise TimelineArgsError(f"text is over {C.TIMELINE_TEXT_CHARS} characters; one short line.")
        out["text"] = text
    status = _flat(raw.get("status")).lower()
    if status:
        if status not in C.TIMELINE_STATUSES:
            raise TimelineArgsError(f"status must be one of {', '.join(C.TIMELINE_STATUSES)}.")
        if out.get("kind", C.TIMELINE_STATUS_KINDS[0]) not in C.TIMELINE_STATUS_KINDS:
            raise TimelineArgsError("status is for goals and deadlines only.")
        out["status"] = status
    elif not partial and out.get("kind") in C.TIMELINE_STATUS_KINDS:
        out["status"] = "open"
    return out


def clean_item(owner, raw: Any, *, subject: Any = None) -> Tuple[Any, Dict[str, Any]]:
    """One model item ``{subject?, kind, when, end?, approx?, rel?, text}`` -> (Subject, entry).
    ``subject`` given = the item's own subject is ignored (a page's stage writes onto that page)."""
    if not isinstance(raw, dict):
        raise TimelineArgsError("item must be an object.")
    entry = clean_entry(raw)
    return resolve_subject(owner, subject if subject is not None else raw.get("subject"), write=True), entry


def _page_level(subj, trusted: bool) -> Optional[str]:
    """Vault trust level a model write pins: untrusted = generated; trusted = the page's own (never raised)."""
    from src.vault import trust as vault_trust
    if not trusted:
        return vault_trust.GENERATED
    if not subj.page:
        return None
    return vault_trust.page_level(subj.v_owner, subj.page["id"], subj.page.get("hash"))


def write_items(owner, items: List[Any], *, source: str, trusted: bool, subject: Any = None, limit: int = 0,
                job: Optional[str] = None, reason: str = "timeline", backed=None) -> Dict[str, Any]:
    """Model items -> unconfirmed entries, each a system write (``job`` = one Undo); ``backed(text)`` True = the
    user's own words state it: written confirmed. Returns {added, repeats, dropped, reasons, ids, entries}; never
    raises."""
    from src.timeline import store as tl
    from src.vault import history as vault_history
    out: Dict[str, Any] = {"added": 0, "repeats": 0, "dropped": 0, "reasons": [], "ids": [], "entries": []}
    for raw in list(items or []):
        if limit and out["added"] >= limit:
            out["dropped"] += 1
            out["reasons"].append("over the per-pass limit")
            continue
        try:
            subj, entry = clean_item(owner, raw, subject=subject)
        except TimelineInputError as exc:
            out["dropped"] += 1
            out["reasons"].append(str(exc))
            continue
        try:
            with vault_history.actor("system", job=job, reason=reason, trust=_page_level(subj, trusted)):
                sure = bool(trusted and backed is not None and backed(entry.get("text")))
                got = tl.add(owner, subj, entry, source=source, confirmed=sure, trusted=trusted)
        except Exception as exc:
            logger.warning("timeline item not written: %s", exc)
            out["dropped"] += 1
            out["reasons"].append(f"not written ({exc})"[:200])
            continue
        if _is_repeat(got):
            out["repeats"] += 1
        else:
            out["added"] += 1
            if isinstance(got, dict) and got.get("id"):
                out["ids"].append(got["id"])
                out["entries"].append({**got, "subject": {"type": subj.type, "id": subj.id,
                                                          "title": getattr(subj, "title", "") or ""}})
    return out


def _is_repeat(got: Any) -> bool:
    return isinstance(got, dict) and got.get("added") is False


# ── tool ──────────────────────────────────────────────────────────────────

def _session_source(session_id: Optional[str]) -> str:
    sid = _flat(session_id)
    return f"chat:{sid}"[:80] if sid else "agent"


def _run_trusted() -> bool:
    """Agent write after outside content (or no bound run) = untrusted; fails closed."""
    try:
        from src.vault import trust as vault_trust
        return vault_trust.run_taint() is False
    except Exception:
        return False


def _entry_line(e: Dict[str, Any], *, subject: bool = False) -> str:
    bits = [str(e.get("label") or e.get("when") or "?"), str(e.get("kind") or "event")]
    if e.get("status"):
        bits.append(str(e["status"]))
    if e.get("overdue"):
        bits.append("overdue")
    if subject and isinstance(e.get("subject"), dict):
        s = e["subject"]
        bits.append(f"{s.get('type')} {_flat(s.get('title'))[:60]!r} [{s.get('id')}]")
    if e.get("origin") == "derived":
        bits.append(f"derived from {e.get('source_label') or e.get('source') or '?'}, read-only")
    else:
        if not e.get("confirmed"):
            bits.append("unconfirmed")
        if e.get("trusted") is False:
            bits.append("from outside content")
    head = f"id={e['id']} · " if e.get("id") and e.get("origin") != "derived" else ""
    return f"- {head}{' · '.join(bits)}: {_flat(e.get('text'))}"


def _rollup_line(r: Dict[str, Any]) -> str:
    bits = [f"{r.get('count', 0)} items"]
    if r.get("overdue"):
        bits.append(f"{r['overdue']} overdue")
    nxt = r.get("next") if isinstance(r.get("next"), dict) else None
    if nxt:
        bits.append(f"next {_flat(nxt.get('due'))} {_flat(nxt.get('title'))[:80]}".rstrip())
    return f"- {r.get('label') or r.get('key')}: {', '.join(bits)}"


def _shown(text: str, shown: List[Dict[str, Any]], **extra) -> Dict[str, Any]:
    outside = any(e.get("trusted") is False for e in shown)
    return tool_ok(text, trust="untrusted" if outside else "own", **extra)


def _list(owner, args: Dict[str, Any]) -> Dict[str, Any]:
    from src.timeline import store as tl
    if args.get("subject") in (None, "", {}):
        days = int(args.get("days") or C.TIMELINE_UPCOMING_DAYS)
        days = max(1, min(days, C.TIMELINE_UPCOMING_MAX_DAYS))
        entries = list((tl.upcoming(owner, days=days) or {}).get("entries") or [])
        lines = [f"Open goals and deadlines, next {days} days (overdue first):"]
        lines += [_entry_line(e, subject=True) for e in sorted(entries, key=lambda e: not e.get("overdue"))]
        return _shown("\n".join(lines) if entries else f"No open goals or deadlines in the next {days} days.",
                      entries, entries=len(entries))
    subj = resolve_subject(owner, args.get("subject"))
    data = tl.read(owner, subj) or {}
    entries = list(data.get("entries") or [])
    rollups = list(data.get("rollups") or [])
    lines = [f"Timeline of {subj.type} {subj.title!r} [{subj.id}]{'' if subj.writable else ' (read-only)'}:"]
    lines += [_entry_line(e) for e in entries] or ["(no entries)"]
    if rollups:
        lines.append("Roll-ups (dated items in their home; manage there):")
        lines += [_rollup_line(r) for r in rollups]
    return _shown("\n".join(lines), entries, entries=len(entries))


def _mine(tl_id: str) -> Dict[str, Any]:
    """Model edit of a page entry: unconfirmed again, trust of this run (a memory's dates have neither)."""
    return {} if tl_id.startswith("mem:") else {"confirmed": False, "trusted": _run_trusted()}


def _write(owner, action: str, args: Dict[str, Any], session_id: Optional[str]) -> Dict[str, Any]:
    """One change; returns {text, label}. Raises TimelineInputError / store errors."""
    from src.timeline import store as tl
    if action == "add":
        subj, entry = clean_item(owner, args)
        got = tl.add(owner, subj, entry, source=_session_source(session_id), confirmed=False,
                     trusted=_run_trusted())
        if _is_repeat(got):
            return {"text": f"Already on the timeline of {subj.title!r}; nothing added.", "unchanged": True}
        return {"text": f"Added to the timeline of {subj.type} {subj.title!r} (unconfirmed): id={got.get('id')} · "
                        f"{got.get('label') or entry['when']} · {entry['kind']}: {got.get('text') or entry['text']}",
                "label": subj.title or subj.id}
    tl_id = _flat(args.get("id")).removeprefix("id=").removeprefix("tl=")
    if not tl_id:
        raise TimelineArgsError(f"{action} needs id (from list).")
    if action == "remove":
        tl.remove(owner, tl_id)
        return {"text": f"Removed timeline entry {tl_id}.", "label": tl_id}
    if action == "set_status":
        status = _flat(args.get("status")).lower()
        if status not in C.TIMELINE_STATUSES:
            raise TimelineArgsError(f"status must be one of {', '.join(C.TIMELINE_STATUSES)}.")
        tl.update(owner, tl_id, status=status, **_mine(tl_id))
        return {"text": f"Timeline entry {tl_id} is now {status} (unconfirmed).", "label": tl_id}
    fields = clean_entry({k: args[k] for k in _EDIT_FIELDS if k in args}, partial=True)
    if not fields:
        raise TimelineArgsError(f"update needs at least one of {', '.join(_EDIT_FIELDS)}.")
    tl.update(owner, tl_id, **fields, **_mine(tl_id))
    return {"text": f"Changed timeline entry {tl_id} (unconfirmed): {', '.join(sorted(fields))}.",
            "label": tl_id}


_TIME = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")


def _mirror_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return _flat(value).lower() in ("true", "on", "yes", "1")


async def schedule(owner, tl_id: str, *, mirror: bool = False, time: Any = None) -> Dict[str, Any]:
    """Task for an exactly dated entry in the Outis-only "Timeline" list (``time`` HH:MM = timed). Already
    scheduled = its due (and mirror) follow. Returns {text, task_id, created, label}."""
    from src.tasks import store as task_store
    from src.timeline import store as tl, task_links
    from src.tools.impl import todos
    entry = await asyncio.to_thread(tl.get_entry, owner, tl_id)
    if not task_links.exact_day(entry.get("when")):
        raise TimelineInputError(
            f"Entry {tl_id} is dated {entry.get('label') or entry.get('when')}, not an exact day: only an entry dated "
            "YYYY-MM-DD becomes a task, and vague dates (year, quarter, month) are never mirrored to TickTick. "
            "Ask the user for the exact day, update the entry's when, then schedule.")
    at = _flat(time)
    if at and not _TIME.match(at):
        raise TimelineArgsError("time must be HH:MM (24 h).")
    when = entry["when"] + (f" {at}" if at else "")
    towner = task_store.task_owner(owner or None)
    have = await asyncio.to_thread(task_links.linked_task, owner, tl_id)
    extra = {"mirror": "on"} if mirror else {}
    if have:
        res = await todos.run_task_action(json.dumps({"action": "update", "id": have["id"], "due": when, **extra}),
                                          towner)
        if res.get("error"):
            raise TimelineInputError(str(res["error"]))
        return {"text": f"Rescheduled task {have['id'][:8]} to {when}"
                        + (" (mirrored to TickTick)" if mirror else "") + f": {entry['text']}",
                "task_id": have["id"], "created": False, "label": tl_id}

    def _list_id():
        from core.database import SessionLocal
        with SessionLocal() as db:
            row = task_store.ensure_local_list(db, towner, C.TASK_LIST_TIMELINE)
            db.commit()
            return row.id
    add = {"action": "add", "title": entry["text"][:C.TIMELINE_TEXT_CHARS], "due": when,
           "list": await asyncio.to_thread(_list_id), **extra}
    res = await todos.run_task_action(json.dumps(add), towner)
    if res.get("error") or not res.get("id"):
        raise TimelineInputError(str(res.get("error") or "the task was not made"))
    task_id = res["id"]
    try:
        await asyncio.to_thread(task_links.set_link, owner, task_id, entry)
    except Exception:
        await todos.run_task_action(json.dumps({"action": "delete", "id": task_id}), towner)
        raise
    return {"text": f"Scheduled {when} as task {task_id[:8]} in Tasks > {C.TASK_LIST_TIMELINE} (Outis only"
                    + (", mirrored to TickTick" if mirror else "") + f"): {entry['text']}",
            "task_id": task_id, "created": True, "label": tl_id}


async def unschedule(owner, tl_id: str) -> Dict[str, Any]:
    """The entry's task to the Trash (its TickTick copy goes too); the entry stays."""
    from src.tasks import store as task_store
    from src.timeline import task_links
    from src.tools.impl import todos
    have = await asyncio.to_thread(task_links.linked_task, owner, tl_id)
    if not have:
        raise TimelineInputError(f"Entry {tl_id} has no scheduled task.")
    res = await todos.run_task_action(json.dumps({"action": "delete", "id": have["id"]}),
                                      task_store.task_owner(owner or None))
    if res.get("error"):
        raise TimelineInputError(str(res["error"]))
    return {"text": f"Unscheduled entry {tl_id} (task {have['id'][:8]} in Trash).", "task_id": have["id"],
            "label": tl_id}


async def run_change(owner, action: str, args: Dict[str, Any], session_id: Optional[str]) -> Dict[str, Any]:
    """One change under its own vault job + undo run; {text, undo keys...}."""
    from src.data import bulk_tidy
    from src.tools import list_forms
    run_id = bulk_tidy._new_run_id()
    steps = []
    with bulk_tidy._vault_run(run_id, f"timeline {action}"):
        if action in ("schedule", "unschedule"):
            tl_id = _flat(args.get("id")).removeprefix("id=").removeprefix("tl=")
            if not tl_id:
                raise TimelineArgsError(f"{action} needs id (from list).")
            if action == "schedule":
                out = await schedule(owner, tl_id, mirror=_mirror_flag(args.get("mirror")), time=args.get("time"))
                if out.get("created"):
                    steps.append({"op": "discard", "source": "tasks", "id": out["task_id"]})
            else:
                out = await unschedule(owner, tl_id)
                steps.append({"op": "trash", "source": "tasks", "id": out["task_id"]})
        else:
            out = await asyncio.to_thread(_write, owner, action, args, session_id)
            if action in ("set_status", "update"):
                from src.timeline import task_links
                await asyncio.to_thread(task_links.sync, owner)
    if out.get("unchanged"):
        return {"text": out["text"]}
    undo = list_forms.single_undo(TOOL, action, out.get("label") or action, steps, owner=owner, run_id=run_id,
                                  vault_job=True)
    return {"text": out["text"], **undo}


def _known_error(exc: Exception) -> bool:
    try:
        from src.timeline import store as tl
        errors = tuple(e for e in (getattr(tl, "TimelineError", None),) if isinstance(e, type))
    except Exception:
        errors = ()
    from src.vault import store as vs
    return isinstance(exc, (TimelineInputError, vs.VaultError) + errors)


async def do_manage_timeline(content: str, owner: Optional[str] = None,
                             session_id: Optional[str] = None) -> Dict[str, Any]:
    try:
        args = tool_args(content)
    except ValueError as exc:
        return {"error": str(exc), "exit_code": 1}
    undo = _flat(args.get("undo"))
    if undo:
        from src.tools import list_forms
        return await asyncio.to_thread(list_forms.undo, owner, undo)
    action = _flat(args.get("action") or "list").replace("-", "_").lower()
    if action not in ACTIONS:
        return invalid_args(f"Unknown action: {action}. {TOOL} actions: {', '.join(sorted(ACTIONS))}.")
    try:
        if action == "list":
            return await asyncio.to_thread(_list, owner, args)
        out = await run_change(owner, action, args, session_id)
        text = out.pop("text")
        hint = out.pop("undo_hint", "")
        return {"response": text + ("\n" + hint if hint else ""), "exit_code": 0, "own_data_result": True, **out}
    except TimelineArgsError as exc:
        return invalid_args(str(exc))
    except Exception as exc:
        if _known_error(exc):
            return {"error": str(exc), "exit_code": 1}
        logger.error("%s error: %s", TOOL, exc, exc_info=True)
        return {"error": str(exc) or type(exc).__name__, "exit_code": 1}
