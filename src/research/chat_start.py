"""A Research chat's message is the question: starts the run ``trigger_research`` starts, without a model turn."""
from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, Tuple


def _reply(result: Dict[str, Any]) -> str:
    if result.get("error"):
        return f"The research did not start: {result['error']}"
    name = str(result["anchor"])
    end = "" if name.split("](")[0].endswith(("?", "!", ".")) else "."
    questions = result.get("questions") or []
    if not questions:
        return (f"Research started: {name}{end} The report opens there; "
                "its progress is in the Research window.")
    lines = [f"{i}. {q.get('text') or ''}" for i, q in enumerate(questions, 1)]
    return (f"Research created: {name}{end} It asks first (answer here or in the Research window):\n\n"
            + "\n".join(lines))


async def start_from_chat(question: str, owner: Any, session_id: str,
                          refused: str = "") -> Tuple[Dict[str, Any], str]:
    """-> (tool_output event, the answer). The chat is on Auto again once the run exists,
    or when research is off here (``refused`` = why)."""
    from src.plans import state
    from src.tools.impl.research import do_trigger_research
    args = json.dumps({"topic": question})
    result = {"error": refused} if refused else \
        await do_trigger_research(args, owner=owner, chat_session_id=session_id, by_user=True)
    failed = bool(result.get("error"))
    if refused or not failed:
        await asyncio.to_thread(state.set, session_id, "auto", owner)
    event = {"type": "tool_output", "tool": "trigger_research", "command": question[:200], "round": 1,
             "output": result.get("output") or result.get("error") or "", "exit_code": 1 if failed else 0}
    if not failed:
        event.update({k: result[k] for k in ("ui_event", "research_session_id") if result.get(k)})
    return event, _reply(result)
