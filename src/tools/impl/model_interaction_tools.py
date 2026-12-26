"""Agent tools for other models: chat_with_model, Teacher."""
import asyncio
import logging
from typing import Dict, Optional
from src.settings.read import setting
from src.tools.utils import invalid_args

logger = logging.getLogger(__name__)


_TEACHER_SYSTEM_PROMPT = (
    "You are a senior AI mentor. A less capable model is stuck on a problem and asking for help. "
    "Provide clear, actionable guidance:\n"
    "1. Brief analysis of the problem\n"
    "2. Recommended approach (step by step)\n"
    "3. Key things to watch out for\n\n"
    "Be concise and practical. No preamble."
)


async def chat_with_model(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """Ask named model. Line 1 ``model[@endpoint]``, rest message."""
    from src.models.resolve import resolve_model, AI_CHAT_TIMEOUT
    from src.models.llm_core import llm_call_async

    lines = content.strip().split("\n", 1)
    if not lines or not lines[0].strip():
        return invalid_args("First line must be the model name")

    model_spec = lines[0].strip()
    message = lines[1].strip() if len(lines) > 1 else ""
    if not message:
        return invalid_args("No message provided (line 2+ is the message)")

    try:
        url, model, headers = await asyncio.to_thread(resolve_model, model_spec, owner=owner)
    except ValueError as e:
        return {"error": str(e)}

    try:
        response = await llm_call_async(
            url, model,
            [{"role": "user", "content": message}],
            headers=headers,
            timeout=AI_CHAT_TIMEOUT,
        )
        from src.tools.budget import current as _tool_budget
        _cap = _tool_budget().result_chars
        if len(response) > _cap:
            response = response[:_cap] + "\n... (truncated)"
        return {"model": model, "response": response}
    except Exception as e:
        logger.error(f"chat_with_model failed: {e}")
        return {
            "error": f"Failed to get response from {model_spec}: {e}",
            "untrusted_content": True,
        }


_TEACHER_SKILL_HINT = (
    "\n\nIf your guidance is a reusable procedure, end with ONE fenced ```json block "
    "{\"name\": \"short-kebab-slug\", \"description\": \"one line\", \"when_to_use\": \"...\", "
    "\"procedure\": [\"Step 1: ...\"], \"pitfalls\": [], \"category\": \"one word\"} with "
    "no hostnames, personal paths or other user-specific details; otherwise omit it."
)


def teacher_messages(question: str, focus: str = "", *, asker_tools: Optional[list] = None,
                     worker: bool = False) -> list:
    """Teacher request: system prompt (+ the asker's own tools and the errand rule), the problem."""
    from src.lookout.core import asker_tools_text
    system = _TEACHER_SYSTEM_PROMPT + _TEACHER_SKILL_HINT
    out = [{"role": "system", "content": system}]
    if asker_tools is not None or worker:
        out.append({"role": "system", "content": asker_tools_text(asker_tools or [], worker=worker),
                    "metadata": {"asker_tools": sorted({str(t) for t in asker_tools or () if t}),
                                 "asker_worker": bool(worker)}})
    problem = f"Problem:\n{question}" + (f"\n\nContext:\n{focus}" if focus else "")
    return out + [{"role": "user", "content": problem}]


async def escalate_to_teacher(question: str, focus: str = "", owner: Optional[str] = None, *,
                              asker_tools: Optional[list] = None, worker: bool = False) -> Dict:
    """Ask Teacher role model. Returns {"model", "response", "skill"} or {"error"}."""
    from src.models.resolve import AI_CHAT_TIMEOUT, resolve_role_model
    from src.models.llm_core import llm_call_async
    from src.agent.teacher_escalation import _extract_skill_json

    spec = setting("teacher_model")
    if not spec:
        return {"error": "No Teacher model configured (Settings > Roles > Teacher)."}
    try:
        url, model, headers = await asyncio.to_thread(resolve_role_model, "teacher", spec, owner)
    except ValueError as e:
        return {"error": str(e)}
    messages = teacher_messages(question, focus, asker_tools=asker_tools, worker=worker)
    try:
        from src.models.llm_core import side_call_affinity
        with side_call_affinity("teacher"):
            response = await llm_call_async(
                url, model, messages,
                headers=headers,
                timeout=AI_CHAT_TIMEOUT,
            )
    except Exception as e:
        logger.error(f"teacher escalation failed: {e}")
        return {"error": f"Teacher call failed: {e}"}
    response = str(response or "")
    from src.tools.budget import current as _tool_budget
    _cap = _tool_budget().result_chars
    if len(response) > _cap:
        response = response[:_cap] + "\n... (truncated)"
    return {"model": model, "response": response, "skill": _extract_skill_json(response)}


class ChatWithModelTool:
    async def execute(self, content: str, ctx: dict) -> Dict:
        return await chat_with_model(content, ctx.get("session_id"), owner=ctx.get("owner"))
