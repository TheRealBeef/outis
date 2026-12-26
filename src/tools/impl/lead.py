"""``lead_workers``, the project lead's worker chats (src/agent/lead/)."""
from __future__ import annotations

import json


class LeadWorkersTool:
    async def execute(self, content, ctx):
        try:
            parsed = json.loads((content or "").strip() or "{}")
        except (ValueError, TypeError):
            parsed = {}
        ctx = ctx or {}
        from src.agent import lead
        return await lead.tool(parsed if isinstance(parsed, dict) else {}, owner=ctx.get("owner"),
                               session_id=ctx.get("session_id"))
