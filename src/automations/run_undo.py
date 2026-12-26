""""Undo this run" for Prompt automation runs."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

from src.constants import WIKI_TOOLS

logger = logging.getLogger(__name__)

UNDO_CALL_TOOLS = frozenset({"change_task", "save_automation", "automation_settings", "control_automation",
                             "manage_email"})
VAULT_TOOLS = WIKI_TOOLS | frozenset({"manage_memory", "change_entity", "entity_facts", "link_entities",
                         "manage_timeline"})
TRASH_SOURCES = frozenset({"tasks", "automations"})
UNDO_KEY = "undo"
RETRY_STATUSES = frozenset({"failed", "running"})
_NO_FP = "-"
_TASK_FIELDS = ("title", "content", "desc", "kind", "start_at", "due_at", "all_day", "timezone", "rrule",
                "repeat_from", "reminders", "priority", "tags", "status", "checklist", "list_id", "column_id",
                "parent_id", "deleted_at")
_AUTOMATION_FIELDS = ("name", "prompt", "status", "automation_type", "action", "schedule", "cron_expression",
                      "interval_minutes", "run_at", "trigger_type", "trigger_event", "output_target")
# run bookkeeping, never restored
_COLS_SKIP = frozenset({"id", "owner", "created_at", "updated_at", "last_run", "run_count", "consecutive_failures",
                        "last_success_at", "last_failure_at", "next_run", "retry_attempt",
                        "unreachable_since", "mute_until_success",
                        "version", "lessons_rejected"})


class UndoError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def _base(tool: Any) -> str:
    from src.tools.describe import base_tool
    return base_tool(tool)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# ── at call time ──────────────────────────────────────────────────────────

def inverse_call(tool: Any, args_text: Any, result: Any, output: Any) -> Optional[Dict[str, Any]]:
    """Inverse {"tool", "args"} of automation / automation / email-flag change, or None."""
    base = _base(tool)
    if base not in UNDO_CALL_TOOLS or not isinstance(result, dict):
        return None
    if result.get("blocked") or result.get("error") or result.get("exit_code") not in (0, None):
        return None
    try:
        args = json.loads(args_text) if isinstance(args_text, str) else args_text
    except (TypeError, ValueError):
        return None
    if not isinstance(args, dict):
        return None
    if base == "manage_email" and str(args.get("action") or "") not in ("read", "unread"):
        return None
    from src.lookout.pane import action_outcome
    undo = action_outcome(base, args, result, str(output or "")).get("undo")
    if not isinstance(undo, dict) or undo.get("tool") not in UNDO_CALL_TOOLS or not isinstance(undo.get("args"), dict):
        return None
    return {"tool": undo["tool"], "args": undo["args"]}


def undo_fields(tool: Any, args_text: Any, result: Any, output: Any) -> Dict[str, Any]:
    """Undo data for call's tool_output event (server-side only)."""
    out: Dict[str, Any] = {}
    call = inverse_call(tool, args_text, result, output)
    if call:
        out["undo_call"] = call
    if not isinstance(result, dict) or result.get("error") or result.get("exit_code") not in (0, None):
        return out
    base = _base(tool)
    trash = result.get("trash")
    if (base in ("change_task", "control_automation") and isinstance(trash, dict)
            and trash.get("source") in TRASH_SOURCES and trash.get("id")):
        out["undo_trash"] = {"source": str(trash["source"]), "id": str(trash["id"])}
    cols = result.get("previous_cols")
    if base in ("save_automation", "automation_settings") and isinstance(cols, dict) and cols.get("id") and cols.get("before"):
        out["undo_cols"] = {"id": str(cols["id"]), "before": cols["before"], "after": cols.get("after") or {}}
    sets = result.get("settings_undo")
    if base == "manage_settings" and isinstance(sets, dict) and isinstance(sets.get("before"), dict) and sets["before"]:
        out["undo_settings"] = {"before": sets["before"], "after": sets.get("after") or {}}
    return out


def _target(call: Dict[str, Any]) -> tuple:
    args = call.get("args") or {}
    if call.get("tool") == "change_task":
        return "task", str(args.get("id") or args.get("task_id") or "")
    if call.get("tool") == "manage_email":
        return "email", str(args.get("uid") or args.get("uids") or "")
    return "automation", str(args.get("automation_id") or args.get("id") or "")


def _fp(row, fields) -> str:
    vals = [str(getattr(row, f, None)) for f in fields]
    return hashlib.sha256("\x1f".join(vals).encode("utf-8")).hexdigest()[:24]


def fingerprint(call: Dict[str, Any], db=None) -> Optional[str]:
    """Undo target as now (None: gone)."""
    from core.database import Automation, SessionLocal, TaskItem
    kind, tid = _target(call)
    if not tid:
        return None
    if kind == "email":
        return _NO_FP
    own = db is None
    db = db or SessionLocal()
    try:
        if kind == "task":
            row = db.query(TaskItem).filter(TaskItem.id == tid).first()
            return None if row is None else _fp(row, _TASK_FIELDS)
        row = db.query(Automation).filter(Automation.id == tid).first()
        return None if row is None else _fp(row, _AUTOMATION_FIELDS)
    finally:
        if own:
            db.close()


def _target_owned(call: Dict[str, Any], owner: str, db) -> bool:
    from core.database import Automation, TaskItem
    kind, tid = _target(call)
    if kind == "email":
        return True
    if kind == "task":
        from src.tasks.store import task_owner
        row = db.query(TaskItem.owner).filter(TaskItem.id == tid).first()
        return row is not None and (row[0] or "") == (task_owner(owner) or "")
    row = db.query(Automation.owner).filter(Automation.id == tid).first()
    return row is not None and (row[0] or "") == (owner or "")


def encode_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return {"$dt": value.isoformat()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return {"$str": str(value)}


def _decode_value(value: Any) -> Any:
    if isinstance(value, dict) and "$dt" in value:
        try:
            return datetime.fromisoformat(str(value["$dt"]))
        except ValueError:
            return None
    if isinstance(value, dict) and "$str" in value:
        return str(value["$str"])
    return value


def column_snapshot(row) -> Dict[str, Any]:
    """Encoded automation columns before edit, for :func:`column_changes`."""
    return {c.name: encode_value(getattr(row, c.name, None)) for c in row.__table__.columns
            if c.name not in _COLS_SKIP}


def column_changes(row, before: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """{id, before, after} of changed columns, or None."""
    now = column_snapshot(row)
    keys = [k for k in before if before.get(k) != now.get(k)]
    if not keys:
        return None
    return {"id": str(row.id), "before": {k: before[k] for k in keys}, "after": {k: now.get(k) for k in keys}}


# ── plan ──────────────────────────────────────────────────────────────────

def _details(run) -> Dict[str, Any]:
    from src.automations.run_changes import _details as details
    return details(run)


def _bulk_run(rec: Dict[str, Any]) -> str:
    from src.tools.describe import _BULK_UNDO_RE
    run = str(rec.get("bulk_run") or "")
    return run if _BULK_UNDO_RE.fullmatch(run) else ""


def _session(automation, details: Dict[str, Any]) -> Optional[str]:
    from src.automations.run_changes import session_of
    return session_of(automation, details)


def _window(run) -> Optional[tuple]:
    from src.automations.run_changes import window
    span = window(run)
    if span is None or getattr(run, "finished_at", None) is None:
        return None
    return span


def _vault_unit(owner: str, automation, run, details: Dict[str, Any], exclude: set) -> Optional[Dict[str, Any]]:
    """Run's vault undo: own job, else chat jobs in window."""
    try:
        from src.vault import history as vault_history
        job = details.get("changes_job")
        if job:
            return {"jobs": [str(job)], "window": None} if vault_history.job_has_rows(owner or None, str(job)) else None
        session, window = _session(automation, details), _window(run)
        if not session or window is None:
            return None
        jobs = [j for j in vault_history.window_jobs(owner or None, session, *window) if j not in exclude]
        return {"jobs": jobs, "window": window} if jobs else None
    except Exception:
        logger.debug("run undo: vault history unavailable", exc_info=True)
        return None


def _none(i: int, label: str, message: str) -> Dict[str, Any]:
    return {"pos": i, "key": f"none:{i}", "kind": "none", "label": label, "message": message}


def plan(owner: str, automation, run) -> List[Dict[str, Any]]:
    """Run's undo units, newest first."""
    details = _details(run)
    recs = [r for r in details.get("changes") or [] if isinstance(r, dict)]
    units: List[Dict[str, Any]] = []
    docs: Dict[str, Dict[str, Any]] = {}
    bulk: set = set()
    vault_pos = -1
    for i, r in enumerate(recs):
        tool = _base(r.get("tool"))
        label = r.get("title") or r.get("tool") or "Change"
        if r.get("uncertain"):
            units.append(_none(i, label, "This call may or may not have gone through; nothing recorded to undo. "
                                         "Check it."))
            continue
        doc = r.get("doc") if isinstance(r.get("doc"), dict) else None
        if doc and doc.get("id"):
            d = docs.setdefault(str(doc["id"]), {"kind": "document", "key": f"doc:{doc['id']}", "id": str(doc["id"]),
                                                 "lo": None, "hi": 0, "created": False,
                                                 "label": doc.get("title") or label})
            v = int(doc.get("version") or 0)
            if v:
                d["lo"] = v if d["lo"] is None else min(d["lo"], v)
                d["hi"] = max(d["hi"], v)
            d["created"] = d["created"] or doc.get("action") == "create"
            d["pos"] = i
            continue
        run_id = _bulk_run(r)
        if run_id:
            bulk.add(run_id)
            units.append({"pos": i, "key": f"bulk:{run_id}", "kind": "bulk", "run": run_id, "label": label})
            continue
        if tool in VAULT_TOOLS or r.get("vault"):
            vault_pos = i
            continue
        trash = r.get("undo_trash")
        if isinstance(trash, dict) and trash.get("source") in TRASH_SOURCES and trash.get("id"):
            units.append({"pos": i, "key": f"trash:{trash['source']}:{trash['id']}", "kind": "trash",
                          "source": str(trash["source"]), "id": str(trash["id"]), "label": label})
            continue
        cols = r.get("undo_cols")
        if isinstance(cols, dict) and cols.get("id") and isinstance(cols.get("before"), dict):
            units.append({"pos": i, "key": f"cols:{i}", "kind": "cols", "id": str(cols["id"]),
                          "before": cols["before"], "after": cols.get("after") or {}, "label": label})
            continue
        filed = r.get("undo_file")
        if isinstance(filed, dict) and filed.get("op"):
            units.append({"pos": i, "key": f"file:{i}", "kind": "file", "entry": filed, "label": label})
            continue
        link = r.get("undo_link")
        if isinstance(link, dict) and link.get("id"):
            units.append({"pos": i, "key": f"link:{link['id']}", "kind": "link", "id": str(link["id"]),
                          "label": label})
            continue
        task_run = str(r.get("task_run") or "")
        if task_run.startswith("tr_"):
            units.append({"pos": i, "key": f"taskrun:{task_run}", "kind": "taskrun", "run": task_run,
                          "label": label})
            continue
        sets = r.get("undo_settings")
        if isinstance(sets, dict) and isinstance(sets.get("before"), dict) and sets["before"]:
            units.append({"pos": i, "key": f"settings:{i}", "kind": "settings", "before": sets["before"],
                          "after": sets.get("after") or {}, "label": label})
            continue
        call = r.get("undo_call")
        if isinstance(call, dict) and call.get("tool") in UNDO_CALL_TOOLS and r.get("fp"):
            units.append({"pos": i, "key": f"call:{i}", "kind": "call", "call": call, "fp": r["fp"], "label": label})
            continue
        units.append(_none(i, label, r.get("no_undo")
                           or f"Can't be undone here ({r.get('tool') or 'this tool'} has no undo)."))
    for d in docs.values():
        d["created"] = d["created"] or d["lo"] == 1
        units.append(d)
    if vault_pos >= 0:
        vault = _vault_unit(owner, automation, run, details, bulk)
        units.append({"pos": vault_pos, "key": "vault", "kind": "vault", "label": "Wiki, notes and memory pages",
                      **vault} if vault else
                     _none(vault_pos, "Wiki, notes and memory pages",
                           "No page history recorded for this run; can't be undone."))
    units.sort(key=lambda u: -u["pos"])
    return units


def undoable(units: List[Dict[str, Any]]) -> bool:
    return any(u["kind"] != "none" for u in units)


def _covered(done: Dict[str, Any]) -> Dict[str, str]:
    """{unit key: status} of earlier outcome (vault pages under "vault")."""
    out: Dict[str, str] = {}
    for it in done.get("items") or []:
        if not isinstance(it, dict) or not it.get("key"):
            continue
        key = str(it["key"])
        unit = "vault" if key.startswith("vault") else key
        st = str(it.get("status") or "")
        if out.get(unit) in RETRY_STATUSES:
            continue
        out[unit] = st
    return out


def _todo(units: List[Dict[str, Any]], done: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Units an Undo / retry still must run."""
    if not isinstance(done, dict):
        return [u for u in units]
    covered = _covered(done)
    if not any(isinstance(i, dict) and i.get("key") for i in done.get("items") or []):
        return []
    return [u for u in units if u["kind"] != "none" and (covered.get(u["key"]) in RETRY_STATUSES
                                                          or u["key"] not in covered)]


def _type_ok(automation) -> bool:
    kind = getattr(automation, "automation_type", None) or "llm"
    if kind == "action":
        from src.constants import AUTOMATION_RECORDED_ACTIONS
        return (getattr(automation, "action", None) or "") in AUTOMATION_RECORDED_ACTIONS
    return kind in ("llm", "research")


def can_undo(owner: str, automation, run) -> bool:
    """Show "Undo this run" while undoable changes remain."""
    if not _type_ok(automation) or getattr(run, "status", "") in ("queued", "running"):
        return False
    try:
        units = plan(owner, automation, run)
        done = _details(run).get(UNDO_KEY)
        if isinstance(done, dict):
            return bool(_todo(units, done))
        return undoable(units)
    except Exception:
        logger.debug("run undo plan failed", exc_info=True)
        return False


# ── apply ─────────────────────────────────────────────────────────────────

def _item(unit: Dict[str, Any], status: str, message: str = "", **extra: Any) -> Dict[str, Any]:
    out = {"key": str(unit.get("key") or ""), "kind": unit["kind"] if unit["kind"] != "none" else "call",
           "label": str(unit.get("label") or "")[:200], "status": status}
    if message:
        out["message"] = message[:300]
    out.update(extra)
    return out


_CHANGED = "Changed since the run; left as it is."


def _undo_document(owner: str, unit: Dict[str, Any]) -> Dict[str, Any]:
    from core.database import Document, DocumentVersion, SessionLocal
    from src.automations.action_policy import owner_privilege
    if not owner_privilege(owner or None, "can_use_documents"):
        return _item(unit, "cannot", "Your account can't edit documents.")
    if not unit.get("hi"):
        return _item(unit, "cannot", "The run didn't record the document's version.")
    with SessionLocal() as db:
        doc = db.query(Document).filter(Document.id == unit["id"]).first()
        if doc is None:
            return _item(unit, "skipped", "Deleted since the run; left as it is.")
        if (doc.owner or "") != (owner or ""):
            return _item(unit, "cannot", "Not your document.")
        if int(doc.version_count or 0) != int(unit["hi"]):
            return _item(unit, "skipped", _CHANGED)
        from src.research.store import is_read_only
        if is_read_only(doc):
            return _item(unit, "cannot", "Generated research documents are read-only.")
        if unit.get("created"):
            db.close()
            from src.data import trash
            trash.trash(owner or None, "documents", unit["id"])
            return _item(unit, "undone", "Created by the run; moved to the Trash.")
        old = (db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id,
                                                DocumentVersion.version_number == int(unit["lo"] or 1) - 1).first())
        if old is None:
            return _item(unit, "cannot", "The version before the run is no longer kept.")
        from src.documents.actions import restore_version
        restore_version(db, doc, old)
        db.commit()
        return _item(unit, "undone", f"Back to version {old.version_number} (kept as a new version).")


def _undo_vault(owner: str, unit: Dict[str, Any], only: Optional[set] = None) -> List[Dict[str, Any]]:
    from src.data import housekeeping_runs
    from src.vault import history as vault_history
    items: List[Dict[str, Any]] = []
    before = housekeeping_runs._memory_ids()
    for job in reversed(unit["jobs"]):
        try:
            since, until = unit["window"] if unit.get("window") else (None, None)
            out = vault_history.undo(owner or None, job=job, since=since, until=until, only=only)
        except vault_history.HistoryError as exc:
            if only is None:
                items.append(_item(unit, "skipped", str(exc)))
            continue
        for p in out.get("pages") or []:
            st = p.get("status")
            page = {"kind": "vault", "key": f"vault:{p.get('id') or p.get('path') or ''}",
                    "label": p.get("path") or p.get("id") or "Page"}
            if st == "restored":
                items.append(_item(page, "undone", "Put back as it was before the run."))
            elif st == "removed":
                items.append(_item(page, "undone", "Created by the run; moved to the Trash."))
            elif st == "conflict":
                items.append(_item(page, "skipped", _CHANGED))
            else:
                items.append(_item(page, "failed", p.get("message") or "Couldn't put it back."))
    if before is not None:
        housekeeping_runs._reindex_memories(before)
    return items


def _undo_bulk(owner: str, unit: Dict[str, Any]) -> Dict[str, Any]:
    from src.data import bulk_tidy
    try:
        out = bulk_tidy.undo(owner or None, unit["run"])
    except bulk_tidy.BulkError as exc:
        return _item(unit, "skipped", str(exc))
    n, c = int(out.get("undone") or 0), int(out.get("conflicts") or 0)
    if not n and c:
        return _item(unit, "skipped", f"{c} changed since the run; left as they are.")
    return _item(unit, "undone", f"{n} put back" + (f"; {c} changed since and left as they are." if c else "."))


def _undo_file(owner: str, unit: Dict[str, Any]) -> Dict[str, Any]:
    """One journaled file action back; changed since / a clash is reported, never overwritten."""
    from src.workspace import file_journal
    status, message = file_journal.undo(owner or None, unit["entry"])
    return _item(unit, status, message)


def _undo_link(owner: str, unit: Dict[str, Any]) -> Dict[str, Any]:
    """An entity link the run made goes again."""
    from src.entities import store as entity_store
    try:
        entity_store.unlink(owner or None, unit["id"])
    except entity_store.EntityError:
        return _item(unit, "skipped", "Gone since the run; left as it is.")
    return _item(unit, "undone", "Link removed.")


def _undo_taskrun(owner: str, unit: Dict[str, Any]) -> Dict[str, Any]:
    """An app-made task batch back (items changed since are skipped and named)."""
    from src.tasks import batches
    from src.tasks.store import task_owner
    try:
        out = batches.undo(task_owner(owner), unit["run"])
    except batches.BatchError as exc:
        return _item(unit, "skipped" if getattr(exc, "status", 400) in (404, 409) else "failed", str(exc))
    skipped = [str(x) for x in (out.get("skipped") or [])]
    if skipped and not out.get("undone"):
        return _item(unit, "skipped", _CHANGED)
    return _item(unit, "undone", ("Changed since, left as they are: " + ", ".join(skipped)[:200]) if skipped else "")


def _undo_trash(owner: str, unit: Dict[str, Any]) -> Dict[str, Any]:
    from src.data import trash
    try:
        trash.restore(owner or None, unit["source"], unit["id"])
    except trash.TrashError as exc:
        if getattr(exc, "status", 400) in (404, 409):
            return _item(unit, "skipped", "Not in the Trash any more; left as it is.")
        return _item(unit, "failed", str(exc))
    return _item(unit, "undone", "Back from the Trash.")


def _undo_cols(owner: str, unit: Dict[str, Any]) -> Dict[str, Any]:
    from core.database import Automation, SessionLocal
    with SessionLocal() as db:
        row = db.query(Automation).filter(Automation.id == unit["id"]).first()
        if row is None:
            return _item(unit, "skipped", "Gone since the run; left as it is.")
        if (row.owner or "") != (owner or ""):
            return _item(unit, "cannot", "Not your automation.")
        before, after = unit.get("before") or {}, unit.get("after") or {}
        cols = {c.name for c in row.__table__.columns} - _COLS_SKIP
        if any(k not in cols for k in before):
            return _item(unit, "cannot", "The automation's fields changed shape; can't put them back.")
        if any(encode_value(getattr(row, k, None)) != after.get(k) for k in before):
            return _item(unit, "skipped", _CHANGED)
        for k, v in before.items():
            setattr(row, k, _decode_value(v))
        if (row.trigger_type or "schedule") == "schedule" and row.status == "active":
            # next run from now, never stale time firing at once
            try:
                from src.automations.scheduler import _resolve_automation_timezone, compute_next_run
                row.next_run = compute_next_run(
                    row.schedule, row.scheduled_time, row.scheduled_day, row.scheduled_date,
                    cron_expression=row.cron_expression, tz_name=_resolve_automation_timezone(db, row))
            except Exception:
                logger.warning("run undo: next_run not recomputed", exc_info=True)
        db.commit()
        return _item(unit, "undone", "Back to its settings before the run: " + ", ".join(sorted(before))[:200] + ".")


_MISSING = {"$missing": True}


def _undo_settings(owner: str, unit: Dict[str, Any]) -> Dict[str, Any]:
    from src.settings.store import update_settings
    from src.automations.action_policy import owner_has_admin_automation_privileges
    if not owner_has_admin_automation_privileges(owner or None):
        return _item(unit, "cannot", "Only an admin can change settings.")
    before, after = unit.get("before") or {}, unit.get("after") or {}
    state = {"ok": False}

    def _mutate(current):
        if any(current.get(k, _MISSING) != after.get(k, _MISSING) for k in before):
            return
        for k, v in before.items():
            if v == _MISSING:
                current.pop(k, None)
            else:
                current[k] = v
        state["ok"] = True
    update_settings(mutate=_mutate)
    if not state["ok"]:
        return _item(unit, "skipped", _CHANGED)
    return _item(unit, "undone", "Back to " + ", ".join(f"{k} = {before[k]}" for k in sorted(before))[:200] + ".",
                 settings_changed=sorted(before))


async def _undo_call(owner: str, session_id: str, unit: Dict[str, Any], runner) -> Dict[str, Any]:
    import asyncio
    from core.database import SessionLocal

    def _check():
        with SessionLocal() as db:
            if not _target_owned(unit["call"], owner, db):
                return "gone"
            if unit["fp"] == _NO_FP:
                return "ok"
            return "ok" if fingerprint(unit["call"], db) == unit["fp"] else "changed"
    state = await asyncio.to_thread(_check)
    if state == "gone":
        return _item(unit, "skipped", "Gone since the run; left as it is.")
    if state == "changed":
        return _item(unit, "skipped", _CHANGED)
    call = unit["call"]
    try:
        result = await runner(owner, session_id, call["tool"], dict(call["args"]))
    except Exception as exc:
        return _item(unit, "failed", str(exc)[:300])
    result = result if isinstance(result, dict) else {"output": str(result)}
    if result.get("blocked") or result.get("error") or result.get("exit_code") not in (0, None):
        from src.lookout.pane import plain_result
        return _item(unit, "failed", plain_result(str(result.get("error") or result.get("output") or "")))
    return _item(unit, "undone")


async def _default_runner(owner, session_id, tool, args):
    from src.lookout.pane import run_tool
    return await run_tool(owner, session_id, tool, args, review_source="automation run undo")


def _load(owner: str, run_id: str):
    from core.database import Automation, SessionLocal, AutomationRun
    with SessionLocal() as db:
        run = db.query(AutomationRun).filter(AutomationRun.id == str(run_id or "")).first()
        automation = run is not None and db.query(Automation).filter(Automation.id == run.automation_id).first()
        if not run or not automation or (automation.owner or "") != (owner or ""):
            raise UndoError("Run not found", 404)
        db.expunge(run)
        db.expunge(automation)
        return automation, run


def _save(run_id: str, outcome: Dict[str, Any]) -> None:
    from core.database import SessionLocal, AutomationRun
    with SessionLocal() as db:
        row = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
        if row is not None:
            data = _details(row)
            data[UNDO_KEY] = outcome
            row.details = json.dumps(data, ensure_ascii=False)
            db.commit()


def _counts(outcome: Dict[str, Any]) -> Dict[str, Any]:
    items = outcome.get("items") or []
    for k in ("undone", "skipped", "cannot", "failed"):
        outcome[k] = sum(1 for i in items if i.get("status") == k)
    return outcome


def _merge(items: List[Dict[str, Any]], key: str, new: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """``items`` with unit ``key`` entries replaced by ``new``; undone pages stay undone."""
    if key == "vault":
        new_keys = {i["key"] for i in new}
        kept = [i for i in items if not (str(i.get("key") or "") == "vault"
                                         or (str(i.get("key") or "").startswith("vault:") and i["key"] in new_keys
                                             and i.get("status") != "undone"))]
        undone = {i["key"] for i in kept if str(i.get("key") or "").startswith("vault:")}
        return kept + [i for i in new if i["key"] not in undone]
    out, placed = [], False
    for i in items:
        if i.get("key") == key:
            if not placed:
                out.extend(new)
                placed = True
            continue
        out.append(i)
    if not placed:
        out.extend(new)
    return out


async def _apply_unit(owner: str, session_id: str, unit: Dict[str, Any], runner=None,
                      only: Optional[set] = None) -> List[Dict[str, Any]]:
    """Outcome items of one unit (never raises)."""
    import asyncio
    try:
        if unit["kind"] == "none":
            return [_item(unit, "cannot", unit.get("message") or "Can't be undone.")]
        if unit["kind"] == "document":
            new = [await asyncio.to_thread(_undo_document, owner, unit)]
        elif unit["kind"] == "vault":
            new = await asyncio.to_thread(_undo_vault, owner, unit, only)
        elif unit["kind"] == "bulk":
            new = [await asyncio.to_thread(_undo_bulk, owner, unit)]
        elif unit["kind"] == "trash":
            new = [await asyncio.to_thread(_undo_trash, owner, unit)]
        elif unit["kind"] == "cols":
            new = [await asyncio.to_thread(_undo_cols, owner, unit)]
        elif unit["kind"] == "settings":
            new = [await asyncio.to_thread(_undo_settings, owner, unit)]
        elif unit["kind"] == "file":
            new = [await asyncio.to_thread(_undo_file, owner, unit)]
        elif unit["kind"] == "link":
            new = [await asyncio.to_thread(_undo_link, owner, unit)]
        elif unit["kind"] == "taskrun":
            new = [await asyncio.to_thread(_undo_taskrun, owner, unit)]
        else:
            new = [await _undo_call(owner, session_id, unit, runner or _default_runner)]
    except Exception as exc:
        logger.warning("run undo: %s failed", unit["kind"], exc_info=True)
        new = [_item(unit, "failed", str(exc)[:300])]
    return new or [_item(unit, "skipped", "Nothing left to put back.")]


def plan_changes(owner: str, details: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Undo units of change records outside an automation run (``changes`` + ``changes_job``)."""
    return plan(owner, None, {"details": details})


async def undo_changes(owner: str, details: Dict[str, Any], *, session_id: str,
                       runner: Optional[Callable[..., Awaitable[Any]]] = None) -> Dict[str, Any]:
    """Undo change records once, newest first; outcome not stored."""
    import asyncio
    owner = owner or ""
    units = await asyncio.to_thread(plan_changes, owner, details)
    items: List[Dict[str, Any]] = []
    for unit in units:
        items.extend({**i, "pos": unit["pos"]} for i in await _apply_unit(owner, session_id, unit, runner))
    outcome: Dict[str, Any] = {"at": _now(), "items": items}
    if int(details.get("changes_more") or 0):
        outcome["not_recorded"] = int(details["changes_more"])
    return _counts(outcome)


def left_over(outcome: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Items still in place after an undo (gone-since items aren't)."""
    return [i for i in outcome.get("items") or []
            if i.get("status") in ("cannot", "failed") or (i.get("status") == "skipped" and i.get("message") == _CHANGED)]


async def undo_run(owner: str, run_id: str, *,
                   runner: Optional[Callable[..., Awaitable[Any]]] = None,
                   keys: Optional[List[str]] = None) -> Dict[str, Any]:
    """Undo finished Prompt run or retry unfinished items; returns stored outcome. ``keys`` = only these units
    (per-action Undo); the rest stays for a later Undo."""
    import asyncio
    owner = owner or ""
    automation, run = await asyncio.to_thread(_load, owner, run_id)
    if not _type_ok(automation):
        raise UndoError("Only Prompt automation runs are undone here.", 400)
    if run.status in ("queued", "running"):
        raise UndoError("Wait for the run to finish before undoing it.")
    from src.data.run_records import claim_undo
    with claim_undo("automation_run", run.id, UndoError("This run is being undone already.")):
        return await _undo_claimed(owner, run_id, runner, keys)


async def _undo_claimed(owner: str, run_id: str, runner, keys: Optional[List[str]] = None) -> Dict[str, Any]:
    import asyncio
    automation, run = await asyncio.to_thread(_load, owner, run_id)
    details = _details(run)
    done = details.get(UNDO_KEY) if isinstance(details.get(UNDO_KEY), dict) else None
    units = await asyncio.to_thread(plan, owner, automation, run)
    todo = _todo(units, done)
    if keys is not None:
        want = {str(k) for k in keys}
        if not any(u["key"] in want for u in units):
            raise UndoError("That change is not in this run.", 404)
        todo = [u for u in todo if u["key"] in want and u["kind"] != "none"]
        if not todo:
            return {**(done or {"items": []}), "already": True}
    if done is not None and not todo:
        return {**done, "already": True}
    if done is None and not undoable(units):
        raise UndoError("Nothing in this run can be undone.")
    session_id = _session(automation, details) or "automation-undo"
    if done is None:
        items = []
        outcome = {"at": _now(), "by": "user", "items": items}
        if keys is None:
            todo = list(units)  # in order; "none" -> "cannot"
    else:
        outcome = {**{k: v for k, v in done.items() if k != "already"}, "retried_at": _now()}
        items = list(outcome.get("items") or [])
    more = int(details.get("changes_more") or 0)
    if more:
        outcome["not_recorded"] = more
    retry_pages = None
    if done is not None:
        retry_pages = {str(i["key"])[len("vault:"):] for i in items
                       if str(i.get("key") or "").startswith("vault:") and i.get("status") in RETRY_STATUSES}
    for unit in sorted(todo, key=lambda u: -u["pos"]):
        if unit["kind"] == "none":
            items.append(_item(unit, "cannot", unit.get("message") or "Can't be undone."))
            continue
        # persist "running" first: crash -> guarded retry
        items = _merge(items, unit["key"], [_item(unit, "running")])
        outcome["items"] = items
        await asyncio.to_thread(_save, run.id, _counts(dict(outcome)))
        only = None
        if unit["kind"] == "vault":
            vault_ran = any(str(i.get("key")) == "vault" for i in (done or {}).get("items") or [])
            only = retry_pages if (done is not None and retry_pages and not vault_ran) else None
        new = await _apply_unit(owner, session_id, unit, runner, only)
        items = _merge(items, unit["key"], new)
        outcome["items"] = items
        await asyncio.to_thread(_save, run.id, _counts(dict(outcome)))
    outcome["items"] = items
    _counts(outcome)
    await asyncio.to_thread(_save, run.id, outcome)
    return outcome


def summary(outcome: Dict[str, Any]) -> str:
    """"2 undone, 1 changed since (skipped), 1 can't be undone"."""
    parts = []
    for key, word in (("undone", "undone"), ("skipped", "changed since (skipped)"),
                      ("cannot", "can't be undone"), ("failed", "failed")):
        if outcome.get(key):
            parts.append(f"{outcome[key]} {word}")
    if outcome.get("not_recorded"):
        parts.append(f"{outcome['not_recorded']} not recorded (not undone)")
    return ", ".join(parts) or "nothing to undo"
