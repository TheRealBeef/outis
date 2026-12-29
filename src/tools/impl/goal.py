"""``update_goal``, the chat goal's progress record and met claim (src/agent/goals.py)."""
from __future__ import annotations

import json


class UpdateGoalTool:
    async def execute(self, content, ctx):
        try:
            parsed = json.loads((content or "").strip() or "{}")
        except (ValueError, TypeError):
            parsed = {}
        ctx = ctx or {}
        from src.agent import goals
        import asyncio
        return await asyncio.to_thread(goals.update, ctx.get("session_id"), ctx.get("owner"),
                                       parsed if isinstance(parsed, dict) else {})


class AskMainTool:
    """``ask_main``: a helper's question to the main agent (src/agent/subagents.py)."""

    async def execute(self, content, ctx):
        from src.agent import subagents
        from src.tools.impl.delegate import tool_args
        try:
            args = tool_args(content, text_key="question", fallback=lambda text: {"question": text})
        except ValueError as exc:
            return "ask_main: bad arguments", {"error": str(exc), "exit_code": 1}
        wait = str(args.get("wait", True)).strip().lower() not in ("false", "0", "no")
        return "ask_main", await subagents.ask_main(args.get("question"), wait=wait)
