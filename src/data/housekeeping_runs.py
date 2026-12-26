"""Manual Tidy / clean-up buttons as recorded runs.

Record on ``AutomationRun.details["record"]``: items + ordered undo steps;
step changed since = conflict.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

RECORD_KEY = "record"
from src.constants import HOUSEKEEPING_RECORD_ITEMS as MAX_ITEMS  # noqa: E402
_TEXT = 300

STARTABLE = frozenset({"consolidate_memory", "tidy_sessions", "tidy_documents", "research_tidy", "purge_trash",
                       "organise_tidy",
                       "organise_harvest",
                       "organise_cards",
                       "lookout_system_review",
                       "memory_tidy", "wiki_tidy", "documents_tidy", "entities_tidy", "chats_tidy"})
PRIVILEGE = {"consolidate_memory": "can_manage_memory", "tidy_documents": "can_use_documents",
             "organise_harvest": "can_manage_memory", "lookout_system_review": "can_manage_memory",
             "memory_tidy": "can_manage_memory", "documents_tidy": "can_use_documents"}


class RunError(Exception):
    pass


def home(action: str) -> Tuple[str, Optional[str]]:
    """(built-in running ``action``, its option or None)."""
    from src.constants import MERGED_BUILTIN_ACTIONS
    merged = MERGED_BUILTIN_ACTIONS.get(action or "")
    return (merged[0], merged[1]) if merged else (action, None)


_COLLECT: contextvars.ContextVar = contextvars.ContextVar("housekeeping_collect", default=None)


@contextlib.contextmanager
def collecting(run_id: Optional[str]):
    token = _COLLECT.set((run_id, {}) if run_id else None)
    try:
        yield
    finally:
        _COLLECT.reset(token)


def combine(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Combine records: items and Undo steps concatenated, ``step`` indexes shifted."""
    records = [r for r in records if isinstance(r, dict)]
    if len(records) == 1:
        return records[0]
    out: Dict[str, Any] = {"area": "housekeeping", "items": [], "more": 0, "undo": [], "undone": None,
                           "areas": [r.get("area") for r in records if r.get("area")]}
    for rec in records:
        offset = len(out["undo"])
        for it in rec.get("items") or []:
            if isinstance(it, dict) and isinstance(it.get("step"), int):
                it = {**it, "step": it["step"] + offset}
            out["items"].append(it)
        out["undo"].extend(rec.get("undo") or [])
        out["more"] += int(rec.get("more") or 0)
        for key, value in rec.items():
            if key not in out and key not in ("items", "undo", "more", "undone"):
                out[key] = value
    return out


class PrivilegeError(RunError):
    """Owner lacks action's PRIVILEGE (routes: 403)."""


def check_privilege(owner, action: Optional[str]) -> None:
    """Privilege check per start. Raises PrivilegeError."""
    need = PRIVILEGE.get(action or "")
    if not need:
        return
    from src.automations.action_policy import owner_privilege
    if not owner_privilege(owner or None, need):
        raise PrivilegeError(f"Your account is not allowed to {need.replace('can_', '').replace('_', ' ')}.")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _clip(value: Any) -> Optional[str]:
    if value is None:
        return None
    from core.text_clip import clip
    return clip(value, _TEXT, flat=True)


def item(change: str, label: Any, *, before: Any = None, after: Any = None, kind: str = "") -> Dict[str, Any]:
    """One changed thing (texts clipped)."""
    out: Dict[str, Any] = {"change": str(change), "label": _clip(label) or "(untitled)"}
    if before is not None:
        out["before"] = _clip(before)
    if after is not None:
        out["after"] = _clip(after)
    if kind:
        out["kind"] = kind
    return out


def new_record(area: str, items: Iterable[Dict[str, Any]] = (), undo: Iterable[Dict[str, Any]] = (),
               **extra: Any) -> Dict[str, Any]:
    items = list(items)
    rec = {"area": area, "items": items[:MAX_ITEMS], "more": max(0, len(items) - MAX_ITEMS),
           "undo": list(undo), "undone": None}
    rec.update(extra)
    return rec


# ── run rows ──────────────────────────────────────────────────────────────

def _details(row) -> Dict[str, Any]:
    try:
        data = json.loads(getattr(row, "details", None) or "{}")
    except (TypeError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def record_of(row) -> Optional[Dict[str, Any]]:
    rec = _details(row).get(RECORD_KEY)
    return rec if isinstance(rec, dict) else None


def save(run_id: Optional[str], record: Dict[str, Any]) -> None:
    """Keep ``record`` on run row; other details untouched."""
    if not run_id:
        return
    collect = _COLLECT.get()
    if collect is not None and collect[0] == run_id:
        collect[1][id(record)] = record
        record = combine(list(collect[1].values()))
    try:
        from core import run_steps
        steps = run_steps.current()
        if steps is not None and steps.run_id == run_id:
            steps.write_items(record)
    except Exception:
        logger.debug("write steps not recorded", exc_info=True)
    items = record.get("items")
    if isinstance(items, list) and len(items) > MAX_ITEMS:
        record = {**record, "items": items[:MAX_ITEMS], "more": int(record.get("more") or 0) + len(items) - MAX_ITEMS}
    try:
        from core.database import SessionLocal, AutomationRun
        with SessionLocal() as db:
            row = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
            if row is not None:
                data = _details(row)
                data[RECORD_KEY] = record
                row.details = json.dumps(data, ensure_ascii=False)
                db.commit()
    except Exception:
        logger.debug("housekeeping record not saved", exc_info=True)


def _find_automation(db, owner, action: str):
    from core.database import Automation
    q = db.query(Automation).filter(Automation.automation_type == "action", Automation.action == action)
    q = q.filter((Automation.owner.is_(None)) | (Automation.owner == "")) if not owner \
        else q.filter(Automation.owner == owner)
    return q.order_by(Automation.created_at.asc()).first()


def ensure_automation(owner, action: str):
    """(automation id, name) of owner's built-in for ``action``; seeded if missing."""
    from core.database import SessionLocal
    from src.automations import scheduler as automation_scheduler
    action = home(action)[0]
    with SessionLocal() as db:
        automation = _find_automation(db, owner, action)
        if automation is None:
            defs = automation_scheduler.builtin_defaults_for(owner or "").get(action)
            if defs is None:
                raise RunError("This clean-up is not available for your account.")
            automation = automation_scheduler._new_builtin_row(owner or "", action, defs)
            db.add(automation)
            db.commit()
        if automation.status not in ("active", "paused"):
            raise RunError(f"The automation \"{automation.name}\" is {automation.status}; revert it in Automations.")
        return automation.id, automation.name


async def start(owner, action: str, params: Optional[Dict[str, Any]] = None, *, scheduler=None) -> Dict[str, Any]:
    """Start run of owner's built-in ``action``; works while paused."""
    if action not in STARTABLE:
        raise RunError(f"Unknown clean-up: {action}")
    check_privilege(owner, action)
    if scheduler is None:
        from src.automations.event_bus import get_automation_scheduler
        scheduler = get_automation_scheduler()
    if scheduler is None:
        raise RunError("The automation scheduler is not running.")
    from core import app_pause
    if app_pause.paused():
        raise RunError(app_pause.blocks())
    automation_id, automation_name = ensure_automation(owner, action)
    option = home(action)[1]
    if option:
        params = {**(params or {}), "steps": [option]}
    from src.automations import scheduler as automation_scheduler
    why = automation_scheduler.builtin_start_failure(owner, automation_id)
    if why:
        raise RunError(why)
    run_id = str(uuid.uuid4())
    started = await scheduler.run_automation_now(automation_id, source="manual", params={**(params or {}), "manual": True},
                                           run_id=run_id)
    if not started:
        raise RunError(f"\"{automation_name}\" is already running; wait for it to finish (see Automations).")
    return {"automation_id": automation_id, "automation_name": automation_name, "run_id": run_id, "action": action}


def record_run(owner, action: str, record: Dict[str, Any], *, result: str, status: str = "success") -> Dict[str, Any]:
    """Finished run for already-done work; returns run view."""
    from core.database import SessionLocal, AutomationRun, utcnow_naive
    automation_id, _name = ensure_automation(owner, action)
    now = utcnow_naive()
    run_id = str(uuid.uuid4())
    from core import run_steps
    steps = run_steps.Recorder(None, persist=False)
    head = (str(result or "").strip().splitlines() or [action])[0]
    steps.finish(steps.add("stage", head, running=True),
                 counts={"changes": len(record.get("items") or []) + int(record.get("more") or 0)},
                 ok=False if status == "error" else None)
    steps.write_items(record)
    with SessionLocal() as db:
        db.add(AutomationRun(id=run_id, automation_id=automation_id, started_at=now, finished_at=now, status=status,
                       result=str(result or "")[:20000], attempt=1, duration_ms=0,
                       details=json.dumps({RECORD_KEY: record}, ensure_ascii=False),
                       steps=json.dumps(steps.payload(), ensure_ascii=False)))
        db.commit()
    return get_run(owner, run_id)


def reflect_task_undo(records: Iterable[Optional[Dict[str, Any]]]) -> None:
    """``task_run`` steps undone from Tasks > Recent changes count as undone here. Run with only such steps left:
    ``undone`` set (``by: tasks``). In place, not saved."""
    recs = [r for r in records if isinstance(r, dict) and not r.get("undone")]
    steps = [s for r in recs for s in r.get("undo") or []
             if isinstance(s, dict) and s.get("op") == "task_run" and not s.get("undone")]
    if not steps:
        return
    try:
        from src.tasks import batches
        gone = batches.undone_counts(s.get("id") for s in steps)
    except Exception:
        logger.debug("task run state not read", exc_info=True)
        return
    for s in steps:
        if str(s.get("id") or "") in gone:
            s["undone"] = {"undone": gone[str(s["id"])], "conflicts": 0, "by": "tasks"}
    for r in recs:
        undo = r.get("undo") or []
        if undo and all(isinstance(s, dict) and s.get("undone") for s in undo):
            r["undone"] = {"undone": sum(int((s["undone"] or {}).get("undone") or 0) for s in undo),
                           "conflicts": sum(int((s["undone"] or {}).get("conflicts") or 0) for s in undo),
                           "by": "tasks"}


def _run_row(db, owner, run_id: str):
    from core.database import Automation, AutomationRun
    row = db.query(AutomationRun).filter(AutomationRun.id == str(run_id or "")).first()
    automation = row is not None and db.query(Automation).filter(Automation.id == row.automation_id).first()
    if not row or not automation or (automation.owner or None) != (owner or None) or automation.automation_type != "action":
        raise RunError("Unknown run.")
    return row, automation


def _iso(dt) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


def run_view(row, automation) -> Dict[str, Any]:
    rec = record_of(row)
    name = str((rec or {}).get("title") or "") or automation.name
    return {"id": row.id, "automation_id": automation.id, "automation_name": name, "action": automation.action,
            "status": row.status, "result": row.result, "error": row.error,
            "started_at": _iso(row.started_at), "finished_at": _iso(row.finished_at),
            "waiting": (getattr(row, "waiting_reason", None) or None) if row.status == "running" else None,
            "record": _reflected(rec)}


def _reflected(rec: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    reflect_task_undo([rec])
    return rec


def get_run(owner, run_id: str) -> Dict[str, Any]:
    from core.database import SessionLocal
    with SessionLocal() as db:
        row, automation = _run_row(db, owner, run_id)
        return run_view(row, automation)


# ── undo ──────────────────────────────────────────────────────────────────

def _undo_step(owner, step: Dict[str, Any]) -> Dict[str, int]:
    """Apply one undo step -> {"undone": n, "conflicts": m}."""
    op = step.get("op")
    if op == "rule_line":
        from src.organise import fold
        from src.vault import library
        got = library.remove_rule_line(owner, str(step.get("path") or ""), str(step.get("memory") or ""),
                                       str(step.get("line") or ""))
        if got["undone"]:
            fold._set_row_extra(str(step.get("memory") or ""), unfolded="undone")
            if step.get("atoms"):
                fold.restore_atoms(step["atoms"])
        return got
    if op == "rule_lines":
        from src.organise import rules_trim
        return rules_trim.undo_step(owner, step)
    if op == "vault_job":
        from src.vault import history as vault_history
        before = _memory_ids() if step.get("reindex") == "memory" else None
        try:
            out = vault_history.undo(step.get("owner") or None, job=str(step.get("job") or ""))
        except vault_history.HistoryError:
            return {"undone": 0, "conflicts": 0}
        if before is not None:
            _reindex_memories(before)
        return {"undone": int(out.get("undone") or 0), "conflicts": int(out.get("conflicts") or 0)}
    if op == "trash_restore":
        from src.data import trash
        try:
            trash.restore(owner or None, str(step.get("source") or ""), str(step.get("id") or ""))
            return {"undone": 1, "conflicts": 0}
        except Exception:
            return {"undone": 0, "conflicts": 1}
    if op == "chat_archived":
        return _undo_chat_archived(owner, step)
    if op in _FIELDS:
        return _undo_field(owner, op, step)
    if op == "bulk":
        from src.data import bulk_tidy
        try:
            out = bulk_tidy.undo(owner or None, str(step.get("run") or ""))
        except bulk_tidy.BulkError:
            return {"undone": 0, "conflicts": 1}
        return {"undone": int(out.get("undone") or 0), "conflicts": int(out.get("conflicts") or 0)}
    if op == "email_move":
        from src.mail import routes as mail_routes
        try:
            return mail_routes.undo_email_move(owner or "", step)
        except Exception:
            logger.warning("email undo failed", exc_info=True)
            return {"undone": 0, "conflicts": len(step.get("message_ids") or []) or 1}
    if op == "task_run":
        from src.tasks import batches
        from src.tasks.store import task_owner
        try:
            out = batches.undo(task_owner(owner), str(step.get("id") or ""))
        except batches.BatchError:
            return {"undone": 0, "conflicts": 0}
        return {"undone": int(out.get("undone") or 0), "conflicts": len(out.get("skipped") or [])}
    if op == "project_note":
        from src.projects import record, store as projects
        try:
            record.undo_note(owner, **dict(step.get("args") or {}))
            return {"undone": 1, "conflicts": 0}
        except (projects.ProjectError, ValueError):
            return {"undone": 0, "conflicts": 1}
    if op == "research_restore":
        from src.research import tidy as research_tidy
        ok = research_tidy.restore_project(owner or "", str(step.get("id") or ""))
        return {"undone": 1 if ok else 0, "conflicts": 0 if ok else 1}
    if op == "doc_folder_drop":
        return _drop_doc_folder(owner, str(step.get("id") or ""))
    if op in ("doc_revert", "doc_unsplit", "doc_refs", "trash_item", "entity_unlink"):
        from src.organise import core as organise
        return organise.undo_step(owner, step)
    if op in ("entity_trash", "skill_archive"):
        return _undo_harvest(owner, step)
    if op == "memory_restore":
        from src.organise import memory_review as organise_memory_review
        if not organise_memory_review.may_manage_memory(owner):
            return {"undone": 0, "conflicts": 1}
        return organise_memory_review.undo_step(owner, step)
    if op == "fold_undo":
        from src.organise import fold as organise_fold, memory_review as organise_memory_review
        if not organise_memory_review.may_manage_memory(owner):
            return {"undone": 0, "conflicts": 1}
        return organise_fold.undo_step(owner, step)
    if op == "migrate_line_undo":
        from src.data import knowledge_migration
        from src.organise import memory_review as organise_memory_review
        if not organise_memory_review.may_manage_memory(owner):
            return {"undone": 0, "conflicts": 1}
        return knowledge_migration.undo_line(owner, step)
    if op == "item_talk":
        from src.items import talk as item_talk
        return item_talk.undo_step(owner, step)
    if op == "knowledge_answer":
        from src.items import answer_queue
        return answer_queue.undo_step(owner, step)
    if op in ("page_review_props", "relook_ask"):
        from src.organise import page_review as organise_page_review
        return organise_page_review.undo_step(owner, step)
    return {"undone": 0, "conflicts": 0}


def _undo_harvest(owner, step: Dict[str, Any]) -> Dict[str, int]:
    """Harvested entity -> trash, skill -> archived; kept if changed."""
    if step.get("op") == "entity_trash":
        from src.entities import store as entity_store
        ent_owner, ent_id = step.get("owner") or owner or "", str(step.get("id") or "")
        now = entity_store.undo_fingerprint(ent_owner, ent_id)
        if now is None or now != step.get("now"):
            return {"undone": 0, "conflicts": 1}
        try:
            entity_store.delete_entity(ent_owner, ent_id)
            return {"undone": 1, "conflicts": 0}
        except entity_store.EntityError:
            return {"undone": 0, "conflicts": 1}
    from src.skills.store import SkillsManager
    from src.constants import DATA_DIR
    sm = SkillsManager(DATA_DIR)
    name, sk_owner = str(step.get("name") or ""), (step.get("owner") or owner or None)
    if step.get("now") and sm.content_fingerprint(name, sk_owner) != step.get("now"):
        return {"undone": 0, "conflicts": 1}
    ok = sm.archive_skill(name, sk_owner)
    return {"undone": 1 if ok else 0, "conflicts": 0 if ok else 1}


def _drop_doc_folder(owner, folder_id: str) -> Dict[str, int]:
    """Tidy-made Library folder removed on Undo once empty."""
    from core.database import Document, DocumentFolder, ResearchProject, SessionLocal
    with SessionLocal() as db:
        row = db.query(DocumentFolder).filter(DocumentFolder.id == folder_id).first()
        if row is None or (row.owner or "") != (owner or ""):
            return {"undone": 0, "conflicts": 0}
        if (db.query(Document.id).filter(Document.folder_id == folder_id).first()
                or db.query(DocumentFolder.id).filter(DocumentFolder.parent_id == folder_id).first()
                or db.query(ResearchProject.id).filter(ResearchProject.folder_id == folder_id).first()):
            return {"undone": 0, "conflicts": 0}
        db.delete(row)
        db.commit()
        return {"undone": 0, "conflicts": 0}


_FIELDS = {"chat_folder": ("Session", "folder", "folder"), "doc_title": ("Document", "title", "title"),
           "gallery_ai_tags": ("GalleryImage", "ai_tags", "value"),
           "doc_folder": ("Document", "folder_id", "folder_id"),
           "chat_name": ("Session", "name", "name"),
           "chat_tags": ("Session", "tags", "tags"), "doc_tags": ("Document", "tags", "tags")}


def _undo_field(owner, op: str, step: Dict[str, Any]) -> Dict[str, int]:
    from core import database
    from core.database import SessionLocal
    model_name, col, key = _FIELDS[op]
    model = getattr(database, model_name)
    with SessionLocal() as db:
        row = db.query(model).filter(model.id == str(step.get("id") or "")).first()
        if row is None or (owner and (getattr(row, "owner", None) or None) != owner):
            return {"undone": 0, "conflicts": 1}
        if "now" in step and (getattr(row, col) or None) != (step.get("now") or None):
            return {"undone": 0, "conflicts": 1}
        setattr(row, col, step.get(key))
        db.commit()
    if op in ("chat_folder", "chat_name"):
        try:
            from src.data import trash
            mem = trash._mem_session(str(step.get("id")))
            if mem is not None:
                setattr(mem, _FIELDS[op][1], step.get(key))
        except Exception:
            logger.debug("chat folder undo: in-memory session not updated", exc_info=True)
    return {"undone": 1, "conflicts": 0}


def _undo_chat_archived(owner, step: Dict[str, Any]) -> Dict[str, int]:
    """Organise archive undone (or redone) through lifecycle: work parks / resumes with it."""
    from core.database import Session, SessionLocal
    from src.data import lifecycle
    sid = str(step.get("id") or "")
    with SessionLocal() as db:
        row = db.query(Session).filter(Session.id == sid).first()
        if row is None or (owner and (row.owner or None) != owner) or row.trashed_at is not None:
            return {"undone": 0, "conflicts": 1}
        if "now" in step and bool(row.archived) != bool(step.get("now")):
            return {"undone": 0, "conflicts": 1}
    if step.get("archived"):
        lifecycle.archive_chat(owner or None, sid, by="user")
    else:
        lifecycle.unarchive_chat(owner or None, sid, by="user")
    return {"undone": 1, "conflicts": 0}


def _memory_ids() -> Optional[Dict[str, str]]:
    """{id: text} of every memory; None when vectors off."""
    try:
        from src.models import reindex_job
        if reindex_job._memory_manager is None or reindex_job._memory_vector is None:
            return None
        return {e.get("id"): str(e.get("text") or "") for e in reindex_job._memory_manager.load_all()}
    except Exception:
        return None


def _reindex_memories(before: Dict[str, str]) -> None:
    """Re-embed memories undo restored or reworded."""
    try:
        from src.memory import dedupe as memory_dedupe
        from src.models import reindex_job
        for e in reindex_job._memory_manager.load_all():
            text = str(e.get("text") or "")
            if text.strip() and before.get(e.get("id")) != text:
                memory_dedupe._vector_put(reindex_job._memory_vector, e["id"], text)
    except Exception as exc:
        logger.debug("memory re-index after undo failed: %s", exc)


def _undo_claim(run_id: str):
    from src.data.run_records import claim_undo
    return claim_undo("housekeeping", str(run_id), RunError("This run is being undone already."))


def _claimed_record(owner, run_id: str) -> Dict[str, Any]:
    """Record re-read inside the undo claim."""
    from core.database import SessionLocal
    with SessionLocal() as db:
        row, _automation = _run_row(db, owner, run_id)
        if row.status in ("queued", "running"):
            raise RunError("Wait for the run to finish before undoing it.")
        return _reflected(record_of(row))


def undo_run(owner, run_id: str) -> Dict[str, Any]:
    """Undo whole run; steps changed since count as conflicts."""
    with _undo_claim(run_id):
        rec = _claimed_record(owner, run_id)
        if not rec or not rec.get("undo"):
            raise RunError("This run has nothing to undo.")
        if rec.get("undone"):
            raise RunError("This run is undone already.")
        if rec.get("step_undo_only"):
            raise RunError("This run is undone one change at a time.")
        undo_record(owner, rec)
        save(run_id, rec)
    return get_run(owner, run_id)


def undo_record(owner, rec: Dict[str, Any], *, by: str = "") -> Dict[str, Any]:
    """Apply ``rec`` undo steps in order; set ``rec["undone"]``."""
    total = {"undone": 0, "conflicts": 0}
    for step in rec.get("undo") or []:
        if step.get("undone"):
            continue
        got = _apply_step(owner, step)
        total["undone"] += got["undone"]
        total["conflicts"] += got["conflicts"]
    rec["undone"] = {**total, "at": _now(), **({"by": by} if by else {})}
    return rec["undone"]


def _apply_step(owner, step: Dict[str, Any]) -> Dict[str, int]:
    try:
        return _undo_step(owner, step)
    except Exception:
        logger.warning("housekeeping undo step %s failed", step.get("op"), exc_info=True)
        return {"undone": 0, "conflicts": 1}


def undo_step(owner, run_id: str, index: int) -> Dict[str, Any]:
    """Undo one change (item ``step``)."""
    with _undo_claim(run_id):
        rec = _claimed_record(owner, run_id)
        steps = (rec or {}).get("undo") or []
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(steps):
            raise RunError("Unknown change.")
        if rec.get("undone") or steps[index].get("undone"):
            raise RunError("This change is undone already.")
        got = _apply_step(owner, steps[index])
        steps[index]["undone"] = {**got, "at": _now()}
        if all(s.get("undone") for s in steps):
            rec["undone"] = {"undone": sum(int((s["undone"] or {}).get("undone") or 0) for s in steps),
                             "conflicts": sum(int((s["undone"] or {}).get("conflicts") or 0) for s in steps),
                             "at": _now()}
        save(run_id, rec)
    return get_run(owner, run_id)


def mark_bulk_undone(owner, bulk_run_id: str, out: Dict[str, Any]) -> None:
    """Bulk run undone from popup; mark Activity run too."""
    from core.database import SessionLocal, AutomationRun
    with SessionLocal() as db:
        automation = _find_automation(db, owner, "bulk_tidy")
        if automation is None:
            return
        rows = (db.query(AutomationRun).filter(AutomationRun.automation_id == automation.id)
                .order_by(AutomationRun.started_at.desc()).limit(200).all())
        for row in rows:
            rec = record_of(row)
            if rec and not rec.get("undone") and any(
                    s.get("op") == "bulk" and s.get("run") == bulk_run_id for s in rec.get("undo") or []):
                rec["undone"] = {"undone": int(out.get("undone") or 0), "conflicts": int(out.get("conflicts") or 0),
                                 "at": _now()}
                row.details = json.dumps({**_details(row), RECORD_KEY: rec}, ensure_ascii=False)
                db.commit()
                return


def summary(rec: Optional[Dict[str, Any]]) -> str:
    """"3 removed, 1 updated" from a record's items."""
    counts: Dict[str, int] = {}
    for it in (rec or {}).get("items") or []:
        counts[it.get("change") or "changed"] = counts.get(it.get("change") or "changed", 0) + 1
    return ", ".join(f"{n} {k}" for k, n in counts.items())


CHAT_ACTIONS = ("organise_tidy", "organise_harvest")


def session_owned(owner, session_id: str) -> bool:
    """Chat exists, not trashed, owned by ``owner``. Auth off = any."""
    from core.database import Session, SessionLocal
    from core.owner_identity import auth_disabled
    with SessionLocal() as db:
        row = db.query(Session).filter(Session.id == str(session_id or "")).first()
        if row is None or getattr(row, "trashed_at", None) is not None:
            return False
        if not owner and auth_disabled():
            return True
        return (row.owner or None) == (owner or None)


def list_chat_runs(owner, session_id: str, limit: int = 10) -> List[Dict[str, Any]]:
    """Owner's chat-started runs for ``session_id``, newest first."""
    from core.database import Automation, SessionLocal, AutomationRun
    with SessionLocal() as db:
        tq = db.query(Automation).filter(Automation.automation_type == "action",
                                            Automation.action.in_(list(CHAT_ACTIONS)))
        tq = tq.filter((Automation.owner.is_(None)) | (Automation.owner == "")) if not owner \
            else tq.filter(Automation.owner == owner)
        automations = {t.id: t for t in tq.all()}
        if not automations:
            return []
        rows = (db.query(AutomationRun).filter(AutomationRun.automation_id.in_(list(automations)))
                .order_by(AutomationRun.started_at.desc()).limit(200).all())
        out = []
        for row in rows:
            rec = record_of(row)
            if not rec or rec.get("session_id") != session_id or rec.get("dismissed"):
                continue
            out.append(run_view(row, automations[row.automation_id]))
            if len(out) >= max(1, int(limit)):
                break
        return out


def dismiss(owner, run_id: str) -> Dict[str, Any]:
    """Hide finished run's chat card; run stays in Activity."""
    from core.database import SessionLocal
    with SessionLocal() as db:
        row, automation = _run_row(db, owner, run_id)
        if row.status in ("queued", "running"):
            raise RunError("Stop the run first.")
        rec = record_of(row)
        if rec is None:
            raise RunError("Unknown run.")
        rec["dismissed"] = True
        row.details = json.dumps({**_details(row), RECORD_KEY: rec}, ensure_ascii=False)
        db.commit()
        return run_view(row, automation)


@contextlib.asynccontextmanager
async def holder_run(owner, action: str, *, keep_if=None):
    """Steps of a job no automation starts (e.g. chat-turn memory extraction), kept as a finished run of
    owner's holder built-in ``action`` when ``keep_if(job)`` (default: ``job["wrote"]`` or failed).

    Yields ``job``: set ``result``, ``status`` (success / error), ``wrote``, ``record``. Steps stay in memory
    while it runs (short jobs: no row churn); the row is written once, off the event loop. Never raises
    out of setup / teardown.
    """
    import asyncio
    import time
    from core import run_steps
    job: Dict[str, Any] = {"result": "", "status": "success", "wrote": False, "record": None}
    start = time.monotonic()
    with run_steps.bind(None, persist=False) as rec:
        try:
            yield job
        except Exception as exc:
            job["status"] = "error"
            job["result"] = job.get("result") or f"{type(exc).__name__}: {exc}"
            rec.add("error", "Failed", detail=job["result"], ok=False)
            raise
        finally:
            try:
                keep = keep_if(job) if keep_if else (job.get("status") == "error" or bool(job.get("wrote")))
                if keep:
                    rec.close(flush=False)
                    await asyncio.to_thread(_save_holder_run, owner, action, job, rec.payload(),
                                            int((time.monotonic() - start) * 1000))
            except Exception:
                logger.debug("holder run not saved for %s", action, exc_info=True)


def _save_holder_run(owner, action: str, job: Dict[str, Any], steps: Dict[str, Any], duration_ms: int) -> None:
    from datetime import timedelta
    from core.database import SessionLocal, AutomationRun, utcnow_naive
    automation_id, _name = ensure_automation(owner, action)
    now = utcnow_naive()
    status = job.get("status") or "success"
    result = str(job.get("result") or "")[:20000]
    details = {RECORD_KEY: job["record"]} if isinstance(job.get("record"), dict) else None
    with SessionLocal() as db:
        db.add(AutomationRun(id=str(uuid.uuid4()), automation_id=automation_id,
                             started_at=now - timedelta(milliseconds=duration_ms), finished_at=now, status=status,
                             result=result, error=result[:2000] if status == "error" else None, attempt=1,
                             duration_ms=duration_ms, steps=json.dumps(steps, ensure_ascii=False),
                             details=json.dumps(details, ensure_ascii=False) if details else None))
        db.commit()
        try:
            from src.automations.scheduler import _run_history_limit
            old = [r[0] for r in db.query(AutomationRun.id).filter(AutomationRun.automation_id == automation_id)
                   .order_by(AutomationRun.started_at.desc()).offset(_run_history_limit()).all()]
            if old:
                db.query(AutomationRun).filter(AutomationRun.id.in_(old)).delete(synchronize_session=False)
                db.commit()
        except Exception:
            logger.debug("holder run retention skipped", exc_info=True)
