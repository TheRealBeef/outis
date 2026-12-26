"""Run outcomes: did a tool write, alert text, retry policy, schedule advance, health rows."""

import json
import logging
import re
from src.constants import AUTOMATION_INFRA_ACTIONS
from src.trust.capabilities import ToolEffect
from datetime import datetime, timedelta, timezone
from src.automations import scheduler as _sched
from .context import _set_cols
from .tools import _exit_failure
from .timing import compute_next_run

logger = logging.getLogger(__name__)


_WRITE_EFFECTS = frozenset({
    ToolEffect.WRITE_WORKSPACE, ToolEffect.WRITE_PRIVATE, ToolEffect.EXTERNAL_SIDE_EFFECT,
    ToolEffect.ADMIN_CHANGE, ToolEffect.DESTRUCTIVE,
})
from src.constants import SHELL_TOOLS as _SHELL_TOOLS  # noqa: E402


def _api_call_method(command) -> str:
    """api_call HTTP method; "" if unknown."""
    text = str(command or "").strip()
    if text.startswith("{"):
        try:
            payload = json.loads(text)
        except (TypeError, ValueError):
            payload = None
        if isinstance(payload, dict):
            return str(payload.get("method") or "GET").strip().upper()
    m = re.match(r"\s*(GET|HEAD|OPTIONS|POST|PUT|PATCH|DELETE)\b", text, re.IGNORECASE)
    return m.group(1).upper() if m else ""


def _tool_may_write(tool: str, command) -> bool:
    """Call may have changed something outside run.

    Unknown non-MCP tools count (fail closed).
    """
    tool = str(tool or "")
    try:
        from src.trust.capabilities import capabilities_for_action
        if tool in _SHELL_TOOLS:
            try:
                from src.agent.loop import _read_only_shell_command
                return not _read_only_shell_command(str(command or ""))
            except Exception:
                return True
        if tool == "api_call":
            return _api_call_method(command) not in {"GET", "HEAD", "OPTIONS"}
        if tool.startswith("mcp__"):
            try:
                from src.tools.utils import get_mcp_manager
                manager = get_mcp_manager()
                return not (manager is not None and manager.tool_is_readonly(tool))
            except Exception:
                return True
        caps = capabilities_for_action(tool, command or "")
    except Exception:
        return True
    if not caps.known:
        return True
    effects = set(caps.effects)
    if effects & _WRITE_EFFECTS:
        return True
    return ToolEffect.EXECUTE_CODE in effects


def _tool_changed_something(event: dict) -> bool:
    """Successful tool_output that may have written."""
    if not isinstance(event, dict) or isinstance(event.get("ask_user"), dict) or _exit_failure(event):
        return False
    return _sched._tool_may_write(event.get("tool"), event.get("command") or "")


_UNCERTAIN_FAILURE_RE = re.compile(
    r"\btime(?:d)?[\s_-]?out\b|\btimeout\b|\bdeadline exceeded\b|"
    r"\bconnection (?:reset|aborted|closed|lost)\b|"
    r"\bremote ?(?:end closed|protocol error|disconnected)\b|\bbroken pipe\b|\bunexpected eof\b|"
    r"\beof (?:occurred|while|error)\b|\bserver disconnected\b|\bread error\b|"
    r"\b(?:http(?:/[\d.]+)?|status(?: code)?|error|code)[\s:=]*5\d\d\b|"
    r"\bbad gateway\b|\bservice unavailable\b|\bgateway time|\binternal server error\b|"
    r"\bunknown (?:state|result)\b|\bmay have\b",
    re.IGNORECASE)


def _tool_write_uncertain(event: dict) -> bool:
    """Write failed with unknown effect; no retry (double-send)."""
    if not isinstance(event, dict) or isinstance(event.get("ask_user"), dict):
        return False
    failure = _exit_failure(event)
    if not failure or failure.get("blocked"):
        return False
    if not _sched._tool_may_write(event.get("tool"), event.get("command") or ""):
        return False
    return bool(_UNCERTAIN_FAILURE_RE.search(str(failure.get("error") or "")))


def _app_channel_on(source: str, owner) -> bool:
    """"app" channel picked and entry's source ticked."""
    try:
        from src.notify import notifications
        settings = notifications._settings()
        if "app" not in notifications.enabled_channels(settings):
            return False
        return source not in notifications.NOTIFY_SOURCES or notifications.source_enabled(
            source, owner=owner, settings=settings)
    except Exception:
        return False


def _held_approval_data(automation) -> dict | None:
    """App approval event for held run, else None."""
    try:
        from src.notify import app_events
        from src.automations import held_calls
        entry = held_calls.get(getattr(automation, "id", None))
        if not entry:
            return None
        tool = str(entry.get("tool") or "a tool")
        content = " ".join(str(entry.get("content") or "").split())
        return app_events.approval_data(
            chat_id=getattr(automation, "session_id", None) or None, approval_id=f"held:{automation.id}",
            title=f"Automation '{getattr(automation, 'name', '') or automation.id}' wants to run {tool}",
            summary=f"{tool}: {content}" if content else tool, effects=())
    except Exception:
        logger.debug("held approval event data failed", exc_info=True)
        return None


def _automation_retry_policy(automation) -> tuple[int, list[int]]:
    """(max_retries, delay minutes)."""
    from src.constants import AUTOMATION_DEFAULT_MAX_RETRIES, AUTOMATION_DEFAULT_RETRY_DELAYS_MIN
    raw_max = getattr(automation, "max_retries", None)
    try:
        max_retries = max(0, min(10, int(AUTOMATION_DEFAULT_MAX_RETRIES if raw_max is None else raw_max)))
    except (TypeError, ValueError):
        max_retries = AUTOMATION_DEFAULT_MAX_RETRIES
    raw = getattr(automation, "retry_delays_min", None)
    delays = []
    for part in str(AUTOMATION_DEFAULT_RETRY_DELAYS_MIN if raw is None else raw).split(","):
        try:
            delays.append(max(1, min(1440, int(part.strip()))))
        except ValueError:
            continue
    return max_retries, delays or [5]


def parse_retry_delays(value) -> str:
    """"5, 15" / [5, 15] -> "5,15"; ValueError on bad input."""
    parts = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
    out = []
    for part in parts:
        text = str(part).strip()
        if not text:
            continue
        n = int(text)
        if not 1 <= n <= 1440:
            raise ValueError("retry delays must be 1..1440 minutes")
        out.append(str(n))
    if not out:
        raise ValueError("retry delays must list at least one number of minutes")
    return ",".join(out[:10])


def _advance_schedule(db, automation, *, failed: bool = False) -> None:
    """Advance automation past ended run.

    Failed marks spent once-automation "failed".
    """
    if (getattr(automation, "trigger_type", None) or "schedule") == "schedule":
        automation.next_run = compute_next_run(
            getattr(automation, "schedule", None), getattr(automation, "scheduled_time", None),
            getattr(automation, "scheduled_day", None), getattr(automation, "scheduled_date", None),
            after=_sched._utcnow(), cron_expression=getattr(automation, "cron_expression", None),
            tz_name=_sched._resolve_automation_timezone(db, automation),
        )
        if (automation.next_run is None and getattr(automation, "schedule", None) == "once"
                and (getattr(automation, "status", None) or "active") == "active"):
            automation.status = "failed" if failed else "completed"
    else:
        automation.next_run = None


def reset_continuation(automation) -> None:
    """Forget carried notes and hop counter. Caller commits."""
    automation.state_json = None
    automation.hop_count = 0


def once_date_problem(scheduled_date, now: datetime | None = None) -> str | None:
    """Why once-automation can't run at ``scheduled_date`` (naive UTC), else None."""
    if scheduled_date is None:
        return "A one-time automation needs a date and time."
    when = scheduled_date
    if getattr(when, "tzinfo", None) is not None:
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
    if when <= (now or _sched._utcnow()):
        return "That date and time is in the past; pick a time in the future."
    return None


def is_infra_action(automation) -> bool:
    """built-in infra action (AUTOMATION_INFRA_ACTIONS): run history only, failures once per streak."""
    return ((getattr(automation, "automation_type", None) or "") == "action"
            and (getattr(automation, "action", None) or "") in AUTOMATION_INFRA_ACTIONS)


def _note_run_health(automation, outcome: str, *, final: bool = True) -> None:
    """Success sets last_success_at, resets streak, ends a mute "until next success"; a final error / undelivered /
    check_failed result extends the streak (a retried attempt does not). Any finished run reached its
    dependencies. Caller commits."""
    try:
        from src.agent import wakeups
        wakeups.on_bus_event("automation_finished", getattr(automation, "owner", None),
                             {"automation_id": getattr(automation, "id", None), "automation_name": getattr(automation, "name", None)})
    except Exception:
        logger.debug("automation wakeup hook failed", exc_info=True)
    _set_cols(automation, unreachable_since=None)
    if outcome == "success":
        _set_cols(automation, last_success_at=_sched._utcnow(), consecutive_failures=0, mute_until_success=None)
    elif outcome in ("error", "undelivered", "check_failed") and final:
        _set_cols(automation, consecutive_failures=int(getattr(automation, "consecutive_failures", 0) or 0) + 1)


def _raw_check_mode(automation) -> str:
    """"output" / "diff" when check delivered as-is (no model), else ""."""
    if (getattr(automation, "automation_type", None) or "llm") != "llm" or not getattr(automation, "monitor_json", None):
        return ""
    try:
        from src.automations import monitor as automation_monitor
        return automation_monitor.raw_mode(automation_monitor.config_of(automation))
    except Exception:
        return ""


def automation_health_rows(db, automation_ids, *, now: datetime | None = None) -> dict:
    """Health rows for many automations in one query ({automation id: rows, newest first})."""
    from core.database import AutomationRun
    ids = [i for i in automation_ids if i]
    out = {i: [] for i in ids}
    if not ids:
        return out
    since = (now or _sched._utcnow()) - timedelta(days=7)
    from core.database import in_chunks
    for part in in_chunks(ids):
        for r in db.query(AutomationRun).filter(
                AutomationRun.automation_id.in_(part), AutomationRun.started_at >= since,
                AutomationRun.status.notin_(("queued", "running", "skipped")),
        ).order_by(AutomationRun.started_at.desc()).all():
            out[r.automation_id].append(r)
    from sqlalchemy import and_, func
    for chunk in in_chunks(ids):
        newest = (db.query(AutomationRun.automation_id, func.max(AutomationRun.dismissed_at).label("at"))
                  .filter(AutomationRun.automation_id.in_(chunk), AutomationRun.dismissed_at.isnot(None))
                  .group_by(AutomationRun.automation_id).subquery())
        for r in db.query(AutomationRun).join(newest, and_(AutomationRun.automation_id == newest.c.automation_id,
                                                     AutomationRun.dismissed_at == newest.c.at)).all():
            if not any(x.id == r.id or getattr(x, "dismissed_at", None) == r.dismissed_at
                       for x in out[r.automation_id]):
                out[r.automation_id].append(r)
    return out


def automation_health(db, automation, *, now: datetime | None = None, rows: list | None = None) -> dict:
    """last-7-days health for automation list.

    {runs_ok_7, runs_total_7, avg_duration_ms, last_delivery_status, last_delivery_failed}.
    """
    if rows is None:
        rows = automation_health_rows(db, [automation.id], now=now).get(automation.id, [])
    all_rows = rows
    since = (now or _sched._utcnow()) - timedelta(days=7)
    rows = [r for r in all_rows if (getattr(r, "started_at", None) is None or r.started_at >= since)
            and getattr(r, "status", None) not in ("queued", "running", "skipped")]
    durations = [r.duration_ms for r in rows if getattr(r, "duration_ms", None)]
    last = next((r for r in rows if getattr(r, "delivery_status", None)), None)
    last_status = (getattr(last, "delivery_status", None) or "") if last else ""
    out = {
        "runs_ok_7": sum(1 for r in rows if r.status == "success"),
        "runs_total_7": len(rows),
        "avg_duration_ms": int(sum(durations) / len(durations)) if durations else None,
        "last_delivery_status": last_status,
        "last_delivery_failed": last_status.startswith("failed"),
    }
    try:
        from src.automations.audit import health_fields
        acks = [r.dismissed_at for r in all_rows if getattr(r, "dismissed_at", None)]
        out.update(health_fields(automation, now=now, tz_name=_sched._resolve_automation_timezone(db, automation),
                                 acknowledged_at=max(acks) if acks else None))
    except Exception:
        logger.debug("automation health signals unavailable", exc_info=True)
    return out
