"""Task tools split by kind of job for local models.

find_tasks (reads), change_task (one task: add / update / complete / ... / from a template), organise_tasks
(bulk_update, lists, templates). Each checks its own actions and parameters, then runs the one engine
``src.tools.impl.todos.run_task_action``.
"""
from __future__ import annotations

import json
from typing import Any, Dict

from src.constants import TASK_PROJECT_READS, TASK_TOOL_ACTIONS
from src.tools.impl._common import tool_args
from src.tools.utils import invalid_args

_EXAMPLES: Dict[str, Dict[str, Any]] = {
    "today": {}, "tomorrow": {}, "overdue": {}, "inbox": {}, "all": {}, "completed": {}, "notes": {},
    "unscheduled": {}, "lists": {}, "calendars": {}, "templates": {},
    "upcoming": {"days": 7}, "list": {"list": "Work"}, "search": {"query": "dentist"},
    "agenda": {"start": "2026-12-21", "end": "2026-12-27"}, "view": {"id": "..."}, "filter": {"name": "Work week"},
    "add": {"title": "Call the dentist", "list": "Personal", "due": "friday 10am"},
    "update": {"id": "...", "due": "monday"}, "complete": {"id": "..."}, "wont_do": {"id": "..."}, "reopen": {"id": "..."},
    "delete": {"id": "..."}, "duplicate": {"id": "..."}, "check_item": {"id": "...", "item": "0"},
    "uncheck_item": {"id": "...", "item": "0"}, "attach": {"id": "...", "ref_kind": "file", "ref": "notes/plan.md"},
    "detach": {"id": "...", "ref": "notes/plan.md"},
    "bulk_update": {"filter": "overdue", "shift_days": 1, "dry_run": True}, "create_list": {"name": "Garden",
                    "sections": ["To do", "Doing", "Done"], "view": "board"},
    "update_list": {"list": "Garden", "new_name": "Allotment"}, "delete_list": {"list": "Garden"},
    "update_folder": {"folder": "Home", "new_name": "House"}, "delete_folder": {"folder": "House"},
    "save_filter": {"name": "Work week", "where": {"lists": ["Work"], "due": "week"}},
    "delete_filter": {"name": "Work week"}, "plan_day": {"steps": [{"id": "...", "time": "09:30"}, {"id": "..."}]},
    "save_template": {"id": "...", "name": "Weekly review"}, "delete_template": {"name": "Weekly review"},
    "use_template": {"template": "Weekly review", "list": "Work"},
}


def example(tool: str, action: str) -> str:
    """``tool {"action": ..., ...}`` for teaching texts."""
    act = "add" if action == "use_template" else action
    return f"{tool} " + json.dumps({"action": act, **_EXAMPLES.get(action, {})})


def _wrong_tool(tool: str, action: str) -> str:
    from src.tools.impl.todos import TASK_TOOL_OF
    owner = TASK_TOOL_OF[action]
    return (f"{action} is not a {tool} action; nothing ran. It is {owner}'s: {example(owner, action)}. "
            f"{tool} does: {', '.join(TASK_TOOL_ACTIONS[tool])}.")


def _shape(tool: str, args: dict) -> "tuple[dict | None, dict | None]":
    """(engine args, None) or (None, refusal). Old structured shapes read where the intent is clear."""
    from src.tools.impl.todos import TASK_TOOL_OF, canonical_action
    default = ("all" if args.get("project") else "today") if tool == "find_tasks" else ""
    action = canonical_action(args.get("action"), default)
    if tool == "change_task" and action == "use_template":
        args = {k: v for k, v in args.items() if k != "name"} | {"template": args.get("name") or args.get("template")}
        action = "add"
    if tool == "change_task" and not action and args.get("template"):
        action = "add"
    if not action:
        return None, invalid_args(f"{tool} needs action ({', '.join(TASK_TOOL_ACTIONS[tool])}); nothing ran. "
                                  f"E.g. {example(tool, TASK_TOOL_ACTIONS[tool][0])}")
    if action not in TASK_TOOL_OF:
        return None, invalid_args(f"unknown action '{action}'; {tool} does: {', '.join(TASK_TOOL_ACTIONS[tool])}")
    if action == "use_template" or TASK_TOOL_OF[action] != tool:
        return None, invalid_args(_wrong_tool(tool, action))
    from src.tools.schemas import unknown_params_error
    if bad := unknown_params_error(tool, args):
        return None, invalid_args(bad)
    if tool == "find_tasks" and args.get("project") and action not in TASK_PROJECT_READS:
        return None, invalid_args(f"project narrows {', '.join(TASK_PROJECT_READS)}; not {action}")
    args = {**args, "action": action}
    if tool == "change_task" and args.get("template") not in (None, ""):
        if action != "add":
            return None, invalid_args(f"template goes with add only; nothing ran. {example(tool, 'use_template')}")
        title = args.pop("title", None)
        args = {**args, "action": "use_template", "name": args.pop("template"),
                **({"new_title": title, "new_name": title} if title else {})}
    args.pop("template", None)
    return args, None


async def _run(tool: str, content: str, owner: str = "", *, confirmed: bool = False, **_kw) -> dict:
    from src.tools.impl.todos import run_task_action
    try:
        args = tool_args(content)
    except ValueError as exc:
        return invalid_args(str(exc))
    if not isinstance(args, dict):
        return invalid_args(f"{tool} takes a JSON object, e.g. {example(tool, TASK_TOOL_ACTIONS[tool][0])}")
    shaped, refused = _shape(tool, args)
    if refused is not None:
        return refused
    return await run_task_action(json.dumps(shaped), owner, agent=True, confirmed=confirmed)


async def find_tasks(content: str, owner: str = "", **kw) -> dict:
    return await _run("find_tasks", content, owner, **kw)


async def change_task(content: str, owner: str = "", **kw) -> dict:
    return await _run("change_task", content, owner, **kw)


async def organise_tasks(content: str, owner: str = "", **kw) -> dict:
    return await _run("organise_tasks", content, owner, **kw)


TOOL_HANDLERS = {"find_tasks": find_tasks, "change_task": change_task, "organise_tasks": organise_tasks}
