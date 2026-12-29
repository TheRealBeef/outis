"""Built-in automation actions the scheduler runs without an LLM call."""

import logging
from src.constants import LEGACY_MAIL_HEADER_PREFIX, LEGACY_MAIL_ORIGIN, LEGACY_REMINDER_SUBJECT, MAIL_HEADER_PREFIX, MAIL_ORIGIN, REMINDER_SUBJECT_TAG
import os
import json
import re
import time
from datetime import datetime
from typing import Optional, Tuple

from core.platform_compat import IS_WINDOWS, find_bash
from src.automations import action_policy
from src.constants import DATA_DIR, DEEP_RESEARCH_DIR, EMAIL_URGENCY_CACHE_DIR
from src.models.interactive_gate import wait_for_interactive_quiet

logger = logging.getLogger(__name__)


EMAIL_URGENCY_CATEGORY_TAGS = {
    "bills", "receipt", "travel", "calendar", "action-needed",
}


def _heuristic_email_urgency_verdict(
    item: dict,
    *,
    triage_version: int,
    category_tags=None,
) -> dict:
    """Conservative non-LLM email triage. Receipts never urgent."""
    category_tags = set(category_tags or EMAIL_URGENCY_CATEGORY_TAGS)
    blob = (
        f"{item.get('headers','')}\n{item.get('from','')}\n"
        f"{item.get('subject','')}\n{item.get('body','')}"
    ).lower()
    response_tags = []
    type_candidates = []

    def add_response(tag: str):
        if tag in category_tags and tag not in response_tags:
            response_tags.append(tag)

    def add_type(tag: str):
        if tag in category_tags and tag not in type_candidates:
            type_candidates.append(tag)

    bulkish = bool(re.search(
        r"\b(list-unsubscribe|list-id|mailchimp|mailchimpapp|view this email in your browser|unsubscribe|newsletter|digest|precedence:\s*bulk)\b",
        blob,
    ))
    marketingish = bool(re.search(
        r"\b(advertisement|sponsored|promo|promotion|sale|discount|offer|limited time|deal|coupon|shop now|buy now|membership|rewards?)\b",
        blob,
    ))
    receiptish = bool(re.search(
        r"\b(receipt|order|注文|payment confirmation|delivery|shipment|tracking|お届け|購入)\b",
        blob,
    ))
    billish = bool(re.search(
        r"\b(bill|billing|amount due|overdue|pay by|payment due|subscription could not be renewed)\b",
        blob,
    ))
    legalish = bool(re.search(
        r"\b(court|charge|legal|lawyer|solicitor|claim|judgment|registration fee|debt)\b",
        blob,
    ))

    if bulkish or marketingish:
        add_type("newsletter")
    if receiptish:
        add_type("receipt")
    if billish:
        add_type("bills")
    if legalish:
        add_type("legal")
    if re.search(r"\b(flight|hotel|booking|reservation|itinerary|train|ticket|trip|旅|予約)\b", blob):
        add_type("travel")
    if re.search(r"\b(ticket|case|support|helpdesk|request)\b", blob):
        add_type("support")
    if re.search(r"\b(meeting|appointment|calendar|invite|event|schedule|予定|保育園|連絡帳)\b", blob):
        add_response("calendar")

    explicit_action = bool(re.search(
        r"\b(action required|required action|please reply|please respond|deadline|by \d{1,2} |"
        r"submit|sign|confirm|approval|waiting outside|locked out|can't get in|cannot get in)\b",
        blob,
    ))
    consequence_action = bool(re.search(
        r"\b(pay within|pay by|payment due|amount due|overdue|final notice|past due|"
        r"subscription could not be renewed|debt|court|legal|lawyer|solicitor|claim|judgment)\b",
        blob,
    ))
    if explicit_action or consequence_action:
        add_response("action-needed")

    type_priority = ("bills", "receipt", "travel")
    tags = [*response_tags]
    for type_tag in type_priority:
        if type_tag in type_candidates and type_tag not in tags:
            tags.append(type_tag)
        if len(tags) >= len(response_tags) + 2:
            break

    score = 0
    reason = "categorized by email metadata"
    if "action-needed" in response_tags:
        score = 2
        reason = "action likely needed"
    if re.search(r"\b(urgent|immediately|final notice|locked out|waiting outside|can't get in|cannot get in)\b", blob):
        score = 3
        reason = "urgent wording"
    if (bulkish or marketingish) and score < 2:
        score = 0
        reason = "bulk marketing/newsletter"

    _from_raw = item.get("from", "") or ""
    if "<" in _from_raw:
        _from_short = _from_raw.split("<", 1)[0].strip().strip('"') or _from_raw
    else:
        _from_short = _from_raw
    return {
        "score": max(0, min(3, score)),
        "tags": tags[:4],
        "spam": False,
        "reason": reason,
        "subject": (item.get("subject") or "")[:200],
        "from": _from_short[:120],
        "triage_version": triage_version,
        "message_id": (item.get("message_id") or "").strip(),
        "unread": bool(item.get("unread")),
        "ts": time.time(),
    }


def _read_email_urgency_state(state_path):
    """Read one atomic urgency checkpoint; tolerates legacy shape."""
    from pathlib import Path

    state_path = Path(state_path)
    try:
        state = (
            json.loads(state_path.read_text(encoding="utf-8"))
            if state_path.exists()
            else {}
        )
    except Exception:
        return {}
    return state if isinstance(state, dict) else {}


def _email_urgency_account_generations(state):
    """Normalized per-account checkpoint / complete generations. Missing = gen zero."""
    raw = state.get("account_generations", {}) if isinstance(state, dict) else {}
    if not isinstance(raw, dict):
        return {}

    generations = {}
    for account_id, value in raw.items():
        if isinstance(value, dict):
            checkpoint = value.get("checkpoint", 0)
            complete = value.get("complete", 0)
        else:
            checkpoint = value
            complete = value
        try:
            checkpoint = max(0, int(checkpoint))
        except (TypeError, ValueError):
            checkpoint = 0
        try:
            complete = max(0, int(complete))
        except (TypeError, ValueError):
            complete = 0
        generations[str(account_id)] = {
            "checkpoint": checkpoint,
            "complete": complete,
        }
    return generations


def _email_urgency_string_set(value):
    if not isinstance(value, (list, tuple, set, frozenset)):
        return set()
    return {str(item) for item in value if isinstance(item, (str, int))}


def _acquire_email_urgency_state_lock(
    state_path,
    lock_db_path,
    cancel_event,
    timeout_seconds=120,
):
    """Cross-process urgency lock, without blocking app loop."""
    import sqlite3
    import time
    from pathlib import Path

    state_path = Path(state_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout_seconds

    while not cancel_event.is_set():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise sqlite3.OperationalError("timed out waiting for urgency state lock")
        conn = sqlite3.connect(
            str(lock_db_path),
            timeout=min(0.25, max(0.01, remaining)),
            check_same_thread=False,
        )
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            conn.close()
            if "locked" not in str(exc).lower():
                raise
            cancel_event.wait(min(0.05, max(0.0, remaining)))
            continue
        except BaseException:
            conn.close()
            raise

        if cancel_event.is_set():
            conn.rollback()
            conn.close()
            return None, None
        return conn, _read_email_urgency_state(state_path)

    return None, None


def _close_email_urgency_state_lock(conn):
    if conn is None:
        return
    try:
        try:
            conn.rollback()
        except Exception:
            pass
    finally:
        conn.close()


def _commit_email_urgency_state(conn, state_path, next_state):
    """Publish JSON atomically before releasing SQLite write lock."""
    import uuid
    from pathlib import Path

    state_path = Path(state_path)
    temp_path = state_path.with_name(
        f".{state_path.name}.{uuid.uuid4().hex}.tmp"
    )
    try:
        temp_path.write_text(json.dumps(next_state), encoding="utf-8")
        temp_path.replace(state_path)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        temp_path.unlink(missing_ok=True)
        conn.close()


async def _run_email_urgency_state_transaction(
    state_path,
    lock_db_path,
    operation,
):
    """Serialize one urgency decision; ``operation`` awaited on caller's loop.

    Only lock acquisition in worker thread. Cancel rolls back, never publishes.
    """
    import asyncio
    import threading

    loop = asyncio.get_running_loop()
    cancel_event = threading.Event()
    acquire_future = loop.run_in_executor(
        None,
        _acquire_email_urgency_state_lock,
        state_path,
        lock_db_path,
        cancel_event,
    )
    try:
        conn, prior = await asyncio.shield(acquire_future)
    except asyncio.CancelledError as cancelled:
        cancel_event.set()
        while True:
            try:
                conn, _prior = await asyncio.shield(acquire_future)
                break
            except asyncio.CancelledError:
                continue
            except Exception:
                conn = None
                break
        _close_email_urgency_state_lock(conn)
        raise cancelled

    if conn is None:
        raise asyncio.CancelledError

    try:
        result, next_state = await operation(prior)
        try:
            _commit_email_urgency_state(conn, state_path, next_state)
        finally:
            conn = None
        return result
    except BaseException:
        _close_email_urgency_state_lock(conn)
        raise


def _email_urgency_account_key(message_key):
    return str(message_key).split(":", 1)[0]


def _email_urgency_payload_account_ids(state):
    """Account IDs still owning user-visible urgency payload."""
    if not isinstance(state, dict):
        return set()

    per_uid = state.get("per_uid", {})
    per_uid_keys = per_uid if isinstance(per_uid, dict) else {}
    return {
        _email_urgency_account_key(key) for key in per_uid_keys
    } | {
        _email_urgency_account_key(key)
        for key in _email_urgency_string_set(state.get("notified_uids", []))
    }


def _email_urgency_known_account_ids(state):
    """Payload owners plus generation-only active / retired markers."""
    return _email_urgency_payload_account_ids(state) | set(
        _email_urgency_account_generations(state)
    )


def _email_urgency_stale_accounts(
    prior,
    base_account_generations,
    account_ids,
):
    prior_generations = _email_urgency_account_generations(prior)
    base_generations = _email_urgency_account_generations(
        {"account_generations": base_account_generations}
    )
    return {
        str(account_id)
        for account_id in account_ids
        if prior_generations.get(str(account_id), {}).get("checkpoint", 0)
        != base_generations.get(str(account_id), {}).get("checkpoint", 0)
    }


def _merge_email_urgency_state(
    prior,
    *,
    owner,
    per_uid_scores,
    notified_uids,
    all_unread_keys,
    fully_scanned_account_ids,
    base_account_generations,
    timestamp,
    retired_account_ids=(),
    base_payload_account_ids=(),
    known_account_ids=(),
):
    """Merge scan; older snapshot never erases newer facts."""
    prior_per_uid = prior.get("per_uid", {})
    if not isinstance(prior_per_uid, dict):
        prior_per_uid = {}
    complete = {str(account_id) for account_id in fully_scanned_account_ids}
    prior_generations = _email_urgency_account_generations(prior)
    retire_requested = {str(account_id) for account_id in retired_account_ids}
    observed_accounts = {
        _email_urgency_account_key(key) for key in per_uid_scores
    } | complete | retire_requested
    stale_accounts = _email_urgency_stale_accounts(
        prior,
        base_account_generations,
        observed_accounts,
    )
    prior_payload_accounts = _email_urgency_payload_account_ids(prior)
    base_payload_accounts = {
        str(account_id) for account_id in base_payload_account_ids
    }
    retired_accounts = {
        account_id
        for account_id in retire_requested - stale_accounts
        if not (
            account_id in prior_payload_accounts
            and account_id not in base_payload_accounts
        )
    }
    fresh_complete = complete - stale_accounts - retired_accounts
    changed_accounts = set(fresh_complete)

    merged_per_uid = {
        key: value
        for key, value in prior_per_uid.items()
        if _email_urgency_account_key(key) not in retired_accounts
    }
    for key in list(merged_per_uid):
        account_id = _email_urgency_account_key(key)
        if account_id in fresh_complete:
            merged_per_uid.pop(key, None)
            changed_accounts.add(account_id)
    for key, value in per_uid_scores.items():
        account_id = _email_urgency_account_key(key)
        if account_id in stale_accounts or account_id in retired_accounts:
            continue
        if merged_per_uid.get(key) != value:
            changed_accounts.add(account_id)
        merged_per_uid[key] = value

    prior_notified = _email_urgency_string_set(prior.get("notified_uids", []))
    merged_notified = {
        key
        for key in prior_notified
        if _email_urgency_account_key(key) not in retired_accounts
    }
    for key in _email_urgency_string_set(notified_uids) - prior_notified:
        account_id = _email_urgency_account_key(key)
        if account_id in stale_accounts or account_id in retired_accounts:
            continue
        merged_notified.add(key)
        changed_accounts.add(account_id)
    for key in list(merged_notified):
        if (
            _email_urgency_account_key(key) in fresh_complete
            and key not in all_unread_keys
        ):
            merged_notified.discard(key)
            changed_accounts.add(_email_urgency_account_key(key))

    next_generations = {
        account_id: dict(value)
        for account_id, value in prior_generations.items()
    }
    for account_id in changed_accounts:
        generation = next_generations.setdefault(
            account_id,
            {"checkpoint": 0, "complete": 0},
        )
        generation["checkpoint"] += 1
        if account_id in fresh_complete:
            generation["complete"] += 1
    for account_id in {str(value) for value in known_account_ids}:
        next_generations.setdefault(
            account_id,
            {"checkpoint": 0, "complete": 0},
        )
    for account_id in retired_accounts:
        generation = next_generations.setdefault(
            account_id,
            {"checkpoint": 0, "complete": 0},
        )
        generation["checkpoint"] += 1

    total_unread = 0
    total_urgent = 0
    max_score = 0
    for value in merged_per_uid.values():
        if not isinstance(value, dict):
            continue
        try:
            score = max(0, min(3, int(value.get("score", 0))))
        except (TypeError, ValueError):
            score = 0
        max_score = max(max_score, score)
        if value.get("unread"):
            total_unread += 1
            if score >= 2:
                total_urgent += 1

    return {
        "ts": timestamp,
        "owner": owner or "",
        "total_unread": total_unread,
        "total_urgent": total_urgent,
        "max_score": max_score,
        "per_uid": merged_per_uid,
        "notified_uids": sorted(merged_notified),
        "account_generations": next_generations,
    }


class AutomationNoop(BaseException):
    """Action found nothing to do; run dropped silently.

    BaseException so actions' ``except Exception`` won't catch it.
    """


class AutomationSkipped(BaseException):
    """Run could not start for a reason outside it (e.g. its chat's project archived): ``skipped`` row with the
    reason, neither a good run nor a failure (streak and alerts untouched)."""


class AutomationUnreachable(AutomationSkipped):
    """A dependency (model host, MCP server, mail server, TickTick) not reached: skipped run; the failure alert
    waits out AUTOMATION_UNREACHABLE_GRACE_MINUTES (scheduler ``_finish_skipped``)."""

    def __init__(self, dependency: str, detail: str = ""):
        super().__init__(f"Skipped: {dependency} not reached" + (f" ({detail})" if detail else ""))
        self.dependency = dependency
        self.detail = detail


class AutomationDeferred(BaseException):
    """Run later without recording skipped run."""

    def __init__(self, reason: str, delay_seconds: int = 20 * 60):
        super().__init__(reason)
        self.reason = reason
        self.delay_seconds = delay_seconds


def _tidy_progress(kwargs, rec):
    """Tidy progress to run and record."""
    say = kwargs.get("progress_cb")
    run_id = kwargs.get("run_id")

    def progress(text: str) -> None:
        from src.data import housekeeping_runs
        try:
            from src.automations.scheduler import note_run_progress
            note_run_progress()
        except Exception:
            pass
        if say:
            say(text)
        housekeeping_runs.save(run_id, rec)
    return progress


async def action_tidy_sessions(owner: str, **kwargs) -> Tuple[str, bool]:
    """Move empty chats to Trash. Manual run also sorts, with Undo."""
    import asyncio
    from src.data import housekeeping_runs
    from src.chat.session_actions import run_auto_sort
    manual = bool((kwargs.get("params") or {}).get("manual"))
    rec = housekeeping_runs.new_record("chats")
    try:
        sort = run_auto_sort(owner, skip_llm=not manual, record=rec,
                             lead_persona=str((kwargs.get("params") or {}).get("persona") or "") or None,
                             progress=_tidy_progress(kwargs, rec))
        result = await (sort if manual else asyncio.wait_for(sort, timeout=60))
    except asyncio.TimeoutError:
        logger.error("tidy_sessions action timed out")
        housekeeping_runs.save(kwargs.get("run_id"), rec)
        return "Chat session tidy timed out", False
    except Exception as e:
        logger.error(f"tidy_sessions action failed: {e}")
        housekeeping_runs.save(kwargs.get("run_id"), rec)
        return str(e), False
    housekeeping_runs.save(kwargs.get("run_id"), rec)
    if not rec["items"] and not manual:
        raise AutomationNoop("no empty chats")
    return result, True


async def action_tidy_documents(owner: str, **kwargs) -> Tuple[str, bool]:
    """Move owner's junk documents to Trash. Undo kept on run."""
    try:
        from src.data import housekeeping_runs
        from src.documents.actions import run_document_tidy
        rec = housekeeping_runs.new_record("documents")
        params = kwargs.get("params") or {}
        sort = bool(params.get("manual") and params.get("sort"))
        try:
            try:
                result = await run_document_tidy(owner, params=params if params.get("manual") else None, record=rec)
            except AutomationNoop:
                if not sort:
                    raise
                result = "No junk documents"
            if sort:
                from src.organise import entry as organise_entry
                try:
                    out = await organise_entry.run_area(owner, "documents", rec,
                                                        progress=_tidy_progress(kwargs, rec))
                    result = f"{result} · {organise_entry.render(out)}"
                except organise_entry.EntryError as exc:
                    result = f"{result} · Organise skipped: {exc}"
        finally:
            housekeeping_runs.save(kwargs.get("run_id"), rec)
        return result, True
    except AutomationNoop:
        raise
    except Exception as e:
        logger.error(f"tidy_documents action failed: {e}")
        return str(e), False


async def action_consolidate_memory(owner: str, **kwargs) -> Tuple[str, bool]:
    """Memory Tidy: merge duplicates, flag conflicts. Undo kept on run."""
    from src.data import housekeeping_runs
    rec = housekeeping_runs.new_record("memory")
    run_id = kwargs.get("run_id")
    try:
        from src.memory import dedupe as memory_dedupe
        from src.models import reindex_job
        from src.constants import DATA_DIR
        from src.memory.store import MemoryManager, MemoryStoreUnreadable

        manager = MemoryManager(DATA_DIR)
        vector = reindex_job._memory_vector

        def _key(value) -> str:
            return (value or "").strip()

        try:
            all_memories = manager.load_all_for_update()
        except MemoryStoreUnreadable as e:
            logger.error("Memory Tidy: store unreadable, nothing changed: %s", e)
            return "Memory store is temporarily unreadable; nothing was changed.", False
        if _key(owner):
            owners = [_key(owner)]
        else:
            owners = sorted({_key(m.get("owner")) for m in all_memories}, key=str)
        mine = [m for m in all_memories if _key(m.get("owner")) in owners and not m.get("archived")]
        if not mine:
            raise AutomationNoop("no memories to consolidate")
        scanned = sum(1 for m in mine if (m.get("text") or "").strip())

        merged = removed = conflicts = unchecked = unreadable = 0
        failed_any = False
        notes: list = []
        from core import run_steps
        for owner_key in owners:
            with run_steps.stage("Duplicates and conflicts", detail=f"{scanned} memories") as _counts:
                try:
                    from src.memory import dedupe_judge
                    report = await memory_dedupe.dedupe_judged(
                        manager, owner_key or None, vector=vector,
                        call=dedupe_judge.model_call(owner_key or None, background=True))
                except MemoryStoreUnreadable as e:
                    logger.error("Memory Tidy: store unreadable, dedupe skipped: %s", e)
                    if "memory store unreadable, dedupe skipped" not in notes:
                        notes.append("memory store unreadable, dedupe skipped")
                    run_steps.error("Memory store unreadable", "dedupe skipped")
                    unreadable += 1
                    continue
                _counts.update({"merged": len(report.get("merged") or []),
                                "removed": int(report.get("removed") or 0),
                                "conflicts": len(report.get("conflicts") or []),
                                "unchecked": int(report.get("unchecked") or 0)})
                if report.get("failed"):
                    run_steps.warn("Some checks failed", report.get("note"))
            items, undo = memory_dedupe.run_changes(owner_key or None, report)
            rec["items"].extend(items)
            rec["undo"].extend(undo)
            merged += len(report.get("merged") or [])
            removed += int(report.get("removed") or 0)
            conflicts += len(report.get("conflicts") or [])
            unchecked += int(report.get("unchecked") or 0)
            if report.get("note") and report["note"] not in notes:
                notes.append(report["note"])
            failed_any = failed_any or bool(report.get("failed"))
        housekeeping_runs.save(run_id, rec)

        note = f" ({'; '.join(notes)})" if notes else ""
        if not (merged or removed or conflicts):
            if failed_any or unreadable:
                return f"Memory Tidy incomplete: scanned {scanned} memories, nothing merged{note}", False
            raise AutomationNoop(f"scanned {scanned} memories, no duplicates{note}")
        text = (f"Checked {scanned} memories: merged {merged} group(s), removed {removed} duplicate(s), "
                f"flagged {conflicts} conflict(s), {unchecked} unchecked")
        if unreadable:
            return f"Memory Tidy incomplete: {unreadable} owner store(s) unreadable. " + text + note, False
        return text + note, True
    except Exception as e:
        logger.error(f"consolidate_memory action failed: {e}")
        housekeeping_runs.save(run_id, rec)
        return str(e), False


async def _run_subprocess(argv, *, shell: bool = False, timeout: int = 120, label: str = "Command") -> Tuple[str, bool]:
    """Scheduled local work consumes request's sealed launch ceiling."""
    from src.tools.runtime.authority import active_request_authority, ExactOperation
    from src.tools.runtime.process_resources import resolve_process_operation, bind_process_operation
    from src.tools.runtime.resources import NativeBackendResource
    from src.tools.impl.subprocess_tools import _run_owned_command
    authority = active_request_authority()
    if authority is None:
        return "Scheduled process launch has no server authority.", False
    if isinstance(argv, list) and argv and argv[0] == "ssh":
        return "Remote scheduled workload requires an exact external backend binding.", False
    command = argv[-1] if isinstance(argv, list) else argv
    operation = ExactOperation.normalize("bash", command)
    if not authority.permits(operation):
        return "Scheduled launch differs from the sealed operation.", False
    try:
        bound = resolve_process_operation(authority, operation, NativeBackendResource("bash"))
        with bind_process_operation(bound):
            result = await _run_owned_command(command, {"owner": authority.owner,
                "session_id": authority.session_id}, tool="bash", timeout=timeout)
        return result.get("output") or result.get("error") or "(no output)", result.get("exit_code") == 0
    except (ValueError, OSError, RuntimeError) as error:
        return str(error), False


async def _run_in_sandbox(script: str, *, timeout: int) -> Tuple[str, bool]:
    """Run scheduled script in sandbox container.

    Authority checked against script itself, not ssh wrapper.
    """
    from src.tools.runtime.authority import active_request_authority, ExactOperation
    from src.tools.runtime.process_resources import resolve_process_operation, bind_process_operation
    from src.tools.runtime.resources import NativeBackendResource
    from src.sandbox.remote_shell import run_remote
    authority = active_request_authority()
    if authority is None:
        return "Scheduled process launch has no server authority.", False
    operation = ExactOperation.normalize("bash", script)
    if not authority.permits(operation):
        return "Scheduled launch differs from the sealed operation.", False
    try:
        bound = resolve_process_operation(authority, operation, NativeBackendResource("bash"))
        with bind_process_operation(bound):
            result = await run_remote(script, tool="bash", timeout=timeout)
    except (ValueError, OSError, RuntimeError) as error:
        return str(error), False
    return result.get("output") or result.get("error") or "(no output)", result.get("exit_code") == 0


async def action_ssh_command(owner: str, command: str = "", host: str = "localhost", **kwargs) -> Tuple[str, bool]:
    """Run shell command locally or via SSH."""
    if not command:
        return "No command specified", False
    if host in ("localhost", "127.0.0.1", "local"):
        if IS_WINDOWS:
            bash = find_bash()
            if bash:
                return await _run_subprocess([bash, "-c", command], timeout=120, label="Command")
            return await _run_subprocess(command, shell=True, timeout=120, label="Command")
        return await _run_subprocess(["bash", "-c", command], timeout=120, label="Command")
    return await _run_subprocess(
        ["ssh", "-o", "ConnectTimeout=10", host, command], timeout=120, label="Command",
    )


async def action_run_script(owner: str, script: str = "", host: str = "", **kwargs) -> Tuple[str, bool]:
    """Run script locally, or via SSH when host configured."""
    if not script:
        return "No script specified", False
    from src.sandbox.remote_shell import remote_target
    if remote_target():
        return await _run_in_sandbox(script, timeout=300)
    target_host = (host or os.getenv("OUTIS_SCRIPT_HOST", "localhost")).strip()
    if target_host in ("", "localhost", "127.0.0.1", "local"):
        if IS_WINDOWS and find_bash():
            return await _run_subprocess([find_bash(), "-c", script], timeout=300, label="Script")
        return await _run_subprocess(script, shell=True, timeout=300, label="Script")
    return await _run_subprocess(["ssh", target_host, script], timeout=300, label="Script")


async def action_run_local(owner: str, script: str = "", **kwargs) -> Tuple[str, bool]:
    """Run script locally (no SSH)."""
    if not script:
        return "No script specified", False
    from src.sandbox.remote_shell import remote_target
    if remote_target():
        return await _run_in_sandbox(script, timeout=300)
    if IS_WINDOWS and find_bash():
        return await _run_subprocess([find_bash(), "-c", script], timeout=300, label="Script")
    return await _run_subprocess(script, shell=True, timeout=300, label="Script")


async def action_tidy_research(owner: str, **kwargs) -> Tuple[str, bool]:
    """Remove broken research files (empty / bad JSON).

    No owner stamp on broken files: admin / single-user only.
    """
    try:
        from pathlib import Path
        import json as _json
        from src.trust.security import owner_is_admin_or_single_user
        research_dir = Path(DEEP_RESEARCH_DIR)
        if not research_dir.exists():
            raise AutomationNoop("no research directory")
        if not owner_is_admin_or_single_user(owner):
            raise AutomationNoop("not permitted to remove unattributable research files")
        files = list(research_dir.glob("*.json"))
        removed = []
        for p in files:
            try:
                txt = p.read_text(encoding="utf-8").strip()
                if not txt:
                    raise ValueError("empty file")
                _json.loads(txt)
            except Exception:
                p.unlink(missing_ok=True)
                removed.append(p.stem[:8])
        if not removed:
            raise AutomationNoop(f"scanned {len(files)} research file(s), none broken")
        return f"Removed {len(removed)} broken research file(s) of {len(files)}", True
    except Exception as e:
        logger.error(f"tidy_research action failed: {e}")
        return str(e), False


def _result_has_work(result: str | None) -> bool:
    """Did email pass process anything? Decides record vs noop."""
    if not isinstance(result, str) or not result:
        return False
    low = result.lower()
    if re.search(
        r"\b(?:processed|summarized|drafted|sent|created|tagged|moved|translated)\s+[1-9]\d*\b",
        low,
    ):
        return True
    if "processed 0" in low or "no new" in low or "nothing to" in low:
        return False
    if low.count(" 0") >= 2 and ("tagged" in low or "moved" in low or "drafted" in low):
        return False
    return True


def _result_is_config_error(result: str | None) -> bool:
    if not isinstance(result, str):
        return False
    low = result.lower()
    return (
        "no model configured" in low
        or "no model endpoint configured" in low
        or "no llm endpoint available" in low
    )


def _email_automation_account_id(kwargs) -> str | None:
    prompt = (kwargs.get("prompt") or "").strip()
    if not prompt:
        return None
    try:
        data = json.loads(prompt)
        if isinstance(data, dict):
            val = data.get("account_id") or data.get("email_account_id")
            return str(val).strip() or None if val else None
    except Exception:
        pass
    for line in prompt.splitlines():
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        if key.strip().lower() in {"account_id", "email_account_id"}:
            return val.strip() or None
    return None


async def action_summarize_emails(owner: str, **kwargs) -> Tuple[str, bool]:
    """One email-summary pass."""
    try:
        from src.mail.pollers import _run_auto_summarize_once
        result = await _run_auto_summarize_once(
            do_summary=True,
            do_reply=False,
            account_id=_email_automation_account_id(kwargs),
            override_url=kwargs.get("endpoint_url"),
            override_model=kwargs.get("model"),
        )
        if _result_is_config_error(result):
            return result, False
        if not _result_has_work(result):
            raise AutomationNoop(f"summarize: {result or 'no new emails'}")
        return result, True
    except Exception as e:
        logger.error(f"summarize_emails action failed: {e}")
        return str(e), False


async def action_draft_email_replies(owner: str, **kwargs) -> Tuple[str, bool]:
    """One AI reply-drafting pass."""
    try:
        from src.mail.pollers import _run_auto_summarize_once
        result = await _run_auto_summarize_once(
            do_summary=False,
            do_reply=True,
            account_id=_email_automation_account_id(kwargs),
            days_back=7,
            progress_cb=kwargs.get("progress_cb"),
            override_url=kwargs.get("endpoint_url"),
            override_model=kwargs.get("model"),
        )
        if _result_is_config_error(result):
            return result, False
        if not _result_has_work(result):
            raise AutomationNoop(f"draft replies: {result or 'no new emails'}")
        return result, True
    except Exception as e:
        logger.error(f"draft_email_replies action failed: {e}")
        return str(e), False


async def action_email_auto_translate(owner: str, **kwargs) -> Tuple[str, bool]:
    """Cache translations of recent foreign-language emails."""
    try:
        import email as _email_mod
        import json as _json
        import re as _re
        import sqlite3 as _sql3
        from datetime import datetime as _dt, timedelta as _td

        from core.database import EmailAccount as _EA, SessionLocal as _SL
        from src.mail.route_helpers import (
            SCHEDULED_DB, _decode_header, _email_cache_owner_clause, _extract_reply, _extract_text,
            _imap_connect, email_translation_body_hash,
        )
        from src.settings.store import load_settings
        from src.models.task_endpoint import task_llm_call_async

        settings = load_settings()
        target_language = (settings.get("email_translate_language") or "English").strip() or "English"
        account_id = _email_automation_account_id(kwargs)
        days_back = 7
        max_process = 5
        try:
            data = _json.loads((kwargs.get("prompt") or "").strip() or "{}")
            if isinstance(data, dict):
                days_back = max(1, min(30, int(data.get("days_back") or days_back)))
                max_process = max(1, min(20, int(data.get("max_process") or max_process)))
        except Exception:
            pass

        db = _SL()
        try:
            from sqlalchemy import and_ as _and, or_ as _or
            q = db.query(_EA).filter(_EA.enabled == True)  # noqa: E712
            if owner:
                unowned = _or(_EA.owner == None, _EA.owner == "")  # noqa: E711
                same_mailbox = _or(_EA.imap_user == owner, _EA.from_address == owner)
                q = q.filter(_or(_EA.owner == owner, _and(unowned, same_mailbox)))
            if account_id:
                q = q.filter(_EA.id == account_id)
            accounts = q.all()
        finally:
            db.close()
        if not accounts:
            raise AutomationNoop("no email accounts configured")

        def _cached(body_hash: str) -> bool:
            c = _sql3.connect(SCHEDULED_DB)
            try:
                owner_clause, owner_params = _email_cache_owner_clause(owner)
                row = c.execute(
                    f"SELECT 1 FROM email_translations "
                    f"WHERE body_hash = ? AND target_language = ? AND {owner_clause} LIMIT 1",
                    (body_hash, target_language, *owner_params),
                ).fetchone()
                return bool(row)
            finally:
                c.close()

        def _store(
            body_hash: str,
            *,
            uid: str,
            folder: str,
            subject: str,
            sender: str,
            translation: str,
            same_language: bool,
            model_used: str,
        ) -> None:
            c = _sql3.connect(SCHEDULED_DB)
            try:
                c.execute("""
                    INSERT OR REPLACE INTO email_translations
                    (body_hash, owner, target_language, uid, folder, subject, sender,
                     translation, same_language, model_used, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    body_hash, owner, target_language, uid, folder, subject, sender,
                    translation, 1 if same_language else 0, model_used, _dt.utcnow().isoformat(),
                ))
                c.commit()
            finally:
                c.close()

        async def _translate(body: str, subject: str, sender: str) -> tuple[str, bool]:
            content = await task_llm_call_async(
                [
                    {
                        "role": "system",
                        "content": (
                            "You translate emails faithfully. Preserve meaning, names, dates, money, addresses, "
                            "bullet structure, and tone. Do not summarize or answer the email. "
                            "Output only the translation between <<<TRANSLATION>>> and <<<END>>>. "
                            "If the email is already primarily in the target language, output exactly "
                            "<<<SAME_LANGUAGE>>>."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Target language: {target_language}\n\n"
                            f"From: {sender}\nSubject: {subject}\n\n{body[:16000]}\n\n"
                            "Translate the email unless it is already primarily in the target language.\n"
                            "Return only:\n<<<TRANSLATION>>>\ntranslated text\n<<<END>>>"
                        ),
                    },
                ],
                owner=owner,
                override_url=kwargs.get("endpoint_url"),
                override_model=kwargs.get("model"),
                temperature=0.2,
                max_tokens=8192,
                timeout=180,
            )
            content = (content or "").strip()
            if "<<<SAME_LANGUAGE>>>" in content:
                return "", True
            marker_open = _re.search(r"<<<\s*TRANSLATION\s*>>>", content, _re.I)
            if marker_open:
                translated_body = content[marker_open.end():]
                marker_close = _re.search(r"<<<\s*END\s*>>>", translated_body, _re.I)
                content = translated_body[:marker_close.start()] if marker_close else translated_body
            else:
                content = _extract_reply(content)
            content = _re.sub(r"<<<\s*(?:TRANSLATION|END)\s*>>>", "", content, flags=_re.I).strip()
            # Don't cache duplicated output from format repair.
            paragraphs = [p.strip() for p in _re.split(r"\n\s*\n", content) if p.strip()]
            if len(paragraphs) >= 2 and paragraphs[-1] == paragraphs[-2]:
                paragraphs.pop()
                content = "\n\n".join(paragraphs)
            elif len(content) > 1 and len(content) % 2 == 0:
                midpoint = len(content) // 2
                if content[:midpoint].strip() == content[midpoint:].strip():
                    content = content[:midpoint].strip()
            return content, False

        since = (_dt.utcnow() - _td(days=days_back)).strftime("%d-%b-%Y")
        examined = 0
        cached = 0
        translated = 0
        same_language = 0
        skipped = 0
        failures = 0
        processed = 0

        for acct in accounts:
            if processed >= max_process:
                break
            imap = None
            try:
                imap = _imap_connect(acct.id, owner=owner)
                imap.select("INBOX", readonly=True)
                status, data = imap.uid("SEARCH", None, f'(SINCE {since})')
                if status != "OK" or not data or not data[0]:
                    continue
                uids = list(reversed(data[0].split()))[:50]
                for uid_b in uids:
                    if processed >= max_process:
                        break
                    uid = uid_b.decode("utf-8", errors="ignore") if isinstance(uid_b, bytes) else str(uid_b)
                    status, msg_data = imap.uid("FETCH", uid, "(RFC822)")
                    if status != "OK" or not msg_data:
                        continue
                    raw = None
                    for part in msg_data:
                        if isinstance(part, tuple) and len(part) > 1:
                            raw = part[1]
                            break
                    if not raw:
                        continue
                    msg = _email_mod.message_from_bytes(raw)
                    subject = _decode_header(msg.get("Subject", ""))
                    sender = _decode_header(msg.get("From", ""))
                    body = (_extract_text(msg) or "").strip()
                    examined += 1
                    if len(body) < 80:
                        skipped += 1
                        continue
                    body_hash = email_translation_body_hash(body)
                    if _cached(body_hash):
                        cached += 1
                        continue
                    translation, is_same_language = await _translate(body, subject, sender)
                    if is_same_language:
                        _store(
                            body_hash,
                            uid=uid,
                            folder="INBOX",
                            subject=subject,
                            sender=sender,
                            translation="",
                            same_language=True,
                            model_used="background-task",
                        )
                        same_language += 1
                        processed += 1
                        continue
                    if not translation:
                        failures += 1
                        continue
                    _store(
                        body_hash,
                        uid=uid,
                        folder="INBOX",
                        subject=subject,
                        sender=sender,
                        translation=translation,
                        same_language=False,
                        model_used="background-task",
                    )
                    translated += 1
                    processed += 1
            except Exception as acct_e:
                failures += 1
                logger.warning(f"email_auto_translate account scan failed for {getattr(acct, 'id', '?')}: {acct_e}")
            finally:
                if imap:
                    try:
                        imap.logout()
                    except Exception:
                        pass

        if translated == 0 and same_language == 0:
            result = (
                f"no uncached foreign-language emails found "
                f"(examined {examined}, cached {cached}, skipped {skipped}, failures {failures})"
            )
            if failures:
                return f"Email Auto Translate failed: {result}", False
            raise AutomationNoop(result)
        return (
            f"Email Auto Translate cached {translated} translation(s), marked {same_language} same-language "
            f"(examined {examined}, already cached {cached}, skipped {skipped}, failures {failures})",
            True,
        )
    except AutomationNoop:
        raise
    except Exception as e:
        logger.error(f"email_auto_translate action failed: {e}")
        return str(e), False


async def action_extract_email_events(owner: str, **kwargs) -> Tuple[str, bool]:
    """Add booking / meeting / event emails to calendar."""
    import asyncio as _aio
    try:
        from src.mail.pollers import _run_auto_summarize_once
        account_id = _email_automation_account_id(kwargs)
        attempts = [
            ("3d window, 3 emails", 3, 3, 240),
            ("3d window, 2 emails", 3, 2, 150),
            ("1d window, 1 email", 1, 1, 90),
        ]
        timed_out = []
        last_result = ""
        for label, days_back, max_process, timeout in attempts:
            try:
                result = await _aio.wait_for(
                    _run_auto_summarize_once(
                        do_summary=False,
                        do_reply=False,
                        do_calendar=True,
                        days_back=days_back,
                        account_id=account_id,
                        max_process=max_process,
                        override_url=kwargs.get("endpoint_url"),
                        override_model=kwargs.get("model"),
                    ),
                    timeout=timeout,
                )
                last_result = result or ""
                if _result_is_config_error(result):
                    return f"{result} ({label})", False
                if _result_has_work(result):
                    suffix = f"{label}" if not timed_out else f"{label}; retried after timeout"
                    return f"{result} ({suffix})", True
                raise AutomationNoop(f"email→calendar: {result or 'no new emails'} ({label})")
            except _aio.TimeoutError:
                timed_out.append(label)
                logger.warning(f"email calendar extraction timed out for {label}; retrying smaller batch")
                continue
        if timed_out:
            raise AutomationNoop(
                "email→calendar: calendar extraction timed out on smaller batches; "
                "will retry on the next scheduled run"
            )
        raise AutomationNoop(f"email→calendar: {last_result or 'no new emails'}")
    except Exception as e:
        logger.error(f"extract_email_events action failed: {e}")
        return str(e), False


_SIG_SKIP_PREFIXES = (
    "noreply", "no-reply", "donotreply", "do-not-reply",
    "mailer-daemon", "notifications", "notification", "bounce",
    "newsletter", "support", "info", "admin",
)


async def action_learn_sender_signatures(owner: str, **kwargs) -> Tuple[str, bool]:
    """LLM learns signature of senders with >=3 recent emails; cached per address."""
    try:
        import sqlite3 as _sql3
        import re as _re
        import email as _email_mod
        import asyncio as _aio
        from datetime import datetime as _dt, timedelta as _td
        from src.mail.route_helpers import _email_cache_owner_clause, _imap_connect, SCHEDULED_DB
        from src.models.llm_core import llm_call_async_with_fallback

        def _pull_headers():
            results = []
            conn = _imap_connect(None, owner=owner)
            try:
                conn.select("INBOX", readonly=True)
                status, data = conn.uid("SEARCH", None, "ALL")
                if status != "OK" or not data or not data[0]:
                    return results
                uids = data[0].split()[-300:][::-1]
                for uid in uids:
                    try:
                        st, msg_data = conn.uid(
                            "FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (FROM)])"
                        )
                        if st != "OK" or not msg_data or not msg_data[0]:
                            continue
                        raw = msg_data[0][1] if isinstance(msg_data[0], tuple) else None
                        if not raw:
                            continue
                        msg = _email_mod.message_from_bytes(raw)
                        from_raw = msg.get("From", "")
                        from_addr = _email_mod.utils.parseaddr(from_raw)[1].lower().strip()
                        if not from_addr or "@" not in from_addr:
                            continue
                        results.append({
                            "uid": uid.decode() if isinstance(uid, bytes) else str(uid),
                            "from_address": from_addr,
                        })
                    except Exception:
                        continue
            finally:
                try: conn.logout()
                except Exception: pass
            return results

        mails = await _aio.to_thread(_pull_headers)
        if not mails:
            return "No emails to scan", True

        by_sender: dict[str, list[dict]] = {}
        for m in mails:
            addr = m["from_address"]
            local = addr.split("@", 1)[0]
            if any(local == p or local.startswith(p) for p in _SIG_SKIP_PREFIXES):
                continue
            if "+" in local or "-noreply" in addr or "-bounces" in addr:
                continue
            by_sender.setdefault(addr, []).append(m)

        try:
            conn = _sql3.connect(SCHEDULED_DB)
            owner_clause, owner_params = _email_cache_owner_clause(owner)
            cached = {
                r[0]: r[1] for r in conn.execute(
                    f"SELECT from_address, last_built_at FROM sender_signatures WHERE {owner_clause}",
                    owner_params,
                ).fetchall()
            }
            conn.close()
        except Exception:
            cached = {}

        cutoff_iso = (_dt.utcnow() - _td(days=30)).isoformat()
        eligible: list[tuple[str, list[dict]]] = []
        for addr, msgs in by_sender.items():
            if len(msgs) < 3:
                continue
            if cached.get(addr, "") > cutoff_iso:
                continue
            eligible.append((addr, msgs[:5]))

        if not eligible:
            return "All sender sigs already cached (or no eligible senders)", True

        from src.models.task_endpoint import resolve_task_candidates
        candidates = resolve_task_candidates(
            owner=owner,
            override_url=kwargs.get("endpoint_url"),
            override_model=kwargs.get("model"),
        )
        if not candidates:
            return "No LLM endpoint available", False
        model = candidates[0][1]

        analyzed = 0
        no_sig = 0
        for addr, msgs in eligible[:20]:

            def _fetch_bodies(_msgs):
                bodies = []
                conn2 = _imap_connect(None, owner=owner)
                try:
                    conn2.select("INBOX", readonly=True)
                    for mm in _msgs:
                        try:
                            st, data = conn2.uid("FETCH", mm["uid"], "(BODY.PEEK[TEXT])")
                            if st != "OK" or not data or not data[0]:
                                continue
                            raw = data[0][1] if isinstance(data[0], tuple) else None
                            if not raw:
                                continue
                            text = raw.decode("utf-8", errors="replace")
                            bodies.append(text[:4000])
                        except Exception:
                            continue
                finally:
                    try: conn2.logout()
                    except Exception: pass
                return bodies

            try:
                bodies = await _aio.to_thread(_fetch_bodies, msgs)
            except Exception as e:
                logger.warning(f"sig learner: fetch bodies failed for {addr}: {e}")
                continue
            if len(bodies) < 2:
                continue

            joined = "\n\n---NEXT EMAIL---\n\n".join(bodies[:5])
            prompt = (
                "You are extracting the literal common SIGNATURE block that "
                "appears at the END of multiple emails from the same sender.\n\n"
                "Return ONLY the exact signature text, verbatim, with original "
                "line breaks preserved. If there is no clear common signature "
                "block across these emails, respond with the single token: "
                "NONE\n\n"
                "INCLUDE: title, company, address, phone, email/url lines, "
                "legal disclaimer block.\n"
                "EXCLUDE: greetings ('Hi', 'Dear'), closing phrases on their "
                "own ('Best regards'), the sender's name on its own line, the "
                "body content, quoted/forwarded threads (lines starting with "
                "'>' or 'On ... wrote:' or 'From: ... Sent:').\n\n"
                f"EMAILS FROM {addr}:\n{joined}"
            )

            try:
                await wait_for_interactive_quiet("sender signature action")
                from src.models.llm_core import helper_call_kwargs
                from src.constants import UI_HELPER_TIMEOUT_SECONDS
                raw = await llm_call_async_with_fallback(
                    candidates,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.0, timeout=UI_HELPER_TIMEOUT_SECONDS,
                    **helper_call_kwargs(600),
                )
                from src.models.text_helpers import strip_helper_reply
                sig = strip_helper_reply(raw).strip()
                sig = _re.sub(r"^```[\w]*\n?", "", sig)
                sig = _re.sub(r"\n?```\s*$", "", sig)
                sig = sig.strip()
            except Exception as e:
                logger.warning(f"sig LLM call failed for {addr}: {e}")
                continue

            if (
                not sig
                or sig.upper().strip().strip(".") == "NONE"
                or len(sig) < 15
                or len(sig) > 3000
            ):
                cached_sig: str | None = None
                no_sig += 1
            else:
                cached_sig = sig

            try:
                conn = _sql3.connect(SCHEDULED_DB)
                owner_value = (owner or "").strip()
                conn.execute(
                    "INSERT OR REPLACE INTO sender_signatures "
                    "(from_address, owner, signature_text, sample_count, last_built_at, model_used, source) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (addr, owner_value, cached_sig, len(bodies), _dt.utcnow().isoformat(), model, "llm"),
                )
                conn.commit()
                conn.close()
                analyzed += 1
            except Exception as e:
                logger.warning(f"sig cache write failed for {addr}: {e}")

        return f"Learned sigs: {analyzed - no_sig} found, {no_sig} no-sig, of {len(eligible)} eligible", True
    except Exception as e:
        logger.error(f"learn_sender_signatures failed: {e}")
        return str(e), False


async def action_daily_brief(owner: str, **kwargs) -> Tuple[str, bool]:
    """Morning digest: today's events, unread count + top senders, active todos."""
    try:
        from datetime import datetime as _dt, timedelta as _td
        import json as _json

        from core.database import SessionLocal
        from src.mail.route_helpers import _imap_connect, _decode_header

        from datetime import timezone as _tz
        from src.tools.impl.calendar import agenda_text
        from src.settings.user_time import user_timezone
        _view_tz = user_timezone()
        today = _dt.now(_view_tz).replace(hour=0, minute=0, second=0, microsecond=0)
        tomorrow = today + _td(days=1)
        try:
            try:
                from core.auth import shared_auth
            except ImportError:
                from core.auth import AuthManager as shared_auth
            _allow_null = not shared_auth().is_configured
        except Exception:
            _allow_null = False
        with SessionLocal() as db:
            agenda, _tasks, _events = agenda_text(
                db, owner, today.astimezone(_tz.utc).replace(tzinfo=None),
                tomorrow.astimezone(_tz.utc).replace(tzinfo=None), viewer_tz=_view_tz)
            has_agenda = bool(_tasks or _events)

        unread_count = 0
        recent_subjects: list[tuple[str, str]] = []
        try:
            import email as _email
            conn = _imap_connect(None, owner=owner or "")
            try:
                conn.select("INBOX", readonly=True)
                status, data = conn.uid("SEARCH", None, "UNSEEN")
                uids = (data[0].split() if status == "OK" and data and data[0] else [])
                unread_count = len(uids)
                for uid in uids[-5:][::-1]:
                    try:
                        _, msg_data = conn.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
                        if not msg_data or not msg_data[0]:
                            continue
                        hdr = msg_data[0][1] if isinstance(msg_data[0], tuple) else msg_data[0]
                        parsed = _email.message_from_bytes(hdr)
                        subject = _decode_header(parsed.get("Subject") or "") or "(no subject)"
                        from_raw = _decode_header(parsed.get("From") or "") or "?"
                        if "<" in from_raw:
                            name = from_raw.split("<", 1)[0].strip().strip('"') or from_raw
                        else:
                            name = from_raw
                        recent_subjects.append((name, subject))
                    except Exception as fe:
                        logger.debug(f"daily_brief: header fetch for uid {uid} failed: {fe}")
            finally:
                try: conn.logout()
                except Exception: pass
        except Exception as ee:
            logger.debug(f"daily_brief: email fetch failed: {ee}")

        from core.timefmt import label_date
        date_label = label_date(today.date())

        plain = [f"Daily brief — {date_label}", ""]
        if has_agenda:
            plain.append("Calendar:")
            plain.extend("  " + line for line in agenda.splitlines()[1:])
            plain.append("")
        else:
            plain.append("Calendar: nothing scheduled.")
            plain.append("")

        plain.append(f"Email: {unread_count} unread")
        for sender, subj in recent_subjects:
            plain.append(f"  · {sender} — {subj}")

        plain_body = "\n".join(plain)

        return plain_body, True
    except Exception as e:
        logger.error(f"daily_brief action failed: {e}")
        return str(e), False


async def action_test_skills(owner: str, **kwargs) -> Tuple[str, bool]:
    """Test every skill: agent run + LLM judge. Advisory: writes set_audit only."""
    try:
        from src.skills.store import SkillsManager
        from src.constants import DATA_DIR
        from src.skills.routes import _run_skill_test_once, _skill_test_task

        if not owner:
            return "test_skills requires an owner on the automation — refusing to run without scope.", False

        sm = SkillsManager(DATA_DIR)
        skills = sm.load(owner=owner)
        names = [s.get("name") for s in skills if s.get("name")]
        if not names:
            raise AutomationNoop("no skills to test")

        from src.models.task_endpoint import resolve_task_candidates
        candidates = resolve_task_candidates(
            owner=owner,
            override_url=kwargs.get("endpoint_url"),
            override_model=kwargs.get("model"),
        )
        if not candidates:
            return "No Default/Utility model configured — set one in Settings.", False

        url, model, headers = candidates[0]
        try:
            from src.models.llm_core import list_model_ids
            import os as _os

            selected = None
            mismatch_notes = []
            for cand_url, cand_model, cand_headers in candidates:
                avail = list_model_ids(cand_url, headers=cand_headers)
                if not avail or cand_model in avail:
                    selected = (cand_url, cand_model, cand_headers)
                    break
                base = _os.path.basename((cand_model or "").rstrip("/"))
                matched = next((a for a in avail if _os.path.basename(a.rstrip("/")) == base), None)
                if matched:
                    selected = (cand_url, matched, cand_headers)
                    break
                mismatch_notes.append(
                    f"{cand_model} not served by {cand_url}; available: "
                    f"{', '.join(avail[:8])}{'...' if len(avail) > 8 else ''}"
                )
            if selected:
                url, model, headers = selected
            elif mismatch_notes:
                return "No configured automation fallback model is served. " + " | ".join(mismatch_notes[:3]), False
        except Exception as _e:
            logger.warning(f"test_skills model resolve check failed (continuing): {_e}")

        logger.info(f"test_skills: starting on {len(names)} skills, model={model}, owner={owner!r}")

        from collections import Counter
        tally = Counter()
        per_skill_log = []
        for skill in skills:
            name = skill.get("name")
            if not name:
                continue
            md = sm.read_skill_md(name, owner=owner) or ""
            if not md:
                tally["skipped"] += 1
                per_skill_log.append(f"{name}: skipped (no skill page)")
                continue
            test_task = _skill_test_task(skill)
            try:
                transcript, verdict = await _run_skill_test_once(md, test_task, url, model, headers, owner)
                v = (verdict or {}).get("verdict") or "unknown"
                tally[v] += 1
                summary = (verdict or {}).get("summary") or ""
                tlen = len(transcript or "")
                detail = ""
                if v in ("unknown", "inconclusive", "fail", "needs_work"):
                    bits = []
                    if summary: bits.append(summary[:160])
                    if tlen < 200: bits.append(f"transcript {tlen}b")
                    if bits: detail = " — " + "; ".join(bits)
                left = (verdict or {}).get("leftovers") or []
                if left:
                    detail += " — left after testing: " + "; ".join(str(e.get("label")) for e in left)[:300]
                per_skill_log.append(f"{name}: {v}{detail}")
                # Real verdicts only; never rewrite confidence.
                if v in ("pass", "needs_work", "fail", "inconclusive"):
                    try:
                        sm.set_audit(name, v, by_teacher=False, worker_model=model, owner=owner)
                    except Exception as _e:
                        logger.warning(f"test_skills set_audit({name}) failed: {_e}")
                if v == "unknown":
                    logger.warning(f"test_skills: {name} → unknown — {summary[:200]}; transcript_len={tlen}")
            except Exception as e:
                logger.exception(f"test_skills: {name} errored")
                tally["error"] += 1
                per_skill_log.append(f"{name}: error — {str(e)[:200]}")

        parts = []
        for k in ("pass", "needs_work", "fail", "inconclusive", "unknown", "skipped", "error"):
            if tally.get(k):
                parts.append(f"{tally[k]} {k}")
        header = f"Tested {len(names)} skill(s): " + (" · ".join(parts) or "0")
        body = "\n".join(per_skill_log)
        tested = sum(tally.values()) - tally.get("skipped", 0)
        if tested and tally.get("error", 0) == tested:
            return f"Skill tests failed: every test errored. {header}\nmodel={model}\n\n{body}", False
        return f"{header}\nmodel={model}\n\n{body}", True
    except AutomationNoop:
        raise
    except Exception as e:
        logger.error(f"test_skills action failed: {e}")
        return str(e), False


async def action_audit_skills(owner: str, **kwargs) -> Tuple[str, bool]:
    try:
        from src.skills.store import SkillsManager, is_trusted_builtin
        from src.constants import DATA_DIR
        from src.skills.routes import _resolve_audit_models, _run_audit_all_job, _skill_audit_jobs

        if not owner:
            return "audit_skills requires an owner — refusing to run without scope.", False

        params = kwargs.get("params")
        on_demand = isinstance(params, dict)
        params = params if on_demand else {}

        key = (owner or "",)
        existing = _skill_audit_jobs.get(key)
        if existing and existing.get("status") == "running":
            if on_demand:
                return "A skills audit is already running.", False
            raise AutomationNoop("skill audit already running")

        sm = SkillsManager(DATA_DIR)
        skills = sm.load(owner=owner)
        requested = params.get("names")
        if on_demand and (params.get("all") or isinstance(requested, list)):
            auditable = [s for s in skills
                         if s.get("name") and not is_trusted_builtin(s) and s.get("status") != "binned"]
            if isinstance(requested, list):
                by_name = {s["name"] for s in auditable}
                names, seen = [], set()
                for raw in requested:
                    nm = str(raw or "").strip()
                    if nm and nm in by_name and nm not in seen:
                        names.append(nm)
                        seen.add(nm)
                scope = "selected"
            else:
                names = [s["name"] for s in auditable]
                scope = "all"
        else:
            from src.skills.lifecycle import automatic_audit_candidates
            from src.skills.revisions import pending_names
            names = [s["name"] for s in automatic_audit_candidates(skills, priority=pending_names(owner))]
            scope = "scheduled-unchecked"
        if not names:
            if on_demand:
                return "No skills to audit.", True
            raise AutomationNoop("no unaudited skills")

        try:
            url, model, headers, teacher = _resolve_audit_models(
                owner=owner,
                model_spec=kwargs.get("model"),
                endpoint_url=kwargs.get("endpoint_url"),
            )
        except ValueError as e:
            if on_demand:
                return str(e), False
            raise AutomationDeferred(str(e), delay_seconds=20 * 60) from e
        if not on_demand:
            try:
                from src.models.llm_core import seconds_since_model_activity
                recent = seconds_since_model_activity(url, model)
            except Exception:
                recent = None
            if recent is not None and recent < (20 * 60):
                raise AutomationDeferred(
                    f"audit model {model} was used {int(recent)}s ago; waiting for quiet window",
                    delay_seconds=20 * 60,
                )

        import time as _time
        label = {"all": "Audit of all", "selected": "Audit of selected"}.get(scope, "Scheduled audit of")
        _skill_audit_jobs[key] = {
            "status": "running", "scope": scope, "model": model,
            "teacher": teacher[1] if teacher else None,
            "total": len(names), "done": 0, "current": None,
            "results": [], "log": [
                f"{label} {len(names)} skill(s) with {model}"
                + (f"; teacher {teacher[1]}" if teacher else "")
            ],
            "started": _time.time(), "cancel": False,
            "run_id": kwargs.get("run_id"),
        }
        stale = [s for s in skills if s.get("stale") and s.get("status") != "binned"] if scope == "all" else []
        stale_note = ""
        if stale:
            _skill_audit_jobs[key]["stale_suggestions"] = [
                {"name": s.get("name"), "days": s.get("stale_days")} for s in stale]
            stale_note = ("Not used for a while (consider archiving): "
                          + ", ".join(f"{s.get('name')} ({s.get('stale_days')} days)" for s in stale[:20]))
            _skill_audit_jobs[key]["log"].append(stale_note)
        await _run_audit_all_job(key, sm, names, url, model, headers, teacher, owner,
                                 workload="foreground" if on_demand else "background",
                                 progress_cb=kwargs.get("progress_cb"))
        job = _skill_audit_jobs.get(key, {})
        if job.get("unavailable"):
            if on_demand:
                return f"Skill audit model unavailable: {job.get('unavailable')}", False
            raise AutomationDeferred("Skill audit model unavailable; retrying later", delay_seconds=20 * 60)
        counts = {}
        for r in job.get("results", []):
            k = r.get("result") or "unknown"
            counts[k] = counts.get(k, 0) + 1
        summary = " · ".join(f"{v} {k}" for k, v in sorted(counts.items())) or "0 results"
        text = f"Audited {job.get('done', 0)}/{len(names)} skill(s): {summary}"
        left = [f"{r.get('skill')}: {e.get('label')}" for r in job.get("results", [])
                for e in ((r.get("cleanup") or {}).get("leftovers") or [])]
        if left:
            text += "\nLeft after testing (check by hand): " + "; ".join(left[:20])
        return (f"{text}\n{stale_note}" if stale_note else text), True
    except (AutomationNoop, AutomationDeferred):
        raise
    except Exception as e:
        logger.error(f"audit_skills action failed: {e}")
        return str(e), False


async def action_check_email_urgency(owner: str, **kwargs) -> Tuple[str, bool]:
    """Triage unread email (LLM), tag inbox, remind on new urgent (score >= 2)."""
    from src.settings.store import load_settings

    try:
        settings = load_settings()
        import json as _json
        import email as _email_mod
        import asyncio as _aio
        import os as _os
        import re as _re
        import time as _time
        import httpx
        from datetime import datetime as _dt, timedelta as _td
        from pathlib import Path as _P
        from core.database import SessionLocal as _SL, EmailAccount as _EA
        from src.mail.route_helpers import _imap_connect, _decode_header
        from src.models.llm_core import llm_call_async_with_fallback

        _owner_slug = "".join(c if (c.isalnum() or c in "-_.@") else "_" for c in (owner or "default"))
        STATE_PATH = _P(DATA_DIR) / f"email_urgency_state_{_owner_slug}.json"
        STATE_LOCK_DB = STATE_PATH.with_suffix(".lock.sqlite3")
        CACHE_DIR = _P(EMAIL_URGENCY_CACHE_DIR)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        AGE_CUTOFF = _dt.utcnow() - _td(days=7)
        TRIAGE_VERSION = 11
        CATEGORY_TAGS = set(EMAIL_URGENCY_CATEGORY_TAGS)
        VISIBLE_EMAIL_TAGS = CATEGORY_TAGS | {"urgent", "reply-soon"}
        MANAGED_TAGS = VISIBLE_EMAIL_TAGS | {
            "newsletter", "marketing", "notification", "finance", "security",
            "shopping", "social", "work", "personal", "legal", "support", "promo",
        }

        from src.models.task_endpoint import resolve_task_candidates
        candidates = resolve_task_candidates(
            owner=owner,
            override_url=kwargs.get("endpoint_url"),
            override_model=kwargs.get("model"),
        )
        target_account_id = _email_automation_account_id(kwargs)

        def _enumerate_enabled_accounts():
            db = _SL()
            try:
                from sqlalchemy import and_ as _and, or_ as _or
                q = db.query(_EA).filter(_EA.enabled == True)  # noqa: E712
                if owner:
                    unowned = _or(_EA.owner == None, _EA.owner == "")  # noqa: E711
                    same_mailbox = _or(
                        _EA.imap_user == owner,
                        _EA.from_address == owner,
                    )
                    q = q.filter(
                        _or(_EA.owner == owner, _and(unowned, same_mailbox))
                    )
                if target_account_id:
                    q = q.filter(_EA.id == target_account_id)
                return q.all()
            finally:
                db.close()

        initial_accounts = _enumerate_enabled_accounts()
        initial_account_ids = {
            str(account.id) for account in initial_accounts
        }

        registered_state = None
        if initial_account_ids:
            async def _register_accounts(prior):
                next_state = _merge_email_urgency_state(
                    prior,
                    owner=owner,
                    per_uid_scores={},
                    notified_uids=prior.get("notified_uids", []),
                    all_unread_keys=set(),
                    fully_scanned_account_ids=set(),
                    base_account_generations=(
                        _email_urgency_account_generations(prior)
                    ),
                    timestamp=_time.time(),
                    known_account_ids=initial_account_ids,
                )
                return next_state, next_state

            registered_state = await _run_email_urgency_state_transaction(
                STATE_PATH,
                STATE_LOCK_DB,
                _register_accounts,
            )

        verified_accounts = _enumerate_enabled_accounts()
        enabled_account_ids = {
            str(account.id) for account in verified_accounts
        }
        accounts = [
            account
            for account in verified_accounts
            if str(account.id) in initial_account_ids
        ]

        # Checkpoint basis; scan failure never erases state.
        base_state = (
            registered_state
            if registered_state is not None
            else _read_email_urgency_state(STATE_PATH)
        )
        base_account_generations = _email_urgency_account_generations(
            base_state
        )
        base_payload_account_ids = _email_urgency_payload_account_ids(base_state)
        known_state_account_ids = _email_urgency_known_account_ids(base_state)
        if target_account_id:
            retired_account_ids = (
                {str(target_account_id)}
                if str(target_account_id) not in enabled_account_ids
                else set()
            )
        else:
            retired_account_ids = (
                known_state_account_ids - enabled_account_ids
            )

        if retired_account_ids:
            async def _retire_accounts(prior):
                next_state = _merge_email_urgency_state(
                    prior,
                    owner=owner,
                    per_uid_scores={},
                    notified_uids=prior.get("notified_uids", []),
                    all_unread_keys=set(),
                    fully_scanned_account_ids=set(),
                    base_account_generations=base_account_generations,
                    timestamp=_time.time(),
                    retired_account_ids=retired_account_ids,
                    base_payload_account_ids=base_payload_account_ids,
                )
                return None, next_state

            await _run_email_urgency_state_transaction(
                STATE_PATH,
                STATE_LOCK_DB,
                _retire_accounts,
            )
        if not accounts:
            raise AutomationNoop("no email accounts configured")

        if not candidates:
            return "No LLM endpoint available", False

        urgency_prompt = settings.get("urgent_email_prompt", "")
        per_uid_scores = {}
        all_unread_keys = set()
        llm_attempts = 0
        saved_classifications = 0
        failed_classifications = []
        tag_write_details = []
        scanned = 0
        fully_scanned_account_ids = set()

        for acc in accounts:
            cache_file = CACHE_DIR / f"{acc.id}.json"
            try:
                cache = _json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {"uids": {}}
            except Exception:
                cache = {"uids": {}}

            def _scan_one(account=acc, cache_uids=cache.get("uids", {})):
                """Sync IMAP work (thread)."""
                results = []
                scan_complete = True
                conn = _imap_connect(account.id)
                try:
                    select_status, _select_data = conn.select("INBOX", readonly=True)
                    if select_status != "OK":
                        return results, False
                    since_str = AGE_CUTOFF.strftime("%d-%b-%Y")
                    status, data = conn.uid("SEARCH", None, f'(SINCE {since_str})')
                    if status != "OK":
                        return results, False
                    if not data or not data[0]:
                        return results, True
                    matching_uids = data[0].split()
                    if len(matching_uids) > 30:
                        scan_complete = False
                    uids = matching_uids[-30:]
                    for uid_b in uids:
                        uid = uid_b.decode() if isinstance(uid_b, bytes) else str(uid_b)
                        key = f"{account.id}:{uid}"
                        cached = cache_uids.get(uid)
                        cached_ok = isinstance(cached, dict) and cached.get("triage_version") == TRIAGE_VERSION
                        results.append({"key": key, "uid": uid, "cached": cached if cached_ok else None})
                        if cached_ok:
                            try:
                                st, flag_data = conn.uid("FETCH", uid_b, "(UID FLAGS)")
                                if st != "OK" or not flag_data:
                                    scan_complete = False
                                    results.pop()
                                    continue
                                flag_parts = []
                                for part in flag_data:
                                    if isinstance(part, (bytes, bytearray)):
                                        flag_parts.append(bytes(part))
                                    elif (
                                        isinstance(part, tuple)
                                        and part
                                        and isinstance(part[0], (bytes, bytearray))
                                    ):
                                        flag_parts.append(bytes(part[0]))
                                flags_blob = b" ".join(flag_parts)
                                results[-1]["unread"] = b"\\Seen" not in flags_blob
                            except Exception as _fe:
                                scan_complete = False
                                results.pop()
                                logger.debug(
                                    f"urgency: flag fetch for uid {uid} failed: {_fe}"
                                )
                            continue
                        try:
                            st, msg_data = conn.uid("FETCH", uid_b, "(UID FLAGS RFC822.HEADER BODY.PEEK[TEXT]<0.800>)")
                            if st != "OK" or not msg_data:
                                scan_complete = False
                                results.pop()
                                continue
                            flags_blob = b" ".join(
                                part[0] for part in msg_data
                                if isinstance(part, tuple) and part and isinstance(part[0], (bytes, bytearray))
                            )
                            is_unread = b"\\Seen" not in flags_blob
                            raw = b""
                            for part in msg_data:
                                if isinstance(part, tuple) and part[1]:
                                    raw += part[1] + b"\n\n"
                            if not raw:
                                scan_complete = False
                                results.pop()
                                continue
                            msg = _email_mod.message_from_bytes(raw)
                            _ody_origin = (msg.get(MAIL_HEADER_PREFIX + "Origin") or msg.get(LEGACY_MAIL_HEADER_PREFIX + "Origin") or "").strip().lower()
                            _ody_kind = (msg.get(MAIL_HEADER_PREFIX + "Kind") or msg.get(LEGACY_MAIL_HEADER_PREFIX + "Kind") or "").strip().lower()
                            _raw_subj = (msg.get("Subject") or "").lower()
                            if (_ody_origin in (MAIL_ORIGIN, LEGACY_MAIL_ORIGIN) or _ody_kind == "reminder"
                                    or _raw_subj.startswith((REMINDER_SUBJECT_TAG.lower(), LEGACY_REMINDER_SUBJECT.lower()))
                                    or _raw_subj.startswith("reminder:")
                                    or _raw_subj.startswith("[task]")
                                    or _raw_subj.startswith("[automation]")):
                                results.pop()
                                continue
                            subject = _decode_header(msg.get("Subject") or "")
                            from_raw = _decode_header(msg.get("From") or "")
                            header_blob = "\n".join(
                                f"{name}: {msg.get(name, '')}"
                                for name in (
                                    "From", "Subject", "List-Unsubscribe", "List-ID",
                                    "Precedence", "X-Mailchimp-Campaign-Id",
                                    "X-Campaign", "X-MC-User",
                                )
                                if msg.get(name)
                            )
                            body_snippet = ""
                            try:
                                if msg.is_multipart():
                                    for part in msg.walk():
                                        if part.get_content_type() == "text/plain":
                                            body_snippet = part.get_payload(decode=True).decode("utf-8", errors="ignore")[:1600]
                                            break
                                else:
                                    body_snippet = (msg.get_payload(decode=True) or b"").decode("utf-8", errors="ignore")[:1600]
                            except Exception:
                                body_snippet = ""
                            results[-1].update({
                                "subject": subject,
                                "from": from_raw,
                                "headers": header_blob,
                                "body": body_snippet.strip(),
                                "message_id": (msg.get("Message-ID") or "").strip(),
                                "unread": is_unread,
                            })
                        except Exception as _fe:
                            scan_complete = False
                            results.pop()
                            logger.debug(f"urgency: header fetch for uid {uid} failed: {_fe}")
                finally:
                    try: conn.logout()
                    except Exception: pass
                return results, scan_complete

            try:
                items, scan_complete = await _aio.to_thread(_scan_one)
            except Exception as e:
                logger.warning(f"urgency: IMAP scan failed for account {acc.id}: {e}")
                continue
            if scan_complete:
                fully_scanned_account_ids.add(str(acc.id))

            for item in items:
                scanned += 1
                key = item["key"]
                if item.get("unread"):
                    all_unread_keys.add(key)
                if item.get("cached"):
                    cached_v = dict(item["cached"])
                    cached_v["unread"] = bool(item.get("unread"))
                    per_uid_scores[key] = cached_v
                    continue
                if not item.get("subject") and not item.get("from"):
                    continue
                verdict = _heuristic_email_urgency_verdict(
                    item,
                    triage_version=TRIAGE_VERSION,
                    category_tags=CATEGORY_TAGS,
                )
                if verdict.get("tags") or verdict.get("reason") != "categorized by email metadata":
                    cache.setdefault("uids", {})[item["uid"]] = verdict
                    per_uid_scores[key] = verdict
                    saved_classifications += 1
                    continue
                llm_attempts += 1
                prompt = (
                    "You are triaging ONE email. Return ONLY JSON: "
                    "{\"score\":0|1|2|3,\"tags\":[\"...\"],\"spam\":false,"
                    "\"reason\":\"one short phrase\"}.\n"
                    "0 = trivial / promotional · 1 = informational, no reply needed · "
                    "2 = should reply within a day · 3 = urgent, reply now (deadline, blocker).\n\n"
                    "Allowed visible tags: urgent, reply-soon, action-needed, calendar, bills, receipt, travel.\n"
                    "Use action-needed when the user likely needs to reply, pay, sign, book, or decide. "
                    "Use bills for bills or debts, receipt for purchases/deliveries, travel for reservations/trips, "
                    "and calendar only when a calendar event/reminder is involved. spam=true for scams, phishing, "
                    "junk, cold sales, generic ads, or no-personal-action bulk mail.\n"
                    "Important: 'I'm outside', 'I am outside', 'waiting outside', 'at the door', "
                    "'locked out', or 'can't get in' means score 3 unless clearly historical.\n\n"
                    f"User's rules:\n{urgency_prompt}\n\n"
                    f"Email:\nFrom: {item.get('from','')}\nSubject: {item.get('subject','')}\n"
                    f"Snippet:\n{item.get('body','')}\n"
                )
                try:
                    await wait_for_interactive_quiet("email urgency action")
                    from src.models.llm_core import helper_call_kwargs
                    from src.constants import UI_HELPER_TIMEOUT_SECONDS
                    from src.models.text_helpers import strip_helper_reply
                    raw = await llm_call_async_with_fallback(
                        candidates,
                        [{"role": "user", "content": prompt}],
                        temperature=0.1, timeout=UI_HELPER_TIMEOUT_SECONDS,
                        **helper_call_kwargs(220),
                    )
                    from src.models.reply_json import reply_json
                    obj = reply_json(strip_helper_reply(raw))
                    if obj is None:
                        failed_classifications.append({
                            "subject": item.get("subject") or "(no subject)",
                            "from": item.get("from") or "",
                            "reason": "model returned no JSON",
                        })
                        continue
                    score = int(obj.get("score", 0))
                    reason = str(obj.get("reason", ""))[:200]
                    raw_tags = obj.get("tags") or []
                    if isinstance(raw_tags, str):
                        raw_tags = [raw_tags]
                    tags = []
                    for t in raw_tags:
                        if not isinstance(t, str):
                            continue
                        tag = t.strip().lower().replace("_", "-")
                        if tag == "promo":
                            tag = "marketing"
                        if tag in CATEGORY_TAGS and tag not in tags:
                            tags.append(tag)
                    _spam_raw = obj.get("spam")
                    if isinstance(_spam_raw, bool):
                        spam = _spam_raw
                    elif isinstance(_spam_raw, (int, float)):
                        spam = bool(_spam_raw)
                    else:
                        spam = str(_spam_raw or "").strip().lower() in {"1", "true", "yes", "y"}
                    _blob = f"{item.get('headers','')}\n{item.get('subject','')}\n{item.get('body','')}".lower()
                    if _re.search(r"\b(i'?m|i am|im|we'?re|we are)\s+outside\b", _blob) or _re.search(
                        r"\b(waiting outside|at the door|locked out|can'?t get in|cannot get in)\b", _blob
                    ):
                        if score < 3:
                            reason = "person is waiting outside"
                        score = max(score, 3)
                    bulkish = bool(_re.search(
                        r"\b(list-unsubscribe|list-id|mailchimp|mailchimpapp|view this email in your browser|unsubscribe|newsletter|digest|precedence:\s*bulk)\b",
                        _blob,
                    ))
                    marketingish = bool(_re.search(
                        r"\b(advertisement|sponsored|promo|promotion|sale|discount|offer|limited time|deal|tickets?|tour|merch|stream|purchase|sold out|low tickets|coupon|shop now|buy now)\b",
                        _blob,
                    ))
                    if (bulkish or marketingish) and score < 2:
                        score = 0
                        if not reason or "urgent" in reason.lower():
                            reason = "bulk mail; no personal reply needed"
                    _from_raw = item.get("from", "") or ""
                    if "<" in _from_raw:
                        _from_short = _from_raw.split("<", 1)[0].strip().strip('"') or _from_raw
                    else:
                        _from_short = _from_raw
                    verdict = {
                        "score": max(0, min(3, score)),
                        "tags": tags[:4],
                        "spam": spam,
                        "reason": reason,
                        "subject": (item.get("subject") or "")[:200],
                        "from": _from_short[:120],
                        "triage_version": TRIAGE_VERSION,
                        "message_id": (item.get("message_id") or "").strip(),
                        "unread": bool(item.get("unread")),
                        "ts": _time.time(),
                    }
                    cache.setdefault("uids", {})[item["uid"]] = verdict
                    per_uid_scores[key] = verdict
                    saved_classifications += 1
                except Exception as e:
                    failed_classifications.append({
                        "subject": item.get("subject") or "(no subject)",
                        "from": item.get("from") or "",
                        "reason": str(e)[:120] or "classification failed",
                    })
                    logger.debug(f"urgency: LLM classify failed for {key}: {e}")
                    continue

            if scan_complete:
                seen_uids = {it["uid"] for it in items}
                cache_uids = cache.get("uids", {})
                for stale in [u for u in cache_uids if u not in seen_uids]:
                    cache_uids.pop(stale, None)

            try:
                cache_file.write_text(_json.dumps(cache), encoding="utf-8")
            except Exception as e:
                logger.warning(f"urgency: cache write failed for {acc.id}: {e}")

        try:
            import sqlite3 as _sql3
            from src.mail.route_helpers import SCHEDULED_DB, _init_scheduled_db
            from datetime import datetime as _dt2
            _init_scheduled_db()
            _conn = _sql3.connect(SCHEDULED_DB)
            try:
                for _key, _v in per_uid_scores.items():
                    _msg_id = (_v.get("message_id") or "").strip()
                    _score = _v.get("score", 0)
                    if not _msg_id:
                        continue
                    _new_tags = []
                    if _score >= 3:
                        _new_tags.append("urgent")
                    elif _score >= 2:
                        _new_tags.append("reply-soon")
                    for _tag in (_v.get("tags") or []):
                        _tag = str(_tag).strip().lower().replace("_", "-")
                        if _tag == "promo":
                            _tag = "marketing"
                        if _tag == "action-needed" and any(t in _new_tags for t in ("urgent", "reply-soon")):
                            continue
                        if _tag in VISIBLE_EMAIL_TAGS and _tag not in _new_tags:
                            _new_tags.append(_tag)
                    _spam = 1 if _v.get("spam") else 0
                    _acc_id, _uid_only = (_key.split(":", 1) + [""])[:2]
                    _owner_key = owner or ""
                    _row = _conn.execute(
                        "SELECT tags FROM email_tags WHERE message_id=? AND owner=? AND account_id=?",
                        (_msg_id, _owner_key, _acc_id),
                    ).fetchone()
                    if _row:
                        try:
                            _existing = _json.loads(_row[0] or "[]")
                            if not isinstance(_existing, list):
                                _existing = []
                        except Exception:
                            _existing = []
                        _existing = [
                            str(t).strip().lower().replace("_", "-")
                            for t in _existing
                            if str(t).strip().lower().replace("_", "-") not in MANAGED_TAGS
                        ]
                        for _tag in _new_tags:
                            if _tag not in _existing:
                                _existing.append(_tag)
                        if _new_tags or _spam:
                            tag_write_details.append({
                                "uid": _uid_only,
                                "subject": _v.get("subject", ""),
                                "from": _v.get("from", ""),
                                "tags": list(_new_tags),
                                "spam": _spam,
                                "reason": _v.get("reason", ""),
                                "updated": True,
                            })
                        _conn.execute(
                            "UPDATE email_tags SET tags=?, spam_verdict=?, spam_reason=?, uid=?, folder=?, subject=?, sender=? "
                            "WHERE message_id=? AND owner=? AND account_id=?",
                            (_json.dumps(_existing), _spam, _v.get("reason", ""), _uid_only, "INBOX",
                             _v.get("subject", ""), _v.get("from", ""), _msg_id, _owner_key, _acc_id),
                        )
                    else:
                        if not _new_tags and not _spam:
                            continue
                        _conn.execute(
                            "INSERT INTO email_tags "
                            "(message_id, owner, account_id, uid, folder, subject, sender, tags, spam_verdict, spam_reason, created_at) "
                            "VALUES (?, ?, ?, ?, 'INBOX', ?, ?, ?, ?, ?, ?)",
                            (_msg_id, _owner_key, _acc_id, _uid_only, _v.get("subject", ""),
                             _v.get("from", ""), _json.dumps(_new_tags), _spam, _v.get("reason", ""),
                             _dt2.utcnow().isoformat()),
                        )
                        tag_write_details.append({
                            "uid": _uid_only,
                            "subject": _v.get("subject", ""),
                            "from": _v.get("from", ""),
                            "tags": list(_new_tags),
                            "spam": _spam,
                            "reason": _v.get("reason", ""),
                            "updated": False,
                        })
                _conn.commit()
            finally:
                _conn.close()
        except Exception as _te:
            logger.warning(f"urgency: bulk tag write failed: {_te}")

        urgent_keys = [k for k, v in per_uid_scores.items() if v.get("score", 0) >= 2 and v.get("unread")]

        newly_notified = set()
        notify_failed = set()

        def _urgency_reminder_payload(reminder_keys):
            total = len(reminder_keys)
            title = "Urgent email" if total == 1 else f"{total} urgent emails"
            sorted_urgent = sorted(
                ((key, per_uid_scores[key]) for key in reminder_keys),
                key=lambda item: item[1].get("score", 0),
                reverse=True,
            )[:10]
            _pub = (settings.get("app_public_url") or "").strip().rstrip("/")
            from urllib.parse import quote as _quote
            lines = [
                f"{total} email" + ("" if total == 1 else "s")
                + " need an urgent reply:",
                "",
            ]
            for i, (key, value) in enumerate(sorted_urgent, 1):
                subj = (value.get("subject") or "(no subject)")[:160]
                frm = value.get("from") or ""
                why = value.get("reason") or ""
                uid_for_link = str(key).split(":", 1)[-1]
                hash_link = f"#email={_quote('INBOX', safe='')}:{uid_for_link}"
                open_link = f"{_pub}/{hash_link}" if _pub else hash_link
                line = f"{i}. {subj}"
                if frm:
                    line += f"  —  {frm}"
                if why:
                    line += f"  ·  {why}"
                lines.append(line)
                lines.append(f"   Open email: {open_link}")
            if total > len(sorted_urgent):
                lines.append("")
                lines.append(f"…and {total - len(sorted_urgent)} more.")
            return title, "\n".join(lines)

        async def _dispatch_urgency_reminder(reminder_keys):
            from src.notify import notifications
            title, body = _urgency_reminder_payload(reminder_keys)
            return await notifications.notify(
                "urgent_email", title, body, owner=owner or "",
                priority="high", tags="email", ref="urgent-email",
            )

        async def _dispatch_and_checkpoint(prior):
            notified_uids = _email_urgency_string_set(
                prior.get("notified_uids", [])
            )
            observed_accounts = {
                _email_urgency_account_key(key) for key in per_uid_scores
            } | fully_scanned_account_ids
            stale_accounts = _email_urgency_stale_accounts(
                prior,
                base_account_generations,
                observed_accounts,
            )
            deliverable_urgent = [
                key
                for key in urgent_keys
                if _email_urgency_account_key(key) not in stale_accounts
            ]
            # Away reply with "pause notifications": counted as sent, never queued.
            from src.mail.pollers import away_notifications_paused
            paused_accounts = {
                acc for acc in {_email_urgency_account_key(key) for key in deliverable_urgent}
                if away_notifications_paused(settings, acc)
            }
            if paused_accounts:
                notified_uids.update(
                    key for key in deliverable_urgent
                    if _email_urgency_account_key(key) in paused_accounts
                )
                deliverable_urgent = [
                    key for key in deliverable_urgent
                    if _email_urgency_account_key(key) not in paused_accounts
                ]
            new_urgent = [
                key
                for key in deliverable_urgent
                if key not in notified_uids
            ]
            if new_urgent:
                try:
                    dispatch_result = await _dispatch_urgency_reminder(
                        deliverable_urgent
                    )
                    delivered = bool(dispatch_result.get("delivered") or dispatch_result.get("skipped"))
                    if delivered:
                        newly_notified.update(new_urgent)
                        notified_uids.update(new_urgent)
                    else:
                        notify_failed.update(new_urgent)
                        logger.warning(
                            "urgency: reminder dispatch returned no successful "
                            f"delivery path: {dispatch_result}"
                        )
                except Exception as e:
                    logger.warning(f"urgency: reminder dispatch failed: {e}")
                    notify_failed.update(new_urgent)

            next_state = _merge_email_urgency_state(
                prior,
                owner=owner,
                per_uid_scores=per_uid_scores,
                notified_uids=notified_uids,
                all_unread_keys=all_unread_keys,
                fully_scanned_account_ids=fully_scanned_account_ids,
                base_account_generations=base_account_generations,
                timestamp=_time.time(),
            )
            return notified_uids, next_state

        try:
            await _run_email_urgency_state_transaction(
                STATE_PATH,
                STATE_LOCK_DB,
                _dispatch_and_checkpoint,
            )
        except Exception as e:
            logger.warning(f"urgency: state transaction failed: {e}")

        tier_counts = {0: 0, 1: 0, 2: 0, 3: 0}
        for v in per_uid_scores.values():
            tier_counts[v.get("score", 0)] = tier_counts.get(v.get("score", 0), 0) + 1
        if scanned == 0:
            raise AutomationNoop("no unread emails in last 7 days")
        head = (
            f"scanned {scanned} · urgent {tier_counts[3]} · "
            f"reply-soon {tier_counts[2]} · info {tier_counts[1]} · trivial {tier_counts[0]} · "
            f"{saved_classifications} saved classifications"
        )
        if failed_classifications:
            head += f" · {len(failed_classifications)} failed"
        if newly_notified:
            head += f" · notified {len(newly_notified)}"
        if notify_failed:
            head += f" · notify failed {len(notify_failed)}"

        def _fmt_tag_write(v):
            subj = (v.get("subject") or "(no subject)")[:80]
            frm = v.get("from") or ""
            tags = list(v.get("tags") or [])
            if v.get("spam"):
                tags.append("spam")
            tag_txt = ", ".join(tags) if tags else "cleared managed tags"
            why = v.get("reason") or ""
            op = "updated" if v.get("updated") else "created"
            line = f"- **{subj}**" + (f" — _{frm}_" if frm else "")
            line += f" — `{tag_txt}` ({op})"
            if why:
                line += f" · {why}"
            return line

        def _fmt_one(v, newly_notified_set, failed_set, key):
            subj = (v.get("subject") or "(no subject)")[:80]
            frm = v.get("from") or ""
            why = v.get("reason") or ""
            tag = " · *notified now*" if key in newly_notified_set else (" · *notify failed*" if key in failed_set else "")
            line = f"- **{subj}**" + (f" — _{frm}_" if frm else "")
            if why:
                line += f" — {why}"
            return line + tag

        by_tier = {3: [], 2: [], 1: [], 0: []}
        for k, v in per_uid_scores.items():
            by_tier.setdefault(v.get("score", 0), []).append((k, v))
        lines = [head]
        if tag_write_details:
            lines.append("")
            lines.append(f"**Applied tags ({len(tag_write_details)}):**")
            for v in tag_write_details[:16]:
                lines.append(_fmt_tag_write(v))
            if len(tag_write_details) > 16:
                lines.append(f"…and {len(tag_write_details) - 16} more")
        tier_labels = {3: "Urgent", 2: "Reply soon", 1: "Informational", 0: "Trivial"}
        for tier in (3, 2, 1, 0):
            items_t = by_tier.get(tier, [])
            if not items_t:
                continue
            lines.append("")
            lines.append(f"**{tier_labels[tier]} ({len(items_t)}):**")
            for k, v in items_t[:8]:
                lines.append(_fmt_one(v, newly_notified, notify_failed, k))
            if len(items_t) > 8:
                lines.append(f"…and {len(items_t) - 8} more")
        if failed_classifications:
            lines.append("")
            lines.append(f"**Unclassified ({len(failed_classifications)}):**")
            for v in failed_classifications[:8]:
                subj = (v.get("subject") or "(no subject)")[:80]
                frm = v.get("from") or ""
                why = v.get("reason") or ""
                line = f"- **{subj}**" + (f" — _{frm}_" if frm else "")
                if why:
                    line += f" — {why}"
                lines.append(line)
            if len(failed_classifications) > 8:
                lines.append(f"…and {len(failed_classifications) - 8} more")
        return "\n".join(lines), True
    except AutomationNoop:
        raise
    except Exception as e:
        logger.exception("check_email_urgency action failed")
        return str(e), False


async def action_notify(owner: str = None, prompt: str = "", **kwargs) -> Tuple[str, bool]:
    """model-free reminder; automation text delivered as is."""
    text = str(prompt or "").strip()
    if not text:
        return "This reminder has no text to send.", False
    return text, True


async def action_ticktick_sync(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Push local task edits to TickTick, pull its lists."""
    import asyncio
    from src.integrations.ticktick import sync as ticktick_sync
    from src.constants import TICKTICK_PULL_DEADLINE_SECONDS
    if not await asyncio.to_thread(ticktick_sync.has_token, owner or ""):
        raise AutomationNoop("TickTick is not connected (Settings > Integrations).")
    try:
        result = await asyncio.wait_for(ticktick_sync.pull(owner or ""), timeout=TICKTICK_PULL_DEADLINE_SECONDS)
    except asyncio.TimeoutError:
        return "TickTick sync took too long; it runs again on its schedule.", False
    if result.get("paused"):
        raise AutomationNoop(result.get("error") or "Paused during data maintenance.")
    if not result.get("ok"):
        if result.get("offline"):
            raise AutomationUnreachable("TickTick", str(result.get("error") or ""))
        return f"TickTick sync failed: {result.get('error') or 'unknown error'}", False
    counts = {k: v for k, v in result.items() if k != "ok" and isinstance(v, int) and v}
    if not counts:
        raise AutomationNoop("No changes.")
    return "TickTick sync: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in sorted(counts.items())), True


async def action_purge_drafts(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Expire overdue drafts, unstick saves, delete old resolved drafts / skip rules (admin)."""
    import asyncio
    from src.agent.draft_cards.cards import purge_expired
    out = await asyncio.to_thread(purge_expired)
    if not any(out.values()):
        raise AutomationNoop("No drafts to purge.")
    return (f"Drafts: {out.get('purged', 0)} old ones deleted, {out.get('stuck', 0)} stuck saves reset, "
            f"{out.get('skips', 0)} expired skip rules removed."), True


async def action_upload_cleanup(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Delete old unreferenced upload files (admin)."""
    import asyncio
    from src.tools.utils import get_upload_handler
    handler = get_upload_handler()
    if handler is None:
        raise AutomationNoop("Upload folder not available.")
    from src.documents.routes.uploads import _run_reference_safe_cleanup
    removed = await asyncio.to_thread(_run_reference_safe_cleanup, handler)
    if not removed:
        raise AutomationNoop("No unused uploads to delete.")
    return f"Uploads: {removed} unused file(s) older than {handler.cleanup_days} days deleted.", True


async def action_research_tidy(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Condense / archive / purge owner's old unpinned research."""
    import asyncio
    from src.data import housekeeping_runs
    from src.research.tidy import record_for, tidy_owner
    out = await asyncio.to_thread(tidy_owner, owner or "")
    counts = {k: len(v) for k, v in out.items() if isinstance(v, list) and v and k != "skipped"}
    if not counts:
        raise AutomationNoop("No research to tidy.")
    housekeeping_runs.save(kwargs.get("run_id"), await asyncio.to_thread(record_for, owner or "", out))
    return "Research: " + ", ".join(f"{v} {k}" for k, v in counts.items()), True


async def action_vault_enrich(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Fill missing wiki tags / entities, embed new sections."""
    from src.vault import enrich as vault_enrich
    out = await vault_enrich.enrich_owner(owner or None)
    if not out.get("enriched") and not out.get("embedded"):
        raise AutomationNoop("Nothing to enrich.")
    return f"Wiki: {out.get('enriched', 0)} page(s) enriched, {out.get('embedded', 0)} section(s) embedded.", True


async def action_organise_tidy(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """One Organise run. Prompt JSON: {"area", "folder", "paths"}."""
    from src.organise import entry as organise_entry
    params = _prompt_params(kwargs)
    params.pop("manual", None)
    try:
        out = await organise_entry.run_action(owner or None, run_id=kwargs.get("run_id"), params=params,
                                              progress_cb=kwargs.get("progress_cb"))
    except organise_entry.EntryError as exc:
        return f"Organise: Tidy did not run: {exc}", False
    mem = out.get("memories") or {}
    pages = out.get("pages_rechecked") or {}
    lifted = out.get("lifted") or {}
    if not (out.get("applied") or out.get("findings") or out.get("errors") or out.get("failed")
            or mem.get("kept") or mem.get("rewritten") or mem.get("deleted")
            or any(pages.get(k) for k in ("kept", "refreshed", "asked", "archived"))
            or any(lifted.get(k) for k in ("rules", "proposals", "skills", "trim")) or out.get("rules_trim")
            or (out.get("links_fixed") or {}).get("links")):
        raise AutomationNoop(out.get("summary") or "Nothing to organise.")
    return organise_entry.outcome(out)


async def action_organise_cards(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Refresh Organise cards for changed items."""
    from src.organise import cards as organise_cards
    params = _prompt_params(kwargs)
    try:
        out = await organise_cards.run_nightly(owner or None, run_id=kwargs.get("run_id"), params=params,
                                               progress_cb=kwargs.get("progress_cb"))
    except organise_cards.CardError as exc:
        return f"Organise: Cards did not run: {exc}", False
    if params.get("tag_all"):
        if not (out.get("tagged") or out.get("tag_left") or out.get("tag_projects")):
            raise AutomationNoop("Every page has its aliases.")
        return out["summary"], True
    if not (out["built"] or out["failed"] or out["pruned"] or out["summaries"] or out.get("moc_lines")
            or out.get("tagged") or out.get("tag_projects") or out.get("lookout_compacted")
            or out.get("inbox_filed") or out.get("inbox_dropped") or out.get("upkeep")):
        raise AutomationNoop("Cards up to date.")
    return out["summary"], not (out["failed"] and not out["built"])


async def action_organise_harvest(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Harvest sources into memories / entities / skills / wiki."""
    from src.organise import harvest as organise_harvest
    from src.organise.perspectives import OrganiseError
    params = _prompt_params(kwargs)
    wiki = bool(params.get("manual") and (params.get("paths") or params.get("folder")))
    try:
        if params.get("manual") and params.get("session_id"):
            out = await organise_harvest.run_chat(owner or None, str(params["session_id"]),
                                                  run_id=kwargs.get("run_id"), progress_cb=kwargs.get("progress_cb"))
        elif wiki:
            out = await organise_harvest.run_wiki(owner or None, paths=params.get("paths") or None,
                                                  folder=str(params.get("folder") or ""),
                                                  run_id=kwargs.get("run_id"), progress_cb=kwargs.get("progress_cb"))
        else:
            out = await organise_harvest.run_nightly(owner or None, run_id=kwargs.get("run_id"), params=params,
                                                     progress_cb=kwargs.get("progress_cb"))
    except (OrganiseError, organise_harvest.HarvestError) as exc:
        return f"Organise: Harvest did not run: {exc}", False
    from src.organise import fold as organise_fold
    folded = organise_fold.summary(out.get("fold") or {})
    if not out["items"] and not folded:
        raise AutomationNoop("Nothing new to harvest (this chat is harvested and unchanged since)."
                             if params.get("session_id") else
                             "Nothing new to harvest (these pages are harvested and unchanged since)."
                             if wiki else "Nothing new to harvest.")
    return out["summary"], not (out["items"] and not out["harvested"] and out["errors"])


async def action_lookout_system_review(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Weekly Lookout System Review."""
    from src.lookout import review_entry
    try:
        out = await review_entry.run_action(owner or None, run_id=kwargs.get("run_id"),
                                                   params=_prompt_params(kwargs),
                                                   progress_cb=kwargs.get("progress_cb"))
    except review_entry.EntryError as exc:
        return f"System review did not run: {exc}", False
    errors = [str(e) for e in out.get("errors") or []]
    if not out.get("ok") and "nothing collected" in errors and not any(e.startswith("collect:") for e in errors):
        raise AutomationNoop("Nothing to review yet.")
    return review_entry.outcome(out)


async def action_suggest_automations(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Weekly automation suggestion from requests repeated in chats (src/automations/suggestions.py)."""
    from src.automations import suggestions
    out = await suggestions.run(owner or None, run_id=kwargs.get("run_id"))
    if out["status"] in ("none", "skipped"):
        raise AutomationNoop(out["text"])
    return out["text"], out["status"] == "proposed"


def _overnight_progress(kwargs):
    """Progress line + stall watchdog for the overnight passes."""
    say = kwargs.get("progress_cb")

    def progress(text: str) -> None:
        try:
            from src.automations.scheduler import note_run_progress
            note_run_progress()
        except Exception:
            pass
        if say:
            say(text)
    return progress


async def action_photo_read(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Overnight photo pass: caption, text and document flag per new Gallery photo (src/overnight/photos.py)."""
    from src.overnight import photos
    out = await photos.run(owner or None, progress=_overnight_progress(kwargs))
    if out["status"] == "none":
        raise AutomationNoop(out["text"])
    if out["status"] == "skipped":
        raise AutomationSkipped(out["text"])
    return out["text"], bool(out["read"]) or not out["failed"]


async def action_second_pass(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Main model re-checks the day's answer checks; lists disagreements (src/overnight/second_pass.py)."""
    from src.overnight import second_pass
    out = await second_pass.run(owner or None, progress=_overnight_progress(kwargs))
    if out["status"] == "none":
        raise AutomationNoop(out["text"])
    return out["text"], False


async def action_null_owner_sweep(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Give ownerless (auth-off) data to admin (admin automation)."""
    import asyncio
    from core.database import _migrate_assign_legacy_owner
    from src.data.owner_data import adopt_ownerless_data
    out = await asyncio.to_thread(_migrate_assign_legacy_owner)
    await asyncio.to_thread(adopt_ownerless_data)
    if not out:
        raise AutomationNoop("No ownerless data.")
    return f"Ownerless data assigned to the admin: {out}", True


async def action_purge_trash(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Purge old Trash items and Activity runs (keep-days settings)."""
    import asyncio
    from src.data import housekeeping_runs, trash
    from src.automations import scheduler
    gone: list = []
    counts = await asyncio.to_thread(trash.auto_purge, owner or "", gone=gone)
    runs = await asyncio.to_thread(scheduler.prune_old_runs, owner or None)
    logs = 0
    try:
        from src.notify import notifications
        logs = await asyncio.to_thread(notifications.prune_logs)
    except Exception:
        logger.warning("notification log prune failed", exc_info=True)
    try:
        from src.agent import helper_work
        await asyncio.to_thread(helper_work.prune)
    except Exception:
        logger.warning("old helper messages not pruned", exc_info=True)
    try:
        from src.agent import autonomy, helper_work, wakeups
        for prune in (autonomy.prune_log, wakeups.prune, helper_work.prune_steps):
            await asyncio.to_thread(prune)
    except Exception:
        logger.warning("old background work records not pruned", exc_info=True)
    try:
        from core import activity_log
        events = await asyncio.to_thread(activity_log.prune)
    except Exception:
        events = 0
        logger.warning("activity event prune failed", exc_info=True)
    if not counts and not runs and not logs and not events:
        raise AutomationNoop("Nothing old enough to delete.")
    if gone:
        housekeeping_runs.save(kwargs.get("run_id"), trash.gone_record(gone))
    parts = [f"{n} {k}" for k, n in sorted(counts.items())]
    if runs:
        parts.append(f"{runs} old Activity run{'' if runs == 1 else 's'}")
    if logs:
        parts.append(f"{logs} old notification log entr{'y' if logs == 1 else 'ies'}")
    if events:
        parts.append(f"{events} old Activity ending{'' if events == 1 else 's'}")
    return "Deleted for good: " + ", ".join(parts) + ".", True


async def action_archive_trash(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Stale archived chats -> Trash."""
    import asyncio
    from src.chat import archive_cleanup as chat_archive_cleanup
    from src.data import housekeeping_runs
    out = await asyncio.to_thread(chat_archive_cleanup.run, owner or None)
    ws = 0
    try:
        from src.workspace import files as workspace_files
        ws = await asyncio.to_thread(workspace_files.auto_cleanup, owner or None, record=out["record"])
    except Exception:
        logger.warning("workspace cleanup failed", exc_info=True)
    if not out["trashed"] and not ws:
        raise AutomationNoop("No archived chat due." if out["days"] else "Archived chat cleanup is off.")
    housekeeping_runs.save(kwargs.get("run_id"), out["record"])
    n = out["trashed"]
    ws_text = f" Workspace uploads: {ws} cleaned up." if ws else ""
    return f"{n} archived chat{'' if n == 1 else 's'} unchanged for {out['days']} days moved to the Trash.{ws_text}", True


async def action_bulk_tidy(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Holder of Bulk dialogs' runs; does nothing itself."""
    raise AutomationNoop("Bulk changes are started from the Bulk dialogs (Wiki, Notes, Documents).")


async def action_memory_extract(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Holder of chat-turn memory extraction runs (src/memory/extractor.py); does nothing itself."""
    raise AutomationNoop("Memory extraction runs after chat turns (Settings > Memory & Skills); this keeps their steps.")


async def action_projects_lifecycle(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Archive finished one-off projects, trash long-archived projects."""
    import asyncio
    from src.projects import store as projects
    counts = await asyncio.to_thread(projects.run_lifecycle)
    said = [text for n, text in ((counts.get("archived"), f"{counts.get('archived')} finished one-off archived"),
                                 (counts.get("trashed"), f"{counts.get('trashed')} archived moved to the Trash")) if n]
    if not said:
        raise AutomationNoop("No project due.")
    return f"Projects: {'; '.join(said)}.", True


async def action_data_backup(owner: str = None, progress_cb=None, **kwargs) -> Tuple[str, bool]:
    """Checked full backup zip, oldest pruned. Failure raises."""
    import asyncio
    from src.data import backup_schedule as data_backup_schedule
    say = progress_cb or (lambda _m: None)
    out = await asyncio.to_thread(data_backup_schedule.run, owner or None, say)
    size = out.get("size") or 0
    mb = f"{size / 1024 ** 2:.1f} MB" if size >= 1024 ** 2 else f"{max(1, size // 1024)} KB"
    keys = "keys encrypted" if out.get("secrets") == "encrypted" else "no keys (no passphrase stored)"
    return (f"Backup {out.get('id')} ({mb}, {len(out.get('areas') or [])} parts, {keys}) "
            f"in {out.get('folder')}; checked."), True


async def action_system_status(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Health checks; notifies only on a status change."""
    from src.automations import system_status
    text, _ok, changed = await system_status.run(owner or None)
    if not changed:
        raise AutomationNoop("No change. " + text)
    return text, True


async def action_questions_homework(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Research held questions in the user's own records first; ask only what is left (src/items/homework.py)."""
    from src.data import housekeeping_runs
    from src.items import homework
    out = await homework.run(owner or None, say=kwargs.get("progress_cb"))
    rec = housekeeping_runs.new_record(homework.ACTIVITY_AREA, out["items"], out["undo"])
    if rec["items"] or rec["undo"]:
        housekeeping_runs.save(kwargs.get("run_id"), rec)
    if not out["candidates"]:
        raise AutomationNoop("No questions waiting.")
    return out["summary"] + ".", not (out["errors"] and not any(out["counts"].values()))


HOUSEKEEPING_STEPS = {
    "empty_chats": ("Empty chats", "Empty chats go to the Trash (a manual run from Library > Chats > Tidy also "
                    "sorts chats into folders)", action_tidy_sessions, False),
    "junk_documents": ("Junk documents", "Empty / junk documents go to the Trash", action_tidy_documents, False),
    "old_research": ("Old research", "Condense, archive or delete old unpinned research (Research settings)",
                     action_research_tidy, False),
    "broken_research": ("Broken research files", "Delete unreadable research files (admin)",
                        action_tidy_research, True),
    "archived_chats": ("Archived chats and uploads", "Archived chats unchanged for the archive cleanup setting "
                       "and old workspace uploads go to the Trash", action_archive_trash, False),
    "trash": ("Trash purge", "Delete Trash items, Activity runs and notification log entries older than their "
              "retention settings",
              action_purge_trash, False),
    "projects": ("Projects lifecycle", "Archive finished one-off projects, move long-archived ones to the Trash (admin)",
                 action_projects_lifecycle, True),
    "unused_uploads": ("Unused uploads", "Delete upload-folder files older than 30 days that nothing uses "
                       "(chats, documents, Gallery, notes, wiki pages, automations, research, scheduled email, "
                       "settings, personas) (admin)", action_upload_cleanup, True),
    "drafts": ("Draft cards", "Expire overdue draft cards, delete old resolved drafts and skip rules (admin)",
               action_purge_drafts, True),
    "ownerless": ("Ownerless data", "Give data created while sign-in was off to the admin (admin; also at start-up)",
                  action_null_owner_sweep, True),
    "questions": ("Questions: homework first", "Check waiting questions against your wiki, notes, memories, "
                  "entities, timeline and source chats; settle what your notes answer, then ask the few worth "
                  "asking (5 cards a day)", action_questions_homework, False),
}

EMAIL_ASSISTANT_STEPS = {
    "summaries": ("Summaries", "Pre-generate AI summaries for new inbox mail", action_summarize_emails, False),
    "tags": ("Tags and urgent alerts", "Tag unread mail (urgent / reply soon / newsletter / marketing / spam) "
             "and alert when a new one needs a fast reply", action_check_email_urgency, False),
    "events": ("Calendar events", "Add booking and meeting confirmations as dated tasks",
               action_extract_email_events, False),
    "replies": ("Reply drafts", "Pre-draft AI reply suggestions (nothing is sent)", action_draft_email_replies, False),
    "translate": ("Translations", "Cache translations of foreign-language mail for the reader",
                  action_email_auto_translate, False),
}


def _step_kwargs(kwargs, params=None) -> dict:
    """Same run, own params / prompt for a reused action."""
    out = {k: v for k, v in kwargs.items() if k not in ("params", "prompt")}
    out["params"] = params
    out["prompt"] = ""
    return out


def _persona_of(kwargs) -> dict:
    persona = str((kwargs.get("params") or {}).get("persona") or "").strip()
    return {"persona": persona} if persona else {}


def _organise_step(area: str):
    async def step(owner=None, **kwargs):
        return await action_organise_tidy(owner, **_step_kwargs(kwargs, {"area": area, **_persona_of(kwargs)}))
    step.__name__ = f"step_organise_{area}"
    return step


def _save_step(kwargs, rec) -> None:
    if rec.get("items") or rec.get("undo"):
        from src.data import housekeeping_runs
        housekeeping_runs.save(kwargs.get("run_id"), rec)


async def step_memory_dedupe(owner=None, **kwargs) -> Tuple[str, bool]:
    return await action_consolidate_memory(owner, **_step_kwargs(kwargs))


async def step_memory_fold(owner=None, **kwargs) -> Tuple[str, bool]:
    """Fold trusted atoms into their pages (src/organise/fold.py)."""
    from src.data import housekeeping_runs
    from src.organise import fold as organise_fold
    rec = housekeeping_runs.new_record("memory")
    try:
        out = await organise_fold.run(owner or None, rec, wait=False, progress=kwargs.get("progress_cb"))
    finally:
        _save_step(kwargs, rec)
    if out.get("busy"):
        raise AutomationNoop("A fold is already running.")
    line = organise_fold.summary(out)
    if not line:
        if out.get("errors"):
            return "; ".join(str(e) for e in out["errors"][:2]), False
        raise AutomationNoop(f"Nothing to fold ({out['untrusted']} untrusted wait for Trust)."
                             if out.get("untrusted") else "Nothing to fold.")
    return line, not (out.get("errors") and not out.get("folded"))


async def step_memory_trim(owner=None, **kwargs) -> Tuple[str, bool]:
    """Shorten long memories, no-loss checked (src/memory/trim.py); Undo per change."""
    from src.constants import DATA_DIR
    from src.data import housekeeping_runs
    from src.memory import trim as memory_trim
    from src.memory.store import MemoryManager, MemoryStoreUnreadable
    from src.models import reindex_job
    rec = housekeeping_runs.new_record("memory")
    try:
        out = await memory_trim.run(MemoryManager(DATA_DIR), owner or None, rec, vector=reindex_job._memory_vector,
                                    progress=kwargs.get("progress_cb"))
    except MemoryStoreUnreadable:
        return "Memory store is temporarily unreadable; nothing was changed.", False
    finally:
        _save_step(kwargs, rec)
    if out.get("no_model"):
        raise AutomationNoop("No Utility or Default model is set.")
    line = memory_trim.summary(out)
    if not line:
        if out.get("errors"):
            return "; ".join(out["errors"][:2]), False
        n = out["considered"] - out["resting"]
        raise AutomationNoop(f"{n} long memor{'y' if n == 1 else 'ies'} read, none shorter without losing something." if n
                             else "No new long memories.")
    return line, True


async def step_memory_rules(owner=None, **kwargs) -> Tuple[str, bool]:
    """Always-on rules / preferences over their aim: merged, shortened, moved (src/organise/rules_trim.py)."""
    from src.data import housekeeping_runs
    from src.organise import rules_trim
    rec = housekeeping_runs.new_record("memory")
    try:
        out = await rules_trim.run_step(owner or None, rec, say=kwargs.get("progress_cb"))
    finally:
        _save_step(kwargs, rec)
    if out["errors"] and not out["trim"]:
        return "; ".join(out["errors"][:2]), False
    line = rules_trim.summary(out)
    if not out["trim"]:
        raise AutomationNoop(f"{line[:1].upper()}{line[1:]}." if line else "Always-on rules are within their size aim.")
    return f"{line[:1].upper()}{line[1:]}.", True


def _timeline_step(scope: str):
    async def step(owner=None, **kwargs):
        from src.data import housekeeping_runs
        from src.organise import timeline_pages
        rec = housekeeping_runs.new_record(scope)
        try:
            out = await timeline_pages.run(owner or None, rec, scope=scope, progress=kwargs.get("progress_cb"))
        finally:
            _save_step(kwargs, rec)
        if out.get("errors") and not out.get("added"):
            return "; ".join(str(e) for e in out["errors"][:2]), False
        line = timeline_pages.summary(out)
        if not line:
            raise AutomationNoop(f"{out['pages']} changed page(s) read, no new dates." if out.get("pages")
                                 else "No changed pages.")
        return line, True
    step.__name__ = f"step_timeline_{scope}"
    return step


def _bulk_step(fn_name: str, area: str, verb: str):
    """A bulk_tidy call as a step: its changes and one Undo (the bulk run) on this run's record."""
    async def step(owner=None, **kwargs):
        import asyncio
        from src.data import bulk_tidy, housekeeping_runs as hr
        from src.vault import store as vs
        if not vs.enabled():
            raise AutomationNoop("The wiki is off.")
        try:
            out = await asyncio.to_thread(getattr(bulk_tidy, fn_name), owner or None, {})
        except (bulk_tidy.BulkError, vs.VaultError) as exc:
            return str(exc), False
        vs.files_changed(owner or None)
        rep = out.get("bulk_report") or {}
        changed = [str(c) for c in rep.get("changed") or []]
        if not changed or not rep.get("run_id"):
            raise AutomationNoop("Nothing to change.")
        rec = hr.new_record(area, [hr.item(verb, c, kind=area) for c in changed],
                            [{"op": "bulk", "run": rep["run_id"]}])
        hr.save(kwargs.get("run_id"), rec)
        return f"{verb.capitalize()} {len(changed)}.", True
    step.__name__ = f"step_{fn_name}"
    return step


async def step_documents_junk(owner=None, **kwargs) -> Tuple[str, bool]:
    """Junk / duplicate documents to the Trash, stored AI junk verdicts, placeholder titles."""
    from core.database import Document, SessionLocal
    from src.data import housekeeping_runs
    from src.documents.actions import plan_document_tidy, run_document_tidy, tidy_candidates
    from src.documents.routes.helpers import _derive_title
    with SessionLocal() as db:
        docs = tidy_candidates(db, (lambda q: q.filter(Document.owner == owner)) if owner else None)
        plan = plan_document_tidy(docs, derive_title=_derive_title)
        params = {"ids": [d.id for d, _r in plan["junk"]],
                  "ai_ids": [d.id for d in docs if d.tidy_verdict == "junk"],
                  "titles": [{"id": d.id, "title": t} for d, t in plan["titles"]]}
    rec = housekeeping_runs.new_record("documents")
    try:
        return await run_document_tidy(owner, params=params, record=rec), True
    finally:
        _save_step(kwargs, rec)


async def step_entities_harvest(owner=None, **kwargs) -> Tuple[str, bool]:
    """New / changed wiki pages -> entities + links (the wiki source of Organise: Harvest)."""
    return await action_organise_harvest(owner, **_step_kwargs(kwargs, {"sources": ["wiki"]}))


async def step_chats_empty(owner=None, **kwargs) -> Tuple[str, bool]:
    return await action_tidy_sessions(owner, **_step_kwargs(kwargs, {}))


async def step_chats_sort(owner=None, **kwargs) -> Tuple[str, bool]:
    return await action_tidy_sessions(owner, **_step_kwargs(kwargs, {"manual": True, **_persona_of(kwargs)}))


MEMORY_TIDY_STEPS = {
    "dedupe": ("Merge duplicates", "Merge near-duplicate memories, flag contradictions", step_memory_dedupe, False),
    "trim": ("Trim / shorten", "Rewrite long memories shorter: repetition and redundant detail out, every fact "
             "kept (checked; Undo per change)", step_memory_trim, False),
    "fold": ("Fold into pages", "Fold trusted memories into the wiki pages they belong on", step_memory_fold, False),
    "rules": ("Trim rules", "Always-on rules and preferences over their size aim: merged, shortened, and what only "
              "some tasks or projects need moved there (Undo per change)", step_memory_rules, False),
}
WIKI_TIDY_STEPS = {
    "organise": ("Organise pages", "An Organise run over the wiki: moves, merges, splits, links, rewrites, folder "
                 "indexes, page re-check, consolidation", _organise_step("wiki"), False),
    "timeline": ("Update timelines", "Dated events, deadlines and goals from changed wiki and project pages onto "
                 "their Timelines (unconfirmed)", _timeline_step("wiki"), False),
    "rehome": ("Re-home attachments", "Move each file next to the note that links it (copies when several do)",
               _bulk_step("wiki_rehome", "wiki", "re-homed"), False),
}
DOCUMENTS_TIDY_STEPS = {
    "junk": ("Junk to the Trash", "Empty, junk and duplicate documents to the Trash; placeholder titles fixed",
             step_documents_junk, False),
    "sort": ("Organise documents", "An Organise run over the documents: folders, names, merges, links",
             _organise_step("documents"), False),
}
ENTITIES_TIDY_STEPS = {
    "harvest": ("Harvest from wiki pages", "People and organisations named on new or changed wiki pages become "
                "entities, linked from the pages", step_entities_harvest, False),
    "timeline": ("Update timelines", "Dated events, deadlines and goals from changed entity pages onto their "
                 "Timelines (unconfirmed)", _timeline_step("entities"), False),
}
CHATS_TIDY_STEPS = {
    "empty": ("Empty chats to the Trash", "Chats with nothing in them go to the Trash", step_chats_empty, False),
    "sort": ("Sort into folders", "An Organise run over the chats: folders, names, archive",
             step_chats_sort, False),
}
WINDOW_TIDY_STEPS = {"memory_tidy": MEMORY_TIDY_STEPS, "wiki_tidy": WIKI_TIDY_STEPS,
                     "documents_tidy": DOCUMENTS_TIDY_STEPS, "entities_tidy": ENTITIES_TIDY_STEPS,
                     "chats_tidy": CHATS_TIDY_STEPS}

MERGED_STEPS = {"housekeeping": HOUSEKEEPING_STEPS, "email_assistant": EMAIL_ASSISTANT_STEPS, **WINDOW_TIDY_STEPS}


def window_tidy_view(owner=None) -> dict:
    """Each window's Tidy: {window: {action, name, steps: [{key, label, help}]}}."""
    from src.constants import WINDOW_TIDY_ACTIONS, WINDOW_TIDY_SINGLE_STEPS
    from src.automations.scheduler.defaults import HOUSEKEEPING_DEFAULTS
    admin = action_policy.owner_has_admin_automation_privileges(owner)
    out = {}
    for window, action in WINDOW_TIDY_ACTIONS.items():
        table = MERGED_STEPS.get(action)
        if window in WINDOW_TIDY_SINGLE_STEPS or not table:
            label, hlp = WINDOW_TIDY_SINGLE_STEPS.get(window, (action, ""))
            steps = [{"key": "", "label": label, "help": hlp}]
        else:
            steps = [{"key": k, "label": lab, "help": hlp} for k, (lab, hlp, _fn, adm) in table.items()
                     if admin or not adm]
        name = (HOUSEKEEPING_DEFAULTS.get(action) or {}).get("name") or "Housekeeping"
        out[window] = {"action": action, "name": name, "steps": steps}
    return out


def merged_default_steps(action: str, owner=None) -> list:
    """Default steps when none stored (admin-only ones for admin)."""
    from src.constants import EMAIL_ASSISTANT_DEFAULT_STEPS
    if action == "email_assistant":
        return list(EMAIL_ASSISTANT_DEFAULT_STEPS)
    table = MERGED_STEPS.get(action) or {}
    admin = action_policy.owner_has_admin_automation_privileges(owner)
    return [k for k, (_l, _h, _f, admin_only) in table.items() if admin or not admin_only]


MERGED_OPTIONS_ADDED = {"housekeeping": ("unused_uploads", "questions"), "memory_tidy": ("trim", "rules")}


def _unseen_options(action: str, stored: dict, owner=None) -> list:
    """Default-on options stored list didn't know."""
    defaults = merged_default_steps(action, owner)
    seen = stored.get("options_seen")
    if isinstance(seen, list):
        known = {str(k) for k in seen}
        return [k for k in defaults if k not in known]
    added = set(MERGED_OPTIONS_ADDED.get(action, ()))
    return [k for k in defaults if k in added]


def merged_steps_of(action: str, prompt, params=None, owner=None) -> list:
    """Steps one run executes: run params, else stored, else defaults."""
    table = MERGED_STEPS.get(action) or {}
    picked = None
    run_steps = params.get("steps") if isinstance(params, dict) else None
    stored = _prompt_params({"prompt": prompt})
    if isinstance(run_steps, list):
        picked = [str(k) for k in run_steps]
    elif isinstance(stored.get("steps"), list):
        picked = [str(k) for k in stored["steps"]] + _unseen_options(action, stored, owner)
    if picked is None:
        picked = merged_default_steps(action, owner)
    admin = action_policy.owner_has_admin_automation_privileges(owner)
    return [k for k in table if k in picked and (admin or not table[k][3])]


def merged_options(action: str) -> list:
    """[{key, label, help, admin}] for form / API (``/meta/actions``)."""
    return [{"key": k, "label": lab, "help": hlp, "admin": adm}
            for k, (lab, hlp, _fn, adm) in (MERGED_STEPS.get(action) or {}).items()]


async def _run_merged(action: str, owner, kwargs) -> Tuple[str, bool]:
    from src.data import housekeeping_runs
    table = MERGED_STEPS[action]
    steps = merged_steps_of(action, kwargs.get("prompt"), kwargs.get("params"), owner)
    if not steps:
        raise AutomationNoop("No option is on.")
    lines, ok, noops = [], True, []
    say = kwargs.get("progress_cb")
    from core import run_steps
    with housekeeping_runs.collecting(kwargs.get("run_id")):
        for key in steps:
            label, _help, fn, _admin = table[key]
            if say:
                try:
                    say(f"{label}...")
                except Exception:
                    pass
            failed: list = []
            with run_steps.stage(label, errors=failed):
                try:
                    text, success = await fn(owner, **kwargs)
                except AutomationNoop as exc:
                    noops.append(f"{label}: {exc}")
                    run_steps.step("note", str(exc) or "Nothing to do")
                    continue
                except Exception as exc:
                    logger.warning("%s step %s failed", action, key, exc_info=True)
                    text, success = str(exc), False
                if not success:
                    failed.append(text)
            lines.append(f"{label}: {text}")
            ok = ok and bool(success)
    if not lines:
        raise AutomationNoop("; ".join(noops) or "Nothing to do.")
    return "\n".join(lines), ok


async def action_housekeeping(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Daily clean-up, one step per option."""
    return await _run_merged("housekeeping", owner, kwargs)


async def action_email_assistant(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Inbox pass, one step per option."""
    return await _run_merged("email_assistant", owner, kwargs)


def _window_tidy(action: str):
    async def run(owner: str = None, **kwargs) -> Tuple[str, bool]:
        """A list window's Tidy, one step per option."""
        return await _run_merged(action, owner, kwargs)
    run.__name__ = f"action_{action}"
    return run


action_memory_tidy = _window_tidy("memory_tidy")
action_wiki_tidy = _window_tidy("wiki_tidy")
action_documents_tidy = _window_tidy("documents_tidy")
action_entities_tidy = _window_tidy("entities_tidy")
action_chats_tidy = _window_tidy("chats_tidy")


def _prompt_params(kwargs) -> dict:
    import json as _json
    out: dict = {}
    text = str(kwargs.get("prompt") or "").strip()
    if text.startswith("{"):
        try:
            loaded = _json.loads(text)
            if isinstance(loaded, dict):
                out = loaded
        except ValueError:
            pass
    params = kwargs.get("params")
    if isinstance(params, dict):
        out.update({k: v for k, v in params.items() if v is not None})
    return out


async def _watch_call(fn, *args):
    """One blocking web_watch check in thread. Timeout = WatchError."""
    import asyncio
    from src.automations import web_watch
    from src.constants import WEB_WATCH_ACTION_TIMEOUT_SECONDS
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout=WEB_WATCH_ACTION_TIMEOUT_SECONDS)
    except asyncio.TimeoutError as exc:
        raise web_watch.WatchError(
            f"The check took longer than {WEB_WATCH_ACTION_TIMEOUT_SECONDS}s and was stopped.") from exc


def _watch_target(params: dict, *keys: str) -> str:
    for key in keys:
        value = str(params.get(key) or "").strip()
        if value:
            return value
    return ""


async def action_watch_feed(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """New feed items since last run. Prompt JSON: {"url": "..."}."""
    import asyncio
    from src.automations import web_watch
    params = _prompt_params(kwargs)
    url = _watch_target(params, "url", "feed")
    if not url:
        return 'This watch has no feed address. Prompt JSON: {"url": "https://.../feed.xml"}', False
    try:
        feed, fresh, first = await _watch_call(web_watch.feed_check, owner, url, params.get("limit") or 0)
    except web_watch.WatchError as exc:
        return str(exc), False
    if first:
        return "Watching this feed from now on; the latest items:\n" + web_watch.render_feed(feed), True
    if not fresh:
        raise AutomationNoop("No new feed items.")
    return f"{len(fresh)} new item(s):\n" + web_watch.render_feed(feed, fresh, only_new=True), True


async def action_watch_page(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Page (or selector) changes since last run."""
    import asyncio
    from src.automations import web_watch
    params = _prompt_params(kwargs)
    url = _watch_target(params, "url")
    if not url:
        return 'This watch has no page address. Prompt JSON: {"url": "https://..."}', False
    try:
        out = await _watch_call(web_watch.page_check, owner, url, str(params.get("selector") or ""))
    except web_watch.WatchError as exc:
        return str(exc), False
    if not out["first"] and not out["changed"]:
        raise AutomationNoop("No change on the page.")
    return web_watch.render_page(out), True


async def action_watch_price(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Product price change, or price under "below"."""
    import asyncio
    from src.automations import web_watch
    params = _prompt_params(kwargs)
    url = _watch_target(params, "url")
    if not url:
        return 'This watch has no product page. Prompt JSON: {"url": "https://...", "below": 99}', False
    try:
        hit = await _watch_call(web_watch.price_check, owner, url, str(params.get("selector") or ""))
    except web_watch.WatchError as exc:
        return str(exc), False
    below = web_watch.parse_amount(params.get("below")) if params.get("below") not in (None, "") else None
    if below is not None:
        if hit["price"] > below:
            raise AutomationNoop(f"Price {web_watch.format_price(hit)} is not below {below}.")
        if not hit["first"] and not hit["changed"]:
            raise AutomationNoop("Price unchanged (already reported).")
        return f"Price is below {below}: " + web_watch.render_price(hit), True
    if not hit["first"] and not hit["changed"]:
        raise AutomationNoop("Price unchanged.")
    return web_watch.render_price(hit), True


async def action_watch_release(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """New GitHub releases / Hugging Face model updates since last run."""
    import asyncio
    from src.automations import web_watch
    params = _prompt_params(kwargs)
    target = _watch_target(params, "url")
    if not target and _watch_target(params, "repo"):
        target = "github:" + _watch_target(params, "repo")
    if not target and _watch_target(params, "model"):
        target = "hf:" + _watch_target(params, "model")
    if not target:
        return 'This watch names no project. Prompt JSON: {"repo": "owner/name"} or {"model": "org/name"}', False
    try:
        info, fresh, first = await _watch_call(web_watch.release_check, owner, target)
    except web_watch.WatchError as exc:
        return str(exc), False
    if first:
        return "Watching from now on; the latest:\n" + web_watch.render_releases(info), True
    if not fresh:
        raise AutomationNoop("No new release.")
    return web_watch.render_releases(info, fresh, only_new=True), True


async def _starred_emails(owner, account_id, folder: str, limit: int) -> list:
    """Folder's starred (Flagged) emails, newest first, via app's email list API."""
    import httpx
    from src.tools.impl._common import _INTERNAL_BASE, _internal_headers
    query = {"folder": folder or "INBOX", "filter": "favorites", "limit": max(1, min(int(limit or 25), 100))}
    if account_id:
        query["account_id"] = account_id
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.get(f"{_INTERNAL_BASE}/api/email/list", params=query, headers=_internal_headers(owner))
    if resp.status_code != 200:
        raise RuntimeError(f"email list answered HTTP {resp.status_code}")
    data = resp.json() or {}
    if data.get("error"):
        raise RuntimeError(str(data["error"]))
    return [e for e in (data.get("emails") or []) if isinstance(e, dict) and e.get("uid")]


async def action_email_starred_tasks(owner: str = None, **kwargs) -> Tuple[str, bool]:
    """Each newly starred email -> one task."""
    from src.automations import web_watch
    from src.constants import TASK_RUN_UNDO_HINT
    from src.tasks import batches as task_batches
    from src.tasks.store import task_owner
    params = _prompt_params(kwargs)
    folder = str(params.get("folder") or "INBOX")
    account_id = str(params.get("account_id") or "") or _email_automation_account_id(kwargs)
    try:
        emails = await _starred_emails(owner, account_id, folder, int(params.get("limit") or 25))
    except Exception as exc:  # noqa: BLE001
        return f"Could not read starred email: {exc}", False
    items = [{"id": f"{account_id or ''}:{folder}:{e['uid']}", **e} for e in emails]
    key = f"starred_email:{account_id or ''}:{folder}"
    async with _starred_lock(owner, key):
        fresh, first = web_watch.new_since_last(owner, key, items, save=False, baseline=True)
        fresh_ids = {i["id"] for i in fresh}
        still = [i["id"] for i in items if i["id"] not in fresh_ids]
        if first:
            web_watch.mark_seen(owner, key, [i["id"] for i in items])
            return (f"Watching starred email from now on; {len(items)} already starred "
                    f"email(s) left as they are."), True
        if not fresh:
            web_watch.mark_seen(owner, key, still)
            raise AutomationNoop("No newly starred email.")
        calls = []
        for e in fresh:
            sender = e.get("from_name") or e.get("from_address") or "unknown sender"
            when = e.get("date_display") or e.get("date") or ""
            args = {"action": "add", "title": str(e.get("subject") or "(no subject)")[:200],
                    "content": f"Starred email from {sender}" + (f", {when}" if when else "")
                               + f" (folder {folder}, uid {e['uid']})."}
            if params.get("list"):
                args["list"] = str(params["list"])
            if params.get("due"):
                args["due"] = str(params["due"])
            calls.append(args)
        out = await task_batches.apply(task_owner(owner), calls, job="email_starred", label="Starred email",
                                       untrusted=True)
        made, failed, done_ids = [], [], []
        for e, args, result in zip(fresh, calls, out["results"]):
            if task_batches.ok(result):
                made.append(args["title"])
                done_ids.append(e["id"])
            else:
                failed.append(f"{args['title']}: {result.get('error') or 'failed'}")
        web_watch.mark_seen(owner, key, done_ids + still)
    task_batches.note_on_automation_run(out["run"], kwargs.get("run_id"))
    if not made:
        return "Could not add tasks for the starred email: " + "; ".join(failed[:3]), False
    text = f"Added {len(made)} task(s) from starred email: " + "; ".join(made[:10])
    if failed:
        text += f". {len(failed)} could not be added; they are tried again next run."
    if out["run"]:
        text += f". {TASK_RUN_UNDO_HINT}"
    return text, True


_STARRED_LOCKS: dict = {}


def _starred_lock(owner, key: str):
    import asyncio
    lock_key = (str(owner or ""), key)
    lock = _STARRED_LOCKS.get(lock_key)
    if lock is None:
        lock = _STARRED_LOCKS[lock_key] = asyncio.Lock()
    return lock


RESULT_RECORD_ACTIONS = {"email_assistant": "processed", "ticktick_sync": "synced", "daily_brief": "built",
                         "watch_feed": "found", "watch_page": "found", "watch_price": "found",
                         "watch_release": "found"}


def result_record(action: str, text) -> Optional[dict]:
    """Record ({area, items, undo: []}) from result lines, or None."""
    word = RESULT_RECORD_ACTIONS.get(action or "")
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    if not word or not lines:
        return None
    from src.data import housekeeping_runs
    return housekeeping_runs.new_record(action, [housekeeping_runs.item(word, ln) for ln in lines])


def _notebook_action(name: str):
    async def run(**kwargs) -> Tuple[str, bool]:
        from src.automations import notebook_jobs
        return await notebook_jobs.ACTION_FUNCS[name](**kwargs)
    run.__name__ = f"action_{name}"
    return run


def _lazy_action(module: str, name: str):
    """Action from its own module, imported at run time."""
    async def run(**kwargs) -> Tuple[str, bool]:
        import importlib
        return await getattr(importlib.import_module(module), name)(**kwargs)
    run.__name__ = name
    return run


BUILTIN_ACTIONS = {
    "notify": action_notify,
    "housekeeping": action_housekeeping,
    "email_assistant": action_email_assistant,
    "memory_tidy": action_memory_tidy, "wiki_tidy": action_wiki_tidy,
    "documents_tidy": action_documents_tidy, "entities_tidy": action_entities_tidy, "chats_tidy": action_chats_tidy,
    "consolidate_memory": action_consolidate_memory,
    "daily_brief": action_daily_brief,
    "learn_sender_signatures": action_learn_sender_signatures,
    "ssh_command": action_ssh_command,
    "run_script": action_run_script,
    "run_local": action_run_local,
    "test_skills": action_test_skills,
    "audit_skills": action_audit_skills,
    "notebook_file_chats": _notebook_action("notebook_file_chats"),
    "notebook_file_email": _notebook_action("notebook_file_email"),
    "notebook_file_research": _notebook_action("notebook_file_research"),
    "ticktick_sync": action_ticktick_sync,
    "vault_enrich": action_vault_enrich,
    "organise_tidy": action_organise_tidy,
    "organise_cards": action_organise_cards,
    "organise_harvest": action_organise_harvest,
    "photo_read": action_photo_read,
    "second_pass": action_second_pass,
    "lookout_system_review": action_lookout_system_review,
    "suggest_automations": action_suggest_automations,
    "bulk_tidy": action_bulk_tidy,
    "memory_extract": action_memory_extract,
    "data_backup": action_data_backup,
    "system_status": action_system_status,
    "watch_feed": action_watch_feed,
    "watch_page": action_watch_page,
    "watch_price": action_watch_price,
    "watch_release": action_watch_release,
    "email_starred_tasks": action_email_starred_tasks,
    "file_inbox": _lazy_action("src.automations.file_filer", "action_file_inbox"),
    "voice_memo_inbox": _lazy_action("src.automations.voice_memos", "action_voice_memo_inbox"),
    "project_review": _lazy_action("src.projects.weekly_review", "action_project_review"),
}

BUILTIN_ACTION_INFO = {
    "notify": "Send the automation's text as a reminder to its output target (no AI model)",
    "housekeeping": "Daily clean-up, one option per job: empty chats, junk documents, old research, archived chats and old uploads to the Trash, Trash purge (old Trash items, Activity runs and notification log entries); for an admin also broken research files, the projects lifecycle, unused uploads (upload-folder files older than 30 days that nothing uses: chats, documents, Gallery, notes, wiki pages, automations, research, scheduled email, settings and personas), draft cards and ownerless data. Each change has its Undo on the run; the Library / Research / Trash buttons run one option. No AI model. Prompt JSON (optional): {\"steps\": [\"empty_chats\", \"trash\", ...]}",
    "memory_tidy": "Memory window Tidy, one option per step: merge duplicates, trim long memories, fold into pages, trim the always-on rules (proposals in Needs you). Each change has its Undo on the run. Prompt JSON (optional): {\"steps\": [\"dedupe\", \"trim\", \"fold\", \"rules\"]}",
    "wiki_tidy": "Wiki window Tidy, one option per step: an Organise run over the wiki, timelines from changed pages, attachments re-homed beside their notes. Each change has its Undo on the run. Prompt JSON (optional): {\"steps\": [\"organise\", \"timeline\", \"rehome\"]}",
    "documents_tidy": "Documents window Tidy, one option per step: junk and duplicates to the Trash (placeholder titles fixed), an Organise run over the documents. Each change has its Undo on the run. Prompt JSON (optional): {\"steps\": [\"junk\", \"sort\"]}",
    "entities_tidy": "Entities window Tidy, one option per step: entities harvested from new or changed wiki pages, timelines from changed entity pages. Each change has its Undo on the run. Prompt JSON (optional): {\"steps\": [\"harvest\", \"timeline\"]}",
    "chats_tidy": "Chats Tidy, one option per step: empty chats to the Trash, an Organise run that sorts chats into folders. Each change has its Undo on the run. Prompt JSON (optional): {\"steps\": [\"empty\", \"sort\"]}",
    "email_assistant": "One pass over new inbox mail, one option per job: summaries, tags and urgent alerts, calendar events, reply drafts (nothing is sent), translations. Prompt JSON (optional): {\"steps\": [\"summaries\", \"tags\"], \"account_id\": \"...\"}",
    "consolidate_memory": "Remove duplicate memories",
    "daily_brief": "Build a morning digest: today's dated tasks and subscribed calendars, unread email count + top senders, active todos",
    "learn_sender_signatures": "LLM learns each sender's signature from 3+ of their recent emails; cached per address so future renders fold sigs reliably without heuristics",
    "ssh_command": "Run a shell command on a local or remote host",
    "run_script": "Run a script locally or on OUTIS_SCRIPT_HOST",
    "test_skills": "Run the per-skill Test on every skill: agent run + LLM judge → records verdict on the skill (pass/needs_work/fail/inconclusive). Advisory only — never rewrites or demotes anything.",
    "audit_skills": "Audit unaudited skills (on demand from the Skills panel: all or selected skills): test, narrow metadata, self-edit/retry, optional teacher rewrite, tag duplicates/trivial skills, and publish/draft using the auto-approve threshold.",
    "notebook_file_chats": "Agent files chats into the wiki: on demand the chats you name (/file, Save to wiki), on schedule recent chats with unfiled messages. Prompt JSON: {\"chats\": [ids], \"focus\": \"...\"}",
    "notebook_file_email": "Agent files one email into the wiki (an email's More > Save to wiki). Prompt JSON: {\"uid\": \"...\", \"folder\": \"INBOX\"}",
    "notebook_file_research": "Agent files a research's key facts, entities and topics into wiki pages that link back to it (the research's Add to wiki); a re-run takes only what is new. Prompt JSON: {\"project_id\": \"...\"}",
    "ticktick_sync": "Push task edits to TickTick and pull its lists (schedule follows the TickTick sync interval)",
    "vault_enrich": "Fill missing tags on wiki pages you wrote (utility model; summaries come from the Organise: Cards automation) and embed new sections; pausing it also stops search embeddings",
    "organise_tidy": "Organise: cards, clusters, persona lenses per step (Settings > Library & Wiki > Tidy), then every change applied with its own Undo (move, rename, tag, merge, split, rewrite, link, create, archive), folder index pages and a review jury that may undo a clearly worse run. Weekly over chats, documents, notes and the wiki; the Tidy buttons, a page's Tidy, organise_wiki tidy and /tidy start it too. Prompt JSON (optional): {\"area\": \"wiki\", \"folder\": \"...\"}",
    "organise_cards": "Organise step 0: an index card (summary, key facts, tags, entities, links, nearest neighbours) for every chat, document, daily note and wiki page whose content changed, on the Utility model with a fact check against the text; wiki pages get the summary in frontmatter, plus aliases for new or changed record pages (bounded per night; one Undo). Prompt JSON (optional): {\"area\": \"wiki\", \"budget\": 100000, \"tag_all\": true}",
    "organise_harvest": "Organise harvest: chats, Library documents, notes and research reports quiet for 2 days (and changed since their last harvest), plus trusted email and new / changed trusted wiki pages (people / orgs only: entities + links on the page, a few dozen pages a night), go through the harvest-step persona lenses; what is new becomes memories, entities (auto-created), draft skills and wiki pages, each with a back link, the source's trust (citations kept) and its own Undo; sources are never changed, only emptied chats are archived (never pinned or project chats; the Trash is Housekeeping's Archived chats option). Then trusted memories fold into wiki pages (each page change with its own Undo; contradictions it can't settle go to the Memory window). Prompt JSON (optional): {\"budget\": 200000, \"sources\": [\"chats\", \"documents\", \"notes\", \"research\", \"wiki\", \"email\"]}",
    "photo_read": "Overnight queue: each new Gallery photo once through the Vision model: a caption (when it has none), the text on it (searchable in the Gallery) and a \"document\" tag for photos of pages, receipts and screens of text; a stopped run continues with the photos not read yet.",
    "second_pass": "Overnight queue: the Main model checks again the day's automation answer checks (the Utility model's pass / miss) and lists only the runs where the two disagree; nothing is changed or re-sent.",
    "lookout_system_review": "Lookout System Review, weekly: an outside look at how you use Outis since the last review (chats, tool calls, models, automations, Activity, Lookout, knowledge gaps, tasks, research runs, notes / documents / research reports / trusted email; an admin's review adds all users, settings, hosts and logs) through the review lenses (Settings > Lookout > System review); writes memories, entities and wiki pages with Undo, offers settings / automation / skill cards in Lookout (nothing runs until you confirm), files the report in the wiki Reviews/ folder and notifies you. Lookout > System review > Review now starts it too.",
    "suggest_automations": "Weekly: looks for requests you repeat in chats at a regular time or weekday (the last 4 weeks; not automation chats or archived projects) and, with a local Utility model, proposes at most one automation a week in Needs you: Create opens it in the editor, nothing is saved by itself; Dismiss is remembered. Off: Settings > Automations, Suggest automations",
    "bulk_tidy": "Record of the Bulk dialogs' runs (retag / move / archive / improve wiki pages, notes, documents), each with Undo; started only from those dialogs",
    "memory_extract": "Record of memory extraction after chat turns: each run that saved memories / entities or failed, with its steps (model call, what it saved); started only by chats",
    "data_backup": "Full backup zip of your data (chats, wiki and its history, settings, gallery, ...) into the backup folder, checked; oldest pruned (Settings > Data > Scheduled backups)",
    "system_status": "Health check, no AI model: service probes (search, page reader, notifications, mail, model hosts, vector memory), the last Data Backup run, free space on the data disk and the agent sandbox's SSH; notifies (Settings > Notifications, System status) only when a check's status changed since the last run",
    "watch_feed": "New items of an RSS/Atom/JSON Feed since the last run (nothing new = nothing sent). Prompt JSON: {\"url\": \"...\"}",
    "watch_page": "What changed on a web page since the last run. Prompt JSON: {\"url\": \"...\", \"selector\": \"optional CSS\"}",
    "watch_price": "A product page's price: reports a change, or with below only a price under it. Prompt JSON: {\"url\": \"...\", \"below\": 99}",
    "watch_release": "New GitHub releases or Hugging Face model updates. Prompt JSON: {\"repo\": \"owner/name\"} or {\"model\": \"org/name\"}",
    "email_starred_tasks": "Turn each newly starred email into a task. Prompt JSON (optional): {\"list\": \"Inbox\", \"due\": \"tomorrow\"}",
    "file_inbox": "Scan & download filer: each file in the Inbox folder is read (text layer, local OCR), renamed YYYY-MM-DD issuer subject.ext, moved into a folder from your fixed category list, added to the Library with its date, issuer, amount and due date, and linked to the issuer's entity on an exact name match (else proposed in Needs you). The Utility model is asked only for what the text leaves open. Every move, document and link has its Undo; Test (no changes) shows the plan. Prompt JSON: {\"filed\": \"Shared/Filed\", \"categories\": [\"Bills\", \"Bank\", \"Other\"], \"fallback\": \"Other\"}",
    "voice_memo_inbox": "Voice memo inbox: each audio file in the memo folder is transcribed (Settings > Voice; long ones overnight), summarised and split: the transcript and notes become notes, tasks go to your list, calendar events wait for your approval (Approve on the automation). Handled memos move to Done; every change has its Undo; Test (no changes) shows the plan. Prompt JSON: {\"list\": \"Inbox\", \"transcribe\": \"auto\"}",
    "project_review": "Weekly review of one project (code, build or both): reads its page, Log, tasks and issues, parts and dates, CI and milestones; refreshes the board card (TLDR + size; a card you wrote stays), proposes next steps as task cards in the project's review chat (nothing is added until you save a card) and writes one Log line. Switched on from the project's Overview. Prompt JSON: {\"project_id\": \"pj-...\"}",
}

EMAIL_ACTIONS = frozenset({
    "email_assistant",
    "learn_sender_signatures", "notebook_file_email", "email_starred_tasks",
})
NO_MAIL_ACCOUNT_REASON = "No mail account"

MODEL_ACTIONS = frozenset({
    "email_assistant",
    "memory_tidy", "wiki_tidy", "documents_tidy", "entities_tidy", "chats_tidy",
    "learn_sender_signatures", "test_skills", "audit_skills",
    "consolidate_memory", "daily_brief",
    "notebook_file_chats", "notebook_file_email", "notebook_file_research", "vault_enrich",
    "organise_tidy",
    "organise_cards",
    "organise_harvest",
    "lookout_system_review",
    "suggest_automations",
    "photo_read", "second_pass",
    "file_inbox", "voice_memo_inbox",
    "project_review",
})


def action_uses_model(name) -> bool:
    return str(name or "") in MODEL_ACTIONS
