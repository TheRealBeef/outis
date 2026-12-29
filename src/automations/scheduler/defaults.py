"""Built-in automations: defaults per owner, retired actions, TickTick schedule, seeding."""

import contextvars
import json
import logging
import os
import uuid
from datetime import datetime
from src.constants import (
    AUTOMATION_SUGGEST_CRON,
    DATA_BACKUP_TIME,
    SYSTEM_REVIEW_CRON,
    EMAIL_ASSISTANT_CRON,
    HOUSEKEEPING_TIME,
    OVERNIGHT_ENQUEUE_TIME,
    SYSTEM_STATUS_TIME,
)
from src.automations import scheduler as _sched
from .timing import compute_next_run

logger = logging.getLogger(__name__)


BUILTIN_CONFIG_FIELDS = ("trigger_type", "trigger_event", "trigger_count", "schedule", "scheduled_time",
                         "scheduled_day", "cron_expression", "output_target", "notifications_enabled",
                         "overnight")


def builtin_config_snapshot(automation) -> tuple:
    return tuple(getattr(automation, f, None) for f in BUILTIN_CONFIG_FIELDS)


def mark_builtin_customized(automation, before: tuple) -> None:
    """Flag built-in automation as user-customized."""
    if (getattr(automation, "automation_type", None) == "action"
            and (getattr(automation, "action", None) or "") in HOUSEKEEPING_DEFAULTS
            and builtin_config_snapshot(automation) != before):
        automation.builtin_customized = True


def _action_authority_failure(automation, stored, operation, disabled) -> str:
    """Why scheduled action not permitted, and how to fix."""
    from src.tools.turn_contract import canonical_tool
    base = "Scheduled action has no matching server request authority."
    if operation is not None and stored.permits(operation):
        off = {canonical_tool(str(n)) for n in disabled or ()}
        if operation.tool in off:
            return (f"Scheduled action is blocked: the tool '{operation.tool}' is disabled in "
                    "Settings > Agent Tools (Tools card). Turn it back on there to let this automation run.")
        return base + " Tool use is blocked by the current tool policy."
    if ((getattr(automation, "action", None) or "") in HOUSEKEEPING_DEFAULTS
            and not str(getattr(automation, "prompt", None) or "").strip()):
        return (base + " Its stored permissions are missing or out of date: use Revert on the "
                "automation in Automations to restore the built-in's permissions.")
    return base + " Its stored permissions are missing or out of date; re-save the automation in Automations to reseal it."


HOUSEKEEPING_DEFAULTS = {
    "consolidate_memory":   {"name": "Memory: Dedupe",           "trigger_type": "event", "trigger_event": "memory_added", "trigger_count": 5, "schedule": None, "scheduled_time": None, "cron_expression": None, "legacy_names": ["Tidy Memory", "Memory Tidy"]},
    "housekeeping":          {"name": "Housekeeping",             "schedule": "daily", "scheduled_time": HOUSEKEEPING_TIME, "cron_expression": None},
    "email_assistant":       {"name": "Email: Inbox assistant",   "schedule": "cron",  "scheduled_time": None,    "cron_expression": EMAIL_ASSISTANT_CRON, "ship_paused": True},
    "audit_skills":          {"name": "Skills Tidy",              "trigger_type": "schedule", "schedule": "daily", "scheduled_time": OVERNIGHT_ENQUEUE_TIME, "cron_expression": None, "overnight": {"rank": 10, "yields": False}, "legacy_names": ["Audit Skills", "Skills Audit"]},
    "notebook_file_chats":   {"name": "Wiki: File chats",         "legacy_names": ["Notebook: File chats"], "schedule": "cron",  "scheduled_time": None,    "cron_expression": "0 0 * * *", "ship_paused": True, "seed_if": "vault", "overnight": {"rank": 40, "yields": False}},
    "notebook_file_email":   {"name": "Wiki: File email",         "legacy_names": ["Notebook: File email"], "schedule": None,    "scheduled_time": None,    "cron_expression": None, "ship_paused": True, "seed_if": "vault"},
    "notebook_file_research": {"name": "Wiki: File research",     "schedule": None,    "scheduled_time": None,    "cron_expression": None, "ship_paused": True, "seed_if": "vault"},
    "ticktick_sync":         {"name": "TickTick Sync",            "schedule": "cron",  "scheduled_time": None,    "cron_expression": "*/2 * * * *", "seed_if": "ticktick"},
    "vault_enrich":          {"name": "Wiki: Enrich metadata",    "legacy_names": ["Notebook: Enrich metadata"], "schedule": "cron", "scheduled_time": None,    "cron_expression": "*/5 * * * *", "seed_if": "vault"},
    "organise_cards":        {"name": "Organise: Cards",          "schedule": "cron",  "scheduled_time": None,    "cron_expression": "0 0 * * *", "overnight": {"rank": 20, "yields": True}},
    "organise_harvest":      {"name": "Organise: Harvest",        "schedule": "cron",  "scheduled_time": None,    "cron_expression": "0 0 * * *", "overnight": {"rank": 30, "yields": True, "after": ["organise_cards"]}},
    "organise_tidy":         {"name": "Organise: Tidy",           "schedule": "cron",  "scheduled_time": None,    "cron_expression": "0 0 * * 0", "overnight": {"rank": 50, "yields": True, "after": ["organise_harvest"]}},
    "lookout_system_review": {"name": "Lookout: System Review",   "schedule": "cron",  "scheduled_time": None,    "cron_expression": SYSTEM_REVIEW_CRON, "overnight": {"rank": 60, "yields": False, "after": ["organise_tidy"]}},
    "suggest_automations":   {"name": "Automations: Suggestions", "schedule": "cron",  "scheduled_time": None,    "cron_expression": AUTOMATION_SUGGEST_CRON, "overnight": {"rank": 70, "yields": False, "after": ["lookout_system_review"]}},
    "photo_read":            {"name": "Gallery: Read photos",     "schedule": "cron",  "scheduled_time": None,    "cron_expression": "0 0 * * *", "overnight": {"rank": 80, "yields": True}},
    "second_pass":           {"name": "Answer checks: Second pass", "schedule": "cron", "scheduled_time": None,  "cron_expression": "0 0 * * *", "overnight": {"rank": 90, "yields": True}},
    "memory_tidy":           {"name": "Memory Tidy",              "schedule": None,    "scheduled_time": None,    "cron_expression": None, "ship_paused": True},
    "wiki_tidy":             {"name": "Wiki Tidy",                "schedule": None,    "scheduled_time": None,    "cron_expression": None, "ship_paused": True, "seed_if": "vault"},
    "documents_tidy":        {"name": "Documents Tidy",           "schedule": None,    "scheduled_time": None,    "cron_expression": None, "ship_paused": True},
    "entities_tidy":         {"name": "Entities Tidy",            "schedule": None,    "scheduled_time": None,    "cron_expression": None, "ship_paused": True, "seed_if": "vault"},
    "chats_tidy":            {"name": "Chats Tidy",               "schedule": None,    "scheduled_time": None,    "cron_expression": None, "ship_paused": True},
    "bulk_tidy":             {"name": "Bulk changes",             "schedule": None,    "scheduled_time": None,    "cron_expression": None, "ship_paused": True},
    "memory_extract":        {"name": "Memory: Extraction",       "schedule": None,    "scheduled_time": None,    "cron_expression": None, "ship_paused": True},
    "data_backup":           {"name": "Data Backup",              "schedule": "daily", "scheduled_time": DATA_BACKUP_TIME, "cron_expression": None, "seed_if": "admin"},
    "system_status":         {"name": "System Status",            "schedule": "daily", "scheduled_time": SYSTEM_STATUS_TIME, "cron_expression": None, "seed_if": "admin"},
}

# Started by a button or command, never on a schedule: the row only holds their runs (Undo), Automations leaves it out
ON_DEMAND_ACTIONS = frozenset({"memory_tidy", "wiki_tidy", "documents_tidy", "entities_tidy", "chats_tidy",
                               "bulk_tidy", "memory_extract", "notebook_file_chats", "notebook_file_email",
                               "notebook_file_research"})
# Daily and weekly both make sense (switch on the row)
CADENCE_ACTIONS = frozenset({"organise_tidy", "lookout_system_review", "suggest_automations", "audit_skills",
                             "second_pass"})

QUIET_NOOP_ACTIONS = frozenset({"ticktick_sync", "vault_enrich",
                                "housekeeping"})


def _has_mail(owner) -> bool:
    from core.database import EmailAccount, SessionLocal
    with SessionLocal() as db:
        q = db.query(EmailAccount.id).filter(EmailAccount.enabled.is_(True))
        if owner:
            q = q.filter(EmailAccount.owner == owner)
        return q.first() is not None


def unlisted(automation) -> bool:
    """Built-in left out of lists while paused: button-only ones, the Inbox assistant without a mail account."""
    if (getattr(automation, "automation_type", None) or "llm") != "action" or automation.status != "paused":
        return False
    if automation.action in ON_DEMAND_ACTIONS:
        return True
    return automation.action == "email_assistant" and not _has_mail(automation.owner)


def listed(automations) -> list:
    return [a for a in automations if not unlisted(a)]


def cadence_of(automation) -> str | None:
    """'daily' | 'weekly' | 'custom' of a built-in with the switch, else None."""
    if (getattr(automation, "automation_type", None) or "llm") != "action" or automation.action not in CADENCE_ACTIONS:
        return None
    if (automation.trigger_type or "schedule") != "schedule":
        return "custom"
    if automation.schedule in ("daily", "weekly"):
        return automation.schedule
    parts = str(automation.cron_expression or "").split()
    if automation.schedule != "cron" or len(parts) != 5 or not (parts[0].isdigit() and parts[1].isdigit()) \
            or parts[2:4] != ["*", "*"]:
        return "custom"
    return "daily" if parts[4] == "*" else "weekly" if parts[4].isdigit() else "custom"


def set_cadence(db, automation, cadence: str) -> None:
    """Switch a built-in to daily / weekly at the time it has (else its default time). No commit."""
    if cadence not in ("daily", "weekly") or cadence_of(automation) is None:
        raise ValueError("cadence is daily or weekly, for a built-in that has the switch")
    if cadence_of(automation) == cadence:
        return
    defs = HOUSEKEEPING_DEFAULTS[automation.action]

    def clock(cron, at):
        parts = str(cron or "").split()
        if len(parts) == 5 and parts[0].isdigit() and parts[1].isdigit():
            return int(parts[1]), int(parts[0]), parts[4]
        hour, _, minute = str(at or "0:0").partition(":")
        return int(hour), int(minute or 0), "*"
    usual = clock(defs["cron_expression"], defs["scheduled_time"])
    now = clock(automation.cron_expression, automation.scheduled_time) if cadence_of(automation) != "custom" else usual
    day = "*" if cadence == "daily" else usual[2] if usual[2] != "*" else "0"
    automation.trigger_type, automation.trigger_event, automation.trigger_count = "schedule", None, None
    automation.schedule, automation.scheduled_time = "cron", None
    automation.scheduled_day = automation.scheduled_date = None
    automation.cron_expression = f"{now[1]} {now[0]} * * {day}"
    automation.builtin_customized = True
    if usual[:2] == now[:2] and usual[2] == day:
        automation.schedule, automation.scheduled_time = defs["schedule"], defs["scheduled_time"]
        automation.cron_expression = defs["cron_expression"]
    automation.next_run = (compute_next_run(automation.schedule, automation.scheduled_time, None, None,
                                            after=_sched._utcnow(), cron_expression=automation.cron_expression,
                                            tz_name=_sched._resolve_automation_timezone(db, automation))
                           if automation.status == "active" else None)


def ticktick_cron(minutes: int) -> str | None:
    """TickTick Sync schedule for interval minutes (0 = on demand)."""
    minutes = int(minutes or 0)
    if minutes <= 0:
        return None
    if minutes < 60:
        return f"*/{minutes} * * * *"
    hours = max(1, min(24, round(minutes / 60)))
    return "0 0 * * *" if hours >= 24 else f"0 */{hours} * * *"


def _builtin_applies(cond, owner) -> bool:
    """built-in ``seed_if`` applies to owner."""
    if not cond:
        return True
    try:
        if cond == "vault":
            from src.vault import store as vault_store
            return bool(vault_store.enabled())
        if cond == "admin":
            return bool(_sched.owner_has_admin_automation_privileges(owner))
        if cond == "ticktick":
            if os.environ.get("OUTIS_TICKTICK_SYNC", "1").strip().lower() in ("0", "false", "no", "off"):
                return False
            from src.integrations.ticktick import sync as ticktick_sync
            return ticktick_sync.has_token(owner or "")
    except Exception:
        logger.debug("built-in condition %s for %r not checked", cond, owner, exc_info=True)
        return False
    return False


def retired_action_info(automation) -> dict | None:
    """Retired built-in info, else None.

    Such rows paused, never run.
    """
    if (getattr(automation, "automation_type", None) or "llm") != "action":
        return None
    action = getattr(automation, "action", None) or ""
    if not action:
        return None
    from src.automations.builtin_actions import BUILTIN_ACTIONS
    if action in BUILTIN_ACTIONS:
        return None
    from src.constants import RETIRED_BUILTIN_ACTIONS
    replacement = RETIRED_BUILTIN_ACTIONS.get(action)
    replacement_name = (HOUSEKEEPING_DEFAULTS.get(replacement) or {}).get("name") if replacement else None
    if replacement_name:
        note = f"Retired: replaced by {replacement_name}"
    elif action in RETIRED_BUILTIN_ACTIONS:
        note = "Retired: this built-in was removed"
    else:
        note = f"Retired: unknown action {action}"
    return {"action": action, "replacement": replacement, "replacement_name": replacement_name, "note": note}


def builtin_defaults_for(owner) -> dict:
    """built-ins for ``owner`` with per-owner values filled."""
    out = {}
    for action, defs in HOUSEKEEPING_DEFAULTS.items():
        if not _sched._builtin_applies(defs.get("seed_if"), owner):
            continue
        if action == "ticktick_sync":
            from src.integrations.ticktick import sync as ticktick_sync
            cron = ticktick_cron(ticktick_sync.sync_interval_minutes(owner or ""))
            defs = {**defs, "schedule": "cron" if cron else None, "cron_expression": cron,
                    "ship_paused": cron is None}
        out[action] = defs
    return out


def seal_builtin_authority(owner, action: str, prompt=None) -> str:
    """built-in grant sealed outside any request.

    Else chat turn authority caps it to nothing.
    """
    from src.tools.runtime.authority import seal_automation_authority
    return contextvars.Context().run(seal_automation_authority, prompt, "action", action, owner=owner)


def builtin_start_failure(owner, automation_id: str) -> str:
    """'' if on-demand start can run, else reason."""
    from core.database import Automation, SessionLocal
    from src.tools.runtime.authority import restore_automation_authority, automation_operation
    from src.settings.store import get_setting
    with SessionLocal() as db:
        automation = db.query(Automation).filter(Automation.id == automation_id).first()
        # Fail closed on missing / foreign row
        if automation is None or (automation.owner or None) != (owner or None):
            return "No such automation for this account."
        if automation.automation_type != "action":
            return ""
        operation = automation_operation(automation.automation_type, automation.action, automation.prompt)

        def stored():
            return restore_automation_authority(getattr(automation, "request_authority_json", None), automation.prompt,
                                          automation.automation_type, automation.action, owner=automation.owner, quiet=True)
        auth = stored()
        if (operation is not None and not auth.permits(operation)
                and (automation.action or "") in HOUSEKEEPING_DEFAULTS and not str(automation.prompt or "").strip()):
            automation.request_authority_json = seal_builtin_authority(automation.owner, automation.action, automation.prompt)
            db.commit()
            auth = stored()
        disabled = get_setting("disabled_tools", []) or ()
        if operation is None or not auth.restrict(disabled_tools=disabled).permits(operation):
            return _action_authority_failure(automation, auth, operation, disabled)
        return ""


def _new_builtin_row(owner, action: str, defs: dict, *, status: str | None = None):
    """Fresh built-in row as ensure_defaults seeds it."""
    from core.database import Automation
    trigger_type = defs.get("trigger_type", "schedule")
    next_run = None
    if trigger_type == "schedule":
        next_run = compute_next_run(defs["schedule"], defs["scheduled_time"], None, None,
                                    after=_sched._utcnow(), cron_expression=defs["cron_expression"],
                                    tz_name=_sched.automation_timezone_for(owner))
    return Automation(
        id=str(uuid.uuid4())[:8], owner=owner, name=defs["name"], automation_type="action", action=action,
        request_authority_json=seal_builtin_authority(owner, action),
        trigger_type=trigger_type, trigger_event=defs.get("trigger_event"),
        trigger_count=defs.get("trigger_count"), trigger_counter=0,
        schedule=defs["schedule"], scheduled_time=defs["scheduled_time"],
        cron_expression=defs["cron_expression"], next_run=next_run,
        status=status or ("paused" if defs.get("ship_paused") else "active"),
        output_target=defs.get("output_target", "none"), notifications_enabled=False,
        overnight=True if defs.get("overnight") else None,
    )


def apply_ticktick_schedule(owner) -> str | None:
    """TickTick Sync follows connection and interval. Returns automation id."""
    from core.database import SessionLocal, Automation
    owner = owner or ""
    defs = builtin_defaults_for(owner).get("ticktick_sync")
    with SessionLocal() as db:
        automation = (db.query(Automation)
                .filter(Automation.owner == owner, Automation.automation_type == "action",
                        Automation.action == "ticktick_sync").first())
        if defs is None:
            if automation is not None and automation.status == "active":
                automation.status = "paused"
                automation.next_run = None
                db.commit()
            return automation.id if automation is not None else None
        if automation is None:
            automation = _new_builtin_row(owner, "ticktick_sync", defs)
            db.add(automation)
        else:
            automation.trigger_type = "schedule"
            automation.schedule = defs["schedule"]
            automation.scheduled_time = None
            automation.scheduled_day = None
            automation.scheduled_date = None
            automation.cron_expression = defs["cron_expression"]
            automation.status = "paused" if defs.get("ship_paused") else "active"
            automation.next_run = (compute_next_run(automation.schedule, None, None, None, after=_sched._utcnow(),
                                              cron_expression=automation.cron_expression,
                                              tz_name=_sched._resolve_automation_timezone(db, automation))
                             if automation.status == "active" else None)
        db.commit()
        return automation.id


class _DefaultsMixin:
    """Seeds and merges built-in automations per owner."""

    async def ensure_defaults(self, owner: str):
        """Create default housekeeping automations for owner (idempotent per action)."""
        from core.database import SessionLocal, Automation
        try:
            from src.settings.routes.prefs import _load_for_user
            _prefs = _load_for_user(owner) or {}
        except Exception:
            _prefs = {}
        automations_enabled = bool(_prefs.get("automations_enabled"))
        automations_opened = bool(_prefs.get("automations_opened"))

        with SessionLocal() as db:
            try:
                name_to_action = {}
                for action, defs in HOUSEKEEPING_DEFAULTS.items():
                    name_to_action[defs["name"]] = action
                    for legacy in defs.get("legacy_names") or []:
                        name_to_action[legacy] = action
                possible_names = list(name_to_action.keys())
                legacy_named = db.query(Automation).filter(
                    Automation.owner == owner,
                    Automation.name.in_(possible_names),
                ).all()
                for automation in legacy_named:
                    action = name_to_action.get(automation.name)
                    if not action:
                        continue
                    if (automation.automation_type or "llm") != "action" and (
                            str(automation.prompt or "").strip() or getattr(automation, "created_via", None)):
                        continue
                    if (automation.automation_type or "llm") == "action" and automation.action and automation.action != action:
                        continue
                    converted = (automation.automation_type or "llm") != "action" or automation.action != action
                    automation.automation_type = "action"
                    automation.action = action
                    if converted and not str(automation.prompt or "").strip():
                        automation.request_authority_json = seal_builtin_authority(automation.owner, action, automation.prompt)
                db.flush()
                merged_now = self._merge_old_builtins(db, owner)
                retired_now = self._pause_retired_actions(db, owner)

                from core.database import AutomationRun
                try:
                    live_ids = {row[0] for row in db.query(Automation.id).all()}
                    if live_ids:
                        db.query(AutomationRun).filter(~AutomationRun.automation_id.in_(list(live_ids))).delete(synchronize_session=False)
                except Exception:
                    pass
                existing_actions = {
                    row[0] for row in db.query(Automation.action).filter(
                        Automation.owner == owner,
                        Automation.automation_type == "action",
                    ).all() if row[0]
                }
                renamed = []
                builtin_automations = db.query(Automation).filter(
                    Automation.owner == owner,
                    Automation.automation_type == "action",
                    Automation.action.in_(list(HOUSEKEEPING_DEFAULTS.keys())),
                ).all()
                by_action = {}
                for automation in builtin_automations:
                    by_action.setdefault(automation.action, []).append(automation)
                removed_dupes = []
                kept_ids = set()
                for action, automations in by_action.items():
                    defs = HOUSEKEEPING_DEFAULTS.get(action)
                    if not defs:
                        continue
                    desired_trigger = defs.get("trigger_type", "schedule")

                    def _score(candidate):
                        matches_default = (
                            (candidate.trigger_type or "schedule") == desired_trigger
                            and (candidate.trigger_event or None) == defs.get("trigger_event")
                            and (candidate.trigger_count or 1) == (defs.get("trigger_count") or 1)
                            and (candidate.schedule or None) == defs.get("schedule")
                            and (candidate.scheduled_time or None) == defs.get("scheduled_time")
                            and (candidate.cron_expression or None) == defs.get("cron_expression")
                        )
                        created = candidate.created_at or datetime.min
                        created_key = (created.toordinal(), created.hour, created.minute, created.second, created.microsecond)
                        return (1 if getattr(candidate, "builtin_customized", False) else 0,
                                1 if matches_default else 0, 1 if candidate.status == "active" else 0, created_key)

                    keep = sorted(automations, key=_score, reverse=True)[0]
                    kept_ids.add(keep.id)
                    for dupe in automations:
                        if dupe.id == keep.id:
                            continue
                        db.delete(dupe)
                        removed_dupes.append(action)

                applicable = builtin_defaults_for(owner)
                for automation in [t for t in builtin_automations if t.id in kept_ids]:
                    defs = applicable.get(automation.action)
                    if not defs:
                        if automation.status == "active" and HOUSEKEEPING_DEFAULTS.get(automation.action, {}).get("seed_if"):
                            automation.status = "paused"
                            automation.next_run = None
                        continue
                    legacy_names = set(defs.get("legacy_names") or [])
                    if (automation.name or "") in legacy_names:
                        automation.name = defs["name"]
                        renamed.append(automation.action)
                    normalized = False
                    desired_trigger = defs.get("trigger_type", "schedule")
                    if getattr(automation, "builtin_customized", False):
                        desired_trigger = None
                    if desired_trigger == "schedule" and (
                        (automation.trigger_type or "schedule") != "schedule"
                        or automation.trigger_event is not None
                        or automation.trigger_count is not None
                        or automation.schedule != defs.get("schedule")
                        or automation.scheduled_time != defs.get("scheduled_time")
                        or automation.scheduled_date is not None
                        or automation.cron_expression != defs.get("cron_expression")
                    ):
                        automation.trigger_type = "schedule"
                        automation.trigger_event = None
                        automation.trigger_count = None
                        automation.trigger_counter = 0
                        automation.schedule = defs.get("schedule")
                        automation.scheduled_time = defs.get("scheduled_time")
                        automation.scheduled_day = None
                        automation.scheduled_date = None
                        automation.cron_expression = defs.get("cron_expression")
                        automation.next_run = compute_next_run(
                            automation.schedule, automation.scheduled_time,
                            automation.scheduled_day, automation.scheduled_date,
                            after=_sched._utcnow(), cron_expression=automation.cron_expression,
                            tz_name=_sched._resolve_automation_timezone(db, automation),
                        )
                        normalized = True
                    if desired_trigger == "event" and (
                        (automation.trigger_type or "schedule") != "event"
                        or automation.trigger_event != defs.get("trigger_event")
                        or (automation.trigger_count or 1) != (defs.get("trigger_count") or 1)
                        or automation.schedule is not None
                        or automation.scheduled_time is not None
                        or automation.scheduled_date is not None
                        or automation.cron_expression is not None
                    ):
                        automation.trigger_type = "event"
                        automation.trigger_event = defs.get("trigger_event")
                        automation.trigger_count = defs.get("trigger_count") or 1
                        automation.trigger_counter = 0
                        automation.schedule = defs.get("schedule")
                        automation.scheduled_time = defs.get("scheduled_time")
                        automation.scheduled_day = None
                        automation.scheduled_date = None
                        automation.cron_expression = defs.get("cron_expression")
                        normalized = True
                    if desired_trigger is not None and bool(getattr(automation, "overnight", None)) != bool(defs.get("overnight")):
                        automation.overnight = True if defs.get("overnight") else None
                        normalized = True
                    if normalized:
                        renamed.append(automation.action)
                    ships_paused = bool(defs.get("ship_paused"))
                    if not automations_enabled and not automations_opened:
                        if ships_paused and automation.status == "active":
                            automation.status = "paused"
                        elif not ships_paused and automation.status == "paused":
                            automation.status = "active"
                            if (automation.trigger_type or "schedule") == "schedule":
                                automation.next_run = compute_next_run(
                                    automation.schedule, automation.scheduled_time,
                                    automation.scheduled_day, automation.scheduled_date,
                                    after=_sched._utcnow(), cron_expression=automation.cron_expression,
                                    tz_name=_sched._resolve_automation_timezone(db, automation),
                                )
                    if not getattr(automation, "builtin_customized", False):
                        automation.notifications_enabled = False
                        if (automation.output_target or "session") in ("session", "inbox"):
                            automation.output_target = defs.get("output_target", "none")
                seeded = []
                for action, defs in applicable.items():
                    if action in existing_actions:
                        continue
                    db.add(_new_builtin_row(owner, action, defs))
                    seeded.append(action)
                if seeded or renamed or removed_dupes:
                    logger.info(
                        "Housekeeping defaults for %s: seeded=%s renamed=%s deduped=%s",
                        owner, seeded, sorted(set(renamed)), sorted(set(removed_dupes)),
                    )
                db.commit()
                if retired_now:
                    await self._notify_retired_actions(owner, retired_now)
                if merged_now:
                    await self._notify_merged_builtins(owner, merged_now)
            except Exception as e:
                logger.warning(f"Failed to create default automations: {e}")

    @staticmethod
    def _merge_old_builtins(db, owner) -> dict:
        """Fold old built-ins into merged one, once.

        Returns {new name: {"old": [names], "note": str}} or {}.
        """
        from core.database import Automation, AutomationRun
        from src.automations.builtin_actions import merged_default_steps
        from src.constants import MERGED_BUILTIN_ACTIONS
        rows = db.query(Automation).filter(
            Automation.owner == owner, Automation.automation_type == "action",
            Automation.action.in_(list(MERGED_BUILTIN_ACTIONS))).all()
        if not rows:
            return {}
        groups: dict = {}
        for row in rows:
            groups.setdefault(MERGED_BUILTIN_ACTIONS[row.action][0], []).append(row)
        applicable = builtin_defaults_for(owner)
        merged: dict = {}
        trash_rows = []
        for new_action, old_rows in groups.items():
            exists = db.query(Automation.id).filter(
                Automation.owner == owner, Automation.automation_type == "action",
                Automation.action == new_action).first()
            defs = applicable.get(new_action) or HOUSEKEEPING_DEFAULTS.get(new_action)
            if exists is not None or not defs:
                continue
            steps, any_active = [], False
            accounts: list = []
            extra_cfg: dict = {}
            for row in old_rows:
                option = MERGED_BUILTIN_ACTIONS[row.action][1]
                if row.status != "active":
                    continue
                any_active = True
                if option not in steps:
                    steps.append(option)
                try:
                    cfg = json.loads(row.prompt) if str(row.prompt or "").strip().startswith("{") else {}
                except ValueError:
                    cfg = {}
                if not isinstance(cfg, dict):
                    cfg = {}
                acc = str(cfg.get("account_id") or "").strip()
                if acc and acc not in accounts:
                    accounts.append(acc)
                for key, value in cfg.items():
                    if key not in ("steps", "account_id") and key not in extra_cfg:
                        extra_cfg[key] = value
            note = ""
            account = accounts[0] if len(accounts) == 1 else None
            if len(accounts) > 1:
                note = (f"the old ones used {len(accounts)} different email accounts, so no account is set "
                        f"(it uses the default one); pick one in Automations")
            have = {MERGED_BUILTIN_ACTIONS[r.action][1] for r in old_rows}
            for option in merged_default_steps(new_action, owner):
                if option not in have and option not in steps and any_active:
                    steps.append(option)
            from src.automations.builtin_actions import MERGED_STEPS
            steps = [k for k in MERGED_STEPS[new_action] if k in steps]
            cfg = {**extra_cfg, "steps": steps, "options_seen": list(MERGED_STEPS[new_action])}
            if account:
                cfg["account_id"] = str(account)
            prompt = json.dumps(cfg, separators=(",", ":"))
            status = "active" if any_active else "paused"
            automation = _new_builtin_row(owner, new_action, defs, status=status)
            automation.prompt = prompt
            automation.request_authority_json = seal_builtin_authority(owner, new_action, prompt)
            if status != "active":
                automation.next_run = None
            db.add(automation)
            db.flush()
            old_ids = [row.id for row in old_rows]
            for row in old_rows:
                db.query(AutomationRun).filter(AutomationRun.automation_id == row.id).update(
                    {AutomationRun.automation_id: automation.id}, synchronize_session=False)
                trash_rows.append(row)
            db.query(Automation).filter(
                Automation.owner == owner, Automation.then_automation_id.in_(old_ids),
                ~Automation.id.in_(old_ids)).update(
                {Automation.then_automation_id: automation.id}, synchronize_session=False)
            merged[defs["name"]] = {"old": sorted(r.name or r.action for r in old_rows), "note": note}
        if trash_rows:
            from src.automations import automation_trash
            for row in trash_rows:
                try:
                    automation_trash._trash_without_commit(db, row)
                except Exception:
                    logger.warning("merged built-in %s not moved to the Trash", row.id, exc_info=True)
                    db.delete(row)
            logger.info("Merged built-ins for %s: %s", owner, merged)
        return merged

    @staticmethod
    async def _notify_merged_builtins(owner, merged: dict) -> None:
        try:
            from src.notify.notifications import notify
            lines = "\n".join(
                f"- {new}: replaces {', '.join(info['old'])}" + (f" ({info['note']})" if info.get("note") else "")
                for new, info in merged.items())
            await notify(
                "failures", "Built-in automations merged",
                f"These built-ins are now one automation with options (what was on is still on, their runs "
                f"moved over):\n{lines}\nThe old ones are in the Trash. Pick the options in Automations.",
                owner=owner, ref="merged-automations", open="#open=automations")
        except Exception:
            logger.warning("merged-automation notice for %s not sent", owner, exc_info=True)

    @staticmethod
    def _pause_retired_actions(db, owner) -> list:
        """Rows of removed built-ins go to the Trash; an active row of an unknown action is paused.
        [(name, note)] of those that were active."""
        from core.database import Automation
        from src.automations import automation_trash
        from src.constants import RETIRED_BUILTIN_ACTIONS
        paused = []
        for automation in db.query(Automation).filter(
                Automation.owner == owner, Automation.automation_type == "action",
                Automation.action.in_(list(RETIRED_BUILTIN_ACTIONS))).all():
            info = retired_action_info(automation)
            if not info:
                continue
            if automation.status == "active":
                paused.append((automation.name or info["action"], info["note"]))
            automation_trash._trash_without_commit(db, automation)
        db.flush()
        rows = db.query(Automation).filter(
            Automation.owner == owner,
            Automation.automation_type == "action",
            Automation.status == "active",
        ).all()
        for automation in rows:
            info = retired_action_info(automation)
            if not info:
                continue
            automation.status = "paused"
            automation.next_run = None
            paused.append((automation.name or info["action"], info["note"]))
        if paused:
            logger.info("Paused retired automations for %s: %s", owner, [n for n, _ in paused])
        return paused

    @staticmethod
    async def _notify_retired_actions(owner, paused: list) -> None:
        try:
            from src.notify.notifications import notify
            lines = "\n".join(f"- {name}: {note}" for name, note in paused)
            await notify(
                "failures",
                "Retired automations removed" if len(paused) > 1 else "Retired automation removed",
                f"These built-ins were removed and will not run again:\n{lines}\n"
                "Built-ins of Outis are in the Trash; one with an unknown action is paused in Automations.",
                owner=owner, ref="retired-automations", open="#open=automations")
        except Exception:
            logger.warning("retired-automation notice for %s not sent", owner, exc_info=True)
