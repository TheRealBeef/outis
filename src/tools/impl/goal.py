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
