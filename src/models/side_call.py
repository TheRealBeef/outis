"""One factory for side model calls on a role (Utility / Main / Default).

``background=True`` tags the call as background work (model sharing consumer, the local
slot gate's background workload, the automation-run wait mode) so it yields to chat;
``False`` = the user is waiting on it.
"""
from __future__ import annotations

from contextlib import nullcontext
from typing import Any, Awaitable, Callable, Dict, List, Optional

ModelCall = Callable[[List[Dict[str, Any]], int], Awaitable[str]]


def missing_model_message(role: str) -> str:
    return f"No {'Utility' if role == 'utility' else 'Main'} or Default model is set."


def thinking_args(thinking: Optional[str]) -> Dict[str, Any]:
    """``thinking`` (None / off | on = the model's own | a reasoning level) -> llm call kwargs."""
    mode = str(thinking or "off").strip().lower()
    if mode == "off":
        return {"thinking_mode": "off"}
    return {"thinking_mode": "on", "reasoning_effort": None if mode == "on" else mode}


def role_call(role: str, owner=None, *, background: bool, timeout: float,
              error: Callable[[str], Exception] = RuntimeError, thinking: Optional[str] = None,
              json_reply: bool = False) -> ModelCall:
    """``call(messages, max_tokens) -> reply text`` (answer only, think blocks dropped) on ``role``'s endpoint,
    thinking off unless ``thinking`` (on | low | medium | high; the reply budget grows by
    SIDE_CALL_THINKING_EXTRA_TOKENS for the reasoning).
    ``json_reply``: every reply is one JSON object; with thinking off it is constrained to one
    (``response_format`` json_object) where the route takes it.
    ``error(message)`` builds the exception for an unset model."""
    think = thinking_args(thinking)
    structured = {"response_format": {"type": "json_object"}} \
        if json_reply and think["thinking_mode"] == "off" else {}

    async def call(messages: List[Dict[str, Any]], max_tokens: int) -> str:
        from src.models import llm_core
        from src.models.endpoints import resolve_endpoint
        url, model, headers = resolve_endpoint(role, owner=owner or None)
        if not url or not model:
            raise error(missing_model_message(role))
        if background:
            from src.models.interactive_gate import automation_model_wait_info, started_automation_run
            from src.models.sharing import model_consumer, wait_mode
            outer = automation_model_wait_info() or {}
            mode = "never" if outer.get("mode") == "never" else wait_mode("background")
            gate, consumer = started_automation_run(model_wait=mode, on_wait=outer.get("on_wait")), \
                model_consumer("background")
        else:
            gate, consumer = nullcontext(), nullcontext()
        with gate, consumer:
            if think["thinking_mode"] != "off":
                from src.constants import SIDE_CALL_THINKING_EXTRA_TOKENS
                max_tokens = int(max_tokens) + SIDE_CALL_THINKING_EXTRA_TOKENS
            out = await llm_core.llm_call_async(url, model, messages, temperature=0.2, max_tokens=max_tokens,
                                                headers=headers, timeout=timeout, **think, **structured,
                                                reasoning_fallback=False,
                                                workload="background" if background else None)
        if isinstance(out, tuple):
            out = out[0]
        from src.models.text_helpers import strip_helper_reply
        return strip_helper_reply(out)
    return call

