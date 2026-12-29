"""Scheduled automation (automation) CRUD routes."""

from core.off_loop import off_loop
import asyncio
import hmac
import json
import logging
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional, Dict, Any, Union

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from core.database import SessionLocal, Automation, AutomationRun, NotificationLog, utcnow_naive
from core.deps import is_agent_request, require_human, owner_of
from src.vault import history as vault_history
from src.constants import DATA_DIR, EMAIL_URGENCY_CACHE_DIR
from src.models.endpoints import resolve_owner_registered_endpoint_url
from src.automations.action_policy import (
    ADMIN_ONLY_AUTOMATION_ACTIONS, is_admin_only_automation_action, owner_has_admin_automation_privileges,
)
from src.automations.scheduler import cadence_of, listed, set_cadence, compute_next_run, HOUSEKEEPING_DEFAULTS, _resolve_automation_timezone, automation_timezone_for
from src.settings.routes.prefs import PREFS_LOCK, _load_for_user, _save_for_user

from src.constants import UI_HELPER_TIMEOUT_SECONDS  # noqa: E402
from src.models.llm_core import helper_max_tokens  # noqa: E402
from core.request_body import json_object

logger = logging.getLogger(__name__)


_PARSE_DESC_MAX_CHARS = 4000
_PARSE_MAX_TOKENS = helper_max_tokens(4096)
_PARSE_TIMEOUT_S = UI_HELPER_TIMEOUT_SECONDS


def _seal_request_automation_authority(request, prompt, automation_type, action, owner, tool_families=None, *,
                                 tool_names=None, outside_tools=None):
    from src.tools.runtime.authority import MISSING_AUTHORITY, is_internal_tool_request
    from src.automations.info import seal_automation_authority_compat
    parent = None if is_internal_tool_request(request) else MISSING_AUTHORITY
    return seal_automation_authority_compat(prompt, automation_type, action, owner=owner, parent_authority=parent,
                                      tool_families=tool_families, tool_names=tool_names,
                                      outside_tools=outside_tools)


class AutomationCreate(BaseModel):
    name: Optional[str] = None
    prompt: Optional[str] = None
    automation_type: str = "llm"
    action: Optional[str] = None
    schedule: Optional[str] = None
    scheduled_time: str = "09:00"
    scheduled_day: Optional[int] = None
    scheduled_date: Optional[str] = None
    cron_expression: Optional[str] = None
    trigger_type: str = "schedule"
    trigger_event: Optional[str] = None
    trigger_count: Optional[int] = None
    output_target: str = "inbox"
    model: Optional[str] = None
    endpoint_url: Optional[str] = None
    then_automation_id: Optional[str] = None
    notifications_enabled: Optional[bool] = None
    needs_you: Optional[bool] = None
    character_id: Optional[str] = None
    schedule_text: Optional[str] = None
    max_retries: Optional[int] = None
    retry_delays_min: Optional[str] = None
    max_hops: Optional[int] = None
    alert_after_failures: Optional[int] = None
    tool_families: Optional[list[str]] = None
    use_memory: Optional[bool] = None
    keep_runs: Optional[Union[bool, int]] = None
    task_filter: Optional[str] = None
    format: Optional[str] = None
    self_check: Optional[bool] = None
    output_checks: Optional[Any] = None
    no_repeats: Optional[bool] = None
    gather_context: Optional[bool] = None
    since_viewed: Optional[bool] = None
    overnight: Optional[bool] = None
    reply_note: Optional[str] = None
    tool_names: Optional[list[str]] = None
    outside_tools: Optional[str] = None
    event_filter: Optional[dict] = None
    trigger_window: Optional[dict] = None
    trigger_offset: Optional[int] = None
    trigger_expect: Optional[dict] = None
    trigger_folder: Optional[dict] = None
    run_mode: Optional[str] = None
    trigger_batch: Optional[dict] = None
    confirm: Optional[bool] = None
    monitor: Optional[dict] = None
    research_spec: Optional[Any] = None
    save_to: Optional[str] = None
    watch_project: Optional[str] = None
    category: Optional[str] = None
    tags: Optional[list[str]] = None
    # Autosaved form: paused, marked draft, never runs until Create
    draft: Optional[bool] = None


def _route_category_tags(req):
    """validated (category, tags json); 400."""
    from src.automations.category import clean_category, clean_tags, tags_json
    try:
        return clean_category(req.category), tags_json(clean_tags(req.tags))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _route_watch(req, user):
    """``watch_project`` fills research fields. Returns watch state or None."""
    if not req.watch_project:
        return None
    if req.automation_type not in (None, "", "llm", "research") or (req.automation_type == "llm" and req.prompt):
        raise HTTPException(400, "watch_project only works with research automations")
    from src.research import watch as research_watch
    try:
        defaults = research_watch.watch_defaults(user or "", str(req.watch_project).strip())
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    req.automation_type = "research"
    req.prompt = req.prompt or defaults["question"]
    req.name = req.name or defaults["name"]
    if req.research_spec in (None, "", {}) and defaults["spec"]:
        req.research_spec = defaults["spec"]
    if req.trigger_type == "schedule" and not req.schedule and not req.schedule_text:
        req.schedule_text = research_watch.schedule_text("weekly")
    return defaults["state"]


class AutomationUpdate(BaseModel):
    name: Optional[str] = None
    prompt: Optional[str] = None
    automation_type: Optional[str] = None
    action: Optional[str] = None
    schedule: Optional[str] = None
    scheduled_time: Optional[str] = None
    scheduled_day: Optional[int] = None
    scheduled_date: Optional[str] = None
    cron_expression: Optional[str] = None
    trigger_type: Optional[str] = None
    trigger_event: Optional[str] = None
    trigger_count: Optional[int] = None
    output_target: Optional[str] = None
    model: Optional[str] = None
    endpoint_url: Optional[str] = None
    then_automation_id: Optional[str] = None
    notifications_enabled: Optional[bool] = None
    needs_you: Optional[bool] = None
    character_id: Optional[str] = None
    schedule_text: Optional[str] = None
    max_retries: Optional[int] = None
    retry_delays_min: Optional[str] = None
    max_hops: Optional[int] = None
    alert_after_failures: Optional[int] = None
    tool_families: Optional[list[str]] = None
    use_memory: Optional[bool] = None
    keep_runs: Optional[Union[bool, int]] = None
    task_filter: Optional[str] = None
    format: Optional[str] = None
    self_check: Optional[bool] = None
    output_checks: Optional[Any] = None
    no_repeats: Optional[bool] = None
    gather_context: Optional[bool] = None
    since_viewed: Optional[bool] = None
    overnight: Optional[bool] = None
    reply_note: Optional[str] = None
    tool_names: Optional[list[str]] = None
    outside_tools: Optional[str] = None
    event_filter: Optional[dict] = None
    trigger_window: Optional[dict] = None
    trigger_offset: Optional[int] = None
    trigger_expect: Optional[dict] = None
    trigger_folder: Optional[dict] = None
    run_mode: Optional[str] = None
    trigger_batch: Optional[dict] = None
    confirm: Optional[bool] = None
    monitor: Optional[dict] = None
    research_spec: Optional[Any] = None
    save_to: Optional[str] = None
    category: Optional[str] = None
    tags: Optional[list[str]] = None
    draft: Optional[bool] = None
    lessons: Optional[list] = None
    version_source: Optional[str] = None
    base_version: Optional[int] = None


_TEXT_FIELDS = ("name", "prompt", "action", "schedule", "scheduled_time", "scheduled_date", "cron_expression",
                "trigger_type", "trigger_event", "output_target", "model", "endpoint_url", "then_automation_id",
                "character_id", "schedule_text", "retry_delays_min", "outside_tools", "automation_type",
                "save_to")
_CLOCK_RE = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")


def _validate_fields(req) -> None:
    """Type / length / enum checks as plain 400, never SQLite / 500."""
    from src.automations.info import check_basic_fields
    try:
        check_basic_fields({k: getattr(req, k, None) for k in _TEXT_FIELDS})
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if req.schedule not in (None, "", "once", "daily", "weekly", "monthly", "cron"):
        raise HTTPException(400, "schedule must be once, daily, weekly, monthly or cron "
                                 "(or send schedule_text such as \"every weekday 07:00\")")
    if req.scheduled_time not in (None, "") and not _CLOCK_RE.match(req.scheduled_time.strip()):
        raise HTTPException(400, f"scheduled_time must be HH:MM (24h), got {req.scheduled_time!r}")
    if req.scheduled_day is not None and not 0 <= req.scheduled_day <= 31:
        raise HTTPException(400, "scheduled_day must be 0..6 (weekday, 0 = Monday) or 1..31 (day of month)")
    for key in ("trigger_count", "max_retries", "max_hops"):
        value = getattr(req, key, None)
        if value is not None and not -10**6 < int(value) < 10**6:
            raise HTTPException(400, f"{key} is out of range")


def _parse_route_date(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(400, "scheduled_date must be an ISO date-time such as 2026-10-10T09:00")


def _safe_next_run(*args, **kwargs):
    """compute_next_run, 400 not 500 on bad values."""
    try:
        return compute_next_run(*args, **kwargs)
    except (ValueError, TypeError, OverflowError, KeyError) as exc:
        logger.debug("next run computation failed", exc_info=True)
        raise HTTPException(400, "This schedule cannot be computed; check the time, day and date") from exc


def _apply_schedule_text(req, owner_tz: Optional[str] = None) -> bool:
    """Schedule fields from ``schedule_text``; 400 with examples."""
    text = (getattr(req, "schedule_text", None) or "").strip()
    if not text:
        return False
    from src.automations.schedule import parse_schedule
    try:
        fields = parse_schedule(text, owner_tz)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    req.schedule = fields["schedule"]
    req.scheduled_time = fields["scheduled_time"]
    req.scheduled_day = fields["scheduled_day"]
    req.cron_expression = fields["cron_expression"]
    req.scheduled_date = fields["scheduled_date"]
    if getattr(req, "trigger_type", None) in (None, "schedule"):
        req.trigger_type = "schedule"
    return True


def _validate_route_target(value, owner=None) -> str:
    """output-target check like save_automation (400)."""
    from src.automations.schedule import validate_output_target
    try:
        return validate_output_target(value, owner)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _route_tool_names(values, families, automation_type):
    """(exact tool names or None, families); exact tools imply families."""
    if values is None or (automation_type or "llm") != "llm":
        return None, families
    from src.automations.info import families_for_tools, validate_tool_names
    try:
        names = validate_tool_names(values, families)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if names and families is None:
        families = families_for_tools(names)
    return names, families


def _route_outside(value):
    from src.automations.info import validate_outside_tools
    try:
        return validate_outside_tools(value)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _route_monitor(value, automation_type):
    """Validated change check JSON, or None."""
    from src.automations.monitor import validate_config
    try:
        cfg = validate_config(value)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if cfg and (automation_type or "llm") != "llm":
        raise HTTPException(400, "A change check only works with agent (LLM) automations.")
    return json.dumps(cfg) if cfg else None


def _route_research_spec(value, automation_type, owner, notes=None):
    """Validated research spec as canonical JSON, or None."""
    from src.research.spec import list_user_presets, automation_spec_from_args, automation_spec_json
    try:
        presets = list_user_presets(owner)
    except Exception:
        presets = {}
    try:
        spec, spec_notes = automation_spec_from_args(value, user_presets=presets)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if spec and (automation_type or "llm") != "research":
        raise HTTPException(400, "A research spec only works with research automations.")
    if notes is not None:
        notes.extend(spec_notes)
    return automation_spec_json(spec)


def _with_spec_warnings(out: dict, notes) -> dict:
    """research_spec cleanup notes as ``warnings``, if any."""
    if notes:
        out["warnings"] = list(notes)
    return out


async def _route_script_review(request, automation):
    """Review check script on save; refused = 400 (src/automations/script_check.py)."""
    from src.tools.runtime.authority import is_internal_tool_request
    from src.automations.monitor import config_of
    from src.automations import script_check
    try:
        return await script_check.review_for_save(
            automation, config_of(automation), agent_authored=is_internal_tool_request(request))
    except script_check.ScriptCheckRefused as exc:
        raise HTTPException(400, str(exc)) from exc


def _monitor_public(t) -> dict:
    """Change check and last stored value."""
    from src.automations.monitor import config_of, state_of
    from src.automations.script_check import public_review
    state = state_of(t)
    value = state.get("value")
    cfg = config_of(t)
    return {"monitor": cfg, "monitor_review": public_review(t, cfg),
            "monitor_last": ({"checked_at": state.get("checked_at"),
                              "value_preview": (value[:500] if isinstance(value, str) else None)}
                             if state.get("hash") else None)}


def _route_save_to(value, owner, primary):
    """"also save to" doc target; 400 if bad."""
    from src.automations.doc_delivery import validate_save_to
    try:
        return validate_save_to(value, owner, primary)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _route_event_filter(value, trigger_type, trigger_event, expect=None):
    from src.automations.info import validate_event_filter
    try:
        return validate_event_filter(value, trigger_type, trigger_event, expect)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _route_expect(value, trigger_type, trigger_event):
    """event_missing expectation JSON checked; 400."""
    from src.automations.info import validate_trigger_expect
    try:
        return validate_trigger_expect(value, trigger_type, trigger_event)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _route_folder(value, trigger_type, trigger_event, owner):
    """Folder watch config JSON checked; 400."""
    from src.automations.info import validate_trigger_folder
    try:
        return validate_trigger_folder(value, trigger_type, trigger_event, owner)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _route_trigger_extras(window, offset, trigger_type, trigger_event):
    """(window JSON, offset minutes) checked; 400."""
    from src.automations.info import validate_trigger_offset, validate_trigger_window
    try:
        return validate_trigger_window(window, trigger_type), validate_trigger_offset(offset, trigger_type,
                                                                                      trigger_event)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _route_run_mode(mode, batch, trigger_type):
    """(run_mode, trigger_batch JSON) checked; 400."""
    from src.automations.run_modes import normalise_batch, normalise_run_mode
    try:
        return normalise_run_mode(mode, trigger_type), normalise_batch(batch, trigger_type)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _created_via(request) -> str:
    """"agent" for agent tool loopback call."""
    return "agent" if is_agent_request(request) else "user"


def _check_route_external(request, target, owner) -> None:
    """Agent loopback can't set delivery to others; tool asks user."""
    if not is_agent_request(request):
        return
    from src.automations.info import external_delivery
    who = external_delivery(target, owner)
    if who:
        raise HTTPException(403, f"Delivery to {who} needs the user's confirmation; use the save_automation "
                                 "tool (preview, then create with confirm: true) instead of the API.")


def _route_families(values) -> Optional[list]:
    """Validated family ids; 400 names unknown."""
    if values is None:
        return None
    from src.automations.tool_families import resolve_family_ids
    ids, unknown = resolve_family_ids(list(values))
    if unknown:
        raise HTTPException(400, f"Unknown tool families: {', '.join(unknown)}")
    return ids


def _apply_run_limits(automation, req) -> None:
    """Validate + store retry / hop settings."""
    from src.automations.scheduler import parse_retry_delays
    fields_set = getattr(req, "model_fields_set", None) or set()
    for key in ("max_retries", "retry_delays_min", "max_hops", "alert_after_failures"):
        if key in fields_set and getattr(req, key) is None:
            setattr(automation, key, None)
    if getattr(req, "alert_after_failures", None) is not None:
        from src.constants import AUTOMATION_ALERT_AFTER_MAX
        value = req.alert_after_failures
        if isinstance(value, bool) or not 1 <= int(value) <= AUTOMATION_ALERT_AFTER_MAX:
            raise HTTPException(400, f"alert_after_failures must be 1..{AUTOMATION_ALERT_AFTER_MAX}")
        automation.alert_after_failures = int(value)
    if req.max_retries is not None:
        if isinstance(req.max_retries, bool) or not 0 <= int(req.max_retries) <= 10:
            raise HTTPException(400, "max_retries must be 0..10")
        automation.max_retries = int(req.max_retries)
    if req.retry_delays_min is not None:
        try:
            automation.retry_delays_min = parse_retry_delays(req.retry_delays_min)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    if req.max_hops is not None:
        if isinstance(req.max_hops, bool) or not 1 <= int(req.max_hops) <= 100:
            raise HTTPException(400, "max_hops must be 1..100")
        automation.max_hops = int(req.max_hops)


def _run_title(r) -> str:
    """A housekeeping record's own name (e.g. a fold filed under Harvest)."""
    try:
        rec = (_json_obj(getattr(r, "details", None)) or {}).get("record") or {}
        return str(rec.get("title") or "") if isinstance(rec, dict) else ""
    except Exception:
        return ""


def _display_automation_name(t: Automation) -> str:
    defs = HOUSEKEEPING_DEFAULTS.get(t.action) if t.action else None
    if defs and (t.name or "") in set(defs.get("legacy_names") or []):
        return defs["name"]
    return t.name


def _chat_name(target) -> Optional[str]:
    """Chat name for chat:<id> target."""
    target = str(target or "")
    if not target.startswith("chat:"):
        return None
    from src.automations.schedule import chat_session_name
    return chat_session_name(target.split(":", 1)[1]) or "(deleted chat)"

def _refuse_retired(automation) -> None:
    """Run now / Resume on retired action -> 409 with note."""
    from src.automations.scheduler import retired_action_info
    info = retired_action_info(automation)
    if info:
        raise HTTPException(409, info["note"])
    if getattr(automation, "is_draft", False):  # Drafts never run
        raise HTTPException(409, "This is a draft: open it, finish it and press Create first.")


def _automation_to_dict(t: Automation, include_last_run_result: bool = False, extras: Optional[dict] = None) -> dict:
    defs = HOUSEKEEPING_DEFAULTS.get(t.action) if t.action else None
    d = {
        "id": t.id,
        "name": _display_automation_name(t),
        "prompt": t.prompt,
        "automation_type": t.automation_type or "llm",
        "action": t.action,
        "schedule": t.schedule,
        "scheduled_time": t.scheduled_time,
        "scheduled_day": t.scheduled_day,
        "scheduled_date": t.scheduled_date.isoformat() + "Z" if t.scheduled_date else None,
        "cron_expression": t.cron_expression,
        "trigger_type": t.trigger_type or "schedule",
        "trigger_event": t.trigger_event,
        "trigger_count": t.trigger_count,
        "trigger_counter": t.trigger_counter or 0,
        "next_run": t.next_run.isoformat() + "Z" if t.next_run else None,
        "last_run": t.last_run.isoformat() + "Z" if t.last_run else None,
        "status": t.status,
        "draft": bool(getattr(t, "is_draft", False)),
        "output_target": t.output_target,
        "output_chat_name": _chat_name(t.output_target),
        "save_to": getattr(t, "save_to", None),
        "session_id": t.session_id,
        "character_id": getattr(t, "character_id", None),
        "model": t.model,
        "endpoint_url": t.endpoint_url,
        "run_count": t.run_count or 0,
        "then_automation_id": t.then_automation_id,
        "notifications_enabled": bool(getattr(t, "notifications_enabled", True)),
        "needs_you": getattr(t, "needs_you", True) is not False,
        "webhook_token": t.webhook_token if (t.trigger_type or "schedule") == "webhook" else None,
        "created_at": t.created_at.isoformat() + "Z" if t.created_at else None,
        "updated_at": t.updated_at.isoformat() + "Z" if t.updated_at else None,
    }
    d["is_builtin"] = defs is not None
    d["cadence"] = cadence_of(t)
    from src.automations.scheduler import retired_action_info
    d["retired"] = retired_action_info(t)
    if d["retired"] and not d["is_builtin"]:
        from src.constants import RETIRED_BUILTIN_ACTIONS
        d["is_builtin"] = d["retired"]["action"] in RETIRED_BUILTIN_ACTIONS
    from src.automations.category import category_of, tags_of
    d["category"] = category_of(t)
    d["tags"] = tags_of(t)
    if (t.automation_type or "llm") == "action":
        from src.automations.builtin_actions import MERGED_STEPS, action_uses_model, merged_steps_of
        d["uses_model"] = action_uses_model(t.action)
        if t.action in MERGED_STEPS:
            d["options_on"] = merged_steps_of(t.action, t.prompt, None, t.owner)
        # Start privilege; server still refuses
        from src.data.housekeeping_runs import PRIVILEGE as _RUN_PRIVILEGE
        d["needs_privilege"] = _RUN_PRIVILEGE.get(t.action or "") or None
    lookup = (extras or {}).get("host_problem")
    if lookup is not None and t.status != "completed" and (
            (t.automation_type or "llm") != "action" or d.get("uses_model")):
        try:
            d["host_problem"] = lookup(t.endpoint_url or None)
        except Exception:
            d["host_problem"] = None
        if (d.get("host_problem") or {}).get("state") == "down":
            try:
                from src.models.task_endpoint import standby_fallback_model
                d["host_fallback"] = standby_fallback_model(
                    t.endpoint_url or None, t.model or None, owner=t.owner or None, host_problem=lookup)
            except Exception:
                d["host_fallback"] = None
    if defs:
        default_names = {defs["name"], *set(defs.get("legacy_names") or [])}
        d["is_modified"] = (
            (t.name or "") not in default_names
            or (t.schedule or "") != (defs["schedule"] or "")
            or (t.scheduled_time or "") != (defs["scheduled_time"] or "")
            or (t.cron_expression or "") != (defs["cron_expression"] or "")
            or bool(getattr(t, "builtin_customized", False))
        )
    else:
        d["is_modified"] = False
    if include_last_run_result:
        if extras and extras.get("latest_runs") is not None:
            last = extras["latest_runs"].get(t.id)
        else:
            last = next((r for r in t.runs if not getattr(r, "dry_run", None)), None)
        if last is not None:
            d["last_run_status"] = last.status
            d["last_run_dismissed"] = bool(getattr(last, "dismissed_at", None))
            d["last_run_result"] = (last.result or last.error or "")[:500]
    from src.automations import held_calls
    extras = extras or {}
    held = extras.get("held")
    entry = held.get(str(t.id)) if held is not None else held_calls.get(t.id)
    d["held_call"] = held_calls.public(entry)
    from src.automations.approval_rules import public as _rule_public, rules_from_json as _rules_from_json
    d["approval_rules"] = [_rule_public(r) for r in _rules_from_json(getattr(t, "approval_rules", None))]
    d["use_memory"] = bool(getattr(t, "use_memory", False))
    d["keep_runs"] = int(getattr(t, "keep_runs", None) or 0)
    from src.automations.lessons import parse as _parse_lessons
    d["lessons"] = _parse_lessons(getattr(t, "lessons", None))
    d["version"] = getattr(t, "version", None)
    from src.automations import output_quality as _oq, reported as _reported
    d["self_check"] = bool(getattr(t, "self_check", None))
    d["output_checks"] = _oq.checks_of(t)
    d["no_repeats"] = bool(getattr(t, "no_repeats", None))
    d["reported_count"] = _reported.count(t) if d["no_repeats"] else 0
    d["gather_context"] = bool(getattr(t, "gather_context", None))
    d["since_viewed"] = bool(getattr(t, "since_viewed", None))
    d["overnight"] = bool(getattr(t, "overnight", None))
    d["reply_note"] = getattr(t, "reply_note", None) or ""
    from src.automations import run_modes as _rm
    d["run_mode"] = getattr(t, "run_mode", None) or None
    d["run_mode_effective"] = _rm.run_mode(t)
    d["run_mode_text"] = _rm.describe(t)
    d["trigger_batch"] = _rm.parse_batch(getattr(t, "trigger_batch", None))
    d["trigger_batch_text"] = _rm.describe_batch(getattr(t, "trigger_batch", None), t.trigger_count)
    d["format"] = getattr(t, "format_guide", None) or ""
    d["task_filter"] = getattr(t, "task_filter", None) or ""
    if d["task_filter"]:
        from src.tasks.filters import find as _find_filter
        _saved = _find_filter(t.owner or "", d["task_filter"])
        d["task_filter_name"] = _saved["name"] if _saved else ""
    d.update(_monitor_public(t))
    from src.research.spec import automation_spec_loads
    d["research_spec"] = automation_spec_loads(getattr(t, "research_spec", None))
    from src.research.watch import loads as _watch_loads
    _watch = _watch_loads(getattr(t, "research_watch", None))
    d["research_watch"] = ({"project_id": _watch["project_id"], "runs": _watch["runs"]}
                           if _watch is not None else None)
    d.update(_automation_overview(t, extras))
    from src.automations.info import automation_detail_fields
    d.update(automation_detail_fields(t, extras.get("db"), extras.get("health_rows")))
    live_wait = None
    try:
        scheduler = extras.get("scheduler")
        if scheduler is not None and hasattr(scheduler, "waiting_reason"):
            live_wait = scheduler.waiting_reason(t.id)
    except Exception:
        live_wait = None
    d["waiting_reason"] = live_wait or (d.get("last_run_detail") or {}).get("waiting_reason") or None
    d["legacy_identity_warning"] = list((d.get("permissions") or {}).get("legacy_identity_warning") or [])
    if extras.get("internal"):
        # Agent sees held call, never webhook secret
        d["webhook_token"] = None
        if d["held_call"]:
            d["held_call"] = {"tool": d["held_call"].get("tool", ""), "held": True}
        d["approval_rules"] = []
    return d


def _iso_utc(dt) -> Optional[str]:
    return dt.replace(tzinfo=None).isoformat() + "Z" if dt else None


def _time_pair(dt, tz_name: Optional[str]) -> dict:
    """{utc, local} for naive-UTC or aware datetime."""
    from datetime import timezone as _tz
    aware = dt if dt.tzinfo else dt.replace(tzinfo=_tz.utc)
    local = aware
    if tz_name:
        try:
            from zoneinfo import ZoneInfo
            local = aware.astimezone(ZoneInfo(tz_name))
        except Exception:
            pass
    return {"utc": _iso_utc(aware.astimezone(_tz.utc)), "local": local.isoformat()}


from src.automations.info import (  # noqa: E402
    json_list as _json_list, latest_runs as _latest_runs, mcp_server_name as _mcp_server_name,
)


def _automation_permissions(t: Automation, unattended: Optional[dict] = None,
                      integrations: Optional[dict] = None) -> dict:
    """What sealed authority allows; display only."""
    from src.automations.info import automation_permissions
    return automation_permissions(t, unattended, integrations)


def _automation_family_info(t: Automation, extras: dict) -> dict:
    """Tool families for Automations UI; nothing inferred from prompt."""
    from src.automations.tool_families import family_labels, family_warnings, automation_families, automation_tool_names
    out = {"tool_families": None, "tool_family_labels": [],
           "review_families": [], "review_family_tools": {}, "review_trusted": [],
           "family_warnings": [], "delivery_warnings": []}
    if (t.automation_type or "llm") != "llm":
        return out
    try:
        from src.tools.impl.system import automation_self_delivery_warnings
        out["delivery_warnings"] = automation_self_delivery_warnings(t.prompt, t.output_target or "inbox")
    except Exception:
        logger.debug("automation self-delivery check failed", exc_info=True)
    try:
        ids = automation_families(t)
        if ids is None:
            return out
        names = automation_tool_names(t)
        out["tool_families"] = ids
        out["tool_family_labels"] = family_labels(ids)
        out["family_warnings"] = family_warnings(ids, t.prompt, t.owner, names)
        review = set((extras.get("_perms") or {}).get("review_tools") or ())
        if review:
            from src.automations.tool_families import review_family_tools
            by_family = review_family_tools(ids, review, t.owner, names)
            out["review_families"] = list(by_family)
            out["review_family_tools"] = by_family
            unattended = extras.get("unattended")
            if unattended is None:
                from src.automations.info import _unattended_entries
                unattended = _unattended_entries()
            trusted = set().union(*(set(v) for v in (unattended or {}).values())) if unattended else set()
            out["review_trusted"] = sorted({x for v in by_family.values() for x in v} & trusted)
    except Exception:
        logger.debug("automation family info failed", exc_info=True)
    return out


def _automation_overview(t: Automation, extras: dict) -> dict:
    """Automation dict for UI. ``extras``: precomputed list context."""
    from src.constants import AUTOMATION_DEFAULT_MAX_HOPS
    from src.automations.scheduler import _automation_retry_policy
    from src.automations.schedule import describe_schedule, next_runs
    db = extras.get("db")
    try:
        tz_name = _resolve_automation_timezone(db, t) if db is not None else _resolve_automation_timezone(None, t)
    except Exception:
        tz_name = None
    out: dict = {"timezone": tz_name or "UTC"}
    try:
        out["schedule_description"] = describe_schedule(t, tz_name)
    except Exception:
        out["schedule_description"] = ""
    upcoming = []
    try:
        if t.status == "active" and (t.trigger_type or "schedule") == "schedule":
            if t.next_run:
                upcoming.append(t.next_run)
            from datetime import timezone as _tz
            after = t.next_run or None
            for nxt in next_runs(t, tz_name, n=3, after=after):
                if len(upcoming) >= 3:
                    break
                upcoming.append(nxt.astimezone(_tz.utc).replace(tzinfo=None))
        elif t.status == "active" and t.next_run:
            upcoming.append(t.next_run)
    except Exception:
        pass
    out["next_runs"] = [_time_pair(dt, tz_name) for dt in upcoming[:3]]
    scheduler = extras.get("scheduler")
    try:
        if scheduler is None:
            out["live_state"] = "idle"
        elif extras.get("held") is not None:
            out["live_state"] = scheduler.live_state(t.id, held=extras["held"])
        else:
            out["live_state"] = scheduler.live_state(t.id)
    except Exception:
        out["live_state"] = "idle"
    latest_runs = extras.get("latest_runs")
    last = latest_runs.get(t.id) if latest_runs is not None else None
    if latest_runs is None:
        try:
            last = next((r for r in t.runs if not getattr(r, "dry_run", None)), None)
        except Exception:
            last = None
    out["last_run_detail"] = None
    if last is not None:
        out["last_run_detail"] = {
            "status": last.status,
            "started_at": _iso_utc(last.started_at),
            "finished_at": _iso_utc(last.finished_at),
            "duration_ms": getattr(last, "duration_ms", None),
            "attempt": getattr(last, "attempt", None),
            "delivery_status": getattr(last, "delivery_status", None) or "",
            "error": last.error,
            "result_preview": (last.result or "")[:300],
            "tool_failures": _json_list(getattr(last, "tool_failures", None)),
            "waiting_reason": getattr(last, "waiting_reason", None) or None,
            "warnings": _json_list(getattr(last, "warnings", None)),
            "dismissed": bool(getattr(last, "dismissed_at", None)),
            "steps_v": len(getattr(last, "steps", None) or ""),
        }
    max_retries, delays = _automation_retry_policy(t)
    out["retry"] = {"max_retries": max_retries, "delays": delays,
                    "pending_attempt": int(getattr(t, "retry_attempt", 0) or 0),
                    "is_default": getattr(t, "max_retries", None) is None
                    and getattr(t, "retry_delays_min", None) is None}
    from src.automations import incidents as _incidents
    out["alerts"] = {"after_failures": _incidents.alert_after(t), "default": _incidents.alert_after_default(t),
                     "is_default": getattr(t, "alert_after_failures", None) is None,
                     "mute": _incidents.mute_state(t)}
    state = getattr(t, "state_json", None) or ""
    out["continuation"] = {"state_preview": state[:300], "hop_count": int(getattr(t, "hop_count", 0) or 0),
                           "max_hops": int(getattr(t, "max_hops", None) or AUTOMATION_DEFAULT_MAX_HOPS)}
    out["permissions"] = _automation_permissions(t, extras.get("unattended"), extras.get("integrations"))
    out.update(_automation_family_info(t, {**extras, "_perms": out["permissions"]}))
    return out


def _format_guide(value) -> Optional[str]:
    """Writing guide name -> stored name; "" clears (src/vault/formats.py)."""
    if not str(value or "").strip():
        return None
    from src.vault.formats import clean_name
    name = clean_name(value)
    if not name:
        raise HTTPException(400, "format: a guide name from Formats/ (no slashes)")
    return name


def _task_filter(owner, value) -> str:
    """Saved task filter (id or name) -> stored id; "" clears."""
    from src.tasks import filters
    try:
        return filters.resolve_ref(owner or "", value)
    except filters.FilterError as e:
        raise HTTPException(400, str(e))


def _output_checks(value):
    """Validated output_checks -> stored JSON or None (src/automations/output_quality.py)."""
    from src.automations import output_quality
    try:
        return output_quality.stored(output_quality.normalise_checks(value))
    except output_quality.ChecksError as e:
        raise HTTPException(400, str(e))


def _output_check_catalogue() -> dict:
    from src.automations.output_quality import CHECK_TYPES
    from src.constants import AUTOMATION_OUTPUT_CHECK_HEADINGS_MAX, AUTOMATION_OUTPUT_CHECK_N_MAX, AUTOMATION_OUTPUT_CHECKS_MAX
    return {"types": [dict(c) for c in CHECK_TYPES], "max": AUTOMATION_OUTPUT_CHECKS_MAX,
            "n_max": AUTOMATION_OUTPUT_CHECK_N_MAX, "headings_max": AUTOMATION_OUTPUT_CHECK_HEADINGS_MAX}


def _reply_note(value):
    """Validated reply note target or None (src/automations/reply_note.py)."""
    from src.automations import reply_note
    try:
        return reply_note.normalise(value)
    except ValueError as e:
        raise HTTPException(400, str(e))


def _keep_runs(value) -> int:
    """Validated keep_runs (src/automations/messages.py)."""
    from src.automations.messages import normalise_keep_runs
    try:
        return normalise_keep_runs(value)
    except ValueError as e:
        raise HTTPException(400, str(e))


def _run_steps(r: AutomationRun, timeline: bool):
    """Step timeline (core/run_steps.py): full on the run detail, a summary in lists."""
    from core import run_steps
    raw = getattr(r, "steps", None)
    return run_steps.load(raw) if timeline else run_steps.summary(raw)


def _run_to_dict(r: AutomationRun, *, timeline: bool = False) -> dict:
    return {
        "id": r.id,
        "automation_id": r.automation_id,
        "started_at": r.started_at.isoformat() + "Z" if r.started_at else None,
        "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
        "status": r.status,
        "result": r.result,
        "error": r.error,
        "tokens_used": r.tokens_used,
        "model": r.model,
        "attempt": getattr(r, "attempt", None),
        "delivery_status": getattr(r, "delivery_status", None) or "",
        "tool_failures": _json_list(getattr(r, "tool_failures", None)),
        "duration_ms": getattr(r, "duration_ms", None),
        "steps": _run_steps(r, timeline),
        "waiting_reason": getattr(r, "waiting_reason", None) or None,
        "warnings": _json_list(getattr(r, "warnings", None)),
        "details": _json_obj(getattr(r, "details", None)),
        "dry_run": bool(getattr(r, "dry_run", None)),
        "replay_of": getattr(r, "replay_of", None) or None,
        "version": getattr(r, "version", None),
        "input_count": int((_json_obj(getattr(r, "details", None)) or {}).get("input") or 0),
        **({"trigger_input": _run_input_view(r)} if timeline else {}),
    }


def _run_input_view(r: AutomationRun) -> list:
    """A run's trigger data for the run view (kind, time, data)."""
    from src.automations.run_modes import run_input
    return [{"kind": i.get("kind") or "trigger", "at": i.get("at") or "", "data": str(i.get("data") or "")}
            for i in run_input(getattr(r, "trigger_input", None))]


def _reflect_task_undo(runs: list) -> list:
    """Task runs undone from Tasks show undone in Activity (``housekeeping_runs.reflect_task_undo``)."""
    from src.data import housekeeping_runs
    housekeeping_runs.reflect_task_undo((d.get("details") or {}).get("record") for d in runs)
    return runs


def _json_obj(raw) -> Optional[dict]:
    try:
        value = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _run_research_id(automation: Automation) -> str:
    if (automation.automation_type or "llm") == "research" and automation.session_id:
        return automation.session_id
    return ""


def _resolve_run_endpoint(db, automation: Automation, run: AutomationRun) -> str:
    """Best-effort endpoint URL to reopen run in chat."""
    if getattr(automation, "endpoint_url", None):
        return automation.endpoint_url or ""

    try:
        if getattr(automation, "session_id", None):
            from core.database import Session as DbSession
            sess = db.query(DbSession).filter(DbSession.id == automation.session_id).first()
            if sess and sess.endpoint_url:
                return sess.endpoint_url or ""
    except Exception:
        pass

    model = (getattr(run, "model", None) or getattr(automation, "model", None) or "").strip()
    if not model:
        return ""

    try:
        from core.database import ModelEndpoint
        from core.deps import owner_filter
        from src.models.endpoints import _endpoint_enabled_models
        eps = owner_filter(db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True), ModelEndpoint,
                           automation.owner).all()
        for ep in eps:
            if model in _endpoint_enabled_models(ep):
                return ep.base_url or ""
    except Exception:
        pass
    return ""


def _once_problem(scheduled_date) -> Optional[str]:
    """Why one-off can't run then, or None."""
    try:
        from src.automations.scheduler import once_date_problem
        return once_date_problem(scheduled_date)
    except ImportError:
        if scheduled_date is None:
            return "A one-time automation needs a date and time."
        return ("That date and time is in the past; pick a time in the future."
                if scheduled_date <= datetime.utcnow() else None)


def _reset_continuation(automation) -> None:
    """Drop continuation notes / hops (scheduler helper)."""
    try:
        from src.automations.scheduler import reset_continuation
        reset_continuation(automation)
    except ImportError:
        automation.state_json = None
        automation.hop_count = 0


def _schedule_cols(automation) -> tuple:
    return (automation.trigger_type or "schedule", automation.schedule, automation.scheduled_time, automation.scheduled_day,
            automation.scheduled_date, automation.cron_expression)


def _json_obj(text):
    from src.automations.info import json_obj
    return json_obj(text)


_WEBHOOK_MAX_BYTES = 64 * 1024


async def _read_capped_body(request, limit: int) -> bytes:
    """Request body; 413 over ``limit``, never buffers more."""
    if request is None:
        return b""
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > limit:
                raise HTTPException(413, f"Webhook body too large ({limit // 1024} KB max)")
        except ValueError:
            raise HTTPException(400, "Invalid Content-Length")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, f"Webhook body too large ({limit // 1024} KB max)")
        chunks.append(chunk)
    return b"".join(chunks)


def _bump_pending_trigger(automation_id: str) -> None:
    """One more follow-up run owed (atomic)."""
    from sqlalchemy import func
    with SessionLocal() as db:
        try:
            db.query(Automation).filter(Automation.id == automation_id).update(
                {Automation.pending_trigger: func.coalesce(Automation.pending_trigger, 0) + 1},
                synchronize_session=False)
            db.commit()
        except Exception:
            logger.warning("could not count a queued webhook call for automation %s", automation_id, exc_info=True)


def setup_automation_routes(automation_scheduler) -> APIRouter:
    from src.automations import results as _results_list
    _results_list.register_list()
    router = APIRouter(prefix="/api/automations", tags=["automations"])

    _monitor_test_hits: dict = {}

    def _monitor_test_allowed(user) -> bool:
        import time as _time
        from src.constants import AUTOMATION_MONITOR_TEST_PER_MINUTE
        now = _time.monotonic()
        key = user or ""
        hits = [t for t in _monitor_test_hits.get(key, []) if now - t < 60]
        if len(hits) >= AUTOMATION_MONITOR_TEST_PER_MINUTE:
            _monitor_test_hits[key] = hits
            return False
        hits.append(now)
        _monitor_test_hits[key] = hits
        return True

    def _api_token_request(request: Request) -> bool:
        from core.deps import _is_api_token_request
        return _is_api_token_request(request)

    def _extras(db, automations=None, request=None) -> dict:
        """Shared _automation_to_dict context, once per request."""
        try:
            from src.automations.scheduler import unattended_tool_entries
            unattended = unattended_tool_entries()
        except Exception:
            unattended = {}
        extras = {"scheduler": automation_scheduler, "db": db, "unattended": unattended}
        from src.automations.info import LazyIntegrationNames
        extras["integrations"] = LazyIntegrationNames()
        if request is not None:
            from src.tools.runtime.authority import is_internal_tool_request
            try:
                extras["internal"] = is_internal_tool_request(request)
            except AttributeError:
                extras["internal"] = False
        try:
            from src.automations import held_calls
            extras["held"] = held_calls.snapshot()
        except Exception:
            pass
        try:
            from src.models.hosts import problem_lookup
            owner = None
            if request is not None:
                try:
                    owner = owner_of(request)
                except Exception:
                    owner = None
            extras["host_problem"] = problem_lookup(owner)
        except Exception:
            pass
        if automations is not None:
            try:
                extras["latest_runs"] = _latest_runs(db, [t.id for t in automations])
            except Exception:
                logger.debug("latest-run lookup failed", exc_info=True)
            try:
                from src.automations.scheduler import automation_health_rows
                extras["health_rows"] = automation_health_rows(db, [t.id for t in automations])
            except Exception:
                logger.debug("health-runs lookup failed", exc_info=True)
        return extras

    def _dict(db, automation, request=None, **kw) -> dict:
        return _automation_to_dict(automation, extras=_extras(db, [automation], request), **kw)

    async def _generate_automation_name(prompt: str, owner: Optional[str] = None) -> str:
        """LLM-generated short automation name."""
        try:
            from src.models.llm_core import llm_call_async
            from core.database import Session as DbSession
            with SessionLocal() as db:
                q = db.query(DbSession).filter(
                    DbSession.endpoint_url.isnot(None),
                    DbSession.model.isnot(None),
                )
                if owner:
                    q = q.filter(DbSession.owner == owner)
                recent = q.order_by(DbSession.created_at.desc()).first()
                if not recent:
                    return prompt[:50].strip()
                url, model = recent.endpoint_url, recent.model
                from core.models import row_headers
                headers = row_headers(recent)

            result = await llm_call_async(
                url=url, model=model,
                messages=[
                    {"role": "system", "content": "Generate a short title (3-5 words, no quotes) for this automation. Reply with ONLY the title, nothing else."},
                    {"role": "user", "content": prompt[:500]},
                ],
                max_tokens=20,
                headers=headers,
                timeout=15,
                thinking_mode="off", reasoning_fallback=False,
            )
            from src.models.text_helpers import strip_helper_reply
            title = strip_helper_reply(result).strip('"\'').strip()
            return title[:60] if title else prompt[:50].strip()
        except Exception:
            first = prompt.split('\n')[0].split('.')[0].strip()
            return first[:50] if first else "Untitled automation"

    @router.get("")
    async def list_automations(request: Request, status: Optional[str] = None,
                         include_last_run: bool = False):
        user = owner_of(request)
        if user:
            await automation_scheduler.ensure_defaults(user)
        else:
            with SessionLocal() as db_seed:
                owners = {
                    row[0] for row in db_seed.query(Automation.owner)
                    .filter(Automation.automation_type == "action")
                    .filter(Automation.action.in_(list(HOUSEKEEPING_DEFAULTS.keys())))
                    .all()
                    if row[0]
                }
            for owner in owners:
                await automation_scheduler.ensure_defaults(owner)
        with SessionLocal() as db:
            q = db.query(Automation)
            if user:
                q = q.filter(Automation.owner == user)
            if status:
                q = q.filter(Automation.status == status)
            automations = listed(q.order_by(Automation.created_at.desc()).all())
            extras = _extras(db, automations, request)
            return {"automations": [_automation_to_dict(t, include_last_run_result=include_last_run, extras=extras)
                              for t in automations]}

    @router.get("/onboarding")
    async def get_automations_onboarding(request: Request):
        user = owner_of(request)
        prefs = _load_for_user(user) or {}
        return {
            "opened": bool(prefs.get("automations_opened")),
            "enabled": bool(prefs.get("automations_enabled")),
        }

    @router.post("/onboarding")
    async def update_automations_onboarding(request: Request, body: dict):
        user = owner_of(request)
        with PREFS_LOCK:  # No lost prefs write (src.settings.routes.prefs)
            prefs = _load_for_user(user) or {}
            prefs["automations_opened"] = True
            enable = bool(body.get("enabled"))
            if enable:
                prefs["automations_enabled"] = True
            _save_for_user(user, prefs)
        if user:
            await automation_scheduler.ensure_defaults(user)

        resumed = 0
        if enable:
            with SessionLocal() as db:
                automations = db.query(Automation).filter(
                    Automation.owner == user,
                    Automation.automation_type == "action",
                    Automation.action.in_(list(HOUSEKEEPING_DEFAULTS.keys())),
                ).all()
                for automation in automations:
                    defs = HOUSEKEEPING_DEFAULTS.get(automation.action or "")
                    if defs and defs.get("ship_paused"):
                        continue
                    if automation.status == "active":
                        continue
                    automation.status = "active"
                    if (automation.trigger_type or "schedule") == "schedule":
                        automation.next_run = compute_next_run(
                            automation.schedule,
                            automation.scheduled_time,
                            automation.scheduled_day,
                            automation.scheduled_date,
                            cron_expression=automation.cron_expression,
                            tz_name=_resolve_automation_timezone(db, automation),
                        )
                    resumed += 1
                db.commit()
        return {"ok": True, "opened": True, "enabled": bool(prefs.get("automations_enabled")), "resumed": resumed}

    _ADMIN_ONLY_ACTIONS = ADMIN_ONLY_AUTOMATION_ACTIONS

    def _require_admin_for_automation_action(user: str | None, automation_type: str | None, action: str | None) -> None:
        if is_admin_only_automation_action(automation_type, action) and not owner_has_admin_automation_privileges(user):
            raise HTTPException(403, f"Action '{action}' requires admin privileges")

    def _validate_then_automation_id(db, then_automation_id: Optional[str], user: Optional[str], current_automation_id: Optional[str] = None) -> Optional[str]:
        target_id = (then_automation_id or "").strip()
        if not target_id:
            return None
        if current_automation_id and target_id == current_automation_id:
            raise HTTPException(400, "An automation cannot chain to itself")
        q = db.query(Automation).filter(Automation.id == target_id)
        if user:
            q = q.filter(Automation.owner == user)
        target = q.first()
        if not target:
            raise HTTPException(404, "Chained automation not found")
        return target.id

    @router.post("")
    async def create_automation(request: Request, req: AutomationCreate):
        user = owner_of(request)
        from src.automations import versions as _versions
        _versions.set_source("user")
        watch_state = _route_watch(req, user)
        _validate_fields(req)
        _apply_schedule_text(req, automation_timezone_for(user))

        if req.automation_type in ("llm", "research") and not req.prompt:
            raise HTTPException(400, "Prompt is required for LLM/research automations")
        if req.automation_type == "action" and not req.action:
            raise HTTPException(400, "Action name is required for action automations")
        _require_admin_for_automation_action(user, req.automation_type, req.action)
        if req.trigger_type == "schedule" and not req.schedule:
            raise HTTPException(400, "Schedule is required for schedule-triggered automations")
        if req.trigger_type == "schedule" and req.schedule == "cron" and not req.cron_expression:
            raise HTTPException(400, "Cron expression is required for cron schedule")
        if req.trigger_type == "schedule" and req.schedule == "cron" and req.cron_expression:
            from src.automations.schedule import validate_cron
            try:
                req.cron_expression = validate_cron(req.cron_expression)
            except ValueError as exc:
                raise HTTPException(400, str(exc))
        if req.trigger_type == "event" and not req.trigger_event:
            raise HTTPException(400, "Event name is required for event-triggered automations")
        if req.trigger_type == "event" and not req.trigger_count:
            raise HTTPException(400, "Trigger count is required for event-triggered automations")
        if req.trigger_type not in ("schedule", "event", "webhook"):
            raise HTTPException(400, "trigger_type must be schedule, event or webhook")
        if req.automation_type not in ("llm", "research", "action"):
            raise HTTPException(400, "automation_type must be llm, research or action")
        if req.trigger_count is not None and not 1 <= int(req.trigger_count) <= 1000:
            raise HTTPException(400, "trigger_count must be 1..1000")
        req.output_target = _validate_route_target(req.output_target, user)
        families = _route_families(req.tool_families) if req.automation_type == "llm" else None
        tool_names, families = _route_tool_names(req.tool_names, families, req.automation_type)
        outside = _route_outside(req.outside_tools) or "review"
        trigger_expect = _route_expect(req.trigger_expect, req.trigger_type, req.trigger_event)
        trigger_folder = _route_folder(req.trigger_folder, req.trigger_type, req.trigger_event, user)
        event_filter = _route_event_filter(req.event_filter, req.trigger_type, req.trigger_event,
                                           _json_obj(trigger_expect))
        trigger_window, trigger_offset = _route_trigger_extras(req.trigger_window, req.trigger_offset,
                                                               req.trigger_type, req.trigger_event)
        run_mode, trigger_batch = _route_run_mode(req.run_mode, req.trigger_batch, req.trigger_type)
        monitor_json = _route_monitor(req.monitor, req.automation_type)
        spec_notes: list = []
        research_spec = _route_research_spec(req.research_spec, req.automation_type, user, spec_notes)
        created_via = _created_via(request)
        _check_route_external(request, req.output_target, user)
        save_to = _route_save_to(req.save_to, user, req.output_target)
        category, tags = _route_category_tags(req)

        name = req.name
        if not name:
            if req.automation_type == "action":
                from src.automations.builtin_actions import BUILTIN_ACTION_INFO
                name = BUILTIN_ACTION_INFO.get(req.action, req.action or "Action Automation")
            elif req.prompt:
                name = await _generate_automation_name(req.prompt, owner=user)
            else:
                name = "Untitled automation"

        next_run = None
        sched_date = None
        if req.trigger_type == "schedule":
            if req.schedule == "once" and req.scheduled_date:
                sched_date = _parse_route_date(req.scheduled_date)
            next_run = _safe_next_run(
                req.schedule, req.scheduled_time,
                req.scheduled_day, sched_date,
                cron_expression=req.cron_expression,
                tz_name=automation_timezone_for(user),
            )
            if next_run is None and req.schedule != "once":
                # E.g. cron "0 0 30 2 *" (Feb 30) never runs
                raise HTTPException(400, "This schedule never runs; check the time and days")

        webhook_token = None
        if req.trigger_type == "webhook":
            webhook_token = secrets.token_urlsafe(32)

        automation_id = str(uuid.uuid4())
        with SessionLocal() as db:
            then_automation_id = _validate_then_automation_id(db, req.then_automation_id, user)
            endpoint_url = None
            if req.endpoint_url:
                try:
                    endpoint_url = resolve_owner_registered_endpoint_url(db, req.endpoint_url, user)
                except ValueError as exc:
                    raise HTTPException(400, str(exc)) from exc
            notifications_enabled = (
                False if req.automation_type == "action" and req.notifications_enabled is None
                else bool(req.notifications_enabled) if req.notifications_enabled is not None
                else True
            )
            # chained automation must share owner
            if req.then_automation_id:
                chain_target = db.query(Automation).filter(
                    Automation.id == req.then_automation_id
                ).first()
                if not chain_target:
                    raise HTTPException(400, "Chained automation not found")
                if chain_target.owner != user:
                    raise HTTPException(403, "Cannot chain to another user's automation")
            sealed = await asyncio.to_thread(
                _seal_request_automation_authority, request, req.prompt, req.automation_type, req.action, user, families,
                tool_names=tool_names, outside_tools=outside)
            automation = Automation(
                id=automation_id,
                owner=user,
                name=name,
                prompt=req.prompt,
                request_authority_json=sealed,
                tool_families=json.dumps(families) if families is not None else None,
                use_memory=bool(req.use_memory),
                keep_runs=_keep_runs(req.keep_runs),
                task_filter=_task_filter(user, req.task_filter) or None,
                format_guide=_format_guide(req.format),
                self_check=bool(req.self_check) or None,
                output_checks=_output_checks(req.output_checks),
                no_repeats=bool(req.no_repeats) or None,
                gather_context=bool(req.gather_context) or None,
                since_viewed=bool(req.since_viewed) or None,
                overnight=bool(req.overnight) or None,
                reply_note=_reply_note(req.reply_note),
                automation_type=req.automation_type,
                action=req.action,
                schedule=req.schedule,
                scheduled_time=req.scheduled_time,
                scheduled_day=req.scheduled_day,
                scheduled_date=sched_date,
                cron_expression=req.cron_expression,
                trigger_type=req.trigger_type,
                trigger_event=req.trigger_event,
                trigger_count=req.trigger_count,
                trigger_counter=0,
                next_run=next_run,
                status="active" if (req.trigger_type in ("event", "webhook") or next_run) else "completed",
                output_target=req.output_target,
                model=req.model or None,
                endpoint_url=endpoint_url,
                then_automation_id=then_automation_id,
                webhook_token=webhook_token,
                notifications_enabled=notifications_enabled,
                needs_you=req.needs_you is not False,
                character_id=(req.character_id or None),
            )
            automation.created_via = created_via
            automation.tool_names = json.dumps(tool_names) if tool_names else None
            automation.outside_tools = outside
            automation.event_filter = event_filter
            automation.trigger_window, automation.trigger_offset = trigger_window, trigger_offset
            automation.trigger_expect = trigger_expect
            automation.trigger_folder = trigger_folder
            automation.run_mode, automation.trigger_batch = run_mode, trigger_batch
            automation.monitor_json = monitor_json
            automation.research_spec = research_spec
            if watch_state is not None:
                from src.research import watch as research_watch
                automation.research_watch = research_watch.dumps(watch_state)
            automation.save_to = save_to
            automation.category, automation.tags = category, tags
            if req.draft:
                automation.is_draft, automation.status = True, "paused"
            automation.monitor_review = await _route_script_review(request, automation)
            _apply_run_limits(automation, req)
            db.add(automation)
            db.commit()
            db.refresh(automation)
            return _with_spec_warnings(_dict(db, automation, request), spec_notes)

    @router.post("/preview-schedule")
    async def preview_schedule(request: Request):
        """Parse schedule phrase, save nothing. Bad input -> {ok: false}, never 500."""
        user = owner_of(request)
        try:
            body = await json_object(request, required=False)
        except HTTPException as exc:  # live preview while typing: answer, never an error status
            return {"ok": False, "error": exc.detail}
        raw_text, raw_tz = body.get("schedule"), body.get("timezone")
        if raw_text is not None and not isinstance(raw_text, str):
            return {"ok": False, "error": "schedule must be text such as \"every weekday 07:00\""}
        if raw_tz is not None and not isinstance(raw_tz, str):
            return {"ok": False, "error": "timezone must be an IANA zone name such as Europe/London"}
        text = (raw_text or "")[:300]
        tz = (raw_tz or "").strip()[:100] or automation_timezone_for(user)
        from src.automations.schedule import describe_schedule, next_runs, parse_schedule
        try:
            fields = parse_schedule(text, tz)
            tz_name = None if fields["timezone"] == "UTC" else fields["timezone"]
            runs = next_runs(fields, fields["timezone"], n=3)
            return {"ok": True, "fields": fields, "timezone": fields["timezone"],
                    "description": describe_schedule(fields, fields["timezone"]),
                    "next_runs": [_time_pair(dt, tz_name) for dt in runs]}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except (OverflowError, TypeError, KeyError):
            logger.debug("preview-schedule failed", exc_info=True)
            return {"ok": False, "error": "That schedule is out of range; try a nearer date or a shorter interval"}

    @router.get("/idle-state")
    async def idle_state(request: Request):
        """Why automations wait (Outis busy)."""
        user = owner_of(request)
        import time as _time
        from src.models.interactive_gate import foreground_activity_reasons, max_wait_seconds
        reasons = foreground_activity_reasons()
        now = _time.monotonic()
        waiting = []
        with SessionLocal() as db:
            for automation_id, since in list((getattr(automation_scheduler, "_deferred_since", None) or {}).items()):
                automation = db.query(Automation).filter(Automation.id == automation_id).first()
                if automation and (not user or automation.owner == user):
                    waiting.append({"id": automation_id, "name": automation.name, "waiting_seconds": int(now - since)})
        try:
            gate = await automation_scheduler.gate_status(owner=user)
        except Exception:
            gate = {}
        return {"busy": bool(reasons), "reasons": reasons, "waiting": waiting,
                "max_wait_seconds": int(gate.get("max_wait_seconds", max_wait_seconds())),
                "policy": gate.get("policy"), "slots_total": gate.get("slots_total"),
                "slots_busy": gate.get("slots_busy"), "slots_source": gate.get("slots_source"),
                "last_decision": gate.get("last_decision") or {}}

    @router.get("/audit")
    async def get_audit(request: Request):
        from src.automations import audit as automation_audit
        user = owner_of(request)
        entry = automation_audit.last_report(user)
        return {"schedule": automation_audit.describe_schedule(),
                "report": (entry or {}).get("report"), "text": (entry or {}).get("text") or "",
                "delivered": (entry or {}).get("delivered") or []}

    @router.post("/audit")
    async def run_audit(request: Request):
        from src.automations import audit as automation_audit
        user = owner_of(request)
        result = await asyncio.to_thread(automation_audit.run_audit_sync, user)
        return {"schedule": automation_audit.describe_schedule(), "report": result["report"],
                "text": result["text"], "delivered": []}

    @router.post("/audit/ack")
    async def ack_audit(request: Request, body: Optional[dict] = None):
        """Acknowledge "Needs attention" lines (ids, or all); ``undo`` = prev of an earlier ack."""
        from src.automations import audit as automation_audit
        user = owner_of(request)
        body = body or {}
        if isinstance(body.get("undo"), dict):
            await asyncio.to_thread(automation_audit.unacknowledge, user, body["undo"])
            done = {"acknowledged": [], "prev": None}
        else:
            ids = body.get("ids") if isinstance(body.get("ids"), list) else []
            if body.get("all") is True:
                entry = automation_audit.last_report(user) or {}
                ids = automation_audit.attention_ids(entry.get("report") or {})
            if not ids:
                raise HTTPException(400, "Nothing to acknowledge")
            done = await asyncio.to_thread(automation_audit.acknowledge, user, [str(i) for i in ids][:500])
        result = await asyncio.to_thread(automation_audit.run_audit_sync, user)
        return {"schedule": automation_audit.describe_schedule(), "report": result["report"],
                "text": result["text"], "acknowledged": done["acknowledged"], "undo": done["prev"]}

    @router.get("/pause-all")
    async def get_pause_all(request: Request):
        user = owner_of(request)
        from src.automations.scheduler import _pause_all
        return {"paused": _pause_all(), "can_change": owner_has_admin_automation_privileges(user)}

    @router.post("/pause-all")
    async def set_pause_all(request: Request, body: dict):
        user = owner_of(request)
        if not owner_has_admin_automation_privileges(user):
            raise HTTPException(403, "Only an admin can pause all automations")
        paused = body.get("paused") if isinstance(body, dict) else None
        if not isinstance(paused, bool):
            raise HTTPException(400, "paused must be true or false")
        from src.automations.scheduler import update_settings_converting_automations
        try:
            await asyncio.to_thread(update_settings_converting_automations, {"automation_pause_all": paused})
        except Exception:
            logger.warning("Saving automation_pause_all failed", exc_info=True)
            raise HTTPException(500, "The setting was not saved")
        logger.info("All automations %s by %s", "paused" if paused else "resumed", user or "admin")
        return {"paused": paused, "can_change": True}

    @router.get("/notifications")
    async def get_notifications(request: Request, after: Optional[int] = None):
        """Stored automation-run feed after ``after``; anonymous gets none."""
        user = owner_of(request)
        if not user:
            return {"notifications": [], "last_id": 0}
        from src.notify import feed as notification_feed
        page = await asyncio.to_thread(notification_feed.feed, user, after=after,
                                       limit=50 if after is not None else 0)
        return {"notifications": [
            {"id": i["id"], "automation_name": i["title"], "status": i["status"], "automation_id": i["automation_id"],
             "owner": i["owner"], "body": i["body"], "timestamp": i["created_at"],
             "automation_type": i["automation_type"], **({"open": i["url"]} if i["url"] else {})}
            for i in page["items"] if i["web"]], "last_id": page["last_id"]}

    @router.get("/notification-logs")
    @off_loop
    async def get_notification_logs(request: Request, limit: int = 200):
        """Persisted automation notifications, not consumed."""
        user = owner_of(request)
        if not user:
            return {"notifications": []}
        limit = max(1, min(int(limit or 200), 1000))
        with SessionLocal() as db:
            rows = (db.query(NotificationLog)
                    .filter(NotificationLog.owner == user)
                    .order_by(NotificationLog.timestamp.desc())
                    .limit(limit)
                    .all())
            return {"notifications": [
                {
                    "id": row.id,
                    "automation_name": row.automation_name,
                    "automation_id": row.automation_id,
                    "status": row.status,
                    "body": row.body,
                    "timestamp": row.timestamp.isoformat() + "Z" if row.timestamp else None,
                }
                for row in rows
            ]}


    @router.post("/{automation_id}/clear-cache")
    @off_loop
    async def clear_automation_cache(request: Request, automation_id: str):
        """Clear derived cache for one built-in automation."""
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            action = automation.action or ""

        cache_tables = {
            "email_assistant": ("email_summaries", "email_ai_replies", "email_translations",
                                "email_calendar_extractions", "email_calendar_tries", "email_tags", "email_urgency_alerts"),
            "learn_sender_signatures": ("sender_signatures",),
        }
        tables = cache_tables.get(action)
        if not tables:
            raise HTTPException(400, "This automation has no clearable cache")

        import sqlite3
        from pathlib import Path
        from src.mail.route_helpers import (
            SCHEDULED_DB, OWNER_SCOPED_EMAIL_CACHE_TABLES, _email_cache_owner_clause,
        )

        cleared = {}
        conn = sqlite3.connect(SCHEDULED_DB)
        try:
            for table in tables:
                try:
                    if table == "email_tags" and user:
                        before = conn.execute(
                            "SELECT COUNT(*) FROM email_tags WHERE owner = ? OR owner = ''",
                            (user,),
                        ).fetchone()[0]
                        conn.execute("DELETE FROM email_tags WHERE owner = ? OR owner = ''", (user,))
                    elif table in OWNER_SCOPED_EMAIL_CACHE_TABLES and user:
                        owner_clause, owner_params = _email_cache_owner_clause(user)
                        before = conn.execute(
                            f"SELECT COUNT(*) FROM {table} WHERE {owner_clause}",
                            owner_params,
                        ).fetchone()[0]
                        conn.execute(f"DELETE FROM {table} WHERE {owner_clause}", owner_params)
                    else:
                        before = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                        conn.execute(f"DELETE FROM {table}")
                    cleared[table] = int(before or 0)
                except sqlite3.OperationalError:
                    cleared[table] = 0
            conn.commit()
        finally:
            conn.close()

        removed_files = 0
        if action == "email_assistant":
            cache_dir = Path(EMAIL_URGENCY_CACHE_DIR)
            if cache_dir.exists():
                for child in cache_dir.glob("*.json"):
                    try:
                        child.unlink()
                        removed_files += 1
                    except Exception:
                        pass
            owner_slug = "".join(c if (c.isalnum() or c in "-_.@") else "_" for c in (user or "default"))
            for state_path in [Path(DATA_DIR) / f"email_urgency_state_{owner_slug}.json"]:
                try:
                    if state_path.exists():
                        state_path.unlink()
                        removed_files += 1
                except Exception:
                    pass

        return {"ok": True, "action": action, "cleared": cleared, "files": removed_files}


    def _nb_owner(request: Request):
        from core.deps import require_user
        return require_user(request) or None

    def _nb_error(exc: Exception) -> HTTPException:
        msg = str(exc)
        if msg.startswith("Unknown run") or "found for you" in msg:
            return HTTPException(404, msg)
        if "already running" in msg:
            return HTTPException(409, msg)
        return HTTPException(400, msg)

    @router.post("/notebook-runs", dependencies=[Depends(vault_history.as_user)])
    async def start_notebook_run(request: Request):
        """Start matching built-in automation run. Body {kind, params}."""
        from src.automations import notebook_jobs
        owner = _nb_owner(request)
        body = await json_object(request, required=False)
        params = body.get("params") if isinstance(body.get("params"), dict) else {}
        if params.get("account_id"):
            from src.mail.route_helpers import _assert_owns_account
            _assert_owns_account(str(params["account_id"]), owner or "")
        try:
            out = await notebook_jobs.start_run(owner, str(body.get("kind") or ""), params,
                                                scheduler=automation_scheduler)
        except notebook_jobs.JobError as exc:
            raise _nb_error(exc)
        return {"ok": True, **out}

    @router.get("/notebook-runs")
    async def list_notebook_runs(request: Request, session_id: Optional[str] = None, limit: int = 10):
        from src.automations import notebook_jobs
        owner = _nb_owner(request)
        runs = await asyncio.to_thread(notebook_jobs.list_runs, owner, session_id=session_id,
                                       limit=max(1, min(int(limit or 10), 50)))
        return {"runs": runs}

    @router.get("/notebook-runs/{run_id}")
    async def get_notebook_run(request: Request, run_id: str):
        from src.automations import notebook_jobs
        try:
            return {"run": await asyncio.to_thread(notebook_jobs.get_run, _nb_owner(request), run_id)}
        except notebook_jobs.JobError as exc:
            raise _nb_error(exc)

    @router.post("/notebook-runs/{run_id}/undo", dependencies=[Depends(vault_history.as_user)])
    async def undo_notebook_run(request: Request, run_id: str):
        """Undo run: pages restored, filing bookmarks rolled back."""
        from src.automations import notebook_jobs
        try:
            return {"run": await asyncio.to_thread(notebook_jobs.undo_run, _nb_owner(request), run_id)}
        except notebook_jobs.JobError as exc:
            raise _nb_error(exc)

    @router.post("/notebook-runs/{run_id}/dismiss")
    async def dismiss_notebook_run(request: Request, run_id: str):
        """Hide run's progress card in chat; run stays in Automations."""
        from src.automations import notebook_jobs
        try:
            return {"run": await asyncio.to_thread(notebook_jobs.dismiss_run, _nb_owner(request), run_id)}
        except notebook_jobs.JobError as exc:
            raise _nb_error(exc)

    @router.post("/notebook-runs/{run_id}/seen")
    async def seen_notebook_run(request: Request, run_id: str):
        """The run's popup was shown on one page; the owner's other pages skip it."""
        from src.automations import notebook_jobs
        try:
            return {"run": await asyncio.to_thread(notebook_jobs.mark_popup_seen, _nb_owner(request), run_id)}
        except notebook_jobs.JobError as exc:
            raise _nb_error(exc)


    def _hk_error(exc: Exception) -> HTTPException:
        from src.data.housekeeping_runs import PrivilegeError
        msg = str(exc)
        if isinstance(exc, PrivilegeError) or isinstance(exc.__cause__, PrivilegeError):
            return HTTPException(403, msg)
        if msg.startswith("Unknown"):
            return HTTPException(404, msg)
        if "already running" in msg:
            return HTTPException(409, msg)
        return HTTPException(400, msg)

    def _hk_privilege(request: Request, action: Optional[str]) -> None:
        from src.data import housekeeping_runs
        from core.deps import require_privilege
        priv = housekeeping_runs.PRIVILEGE.get(action or "")
        if priv:
            require_privilege(request, priv)

    @router.post("/housekeeping-runs")
    async def start_housekeeping_run(request: Request):
        """Start caller's built-in automation for action. Returns {run_id, automation_id, automation_name}."""
        from src.data import housekeeping_runs
        user = owner_of(request)
        body = await json_object(request, required=False)
        action = str(body.get("action") or "")
        params = body.get("params") if isinstance(body.get("params"), dict) else {}
        _require_admin_for_automation_action(user, "action", action)
        _hk_privilege(request, action)
        sid = str(params.get("session_id") or "").strip()
        if sid and not await asyncio.to_thread(housekeeping_runs.session_owned, user, sid):
            raise HTTPException(404, "Unknown chat")
        if action == "organise_harvest":
            paths = [str(p) for p in params.get("paths") or [] if isinstance(p, str)] \
                if isinstance(params.get("paths"), list) else []
            folder = str(params.get("folder") or "").strip()
            if sid:
                params = {"session_id": sid}
            elif paths or folder:
                from src.constants import ORGANISE_HARVEST_WIKI_PAGES_MAX
                params = {"paths": paths[:ORGANISE_HARVEST_WIKI_PAGES_MAX], "folder": folder}
            else:
                raise HTTPException(400, "Pick a chat or wiki pages to harvest.")
        if action == "organise_tidy":
            from src.organise import entry as organise_entry
            from core.deps import require_privilege
            if str(params.get("area") or "").strip().lower() in ("", "documents"):
                require_privilege(request, "can_use_documents")
            try:
                return {"ok": True, **await organise_entry.start(user, params, scheduler=automation_scheduler)}
            except organise_entry.EntryError as exc:
                raise _hk_error(exc)
        try:
            out = await housekeeping_runs.start(user, action, params, scheduler=automation_scheduler)
        except housekeeping_runs.RunError as exc:
            raise _hk_error(exc)
        return {"ok": True, **out}

    @router.get("/housekeeping-runs")
    async def list_chat_housekeeping_runs(request: Request, session_id: str = "", limit: int = 10):
        """Tidy / Harvest runs from one chat, newest first."""
        from src.data import housekeeping_runs
        if not session_id:
            raise HTTPException(400, "session_id is required")
        runs = await asyncio.to_thread(housekeeping_runs.list_chat_runs, owner_of(request), session_id,
                                       max(1, min(int(limit), 20)))
        return {"runs": runs}

    @router.get("/housekeeping-runs/tidy")
    async def window_tidy_steps(request: Request):
        """Each list window's Tidy: {windows: {key: {action, name, steps: [{key, label, help}]}}}."""
        from src.automations.builtin_actions import window_tidy_view
        return {"windows": await asyncio.to_thread(window_tidy_view, owner_of(request))}

    @router.post("/housekeeping-runs/{run_id}/dismiss")
    async def dismiss_housekeeping_run(request: Request, run_id: str):
        """Hide run's card in chat; stays in Activity."""
        from src.data import housekeeping_runs
        try:
            return {"run": await asyncio.to_thread(housekeeping_runs.dismiss, owner_of(request), run_id)}
        except housekeeping_runs.RunError as exc:
            raise _hk_error(exc)

    @router.get("/housekeeping-runs/{run_id}")
    async def get_housekeeping_run(request: Request, run_id: str):
        from src.data import housekeeping_runs
        try:
            return {"run": await asyncio.to_thread(housekeeping_runs.get_run, owner_of(request), run_id)}
        except housekeeping_runs.RunError as exc:
            raise _hk_error(exc)

    @router.post("/housekeeping-runs/{run_id}/undo", dependencies=[Depends(vault_history.as_user)])
    async def undo_housekeeping_run(request: Request, run_id: str):
        """Revert everything run changed, step per item."""
        from src.data import housekeeping_runs
        user = owner_of(request)
        try:
            run = await asyncio.to_thread(housekeeping_runs.get_run, user, run_id)
            _hk_privilege(request, run.get("action"))
            return {"run": await asyncio.to_thread(housekeeping_runs.undo_run, user, run_id)}
        except housekeeping_runs.RunError as exc:
            raise _hk_error(exc)

    @router.post("/housekeeping-runs/{run_id}/undo/{step}", dependencies=[Depends(vault_history.as_user)])
    async def undo_housekeeping_step(request: Request, run_id: str, step: int):
        """Revert one change (record item's ``step``)."""
        from src.data import housekeeping_runs
        user = owner_of(request)
        try:
            run = await asyncio.to_thread(housekeeping_runs.get_run, user, run_id)
            _hk_privilege(request, run.get("action"))
            return {"run": await asyncio.to_thread(housekeeping_runs.undo_step, user, run_id, step)}
        except housekeeping_runs.RunError as exc:
            raise _hk_error(exc)

    @router.post("/housekeeping-runs/{run_id}/undo-op/{n}", dependencies=[Depends(vault_history.as_user)])
    async def undo_organise_op(request: Request, run_id: str, n: int):
        """Revert one Organise op (``record["ops"][].n``, src/organise/core.undo_op)."""
        from src.data import housekeeping_runs
        from src.organise import core as organise
        user = owner_of(request)
        try:
            run = await asyncio.to_thread(housekeeping_runs.get_run, user, run_id)
            _hk_privilege(request, run.get("action"))
            await asyncio.to_thread(organise.undo_op, user, run_id, n)
            return {"run": await asyncio.to_thread(housekeeping_runs.get_run, user, run_id)}
        except housekeeping_runs.RunError as exc:
            raise _hk_error(exc)

    @router.get("/{automation_id}")
    @off_loop
    async def get_automation(request: Request, automation_id: str):
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            return _dict(db, automation, request)

    @router.put("/{automation_id}")
    async def update_automation(request: Request, automation_id: str, req: AutomationUpdate):
        user = owner_of(request)
        _validate_fields(req)
        fields_set = getattr(req, "model_fields_set", None) or getattr(req, "__fields_set__", set())
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            # Versions: who changed it; a client edit of a version that moved on is refused
            from src.automations import versions as _versions
            if req.version_source not in (None, "", "improve"):
                raise HTTPException(400, "version_source must be improve")
            _versions.set_source(req.version_source or "user",
                                 "Improved instructions" if req.version_source == "improve" else "")
            if req.base_version is not None and (automation.version or 0) != int(req.base_version or 0):
                raise HTTPException(409, "The automation changed since you opened this; reload and try again")
            if "lessons" in fields_set:
                from src.automations import lessons as _lessons
                try:
                    automation.lessons = _lessons.normalise(req.lessons, automation.lessons)
                except ValueError as exc:
                    raise HTTPException(400, str(exc))
            from src.automations.scheduler import builtin_config_snapshot, mark_builtin_customized
            _builtin_before = builtin_config_snapshot(automation)
            _sched_before = _schedule_cols(automation)
            from_text = _apply_schedule_text(req, _resolve_automation_timezone(db, automation))
            _apply_run_limits(automation, req)
            if req.trigger_type is not None and req.trigger_type not in ("schedule", "event", "webhook"):
                raise HTTPException(400, "trigger_type must be schedule, event or webhook")
            if req.automation_type is not None and req.automation_type not in ("llm", "research", "action"):
                raise HTTPException(400, "automation_type must be llm, research or action")
            if req.trigger_count is not None and not 1 <= int(req.trigger_count) <= 1000:
                raise HTTPException(400, "trigger_count must be 1..1000")
            next_trigger = req.trigger_type or automation.trigger_type or "schedule"
            if next_trigger == "event" and not (req.trigger_event or automation.trigger_event) \
                    or next_trigger == "event" and not (req.trigger_count or automation.trigger_count):
                raise HTTPException(400, "Event name and trigger count are required for event-triggered automations")
            if req.output_target is not None and req.output_target != automation.output_target:
                req.output_target = _validate_route_target(req.output_target, user)
                _check_route_external(request, req.output_target, user)
            families_given = "tool_families" in fields_set
            families = _route_families(req.tool_families) if families_given else None

            next_automation_type = req.automation_type if req.automation_type is not None else automation.automation_type
            next_action = req.action if req.action is not None else automation.action
            _require_admin_for_automation_action(user, next_automation_type, next_action)

            from src.automations.info import json_list as _jl
            from src.automations.tool_families import automation_families
            names_given = "tool_names" in fields_set
            new_names = _jl(automation.tool_names) or None
            if names_given:
                base_families = families if families_given else automation_families(automation)
                new_names, derived = _route_tool_names(req.tool_names, base_families,
                                                       next_automation_type or "llm")
                if derived is not None and base_families is None and not families_given:
                    families, families_given = derived, True
            outside = _route_outside(req.outside_tools) if req.outside_tools is not None else None
            next_expect = _json_obj(automation.trigger_expect)
            if {"trigger_expect", "trigger_event", "trigger_type"} & set(fields_set):
                next_event = req.trigger_event if req.trigger_event is not None else automation.trigger_event
                raw_expect = req.trigger_expect if "trigger_expect" in fields_set else next_expect
                if (next_trigger != "event" or next_event != "event_missing") and "trigger_expect" not in fields_set:
                    raw_expect = None
                automation.trigger_expect = _route_expect(raw_expect, next_trigger, next_event)
                next_expect = _json_obj(automation.trigger_expect)
            if {"trigger_folder", "trigger_event", "trigger_type"} & set(fields_set):
                next_event = req.trigger_event if req.trigger_event is not None else automation.trigger_event
                raw_folder = req.trigger_folder if "trigger_folder" in fields_set else _json_obj(automation.trigger_folder)
                from src.automations.triggers import FILE_EVENTS
                if (next_trigger != "event" or next_event not in FILE_EVENTS) and "trigger_folder" not in fields_set:
                    raw_folder = None
                automation.trigger_folder = _route_folder(raw_folder, next_trigger, next_event, automation.owner or user)
            if "event_filter" in fields_set or req.trigger_event is not None or req.trigger_type is not None \
                    or "trigger_expect" in fields_set:
                raw_filter = req.event_filter if "event_filter" in fields_set else _json_obj(automation.event_filter)
                next_event = req.trigger_event if req.trigger_event is not None else automation.trigger_event
                from src.automations.info import event_filter_fits
                if raw_filter and (next_trigger != "event" or not event_filter_fits(raw_filter, next_event, next_expect)) \
                        and "event_filter" not in fields_set:
                    raw_filter = None
                automation.event_filter = _route_event_filter(raw_filter, next_trigger, next_event, next_expect)
            if {"trigger_window", "trigger_offset", "trigger_event", "trigger_type"} & set(fields_set):
                next_event = req.trigger_event if req.trigger_event is not None else automation.trigger_event
                raw_window = req.trigger_window if "trigger_window" in fields_set else _json_obj(automation.trigger_window)
                if raw_window and next_trigger not in ("event", "webhook") and "trigger_window" not in fields_set:
                    raw_window = None
                raw_offset = req.trigger_offset if "trigger_offset" in fields_set else automation.trigger_offset
                from src.automations.triggers import CALENDAR_EVENTS
                if (next_trigger != "event" or next_event not in CALENDAR_EVENTS) and "trigger_offset" not in fields_set:
                    raw_offset = None
                automation.trigger_window, automation.trigger_offset = _route_trigger_extras(
                    raw_window, raw_offset, next_trigger, next_event)
            if {"run_mode", "trigger_batch", "trigger_type"} & set(fields_set):
                keep = next_trigger in ("event", "webhook")
                raw_mode = req.run_mode if "run_mode" in fields_set else (automation.run_mode if keep else None)
                raw_batch = (req.trigger_batch if "trigger_batch" in fields_set
                             else (_json_obj(automation.trigger_batch) if keep else None))
                automation.run_mode, automation.trigger_batch = _route_run_mode(raw_mode, raw_batch, next_trigger)

            if "monitor" in fields_set:
                new_monitor = _route_monitor(req.monitor, req.automation_type or automation.automation_type)
                if new_monitor != automation.monitor_json:
                    automation.monitor_json = new_monitor
                    automation.monitor_state = None
            elif req.automation_type not in (None, "llm") and automation.monitor_json:
                automation.monitor_json = automation.monitor_state = None

            substantive = False
            spec_notes: list = []
            if "research_spec" in fields_set:
                new_spec = _route_research_spec(req.research_spec, next_automation_type, automation.owner or user, spec_notes)
                if new_spec != getattr(automation, "research_spec", None):
                    automation.research_spec = new_spec
                    substantive = True
            elif (next_automation_type or "llm") != "research" and getattr(automation, "research_spec", None):
                automation.research_spec = None
            if req.name is not None:
                automation.name = req.name
            if req.prompt is not None and req.prompt != automation.prompt:
                automation.prompt = req.prompt
                substantive = True
            if req.automation_type is not None and req.automation_type != automation.automation_type:
                automation.automation_type = req.automation_type
                substantive = True
            if req.action is not None and req.action != automation.action:
                automation.action = req.action
                substantive = True
            if families_given:
                new_families = json.dumps(families) if families is not None else None
                if new_families != automation.tool_families:
                    automation.tool_families = new_families
                    substantive = True
                else:
                    families_given = False
            names_changed = False
            if names_given:
                stored = json.dumps(new_names) if new_names else None
                if stored != automation.tool_names:
                    automation.tool_names = stored
                    names_changed = substantive = True
            outside_changed = outside is not None and outside != (automation.outside_tools or "review")
            if outside_changed:
                automation.outside_tools = outside
                substantive = True
            if req.use_memory is not None:
                automation.use_memory = bool(req.use_memory)
            if req.keep_runs is not None:
                automation.keep_runs = _keep_runs(req.keep_runs)
            if req.self_check is not None:
                automation.self_check = bool(req.self_check) or None
            if req.output_checks is not None:
                automation.output_checks = _output_checks(req.output_checks)
            if req.no_repeats is not None:
                automation.no_repeats = bool(req.no_repeats) or None
            if req.gather_context is not None:
                automation.gather_context = bool(req.gather_context) or None
            if req.since_viewed is not None:
                automation.since_viewed = bool(req.since_viewed) or None
            if req.overnight is not None:
                automation.overnight = bool(req.overnight) or None
            if req.reply_note is not None:
                automation.reply_note = _reply_note(req.reply_note)
            if req.task_filter is not None:
                automation.task_filter = _task_filter(automation.owner, req.task_filter) or None
            if req.format is not None:
                automation.format_guide = _format_guide(req.format)
            if families_given or names_changed or outside_changed or any(
                    value is not None for value in (req.prompt, req.automation_type, req.action)):
                automation.request_authority_json = await asyncio.to_thread(
                    _seal_request_automation_authority,
                    request, automation.prompt, automation.automation_type, automation.action, user,
                    automation_families(automation) if (automation.automation_type or "llm") == "llm" else None,
                    tool_names=_jl(automation.tool_names) or None, outside_tools=automation.outside_tools or "review")
            if req.output_target is not None:
                if req.output_target != automation.output_target:
                    substantive = True
                automation.output_target = req.output_target
            if "save_to" in fields_set or (getattr(automation, "save_to", None) and req.output_target is not None):
                raw_save = req.save_to if "save_to" in fields_set else automation.save_to
                new_save = _route_save_to(raw_save, automation.owner or user, automation.output_target)
                if new_save != getattr(automation, "save_to", None):
                    automation.save_to = new_save
                    substantive = True
            if substantive:
                automation.created_via = _created_via(request)
            if "category" in fields_set or "tags" in fields_set:
                category, tags = _route_category_tags(req)
                if "category" in fields_set:
                    automation.category = category
                if "tags" in fields_set:
                    automation.tags = tags
            if req.model is not None:
                automation.model = req.model or None
            if req.endpoint_url is not None:
                try:
                    automation.endpoint_url = (
                        resolve_owner_registered_endpoint_url(db, req.endpoint_url, user)
                        if req.endpoint_url else None
                    )
                except ValueError as exc:
                    raise HTTPException(400, str(exc)) from exc
            if req.trigger_type is not None:
                was = automation.trigger_type or "schedule"
                # Fresh token on switch to webhook; dropped otherwise
                if req.trigger_type == "webhook" and (was != "webhook" or not automation.webhook_token):
                    automation.webhook_token = secrets.token_urlsafe(32)
                elif req.trigger_type != "webhook":
                    automation.webhook_token = None
                automation.trigger_type = req.trigger_type
            if req.trigger_event is not None:
                automation.trigger_event = req.trigger_event
            if req.trigger_count is not None:
                automation.trigger_count = req.trigger_count
            if req.then_automation_id is not None:
                automation.then_automation_id = _validate_then_automation_id(db, req.then_automation_id, user, current_automation_id=automation.id)
            if req.notifications_enabled is not None:
                automation.notifications_enabled = bool(req.notifications_enabled)
            if req.needs_you is not None:
                automation.needs_you = bool(req.needs_you)
            if req.character_id is not None:
                automation.character_id = req.character_id or None
            if req.cron_expression is not None:
                if req.cron_expression:
                    from src.automations.schedule import validate_cron
                    try:
                        req.cron_expression = validate_cron(req.cron_expression)
                    except ValueError as exc:
                        raise HTTPException(400, str(exc))
                automation.cron_expression = req.cron_expression or None

            schedule_changed = False
            if from_text:
                automation.schedule = req.schedule
                automation.scheduled_time = req.scheduled_time
                automation.scheduled_day = req.scheduled_day
                automation.cron_expression = req.cron_expression
                automation.scheduled_date = _parse_route_date(req.scheduled_date) if req.scheduled_date else None
                schedule_changed = True
                req.schedule = req.scheduled_time = req.scheduled_day = None
                req.scheduled_date = req.cron_expression = None
            if req.schedule is not None:
                automation.schedule = req.schedule
                schedule_changed = True
            if req.scheduled_time is not None:
                automation.scheduled_time = req.scheduled_time
                schedule_changed = True
            if req.scheduled_day is not None:
                automation.scheduled_day = req.scheduled_day
                schedule_changed = True
            if req.scheduled_date is not None:
                automation.scheduled_date = _parse_route_date(req.scheduled_date)
                schedule_changed = True

            if req.cron_expression is not None:
                schedule_changed = True
            if req.trigger_type is not None:
                if req.trigger_type == "schedule" and not automation.schedule:
                    raise HTTPException(400, "Schedule is required for schedule-triggered automations")
                if req.trigger_type == "schedule":
                    schedule_changed = True
                elif automation.status == "active":
                    automation.next_run = None

            really_changed = _schedule_cols(automation) != _sched_before
            if (really_changed and (automation.trigger_type or "schedule") == "schedule"
                    and automation.schedule == "once"):
                # Past one-off would sit "active" with nothing to run
                problem = _once_problem(automation.scheduled_date)
                if problem:
                    raise HTTPException(400, problem)
            if (schedule_changed and automation.status in ("active", "completed", "failed")
                    and (automation.trigger_type or "schedule") == "schedule"):
                automation.next_run = _safe_next_run(
                    automation.schedule, automation.scheduled_time,
                    automation.scheduled_day, automation.scheduled_date,
                    cron_expression=automation.cron_expression,
                    tz_name=_resolve_automation_timezone(db, automation),
                )
                if automation.next_run is None and automation.schedule != "once":
                    raise HTTPException(400, "This schedule never runs; check the time and days")
                if automation.status in ("completed", "failed") and automation.next_run is not None:
                    automation.status = "active"
                automation.retry_attempt = 0
            if really_changed:
                _reset_continuation(automation)

            if automation.monitor_json or automation.monitor_review:
                automation.monitor_review = await _route_script_review(request, automation)
            if "draft" in fields_set and req.draft is False and automation.is_draft:
                automation.is_draft, automation.status = False, "active"
                if (automation.trigger_type or "schedule") == "schedule":
                    automation.next_run = _safe_next_run(
                        automation.schedule, automation.scheduled_time,
                        automation.scheduled_day, automation.scheduled_date,
                        cron_expression=automation.cron_expression,
                        tz_name=_resolve_automation_timezone(db, automation))
                    if automation.next_run is None:
                        automation.status = "completed"
            mark_builtin_customized(automation, _builtin_before)
            db.commit()
            db.refresh(automation)
            return _with_spec_warnings(_dict(db, automation, request), spec_notes)

    @router.delete("/{automation_id}")
    @off_loop
    async def delete_automation(request: Request, automation_id: str):
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            from src.automations import automation_trash
            if str(request.query_params.get("forever") or "") in ("1", "true"):
                automation_trash.purge_automation(db, automation)
                return {"ok": True}
            out = automation_trash.trash_automation(db, automation)
            return {"ok": True, "undo": {"source": automation_trash.SOURCE, "id": out["id"]}}

    @router.post("/{automation_id}/pause")
    @off_loop
    async def pause_automation(request: Request, automation_id: str):
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            automation.status = "paused"
            db.commit()
            return {"ok": True, "status": "paused"}

    @router.post("/{automation_id}/resume")
    @off_loop
    async def resume_automation(request: Request, automation_id: str):
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            _require_admin_for_automation_action(user, automation.automation_type, automation.action)
            _refuse_retired(automation)
            if (automation.automation_type or "llm") == "action":
                from src.data.housekeeping_runs import PrivilegeError, check_privilege
                try:
                    check_privilege(automation.owner or user, automation.action)
                except PrivilegeError as exc:
                    raise HTTPException(403, str(exc))
            automation.status = "active"
            automation.retry_attempt = 0
            if (automation.trigger_type or "schedule") == "schedule":
                automation.next_run = compute_next_run(
                    automation.schedule, automation.scheduled_time,
                    automation.scheduled_day, automation.scheduled_date,
                    cron_expression=automation.cron_expression,
                    tz_name=_resolve_automation_timezone(db, automation),
                )
            db.commit()
            return {"ok": True, "status": "active", "next_run": automation.next_run.isoformat() + "Z" if automation.next_run else None}

    @router.post("/{automation_id}/cadence")
    @off_loop
    async def set_automation_cadence(request: Request, automation_id: str, body: dict):
        """Built-in daily / weekly switch. Body {cadence}."""
        user = owner_of(request)
        from src.automations import versions as _versions
        _versions.set_source("user", "")
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            _require_admin_for_automation_action(user, automation.automation_type, automation.action)
            try:
                set_cadence(db, automation, str(body.get("cadence") or ""))
            except ValueError as exc:
                raise HTTPException(400, str(exc))
            db.commit()
            db.refresh(automation)
            return {"ok": True, "automation": _dict(db, automation, request)}

    @router.post("/{automation_id}/revert")
    @off_loop
    async def revert_automation(request: Request, automation_id: str):
        """Reset built-in automation to default config."""
        user = owner_of(request)
        from src.automations import versions as _versions
        _versions.set_source("user", "Reset to the built-in definition")
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            defs = HOUSEKEEPING_DEFAULTS.get(automation.action) if automation.action else None
            if not defs:
                raise HTTPException(400, "Not a built-in automation")
            from src.automations.scheduler import builtin_defaults_for
            defs = builtin_defaults_for(automation.owner).get(automation.action) or defs
            automation.name = defs["name"]
            automation.schedule = defs["schedule"]
            automation.scheduled_time = defs["scheduled_time"]
            automation.scheduled_day = None
            automation.scheduled_date = None
            automation.cron_expression = defs["cron_expression"]
            automation.trigger_type = defs.get("trigger_type", "schedule")
            automation.trigger_event = defs.get("trigger_event")
            automation.trigger_count = defs.get("trigger_count")
            automation.trigger_counter = 0
            automation.prompt = None
            automation.model = None
            automation.endpoint_url = None
            from src.tools.runtime.authority import seal_automation_authority
            automation.request_authority_json = seal_automation_authority(None, "action", automation.action, owner=automation.owner)
            automation.status = "paused" if defs.get("ship_paused") else "active"
            automation.builtin_customized = False
            automation.next_run = None
            if automation.trigger_type == "schedule":
                automation.next_run = compute_next_run(
                    defs["schedule"], defs["scheduled_time"], None, None,
                    cron_expression=defs["cron_expression"],
                    tz_name=_resolve_automation_timezone(db, automation),
                )
            db.commit()
            db.refresh(automation)
            return {"ok": True, "automation": _dict(db, automation, request)}

    _SCRIPT_CHECK_SLOTS: dict = {}

    def _script_check_slot(user) -> asyncio.Semaphore:
        from src.constants import AUTOMATION_SCRIPT_CHECK_NOW_CONCURRENCY
        key = user or ""
        slot = _SCRIPT_CHECK_SLOTS.get(key)
        if slot is None:
            slot = _SCRIPT_CHECK_SLOTS[key] = asyncio.Semaphore(AUTOMATION_SCRIPT_CHECK_NOW_CONCURRENCY)
        return slot

    @router.post("/monitor/test")
    async def test_monitor(request: Request, body: dict):
        """Run change check once; saved automations show if it differs."""
        user = owner_of(request)
        from src.automations import monitor as automation_monitor
        try:
            cfg = automation_monitor.validate_config(body.get("monitor"))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        if not cfg:
            raise HTTPException(400, "Enter a URL to check.")
        if cfg.get("kind") == "script":
            return await _test_script_check(request, user, cfg, str(body.get("automation_id") or ""))
        if _api_token_request(request):
            raise HTTPException(403, "Change checks can't be tested with an API token.")
        if not _monitor_test_allowed(user):
            raise HTTPException(429, "Too many checks; wait a minute and try again.")
        logger.info("Change check test by %s: %s", user or "(single user)", cfg.get("url"))
        try:
            result = await automation_monitor.run_check(cfg)
        except automation_monitor.ChangeCheckFailed as exc:
            return {"ok": False, "error": str(exc)}
        changed = None
        automation_id = str(body.get("automation_id") or "")
        if automation_id:
            with SessionLocal() as db:
                automation = db.query(Automation).filter(Automation.id == automation_id).first()
                if automation and (not user or automation.owner == user):
                    stored = automation_monitor.state_of(automation)
                    changed = None if not stored.get("hash") else stored.get("hash") != result.hash
        value = result.value
        return {"ok": True, "value": value[:2000], "truncated": len(value) > 2000,
                "length": len(value), "changed": changed}

    async def _test_script_check(request, user, cfg, automation_id):
        from src.automations import monitor as automation_monitor, script_check as script_check
        if _api_token_request(request):
            raise HTTPException(403, "Change checks can't be tested with an API token.")
        # Agent loopback can't run check scripts
        require_human(request, message="Check scripts run only from the Automations panel or before a run.")
        if not automation_id:
            return {"ok": False, "error": "Save the automation first; its check script is reviewed on save."}
        if not _monitor_test_allowed(user):
            raise HTTPException(429, "Too many checks; wait a minute and try again.")
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation or (user and automation.owner != user):
                raise HTTPException(404, "Automation not found")
            if not automation_monitor.same_check(automation_monitor.config_of(automation), cfg):
                return {"ok": False, "error": "Save the automation first; the script differs from the saved one."}
            logger.info("Change check script test by %s for automation %s", user or "(single user)", automation_id)
            slot = _script_check_slot(user)
            if slot.locked():
                raise HTTPException(429, "A check script of yours is already running; wait for it to finish.")
            async with slot:
                try:
                    result, _actions = await script_check.run(
                        automation, cfg, **({"allow_empty": True} if automation_monitor.raw_mode(cfg) else {}))
                except automation_monitor.ChangeCheckFailed as exc:
                    return {"ok": False, "error": str(exc)}
            stored = automation_monitor.state_of(automation)
            changed = None if not stored.get("hash") else stored.get("hash") != result.hash
        value = result.value
        return {"ok": True, "value": value[:2000], "truncated": len(value) > 2000,
                "length": len(value), "changed": changed}

    @router.post("/{automation_id}/monitor/approve-script")
    @off_loop
    async def approve_check_script(request: Request, automation_id: str, body: dict):
        """Owner approves check script by digest. Not API tokens / agent."""
        from src.automations import script_check
        user = owner_of(request)
        require_human(request, message="Only you can approve a check script, in the Automations panel.")
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation or (user and automation.owner != user):
                raise HTTPException(404, "Automation not found")
            try:
                automation.monitor_review = script_check.approve(automation, str((body or {}).get("hash") or ""))
            except script_check.ScriptCheckRefused as exc:
                raise HTTPException(400, str(exc)) from exc
            db.commit()
            db.refresh(automation)
            return {"ok": True, "automation": _dict(db, automation, request)}

    @router.post("/{automation_id}/run")
    async def run_automation_now(request: Request, automation_id: str, force: bool = False):
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            _require_admin_for_automation_action(user, automation.automation_type, automation.action)
            _refuse_retired(automation)
            if (automation.automation_type or "llm") == "action":
                from src.data.housekeeping_runs import PrivilegeError, check_privilege
                try:
                    check_privilege(automation.owner or user, automation.action)
                except PrivilegeError as exc:
                    raise HTTPException(403, str(exc))
        started = await automation_scheduler.run_automation_now(automation_id, force=force, source="manual")
        if not started:
            raise HTTPException(409, "Automation is already running or queued")
        return {"ok": True, "message": "Automation triggered"}


    def _start_checks(user, automation, *, dry: bool) -> None:
        if not automation:
            raise HTTPException(404, "Automation not found")
        if user and automation.owner != user:
            raise HTTPException(403, "Access denied")
        _require_admin_for_automation_action(user, automation.automation_type, automation.action)
        _refuse_retired(automation)
        from src.automations.info import can_dry_run
        if dry and not can_dry_run(automation):
            raise HTTPException(400, "Test (no changes) works for prompt automations; built-in actions and "
                                     "research change things as they run")
        if (automation.automation_type or "llm") == "action":
            from src.data.housekeeping_runs import PrivilegeError, check_privilege
            try:
                check_privilege(automation.owner or user, automation.action)
            except PrivilegeError as exc:
                raise HTTPException(403, str(exc))

    async def _start_special(automation_id: str, *, dry: bool, replay: Optional[dict]) -> dict:
        started = await automation_scheduler.run_automation_now(automation_id, source="manual", dry_run=dry,
                                                                replay=replay)
        if not started:
            raise HTTPException(409, "Automation is already running or queued")
        what = "Dry run" if dry else "Run"
        return {"ok": True, "dry_run": dry, "replay_of": (replay or {}).get("run_id"),
                "message": f"{what} started" + (" with that run's input" if replay else "")}

    @router.post("/{automation_id}/dry-run")
    async def dry_run_automation(request: Request, automation_id: str):
        """Test (no changes): read-only tools, outside tools refused, shown in the run only."""
        user = owner_of(request)
        with SessionLocal() as db:
            _start_checks(user, db.query(Automation).filter(Automation.id == automation_id).first(), dry=True)
        return await _start_special(automation_id, dry=True, replay=None)

    @router.post("/runs/{run_id}/rerun")
    async def rerun_with_input(request: Request, run_id: str, body: dict = Body(default=None)):
        """Run again with this run's trigger data against the current instructions; ``dry_run`` = no changes."""
        user = owner_of(request)
        dry = (body or {}).get("dry_run") is True
        from src.automations.run_modes import run_input
        with SessionLocal() as db:
            run = _owned_runs(db, user).filter(AutomationRun.id == run_id).first()
            if run is None:
                raise HTTPException(404, "Run not found")
            automation = db.query(Automation).filter(Automation.id == run.automation_id).first()
            _start_checks(user, automation, dry=dry)
            items = run_input(run.trigger_input)
            if not items:
                raise HTTPException(400, "This run had no trigger input to use again; use Run now")
            automation_id = automation.id
        return await _start_special(automation_id, dry=dry, replay={"run_id": run_id, "items": items})

    def _held_automation_for(request: Request, automation_id: str):
        require_human(request)  # agent never approves own held call
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            _require_admin_for_automation_action(user, automation.automation_type, automation.action)
            return automation.owner

    async def _held_body(request: Request) -> dict:
        """Optional body {"remember": bool, "note": str, "via": "allow_tool"}."""
        body = await json_object(request, required=False)
        remember = body.get("remember", False)
        if not isinstance(remember, bool):
            raise HTTPException(400, "remember must be true or false")
        note = body.get("note") or ""
        if not isinstance(note, str) or len(note) > 300:
            raise HTTPException(400, "note must be text (300 characters at most)")
        # Only held call answered; newer refused
        held_at = body.get("held_at")
        if held_at is not None and (isinstance(held_at, bool) or not isinstance(held_at, (int, float))):
            raise HTTPException(400, "held_at must be a number")
        return {"remember": remember, "note": note, "via": body.get("via"), "held_at": held_at}

    def _check_held_version(entry: dict, opts: dict) -> None:
        if opts.get("held_at") is not None and entry.get("held_at") != opts["held_at"]:
            raise HTTPException(409, "This held call changed since that message: the automation is holding "
                                     "a newer call. Answer the newer one.")

    def _remember_held(automation_id: str, owner: str, entry: dict, decision: str, note: str) -> dict:
        """Store approval rule from held call's shape."""
        from src.automations.approval_rules import add_rule, make_rule, public as rule_public, rules_from_json
        rule = make_rule(decision, entry.get("tool"), entry.get("content"),
                         from_run_id=entry.get("run_id"), note=note, decision_id=entry.get("decision_id"))
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if automation is None or (owner and automation.owner != owner):
                raise HTTPException(404, "Automation not found")
            automation.approval_rules = json.dumps(add_rule(rules_from_json(automation.approval_rules), rule))
            db.commit()
        return rule_public(rule)

    def _log_human(automation_id: str, entry: dict, decision: str, owner: str, rule: dict | None = None) -> None:
        try:
            from src.trust.approvals import decision_log as adl
            adl.record_human(entry.get("decision_id"), decision, by=owner, held_at=entry.get("held_at"),
                             automation_id=automation_id, tool=entry.get("tool"), content=entry.get("content"),
                             rule_id=(rule or {}).get("id"))
        except Exception:
            logger.debug("decision log: automation decision not recorded", exc_info=True)

    @router.post("/{automation_id}/approve-held")
    async def approve_held_call(request: Request, automation_id: str):
        """Approve held call, re-run; remember stores allow rule."""
        from src.automations import held_calls
        owner = _held_automation_for(request, automation_id)
        opts = await _held_body(request)
        entry = held_calls.get(automation_id)
        if not entry or entry.get("owner", "") != str(owner or ""):
            raise HTTPException(404, "No held call for this automation")
        _check_held_version(entry, opts)
        rule = _remember_held(automation_id, owner, entry, "allow", opts["note"]) if opts["remember"] else None
        if not held_calls.approve(automation_id, owner=owner):
            raise HTTPException(404, "No held call for this automation")
        decision = "approve_remember" if rule else ("allow_tool" if opts["via"] == "allow_tool" else "approve_once")
        _log_human(automation_id, entry, decision, owner, rule)
        if entry.get("reply_run_id"):
            from src.automations import messages as _automsg
            run_id = entry["reply_run_id"]
            entry_id = await asyncio.to_thread(_automsg.retry_reply, owner or "", run_id)
            if not entry_id:
                held_calls.clear(automation_id)
                raise HTTPException(409, "That reply has moved on; reply again to use the approval")
            automation_scheduler._spawn(_automsg.answer_reply(automation_scheduler, run_id, entry_id))
            return {"ok": True, "message": "Approved; answering your reply again", "rule": rule, "run_id": run_id}
        started = await automation_scheduler.run_automation_now(automation_id, source="approval")
        if not started:
            raise HTTPException(409, "Automation is already running; the approval applies to its next run")
        return {"ok": True, "message": "Approved; automation re-running", "rule": rule}

    @router.post("/{automation_id}/deny-held")
    async def deny_held_call(request: Request, automation_id: str):
        """Drop held call; {"remember": true} also stores deny rule."""
        from src.automations import held_calls
        owner = _held_automation_for(request, automation_id)
        opts = await _held_body(request)
        entry = held_calls.get(automation_id)
        if not entry or entry.get("owner", "") != str(owner or ""):
            raise HTTPException(404, "No held call for this automation")
        _check_held_version(entry, opts)
        rule = _remember_held(automation_id, owner, entry, "deny", opts["note"]) if opts["remember"] else None
        if not held_calls.dismiss(automation_id, owner=owner):
            raise HTTPException(404, "No held call for this automation")
        _log_human(automation_id, entry, "deny_remember" if rule else "deny", owner, rule)
        return {"ok": True, "rule": rule}

    @router.post("/{automation_id}/dismiss-held")
    async def dismiss_held_call(request: Request, automation_id: str):
        from src.automations import held_calls
        owner = _held_automation_for(request, automation_id)
        entry = held_calls.get(automation_id)
        if not held_calls.dismiss(automation_id, owner=owner):
            raise HTTPException(404, "No held call for this automation")
        if entry:
            _log_human(automation_id, entry, "deny", owner)
        return {"ok": True}

    @router.post("/{automation_id}/dismiss-failure")
    @off_loop
    async def dismiss_failure(request: Request, automation_id: str):
        """Owner saw the failure: one resolve clears it everywhere (Needs you / inbox alerts, incident, Needs
        attention, Activity New)."""
        _owned_automation_for_user(request, automation_id)
        from src.automations import incidents
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            last = (db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id,
                                                   AutomationRun.status.notin_(("queued", "running")))
                    .order_by(AutomationRun.started_at.desc()).first())
            failing = int(getattr(automation, "consecutive_failures", 0) or 0) > 0 or (
                last is not None and (last.status in ("error", "failed")
                                      or str(last.delivery_status or "").startswith("failed")))
        if not failing and automation_id not in incidents.open_incidents():
            raise HTTPException(409, "Nothing failed to dismiss")
        done = incidents.resolve(automation_id, owner_of(request) or "", reason="dismissed")
        return {"ok": True, "run_id": done["run_id"]}

    @router.post("/{automation_id}/mute")
    @off_loop
    async def mute_alerts(request: Request, automation_id: str, body: Optional[dict] = None):
        """Mute failure alerts: {"mode": "success"} until the next good run, {"mode": "until", "until": ISO time},
        {"mode": "off"}. Runs still land in history."""
        _owned_automation_for_user(request, automation_id)
        from src.automations import incidents
        body = body if isinstance(body, dict) else {}
        mode = body.get("mode")
        if mode not in ("success", "until", "off"):
            raise HTTPException(400, 'mode must be "success", "until" or "off"')
        until = None
        if mode == "until":
            try:
                until = datetime.fromisoformat(str(body.get("until") or "").replace("Z", "+00:00"))
            except ValueError:
                raise HTTPException(400, "until must be an ISO date-time") from None
            if until.tzinfo is not None:
                until = until.astimezone(timezone.utc).replace(tzinfo=None)
            if until <= utcnow_naive():
                raise HTTPException(400, "until must be in the future")
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            automation.mute_until_success = True if mode == "success" else None
            automation.mute_until = until
            db.commit()
            return {"ok": True, "mute": incidents.mute_state(automation)}

    @router.post("/{automation_id}/forget-reported")
    @off_loop
    async def forget_reported(request: Request, automation_id: str):
        """No repeats: clear the remembered reported items (src/automations/reported.py)."""
        _owned_automation_for_user(request, automation_id)
        from src.automations import reported
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            n = reported.forget(automation)
            db.commit()
        return {"ok": True, "forgot": n}

    @router.get("/{automation_id}/approval-rules")
    @off_loop
    async def list_approval_rules(request: Request, automation_id: str):
        """automation's remembered approvals. Owner only, never agent tool."""
        from src.automations.approval_rules import public as rule_public, rules_from_json
        _held_automation_for(request, automation_id)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            rules = rules_from_json(getattr(automation, "approval_rules", None)) if automation else []
        return {"rules": [rule_public(r) for r in rules]}

    @router.delete("/{automation_id}/approval-rules/{rule_id}")
    @off_loop
    async def delete_approval_rule(request: Request, automation_id: str, rule_id: str):
        """Forget one remembered approval."""
        from src.automations.approval_rules import rules_from_json
        _held_automation_for(request, automation_id)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            rules = rules_from_json(getattr(automation, "approval_rules", None)) if automation else []
            kept = [r for r in rules if r.get("id") != rule_id]
            if len(kept) == len(rules):
                raise HTTPException(404, "No such rule")
            automation.approval_rules = json.dumps(kept) if kept else None
            db.commit()
        return {"ok": True}

    @router.post("/{automation_id}/stop")
    async def stop_automation_now(request: Request, automation_id: str):
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
        stopped = await automation_scheduler.stop_automation(automation_id)
        if not stopped:
            raise HTTPException(404, "Automation is not running")
        return {"ok": True, "message": "Automation stopped"}


    def _owned_runs(db, user):
        q = db.query(AutomationRun).join(Automation, AutomationRun.automation_id == Automation.id)
        return q.filter(Automation.owner == user) if user else q

    def _delete_runs(db, ids) -> int:
        ids = [str(i) for i in ids if i]
        if not ids:
            return 0
        n = db.query(AutomationRun).filter(AutomationRun.id.in_(ids)).delete(synchronize_session=False)
        db.commit()
        return int(n or 0)

    @router.delete("/runs/{run_id}")
    @off_loop
    async def delete_run(request: Request, run_id: str):
        """Owner only, never agent tool."""
        require_human(request)
        user = owner_of(request)
        with SessionLocal() as db:
            run = _owned_runs(db, user).filter(AutomationRun.id == run_id).first()
            if run is None:
                raise HTTPException(404, "Run not found")
            if run.status in ("queued", "running"):
                raise HTTPException(409, "Stop the run before deleting it")
            return {"deleted": _delete_runs(db, [run.id])}

    @router.get("/runs/{run_id}/detail")
    @off_loop
    async def get_run(request: Request, run_id: str):
        user = owner_of(request)
        with SessionLocal() as db:
            run = _owned_runs(db, user).filter(AutomationRun.id == run_id).first()
            if run is None:
                raise HTTPException(404, "Run not found")
            return {"run": _reflect_task_undo([_run_to_dict(run, timeline=True)])[0]}

    @router.post("/runs/{run_id}/reply")
    async def reply_to_run(request: Request, run_id: str, body: dict = Body(...)):
        """Reply to a run's message; the automation answers in the run's thread (messages.py)."""
        from src.automations import messages as _automsg
        user = owner_of(request)
        try:
            out = await asyncio.to_thread(_automsg.add_reply, user, run_id, (body or {}).get("text"),
                                          save_note=not is_agent_request(request))
        except _automsg.ReplyError as e:
            raise HTTPException(e.status, str(e))
        automation_scheduler._spawn(_automsg.answer_reply(automation_scheduler, run_id, out["entry_id"]))
        return {"thread": out["thread"]}

    @router.get("/runs/{run_id}/changes")
    async def run_changes_view(request: Request, run_id: str):
        from src.automations import run_changes
        user = owner_of(request)

        def _work():
            with SessionLocal() as db:
                run = _owned_runs(db, user).filter(AutomationRun.id == run_id).first()
                if run is None:
                    return None
                automation = db.query(Automation).filter(Automation.id == run.automation_id).first()
                return run_changes.resolve(db, (automation.owner if automation else user) or "", automation, run)
        out = await asyncio.to_thread(_work)
        if out is None:
            raise HTTPException(404, "Run not found")
        return out

    # Undo prompt run; owner only, never agent tool
    @router.post("/runs/{run_id}/undo", dependencies=[Depends(vault_history.as_user)])
    async def undo_prompt_run(request: Request, run_id: str, body: dict = Body(default=None)):
        """``{"key": "<unit key>"}`` = only that change (per-action Undo, e.g. ``file:3``)."""
        from src.automations import run_undo
        require_human(request)
        key = str((body or {}).get("key") or "").strip()
        user = owner_of(request)

        def _run_owner():
            with SessionLocal() as db:
                run = _owned_runs(db, user).filter(AutomationRun.id == run_id).first()
                if run is None:
                    return None
                automation = db.query(Automation).filter(Automation.id == run.automation_id).first()
                return (automation.owner if automation else user) or ""
        owner = await asyncio.to_thread(_run_owner)
        if owner is None:
            raise HTTPException(404, "Run not found")
        try:
            out = await run_undo.undo_run(owner, run_id, keys=[key] if key else None)
        except run_undo.UndoError as exc:
            raise HTTPException(exc.status, str(exc))
        return {"undo": out, "summary": run_undo.summary(out)}

    @router.post("/runs/delete")
    async def delete_runs(request: Request):
        """Delete caller's finished runs in body {"ids": [...]}. Owner only, never agent tool."""
        require_human(request)
        user = owner_of(request)
        body = await json_object(request, required=False)
        ids = [str(i) for i in (body or {}).get("ids") or [] if i][:1000]
        with SessionLocal() as db:
            owned = [r.id for r in _owned_runs(db, user).filter(
                AutomationRun.id.in_(ids), AutomationRun.status.notin_(("queued", "running"))).all()] if ids else []
            return {"deleted": _delete_runs(db, owned)}

    @router.post("/runs/clear")
    async def clear_runs(request: Request):
        """Finished runs to Trash; newest + acknowledged failure stay. Owner only."""
        require_human(request)
        user = owner_of(request)
        body = await json_object(request, required=False)
        automation_id = str(body.get("automation_id") or "")
        status = body.get("status")
        statuses = [str(x) for x in (status if isinstance(status, list) else [status]) if x]
        if not automation_id and not statuses:
            raise HTTPException(400, "automation_id or status is required")
        with SessionLocal() as db:
            q = _owned_runs(db, user).filter(AutomationRun.status.notin_(("queued", "running")))
            if automation_id:
                q = q.filter(AutomationRun.automation_id == automation_id)
            if statuses:
                q = q.filter(AutomationRun.status.in_(statuses))
            from src.automations.run_trash import trash_runs, without_kept
            batches = trash_runs(db, without_kept(db, q.all()))
            return {"deleted": sum(b["count"] for b in batches), "trashed": batches}

    @router.post("/{automation_id}/adjust")
    async def adjust_automation(request: Request, automation_id: str, body: Optional[dict] = Body(None)):
        """Open the automation's chat to talk it through and change it (src/automations/adjust.py); ``{run_id}`` posts
        a line naming that run. -> {session_id, created}. Human only."""
        from src.automations import adjust as _adjust
        require_human(request)
        run_id = str((body or {}).get("run_id") or "").strip() or None
        try:
            return await asyncio.to_thread(_adjust.open_chat, automation_scheduler, owner_of(request),
                                           automation_id, run_id)
        except _adjust.AdjustError as e:
            raise HTTPException(e.status, str(e))

    @router.post("/{automation_id}/runs/clear-old")
    async def clear_old_runs(request: Request, automation_id: str):
        """"Clear old runs" to Trash; ``dry_run`` counts only. Owner only."""
        from src.automations import run_trash
        require_human(request)
        user = owner_of(request)
        body = await json_object(request, required=False)
        mode = str(body.get("mode") or "")
        if mode not in run_trash.MODES:
            raise HTTPException(400, "mode must be 'older' or 'keep'")
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            return run_trash.clear_old(db, automation, mode, body.get("value"),
                                            dry_run=body.get("dry_run") is True)

    @router.get("/runs/recent")
    @off_loop
    async def list_recent_runs(request: Request, limit: int = 50, max_result_chars: int = 6000,
                               skipped: bool = True):
        """Owner's recent runs; drives Activity. ``skipped=false`` omits no-op runs."""
        user = owner_of(request)
        limit = max(1, min(limit, 200))
        max_result_chars = max(500, min(max_result_chars, 20000))
        db = SessionLocal()
        try:
            q = db.query(AutomationRun, Automation).join(
                Automation, AutomationRun.automation_id == Automation.id
            ).filter(AutomationRun.dry_run.isnot(True))
            skipped_count = None
            skipped_clearable = None
            if not skipped:
                sq = db.query(AutomationRun).join(Automation, AutomationRun.automation_id == Automation.id).filter(
                    AutomationRun.status == "skipped")
                if user:
                    sq = sq.filter(Automation.owner == user)
                skipped_count = sq.count()
                from src.automations.run_trash import clearable_count
                skipped_clearable = clearable_count(db, sq) if skipped_count else 0
                q = q.filter(AutomationRun.status != "skipped")
            if user:
                # strict owner scope; never OR NULL owner
                q = q.filter(Automation.owner == user)
            rows = q.order_by(AutomationRun.started_at.desc()).limit(limit * 3).all()
            deduped = []
            seen_urgency_rows = set()
            for r, t in rows:
                if (t.action or "") == "email_assistant":
                    ts = r.started_at.replace(second=0, microsecond=0) if r.started_at else None
                    text = (r.result or r.error or "").strip()
                    key = (ts, r.status or "", text)
                    if key in seen_urgency_rows:
                        continue
                    seen_urgency_rows.add(key)
                deduped.append((r, t))
                if len(deduped) >= limit:
                    break

            from src.data.housekeeping_runs import PRIVILEGE as _RUN_PRIVILEGE
            from src.automations import results as _results
            new_ids = _results.new_run_ids(user or "")

            def _clip_run(r: AutomationRun) -> dict:
                d = _run_to_dict(r)
                for key in ("result", "error"):
                    val = d.get(key)
                    if isinstance(val, str) and len(val) > max_result_chars:
                        d[key] = val[:max_result_chars].rstrip() + "\n\n[Activity preview truncated]"
                return d

            _ep_memo: dict = {}

            def _endpoint_for(t, r):
                key = (getattr(t, "endpoint_url", None) or "", t.session_id or "", (r.model or t.model or "").strip())
                if key not in _ep_memo:
                    _ep_memo[key] = _resolve_run_endpoint(db, t, r)
                return _ep_memo[key]

            return {
                "has_more": len(rows) > len(deduped),
                "skipped_count": skipped_count,
                "skipped_clearable": skipped_clearable,
                "runs": _reflect_task_undo([
                    {
                        **_clip_run(r),
                        "automation_name": _run_title(r) or _display_automation_name(t),
                        "automation_type": t.automation_type or "llm",
                        "action": t.action,
                        "model": r.model or t.model or "",
                        "ran_model": r.model or "",
                        "endpoint_url": _endpoint_for(t, r),
                        "session_id": t.session_id or "",
                        "research_id": _run_research_id(t),
                        "output_target": t.output_target or "inbox",
                        "seen_state": "new" if r.id in new_ids else None,
                        "needs_privilege": _RUN_PRIVILEGE.get(t.action or "") or None
                        if (t.automation_type or "llm") == "action" else None,
                    }
                    for r, t in deduped
                ])
            }
        finally:
            db.close()

    @router.get("/{automation_id}/runs")
    @off_loop
    async def list_runs(request: Request, automation_id: str, limit: int = 20, offset: int = 0):
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            limit = max(1, min(int(limit or 20), 200))
            offset = max(0, int(offset or 0))
            runs = db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id)\
                .order_by(AutomationRun.started_at.desc())\
                .offset(offset).limit(limit).all()
            total = db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id).count()
            return {"runs": _reflect_task_undo([_run_to_dict(r) for r in runs]), "total": total,
                    "offset": offset, "limit": limit, "has_more": offset + len(runs) < total}

    @router.get("/meta/output-targets")
    async def list_output_targets(request: Request):
        """Output targets: delivery/send tools only."""
        user = owner_of(request)
        from src.automations.schedule import available_output_targets, delivery_choices
        choices = await asyncio.to_thread(delivery_choices, user)
        targets = await asyncio.to_thread(available_output_targets, user, check_email=True)
        return {"targets": targets, "choices": choices}

    @router.get("/meta/tool-families")
    async def list_tool_families(request: Request, prompt: Optional[str] = None, target: Optional[str] = None):
        """Tool families for prompt automations; never from prompt wording."""
        user = owner_of(request)
        from src.automations.tool_families import family_catalog
        out = {"families": family_catalog(user)}
        if prompt is not None:
            if target:
                from src.tools.impl.system import automation_self_delivery_warnings
                out["delivery_warnings"] = automation_self_delivery_warnings(prompt, str(target)[:200])
        return out

    @router.get("/meta/form-info")
    @off_loop
    async def automation_form_info(request: Request):
        """Automations form defaults."""
        user = owner_of(request)
        from types import SimpleNamespace
        from src.constants import (AUTOMATION_DEFAULT_MAX_HOPS, AUTOMATION_DEFAULT_MAX_RETRIES,
                                   AUTOMATION_DEFAULT_RETRY_DELAYS_MIN, AUTOMATION_KEEP_RUNS_DEFAULT,
                                   AUTOMATION_KEEP_RUNS_MAX)
        with SessionLocal() as db:
            probe = SimpleNamespace(owner=user, endpoint_url=None, model=None)
            try:
                url, model, _h = automation_scheduler._resolve_automation_model(db, probe)
            except Exception:
                url, model = None, None
        from src.settings.read import setting_bool
        retries_enabled = setting_bool("automation_retries_enabled")
        return {"model": {"configured": bool(url and model), "name": str(model or "")},
                "defaults": {"max_retries": AUTOMATION_DEFAULT_MAX_RETRIES,
                             "retry_delays": str(AUTOMATION_DEFAULT_RETRY_DELAYS_MIN),
                             "max_hops": AUTOMATION_DEFAULT_MAX_HOPS,
                             "keep_runs": AUTOMATION_KEEP_RUNS_DEFAULT, "keep_runs_max": AUTOMATION_KEEP_RUNS_MAX},
                "retries_enabled": retries_enabled,
                "output_checks": _output_check_catalogue()}

    @router.get("/meta/actions")
    async def list_actions(request: Request):
        user = owner_of(request)
        from src.automations.builtin_actions import (
            BUILTIN_ACTION_INFO, action_uses_model, merged_default_steps, merged_options,
        )
        from src.automations.category import default_category
        admin = owner_has_admin_automation_privileges(user)

        def options(name):
            opts = [o for o in merged_options(name) if admin or not o["admin"]]
            return {"options": opts, "default_options": merged_default_steps(name, user)} if opts else {}
        return {"actions": [
            {"name": name, "description": desc, "uses_model": action_uses_model(name),
             "category": default_category("action", name), **options(name)}
            for name, desc in BUILTIN_ACTION_INFO.items()
            if name not in _ADMIN_ONLY_ACTIONS or admin
        ]}

    @router.get("/meta/events")
    async def list_events(request: Request):
        owner_of(request)
        from src.automations.triggers import event_catalogue
        return {"events": event_catalogue()}

    @router.get("/meta/personas")
    async def list_personas(request: Request):
        """built-in personas with prompts (src/agent/personas/registry.BUILTIN_PERSONAS)."""
        owner_of(request)
        from src.agent.personas.registry import BUILTIN_PERSONAS
        return {"personas": [{"id": p["id"], "label": p["name"]} for p in BUILTIN_PERSONAS if p.get("prompt")]}


    def _owned_automation_for_user(request: Request, automation_id: str):
        """(owner) for owner-only human action; 403 for agent tools."""
        require_human(request)
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            _require_admin_for_automation_action(user, automation.automation_type, automation.action)
            return user

    @router.post("/test-run")
    async def test_run_draft(request: Request, req: AutomationCreate):
        """Run draft once as separate "Test run: ..." automation; reply has test_run: true."""
        require_human(request)
        also_deliver = str(request.query_params.get("also_deliver") or "").strip().lower() in ("1", "true", "yes")
        if not also_deliver:
            req.output_target = "none"
            req.notifications_enabled = False
            req.save_to = None
        req.needs_you = False
        base = (req.name or (req.prompt or req.action or "automation").strip().split("\n")[0][:60]).strip()
        req.name = f"Test run: {base}"[:200]
        req.trigger_type = "webhook"
        req.schedule_text = req.schedule = req.cron_expression = req.scheduled_date = None
        req.trigger_event = req.event_filter = None
        req.trigger_window = req.trigger_offset = req.trigger_expect = None
        req.trigger_folder = None
        req.run_mode = req.trigger_batch = None
        req.trigger_count = None
        req.then_automation_id = None
        created = await create_automation(request, req)
        automation_id = created["id"]
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            automation.webhook_token = None
            db.commit()
        created["webhook_token"] = None
        mark_quiet = getattr(automation_scheduler, "mark_quiet_test", None)
        if not also_deliver and callable(mark_quiet):
            mark_quiet(automation_id)
        started = await automation_scheduler.run_automation_now(automation_id, source="manual")
        return {"ok": True, "test_run": True, "automation_id": automation_id, "started": bool(started), "automation": created,
                "delivered": also_deliver}

    @router.post("/{automation_id}/test-payload")
    async def test_payload(request: Request, automation_id: str):
        """Run now with ``body`` as trigger data. Owner only; busy -> 202 queued."""
        _owned_automation_for_user(request, automation_id)
        payload = await json_object(request)
        if not isinstance(payload, dict) or "body" not in payload:
            raise HTTPException(400, "Send JSON such as {\"body\": {\"alert\": \"disk full\"}}")
        data = payload.get("body")
        try:
            size = len(json.dumps(data, ensure_ascii=False).encode("utf-8"))
        except (TypeError, ValueError):
            raise HTTPException(400, "body must be JSON data or text")
        if size > _WEBHOOK_MAX_BYTES:
            raise HTTPException(413, f"Test payload too large ({_WEBHOOK_MAX_BYTES // 1024} KB max)")
        from src.automations import trigger_payload
        if data not in ("", None):
            with SessionLocal() as db:
                automation = db.query(Automation).filter(Automation.id == automation_id).first()
                trigger_payload.append(automation, "webhook", data)
                db.commit()
        started = await automation_scheduler.run_automation_now(automation_id, source="manual")
        if not started:
            note = getattr(automation_scheduler, "note_pending_trigger", None)
            await asyncio.to_thread(note or _bump_pending_trigger, automation_id)
            return JSONResponse({"ok": True, "queued": True,
                                 "message": "Automation is running; the test data is queued for the next run"},
                                status_code=202)
        return {"ok": True, "message": "Automation started with the test data"}

    @router.post("/{automation_id}/allow-tool")
    async def allow_tool(request: Request, automation_id: str):
        """Always allow for this automation: add ``tool``, reseal. Owner only."""
        user = _owned_automation_for_user(request, automation_id)
        payload = await json_object(request, required=False)
        tool = payload.get("tool") if isinstance(payload, dict) else None
        if not isinstance(tool, str) or not tool.strip() or len(tool) > 200:
            raise HTTPException(400, "Send {\"tool\": \"<tool name>\"}")
        tool = tool.strip()
        from src.automations.info import (
            family_for_tool, families_for_tools, json_list as _jl, validate_tool_names,
        )
        from src.automations.tool_families import automation_families
        try:
            validate_tool_names([tool])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        fam = family_for_tool(tool)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if (automation.automation_type or "llm") != "llm":
                raise HTTPException(400, "Only prompt automations have a tool list")
            families = automation_families(automation)
            if families is None:
                current = _automation_permissions(automation).get("tools") or []
                families = families_for_tools(current)
            if fam and fam not in families:
                families = [*families, fam]
            names = _jl(automation.tool_names) or None
            if names is not None and tool not in names:
                names = [*names, tool]
            automation.tool_families = json.dumps(families)
            automation.tool_names = json.dumps(names) if names else None
            automation.request_authority_json = await asyncio.to_thread(
                _seal_request_automation_authority, request, automation.prompt, automation.automation_type, automation.action, user,
                families, tool_names=names, outside_tools=automation.outside_tools or "review")
            automation.created_via = "user"
            db.commit()
            db.refresh(automation)
            return {"ok": True, "tool": tool, "family": fam, "automation": _dict(db, automation, request)}

    @router.post("/{automation_id}/webhook/{token}")
    async def webhook_trigger(automation_id: str, token: str, request: Request = None):
        """Token IS auth; body capped, queued as untrusted trigger data."""
        from src.automations import trigger_payload
        db = SessionLocal()
        try:
            automation = db.query(Automation).filter(
                Automation.id == automation_id,
                Automation.status == "active",
            ).first()
            if (not automation or not token or not automation.webhook_token
                    or not hmac.compare_digest(automation.webhook_token.encode(), token.encode())
                    or (automation.trigger_type or "schedule") != "webhook"):
                raise HTTPException(404, "Not found")
            if (
                is_admin_only_automation_action(automation.automation_type, automation.action)
                and not owner_has_admin_automation_privileges(automation.owner)
            ):
                automation.status = "paused"
                automation.next_run = None
                db.commit()
                raise HTTPException(403, f"Action '{automation.action}' requires admin privileges")
            hook = {"automation": automation.name or "", "automation_id": automation.id}, automation.owner
        finally:
            db.close()
        from src.automations.event_bus import fire_event
        fire_event("webhook_received", hook[1], data=hook[0])
        raw = await _read_capped_body(request, _WEBHOOK_MAX_BYTES)
        body = trigger_payload.webhook_body(
            raw, request.headers.get("content-type") if request is not None else None)
        from src.automations import run_modes
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            arrival = (await run_modes.on_arrival(db, automation, automation_scheduler, "webhook", body)
                       if automation is not None else None)
        if arrival == "drop":
            return {"ok": True, "dropped": True,
                    "message": "Already running; this call was dropped (run mode Single)"}
        if body not in ("", None):
            with SessionLocal() as db:
                automation = db.query(Automation).filter(Automation.id == automation_id).first()
                if automation is not None:
                    trigger_payload.append(automation, "webhook", body)
                    db.commit()
        from src.automations.triggers import window_opens
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            opens = window_opens(automation) if automation is not None else None
            if opens is not None:
                if automation.next_run is None or automation.next_run > opens:
                    automation.next_run = opens
                db.commit()
        if opens is not None:
            return JSONResponse({"ok": True, "queued": True, "deferred_until": opens.isoformat() + "Z",
                                 "message": "Outside this automation's time window; it runs when the window opens"},
                                status_code=202)
        held = None
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if automation is not None and run_modes.batching(automation):
                automation.trigger_counter = (automation.trigger_counter or 0) + 1
                if automation.trigger_counter < run_modes.threshold(automation):
                    held = run_modes.hold(automation)
                else:
                    automation.trigger_counter = 0
                db.commit()
        if held is not None:
            return JSONResponse({"ok": True, "queued": True, "held_until": held.isoformat() + "Z",
                                 "message": "Held with other calls; they run together"}, status_code=202)
        started = await automation_scheduler.run_automation_now(automation_id, source="webhook")
        if not started and getattr(automation_scheduler, "paused", lambda: False)():
            return JSONResponse({"ok": True, "queued": True, "paused": True,
                                 "message": "Automations are paused; this call runs when they resume"},
                                status_code=202)
        if not started:
            return JSONResponse({"ok": True, "queued": True,
                                 "message": "Automation is running; this call is queued for the next run"},
                                status_code=202)
        return {"ok": True, "message": "Automation triggered via webhook"}

    @router.post("/{automation_id}/webhook-regenerate")
    @off_loop
    async def regenerate_webhook(request: Request, automation_id: str):
        user = owner_of(request)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                raise HTTPException(404, "Automation not found")
            if user and automation.owner != user:
                raise HTTPException(403, "Access denied")
            automation.webhook_token = secrets.token_urlsafe(32)
            db.commit()
            return {"ok": True, "webhook_token": automation.webhook_token}

    # ── natural language → automation draft (AI) ──────────────────────────────
    @router.post("/parse")
    async def parse_automation(request: Request) -> Dict[str, Any]:
        """Free-form description -> automation draft for form pre-fill. Never saves."""
        from src.models.endpoints import resolve_endpoint
        from src.models.llm_core import llm_call_async
        from src.models.text_helpers import strip_think as _strip_think
        import re as _re
        from datetime import timezone as _tz
        from zoneinfo import ZoneInfo as _Zone
        from core.timefmt import user_now

        body = await json_object(request)
        desc = (body.get("description") or "").strip()
        if not desc:
            return {"success": False, "message": "Nothing to parse"}
        user = owner_of(request)

        _zone_name = automation_timezone_for(user)
        now = user_now(zone=_Zone(_zone_name) if _zone_name else _tz.utc)
        ctx = now.strftime("%Y-%m-%d %H:%M (%A)")
        sys = (
            "You convert a user's description of a recurring or one-off automation into "
            "STRICT JSON for an automation scheduler. The current local date/time is "
            f"{ctx}. Output ONLY a JSON object, no prose, no markdown fences.\n\n"
            "Schema (omit fields you can't infer):\n"
            "{\n"
            '  "automation_type": "llm" | "research",  // "research" if it asks to research/investigate/find out; else "llm"\n'
            '  "name": "short 3-6 word title",\n'
            '  "prompt": "the instruction the AI should run on schedule (or the research question)",\n'
            '  "schedule": "daily" | "weekly" | "monthly" | "once" | "cron",\n'
            '  "scheduled_time": "HH:MM",        // 24h LOCAL time\n'
            '  "scheduled_day": 0,               // weekly: 0=Mon..6=Sun; monthly: 1..31\n'
            '  "scheduled_date": "YYYY-MM-DDTHH:MM",  // only for "once"\n'
            '  "cron_expression": "m h dom mon dow",  // only if schedule is "cron"\n'
            '  "output_target": "inbox" | "session" | "app" | "email" | "notification"  // inbox unless the user names a place; session when they want to reply in a chat; email when the user asks to email the result; app (the Outis app) when they want it on their phone\n'
            "}\n\n"
            "Rules: default schedule to 'daily' if a time is given without a frequency. "
            "Default scheduled_time to '09:00' if none is stated. For 'every weekday' "
            "use cron '0 H * * 1-5'. Keep the prompt actionable and self-contained."
        )
        try:
            url, model, headers = resolve_endpoint("utility", owner=user or None)
            if not url:
                url, model, headers = resolve_endpoint("default", owner=user or None)
            if not (url and model):
                return {"success": False, "message": "No model endpoint configured"}
            import inspect as _inspect
            extra = {"reasoning_fallback": False} \
                if "reasoning_fallback" in _inspect.signature(llm_call_async).parameters else {}
            raw = await llm_call_async(
                url=url, model=model,
                messages=[{"role": "system", "content": sys},
                          {"role": "user", "content": desc[:_PARSE_DESC_MAX_CHARS]}],
                temperature=0.2, max_tokens=_PARSE_MAX_TOKENS, headers=headers,
                timeout=_PARSE_TIMEOUT_S, max_retries=1, **extra,
            )
            text = _strip_think(raw or "", prose=False, prompt_echo=False).strip()
            if not text or "{" not in text:
                return {
                    "success": False,
                    "message": "Model returned no automation draft (empty or reasoning-only reply). Try again once it has finished loading, or pick a non-reasoning utility model.",
                }
            from src.models.reply_json import reply_json
            draft = reply_json(text)
            if draft is None:
                raise ValueError("not an object")
            out: Dict[str, Any] = {}
            if draft.get("automation_type") in ("llm", "research"):
                out["automation_type"] = draft["automation_type"]
            else:
                out["automation_type"] = "llm"
            for k in ("name", "prompt", "cron_expression", "scheduled_date"):
                if isinstance(draft.get(k), str) and draft[k].strip():
                    out[k] = draft[k].strip()
            if draft.get("schedule") in ("daily", "weekly", "monthly", "once", "cron"):
                out["schedule"] = draft["schedule"]
            else:
                out["schedule"] = "daily"
            st = draft.get("scheduled_time")
            if isinstance(st, str) and _re.match(r"^\d{1,2}:\d{2}$", st.strip()):
                out["scheduled_time"] = st.strip()
            if isinstance(draft.get("scheduled_day"), int):
                out["scheduled_day"] = draft["scheduled_day"]
            if draft.get("output_target") in ("inbox", "session", "app", "email", "notification"):
                out["output_target"] = draft["output_target"]
            out["trigger_type"] = "schedule"
            if not out.get("prompt"):
                return {"success": False, "message": "Could not extract an automation instruction"}
            return {"success": True, "draft": out}
        except HTTPException as e:
            logger.error(f"parse_automation failed: {e.detail}")
            return {"success": False, "message": str(e.detail)}
        except Exception as e:
            # other errors may leak internals; log, generic client message
            logger.error(f"parse_automation failed: {e}")
            return {"success": False, "message": f"Could not draft an automation ({type(e).__name__})"}

    return router
