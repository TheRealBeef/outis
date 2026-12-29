"""``schedule_wakeup``, agent continues same chat on trigger.

Main chat only. Budgets/caps in ``src/agent/wakeups.add``.
"""
from __future__ import annotations

from typing import Any

from src.tools.utils import invalid_args, tool_args, tool_err, tool_ok

ACTIONS = ("add", "cancel", "list")
_ALIASES = {"schedule": "add", "set": "add", "create": "add", "new": "add", "remove": "cancel",
            "delete": "cancel", "clear": "cancel", "stop": "cancel", "show": "list", "status": "list"}


def _error(message: str) -> dict:
    return tool_err(message, trust="own")


def _ok(text: str, next_step: str) -> dict:
    return tool_ok(f"{text}\nNext: {next_step}", trust="neutral")


def _truthy(value: Any) -> bool:
    return value is True or str(value or "").strip().lower() in {"true", "1", "yes", "on"}


async def do_schedule_wakeup(content: Any, *, owner=None, session_id=None) -> dict:
    from src.agent import wakeups
    from src.agent.subagents import current_helper
    try:
        args = tool_args(content, text_key="when")
    except ValueError as exc:
        return _error(str(exc))
    action = str(args.get("action") or "add").strip().lower()
    action = _ALIASES.get(action, action)
    if action not in ACTIONS:
        return invalid_args(f"Unknown action {action!r}; use one of {', '.join(ACTIONS)}.")
    if current_helper() is not None:
        return _error("Helpers can't schedule wakeups; finish your task and report.")
    if not session_id:
        return _error("schedule_wakeup works only in a chat.")
    try:
        from src.tools.impl.delegate import DELEGATE_RUN
        run = DELEGATE_RUN.get() or {}
    except Exception:
        run = {}
    if run.get("review_source") not in (None, "chat"):
        return _error("Wakeups belong to chats; an automation run continues with continue_later.")
    if run.get("plan_mode"):
        from src.trust.security import is_ask, plan_mode_refusal
        return _error(plan_mode_refusal("schedule_wakeup", inherited=False, ask=is_ask(run.get("disabled"))))

    if action == "list":
        items = wakeups.list_for_chat(session_id, pending_only=True)
        lines = [f"{w['id']}: {w['when_text']}{' (loop ' + w['loop_text'] + ')' if w.get('loop_text') else ''}: "
                 f"{w['note']}" for w in items] or ["No wakeups wait in this chat."]
        return _ok("\n".join(lines), "carry on; more turns needed: when=turn_end repeat=N.")

    if action == "cancel":
        ids = wakeups.cancel(session_id, owner, args.get("id"), by="agent",
                             reason="cancelled by the agent")
        if not ids:
            return _ok("No pending wakeup matched." if args.get("id") else "No wakeups were waiting.",
                       "carry on.")
        return _ok(f"Cancelled {len(ids)} wakeup(s) and what was left of their loop: {', '.join(ids)}.",
                   "finish this turn with a short report.")

    from src.settings.read import setting_int
    from src.agent import goals
    when = args.get("when")
    repeat = args.get("repeat")
    try:
        kind = wakeups.parse_when(when)[0]
    except wakeups.WhenError:
        kind = ""
    if kind == "turn_end" and goals.active(session_id) is not None:
        return _error("Not needed: this chat has a goal, and the server continues it by itself after every turn. To "
                      "wait until every helper is done: when=helpers. Next: end the turn.")
    if kind == "turn_end" and repeat in (None, ""):
        return invalid_args("when=turn_end needs repeat=N: estimate the turns you still need. "
                            "Next: call again with repeat.")
    res = wakeups.add(session_id, owner, when=when, note=str(args.get("note") or args.get("prompt") or ""),
                      origin="agent", repeat=repeat)
    if res.get("error"):
        return _error(res["error"])
    w = res["wakeup"]
    pending = len(wakeups.list_for_chat(session_id, pending_only=True))
    cap = setting_int("wakeup_max_pending")
    extra = "".join(" " + n for n in res.get("notes") or [])
    if w["kind"] == "turn_end":
        n = int(w.get("loop_n") or 1)
        head = (f"Armed {n} continuation turn{'s' if n != 1 else ''} after this one (id {w['id']}).{extra}")
        return _ok(head, "end this turn with a one-line status; you continue right after. Re-arm on the last "
                         "turn if work remains; done early: action=cancel.")
    head = "Already scheduled" if res.get("existing") else "Will continue"
    return _ok(f"{head} {w['when_text']} (id {w['id']}; {pending} of {cap} pending).{extra}",
               "carry on or end this turn; you continue when it fires.")
