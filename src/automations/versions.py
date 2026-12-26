"""Automation versions. Every change to an automation's definition is a version.

One rule at the database: a commit that changes definition columns of a finished (non-draft) automation adds
an ``automation_versions`` row with the whole definition (``before_flush`` on every session, one row per
transaction), so every edit path counts the same: the form, ``save_automation`` (chat card Save, wizard),
the chat card's Undo, an accepted lesson, Improve, Roll back, built-in resets. Who changed it comes from
``as_source`` / ``set_source`` (default ``system``). The definition is ``columns()``; the chat card
(``src/agent/draft_cards/cards.py``) snapshots and undoes the same list; run state never counts.

Runs record ``Automation.version`` (``AutomationRun.version``). The first change of an automation made before
versions existed adds its earlier state as ``initial`` first.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional, Tuple

logger = logging.getLogger(__name__)

_DEFINITION_COLUMNS = (
    "name", "prompt", "automation_type", "action", "schedule", "scheduled_time", "scheduled_day", "scheduled_date",
    "cron_expression", "trigger_type", "trigger_event", "trigger_count", "output_target", "tool_families",
    "tool_names", "outside_tools", "event_filter", "monitor_json", "use_memory", "max_retries",
    "retry_delays_min", "max_hops", "max_steps", "model", "endpoint_url", "then_automation_id",
    "notifications_enabled", "research_spec", "save_to", "category", "tags",
    "trigger_window", "trigger_offset", "trigger_expect", "lessons",
    "character_id", "keep_runs", "task_filter", "alert_after_failures", "run_mode", "trigger_batch",
    "self_check", "output_checks", "no_repeats", "gather_context", "reply_note", "since_viewed",
    "trigger_folder",
    "overnight",
    "format_guide",
)
# Kept with a version for Roll back; never shown
_HIDDEN = ("request_authority_json", "monitor_review")
_DATETIME_COLUMNS = frozenset({"scheduled_date"})
_INFO_KEY = "outis_automation_versions"
_INSTALLED = [False]

_SCHEDULE_COLS = ("schedule", "scheduled_time", "scheduled_day", "scheduled_date", "cron_expression",
                  "trigger_type", "trigger_event", "trigger_count")
_SHOWN: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("name", "Name", ("name",)),
    ("prompt", "Instructions", ("prompt",)),
    ("lessons", "Lessons", ("lessons",)),
    ("schedule", "When", _SCHEDULE_COLS),
    ("automation_type", "Type", ("automation_type", "action")),
    ("output_target", "Delivery", ("output_target", "save_to")),
    ("tools", "Tools", ("tool_families", "tool_names", "outside_tools")),
    ("event_filter", "Only when", ("event_filter", "trigger_window", "trigger_offset", "trigger_expect",
                                   "trigger_folder")),
    ("run_mode", "Batching / overlap", ("run_mode", "trigger_batch")),
    ("monitor_json", "Change check", ("monitor_json",)),
    ("research_spec", "Research output", ("research_spec",)),
    ("quality", "Output checks", ("self_check", "output_checks", "no_repeats")),
    ("other", "Other", ("use_memory", "gather_context", "since_viewed", "overnight", "reply_note", "keep_runs", "task_filter", "format_guide", "max_retries", "retry_delays_min", "max_hops",
                        "max_steps", "model", "endpoint_url", "then_automation_id", "notifications_enabled",
                        "category", "tags", "character_id", "alert_after_failures")),
)


def columns() -> Tuple[str, ...]:
    """Definition columns a version stores (those the model has)."""
    from core.database import Automation
    return tuple(col for col in _DEFINITION_COLUMNS if hasattr(Automation, col))


def hidden_columns() -> Tuple[str, ...]:
    """Kept with a version (and a card's Undo), never shown."""
    return _HIDDEN


def _stored_columns() -> Tuple[str, ...]:
    return columns() + _HIDDEN


def set_source(source: str, note: str = "") -> None:
    """Source of the changes the current context commits next (a request handler, a tool call)."""
    from core import change_source
    change_source.set_source(source, note)


def as_source(source: str, note: str = ""):
    from core import change_source
    return change_source.as_source(source, note)


def _current_source() -> Tuple[str, str]:
    """(source, note); a tool call's agent source reads as wizard / review from its chat."""
    from core import change_source
    value = change_source.current()
    if value is None:
        return "system", ""
    source, sid = value.source, value.session_id
    if source == "agent" and sid:
        if sid.startswith("review:"):
            return "review", value.note
        try:
            from src.automations import wizard
            if wizard.active_in_session(sid):
                return "wizard", value.note
        except Exception:  # noqa: BLE001
            logger.debug("wizard state unavailable", exc_info=True)
    return source, value.note


def _json_value(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def snapshot(automation, *, new: bool = False) -> Dict[str, Any]:
    """``new``: a row not yet inserted reads scalar column defaults for unset columns."""
    out = {col: _json_value(getattr(automation, col, None)) for col in _stored_columns()}
    if new:
        table = type(automation).__table__
        for col, value in out.items():
            default = getattr(table.c.get(col), "default", None) if col in table.c else None
            if value is None and default is not None and getattr(default, "is_scalar", False):
                out[col] = _json_value(default.arg)
    return out


def _committed(state, automation) -> Dict[str, Any]:
    """Definition before this flush's changes."""
    out = {}
    for col in _stored_columns():
        hist = state.attrs[col].history
        if hist.deleted:
            value = hist.deleted[0]
        elif hist.unchanged:
            value = hist.unchanged[0]
        else:
            value = getattr(automation, col, None)
        out[col] = _json_value(value)
    return out


def _definition(snap: Dict[str, Any]) -> Dict[str, Any]:
    """The part of a snapshot that makes a new version (hidden columns follow it)."""
    return {k: snap.get(k) for k in columns()}


def _load(raw) -> Dict[str, Any]:
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _latest(session, automation_id: str):
    from core.database import AutomationVersion
    return (session.query(AutomationVersion).filter(AutomationVersion.automation_id == automation_id)
            .order_by(AutomationVersion.number.desc()).first())


def _changed(state) -> bool:
    return any(state.attrs[col].history.has_changes() for col in columns())


_TABLE_SEEN: Dict[Any, bool] = {}


def _has_table(session) -> bool:
    """The versions table exists on this session's database (partial test schemas may lack it)."""
    try:
        bind = session.get_bind()
        engine = getattr(bind, "engine", bind)
        key = (id(engine), str(getattr(engine, "url", "")))
        if key not in _TABLE_SEEN:
            from sqlalchemy import inspect as sa_inspect
            if not sa_inspect(engine).has_table("automation_versions"):
                return False
            _TABLE_SEEN[key] = True
        return True
    except Exception:  # noqa: BLE001
        return False


def _before_flush(session, _flush_context, _instances) -> None:
    from core.database import Automation
    candidates = [o for o in list(session.new) + list(session.dirty) if isinstance(o, Automation)]
    if not candidates or not _has_table(session):
        return
    try:
        from sqlalchemy import inspect as sa_inspect
        pending = session.info.setdefault(_INFO_KEY, {})
        for automation in candidates:
            if not automation.id or getattr(automation, "is_draft", False):
                continue
            state = sa_inspect(automation)
            is_new = automation in session.new
            with session.no_autoflush:
                if not is_new and not _changed(state):
                    continue
                snap = snapshot(automation, new=is_new)
                row = pending.get(automation.id)
                if row is not None:
                    row.snapshot = json.dumps(snap, ensure_ascii=False, default=str)
                    continue
                _add(session, automation, state, snap, is_new)
    except Exception:  # noqa: BLE001  # versions never block a save
        logger.warning("automation version not recorded", exc_info=True)


def _add(session, automation, state, snap: Dict[str, Any], is_new: bool) -> None:
    from core.database import AutomationVersion
    from src.constants import AUTOMATION_VERSIONS_KEEP
    last = None if is_new else _latest(session, automation.id)
    if last is not None and _definition(_load(last.snapshot)) == _definition(snap):
        return
    number = last.number if last is not None else 0
    if last is None and not is_new:
        before = _committed(state, automation)
        was_draft = bool(state.attrs["is_draft"].history.deleted and state.attrs["is_draft"].history.deleted[0])
        if not was_draft and _definition(before) != _definition(snap):
            number += 1
            session.add(AutomationVersion(
                automation_id=automation.id, owner=automation.owner, number=number, source="initial",
                note="", snapshot=json.dumps(before, ensure_ascii=False, default=str),
                created_at=getattr(automation, "updated_at", None) or getattr(automation, "created_at", None)
                or _now()))
    source, note = _current_source()
    number += 1
    row = AutomationVersion(automation_id=automation.id, owner=automation.owner, number=number,
                            source=source, note=note or ("Created" if number == 1 else ""),
                            snapshot=json.dumps(snap, ensure_ascii=False, default=str), created_at=_now())
    session.add(row)
    session.info[_INFO_KEY][automation.id] = row
    automation.version = number
    if number > AUTOMATION_VERSIONS_KEEP:
        (session.query(AutomationVersion)
         .filter(AutomationVersion.automation_id == automation.id,
                 AutomationVersion.number <= number - AUTOMATION_VERSIONS_KEEP)
         .delete(synchronize_session=False))


def _clear(session, *_args) -> None:
    session.info.pop(_INFO_KEY, None)


def _now() -> datetime:
    from core.database import utcnow_naive
    return utcnow_naive()


def install() -> None:
    """Listen on every SQLAlchemy session (idempotent)."""
    if _INSTALLED[0]:
        return
    from sqlalchemy import event
    from sqlalchemy.orm import Session
    event.listen(Session, "before_flush", _before_flush)
    event.listen(Session, "after_commit", _clear)
    event.listen(Session, "after_rollback", _clear)
    _INSTALLED[0] = True


def pin(db, automation) -> Optional[int]:
    """Version a run uses: the current one; an automation from before versions gets its first now."""
    if automation is None or getattr(automation, "is_draft", False):
        return None
    current = getattr(automation, "version", None)
    if current:
        return int(current)
    from core.database import AutomationVersion
    last = _latest(db, automation.id)
    if last is not None:
        automation.version = last.number
        return last.number
    db.add(AutomationVersion(automation_id=automation.id, owner=automation.owner, number=1, source="initial",
                             note="", snapshot=json.dumps(snapshot(automation), ensure_ascii=False, default=str),
                             created_at=_now()))
    automation.version = 1
    return 1


def _text(value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _lessons_text(raw) -> str:
    from src.automations import lessons as _lessons
    return "\n".join(f"- {item['text']}" for item in _lessons.parse(raw))


def _field_text(key: str, cols: Tuple[str, ...], snap: Dict[str, Any], owner: Optional[str]) -> str:
    if key == "prompt":
        return str(snap.get("prompt") or "")
    if key == "lessons":
        return _lessons_text(snap.get("lessons"))
    if key == "schedule":
        from src.agent.draft_cards.cards import _schedule_text
        return _schedule_text(snap, owner)
    lines = []
    for col in cols:
        text = _text(snap.get(col))
        if text:
            lines.append(f"{col}: {text}" if len(cols) > 1 else text)
    return "\n".join(lines)


def changes(before: Optional[Dict[str, Any]], after: Dict[str, Any], owner: Optional[str] = None) -> List[Dict[str, Any]]:
    """Shown fields that differ: [{key, label, before, after}] (texts; prompt / lessons whole)."""
    out = []
    for key, label, cols in _SHOWN:
        if before is not None and all(before.get(c) == after.get(c) for c in cols):
            continue
        a = _field_text(key, cols, before or {}, owner) if before is not None else ""
        b = _field_text(key, cols, after, owner)
        if a == b:
            continue
        out.append({"key": key, "label": label, "before": a, "after": b})
    return out


def _source_label(source: Optional[str]) -> str:
    from src.constants import AUTOMATION_VERSION_SOURCES
    return AUTOMATION_VERSION_SOURCES.get(str(source or "system"), str(source or "system"))


def list_versions(db, automation, *, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Newest first: {number, source, source_label, note, at, current, changes (vs the version before), runs}."""
    from core.database import AutomationRun, AutomationVersion
    from sqlalchemy import func
    rows = (db.query(AutomationVersion).filter(AutomationVersion.automation_id == automation.id)
            .order_by(AutomationVersion.number.asc()).all())
    counts = dict(db.query(AutomationRun.version, func.count(AutomationRun.id))
                  .filter(AutomationRun.automation_id == automation.id, AutomationRun.version.isnot(None))
                  .group_by(AutomationRun.version).all())
    out, prev = [], None
    current = getattr(automation, "version", None)
    for row in rows:
        snap = _load(row.snapshot)
        out.append({"number": row.number, "source": row.source or "system", "source_label": _source_label(row.source),
                    "note": row.note or "", "at": _iso(row.created_at), "current": row.number == current,
                    "changes": changes(prev, snap, automation.owner), "first": prev is None,
                    "runs": int(counts.get(row.number, 0))})
        prev = snap
    out.reverse()
    return out[:limit] if limit else out


def _iso(dt: Optional[datetime]) -> Optional[str]:
    from core.timefmt import iso_utc
    return iso_utc(dt) if dt else None


def get(db, automation_id: str, number: int):
    from core.database import AutomationVersion
    return (db.query(AutomationVersion)
            .filter(AutomationVersion.automation_id == automation_id, AutomationVersion.number == int(number)).first())


class RollbackError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def rollback(db, automation, number: int) -> int:
    """Restore version ``number``'s definition as a new version (source rollback). Caller commits."""
    row = get(db, automation.id, number)
    if row is None:
        raise RollbackError(f"Version {number} not found (kept: the last versions only).", 404)
    if getattr(automation, "version", None) == row.number:
        raise RollbackError(f"Version {number} is the current version.", 409)
    snap = _load(row.snapshot)
    for col in _stored_columns():
        if col not in snap:
            continue
        value = snap[col]
        if col in _DATETIME_COLUMNS and isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                value = None
        setattr(automation, col, value)
    if (automation.trigger_type or "schedule") == "schedule" and (automation.status or "active") == "active":
        try:
            from src.agent.draft_cards.cards import _next_run_for
            automation.next_run = _next_run_for(db, automation)
        except Exception:
            logger.warning("rollback: next_run not recomputed", exc_info=True)
    return row.number


def _local(iso: Optional[str], owner: Optional[str]) -> str:
    if not iso:
        return "-"
    try:
        from datetime import timezone
        from zoneinfo import ZoneInfo
        from src.automations.scheduler import automation_timezone_for
        zone = ZoneInfo(automation_timezone_for(owner) or "UTC")
        at = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(zone)
        return at.strftime("%a %d %b %Y %H:%M")
    except Exception:  # noqa: BLE001
        return iso


def tool_action(db, automation, action: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """``versions`` (newest first) or ``rollback`` (args.version). Rollback: never inside an automation run."""
    if action == "versions":
        try:
            limit = max(1, int(args.get("runs") or 10))
        except (TypeError, ValueError):
            limit = 10
        rows = list_versions(db, automation, limit=limit)
        if not rows:
            return {"response": f"Automation '{automation.name}' has no versions yet.", "exit_code": 0}
        lines = [f"Versions of '{automation.name}' (newest first; rollback version=N restores one as a new version):"]
        for v in rows:
            what = "created" if v["first"] else (", ".join(c["label"] for c in v["changes"]) or "nothing shown")
            note = f" - {v['note']}" if v.get("note") and not v["first"] else ""
            lines.append(f"v{v['number']}{' (current)' if v['current'] else ''} {_local(v['at'], automation.owner)}, "
                         f"{v['source_label']}: {what}{note}; {v['runs']} run(s)")
        return {"response": "\n".join(lines), "exit_code": 0}
    from src.automations.scheduler import current_automation_run
    if current_automation_run() is not None:
        return {"error": "rollback is for the user's chat, not an automation run.", "exit_code": 1}
    try:
        number = int(args.get("version"))
    except (TypeError, ValueError):
        return {"error": "rollback needs version (a number from action=versions).", "exit_code": 1}
    with as_source("rollback", f"Back to version {number}"):
        try:
            rollback(db, automation, number)
        except RollbackError as exc:
            return {"error": str(exc), "exit_code": 1}
        db.commit()
    return {"response": f"Automation '{automation.name}' is back to version {number}'s definition "
                        f"(saved as version {automation.version}).", "exit_code": 0}
