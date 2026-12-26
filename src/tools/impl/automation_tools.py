"""Automation tools split by verb for local models.

find_automations (reads), save_automation (preview / create / edit: one when key, one what-runs key,
starter + fill), automation_settings (an existing automation's advanced settings), control_automation (run,
test, pause, resume, delete, rollback, review_updates), overnight_queue (list / add / cancel) and the
run-only continue_later. Each maps its own arguments to the stored automation fields
(``src/automations/tool_args.py``) and runs the one handler set in ``src/tools/impl/system.py``.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional, Tuple

from src.tools.impl._common import tool_args
from src.tools.utils import invalid_args

_SAVE_ACTIONS = ("preview", "create", "edit")
_FIND_ACTIONS = ("list", "get", "versions", "audit", "starters")
_CONTROL_ACTIONS = ("run_now", "test", "pause", "resume", "delete", "rollback", "review_updates")
_QUEUE_ACTIONS = {"list": "queue", "add": "queue_add", "cancel": "queue_cancel"}


# ── argument shaping (src/automations/tool_args.py) ───────────────────────

def _lookup(args: dict, owner: Optional[str]):
    """(automation, error) an edit names, as the handler resolves it (id, draft id, name; owner-checked)."""
    from core.database import SessionLocal
    from src.tools.impl.system import _automation_lookup
    with SessionLocal() as db:
        row, error = _automation_lookup(db, dict(args), owner, "edit")
        if row is not None:
            db.expunge(row)
    return row, error


def _needs_current(args: dict) -> bool:
    from src.constants import AUTOMATION_WHEN_KEYS
    return any(k in args for k in (*AUTOMATION_WHEN_KEYS, "research", "builtin", "prompt"))


def flatten(args: dict, owner: Optional[str] = None, current=None) -> dict:
    """save_automation arguments -> stored fields; ValueError when refused. An edit whose automation isn't
    found keeps no when / what-runs keys: the handler then reports the lookup error."""
    from src.automations import tool_args as shaping
    from src.constants import AUTOMATION_WHEN_KEYS
    if str(args.get("action") or "").strip().lower() == "edit" and _needs_current(args) and current is None:
        current, error = _lookup(args, owner)
        if error:
            args = {k: v for k, v in args.items() if k not in (*AUTOMATION_WHEN_KEYS, "research", "builtin")
                    and (k != "prompt" or v is not None)}
    return shaping.flatten_save_args(args, current)


def nested_settings(row, tz_name: Optional[str] = None) -> dict:
    from src.automations import tool_args as shaping
    return shaping.nested_settings(row, tz_name)


def settings_of(row) -> dict:
    from src.automations import tool_args as shaping
    return shaping.settings_of(row)


def nested_terms(text: str) -> str:
    from src.automations import tool_args as shaping
    return shaping.nested_terms(text)


def error_example(action: str, args: dict) -> Optional[Tuple[str, str]]:
    from src.automations import tool_args as shaping
    try:
        return shaping.error_example(action, args)
    except Exception:
        return None


def _renamed(result: Any) -> Any:
    if isinstance(result, dict):
        for key in ("error", "response"):
            if isinstance(result.get(key), str):
                result[key] = nested_terms(result[key])
    return result


# ── tools ─────────────────────────────────────────────────────────────────

def _args(content: str) -> Tuple[Optional[dict], Optional[dict]]:
    try:
        args = tool_args(content)
    except ValueError as exc:
        return None, invalid_args(str(exc))
    if not isinstance(args, dict):
        return None, invalid_args("Arguments must be a JSON object")
    return dict(args), None


def _action(args: dict, allowed, default: Optional[str], tool: str) -> Tuple[Optional[str], Optional[dict]]:
    action = str(args.get("action") or default or "").strip().lower()
    if action not in allowed:
        return None, invalid_args(f"{tool} action must be one of {', '.join(allowed)}"
                                  + (f"; got {action!r}" if action else ""))
    return action, None


async def _run(args: dict, owner, session_id) -> Dict:
    from src.tools.impl.system import run_automation_action
    return await run_automation_action(json.dumps(args, ensure_ascii=False), owner=owner, session_id=session_id)


def starter_lines() -> str:
    from src.automations import tool_args as shaping
    return shaping.starter_lines()


async def do_find_automations(content: str, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    args, error = _args(content)
    if error:
        return error
    action, error = _action(args, _FIND_ACTIONS, "list", "find_automations")
    if error:
        return error
    if action == "starters":
        return {"response": starter_lines(), "exit_code": 0, "own_data_result": True}
    return await _run({**args, "action": action}, owner, session_id)


def _tool_available(tool: str) -> bool:
    """``tool`` callable this turn (offered or grantable); False outside a turn."""
    try:
        from src.tools.turn_contract import active_turn_contract
        contract = active_turn_contract()
    except Exception:
        return False
    return contract is not None and tool in contract.executable


ONE_OFF_PING = ("a one-off ping is a task reminder: change_task action=add, title, list (an existing list; inbox "
                "only if the user asked), due=<the time>, reminders [\"at time\"]. Continuing this chat later is "
                "schedule_wakeup; save_automation is for work done unattended.")


async def do_save_automation(content: str, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    from src.automations import tool_args as shaping
    args, error = _args(content)
    if error:
        return error
    action, error = _action(args, _SAVE_ACTIONS, None, "save_automation")
    if error:
        return error
    args["action"] = action
    if not shaping.stored_fields_call():
        retired = shaping.retired_error(args)
        if retired:
            return invalid_args(retired)
    current = None
    if action == "edit":
        current, error = _lookup(args, owner)
        if error:
            return error
    try:
        flat = flatten(args, owner, current)
    except ValueError as exc:
        return invalid_args(str(exc))
    if shaping.one_off_notify(flat, current) and _tool_available("change_task"):
        return {"error": ("Not changed: " if current is not None else "Not created: ") + ONE_OFF_PING,
                "exit_code": 1}
    return _renamed(await _run(flat, owner, session_id))


def settings_call(args: dict, owner: Optional[str]) -> Tuple[Optional[dict], Any, Optional[dict]]:
    """(stored-field edit args or None for a read, automation, refusal) of an automation_settings call."""
    from src.automations import tool_args as shaping
    if str(args.get("action") or "edit").strip().lower() in ("edit", "get"):
        args.pop("action", None)
    if not shaping.stored_fields_call():
        refused = shaping.settings_retired_error(args)
        if refused:
            return None, None, invalid_args(refused)
    if not str(args.get("automation_id") or "").strip():
        return None, None, invalid_args('automation_settings needs automation_id (find_automations lists them). '
                                        'Example: automation_settings {"automation_id": "<id>", "quality": '
                                        '{"self_check": true}}')
    current, error = _lookup({**args, "action": "edit"}, owner)
    if error:
        return None, None, error
    if set(args) <= {"automation_id"}:
        return None, current, None
    if shaping.stored_fields_call():
        return {**args, "action": "edit"}, current, None
    try:
        return shaping.flatten_settings_args(args, current), current, None
    except ValueError as exc:
        return None, None, invalid_args(str(exc))


async def do_automation_settings(content: str, owner: Optional[str] = None,
                                 session_id: Optional[str] = None) -> Dict:
    """Advanced settings of an existing automation; only automation_id = read them."""
    args, error = _args(content)
    if error:
        return error
    flat, current, error = settings_call(args, owner)
    if error:
        return error
    if flat is None:
        shown = json.dumps(settings_of(current), ensure_ascii=False, default=str)
        return {"response": f"Settings of [{current.name}](#automation-{current.id}) (automation_settings shape; "
                            f"send the keys to change): {shown}",
                "exit_code": 0, "own_data_result": True}
    return _renamed(await _run(flat, owner, session_id))


async def do_control_automation(content: str, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    args, error = _args(content)
    if error:
        return error
    action, error = _action(args, _CONTROL_ACTIONS, None, "control_automation")
    if error:
        return error
    return await _run({**args, "action": action}, owner, session_id)


async def do_overnight_queue(content: str, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    args, error = _args(content)
    if error:
        return error
    action, error = _action(args, tuple(_QUEUE_ACTIONS), "list", "overnight_queue")
    if error:
        return error
    return await _run({**args, "action": _QUEUE_ACTIONS[action]}, owner, session_id)


async def do_continue_later(content: str, owner: Optional[str] = None, session_id: Optional[str] = None) -> Dict:
    args, error = _args(content)
    if error:
        return error
    return await _run({**args, "action": "continue_later"}, owner, session_id)


TOOL_HANDLERS = {
    "find_automations": do_find_automations,
    "save_automation": do_save_automation,
    "automation_settings": do_automation_settings,
    "control_automation": do_control_automation,
    "overnight_queue": do_overnight_queue,
    "continue_later": do_continue_later,
}
