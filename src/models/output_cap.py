"""Output cap ("Max output tokens") per model and purpose.

the Models window, per model: Auto (default), a fixed number or No cap (host option ``output_caps``).
Auto on a local host = ``LOCAL_OUTPUT_CAP_BY_PURPOSE`` by time-ledger purpose (agent rounds 48k,
side calls less), fitted to the remaining window. Local servers reserve prompt + cap in their
KV pool for the whole request, so a blanket large cap starves other chats' caches.
A caller's own budget wins over Auto and No cap; a fixed number caps every request to that model.
No cap: agent purposes only (``LOCAL_OUTPUT_CAP_AGENT_PURPOSES``) get the whole remaining window
(cloud: no max_tokens sent); side jobs keep Auto.
"""
from __future__ import annotations

import logging
from typing import Dict, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)


def purpose_cap(purpose: Optional[str]) -> int:
    """Auto cap for a time-ledger purpose ("lookout:watch" -> "lookout")."""
    key = str(purpose or "")
    table = C.LOCAL_OUTPUT_CAP_BY_PURPOSE
    return int(table.get(key) or table.get(key.split(":", 1)[0]) or C.LOCAL_OUTPUT_CAP_OTHER)


def auto_table() -> List[Dict]:
    """Auto caps the Models window shows: [{label, tokens}], "other side jobs" last."""
    rows = [{"label": label, "tokens": purpose_cap(purposes[0])} for label, purposes in C.LOCAL_OUTPUT_CAP_GROUPS]
    rows.append({"label": C.LOCAL_OUTPUT_CAP_OTHER_LABEL, "tokens": int(C.LOCAL_OUTPUT_CAP_OTHER)})
    return rows


def current_purpose(*, stream: bool = True) -> str:
    """Purpose of the model call in progress (time-ledger span, else the caller's module)."""
    try:
        from src.models import time_ledger
        span = time_ledger.current_call()
        if span is not None and getattr(span, "purpose", None):
            return str(span.purpose)
        return time_ledger.resolve_purpose(stream=stream)
    except Exception:
        return ""


def cap_setting(url: str, model: str):
    """the Models window Max output tokens of ``model`` on ``url``'s host: int, ``"none"``, or 0 = Auto."""
    if not url or not model:
        return 0
    try:
        from src.models.hosts import _endpoint_rows, host_key, load_all_options
        ids = {ep_id: caps for ep_id, opts in load_all_options().items()
               if (caps := (opts or {}).get("output_caps")) and str(model) in caps}
        if not ids:
            return 0
        key = host_key(url)
        for ep in _endpoint_rows(ids):
            if key and host_key(getattr(ep, "base_url", "") or "") == key:
                value = ids[str(ep.id)].get(str(model))
                return C.MODEL_OUTPUT_CAP_NONE if value == C.MODEL_OUTPUT_CAP_NONE else int(value or 0)
    except Exception:
        logger.debug("output cap lookup failed", exc_info=True)
    return 0


def fixed_cap(url: str, model: str) -> int:
    """Fixed Max output tokens for ``model`` on ``url``'s host; 0 = Auto or No cap."""
    value = cap_setting(url, model)
    return value if isinstance(value, int) else 0


def agent_purpose(purpose: Optional[str]) -> bool:
    return str(purpose or "").split(":", 1)[0] in C.LOCAL_OUTPUT_CAP_AGENT_PURPOSES


def _auto_applies(url: str, model: str) -> bool:
    from src.models.llm.hosts import _is_managed_stream_endpoint
    if not _is_managed_stream_endpoint(url):
        return False
    from src.models.llm.request_shape import _is_local_minimax_mlx_request, _is_odysseus_qwen_tool_router_model
    return not (_is_odysseus_qwen_tool_router_model(model) or _is_local_minimax_mlx_request(url, model))


def _unset(requested) -> bool:
    """Caller left the budget open: none, 0 or the library default."""
    if requested is None:
        return True
    try:
        value = int(requested)
    except (TypeError, ValueError):
        return True
    from src.models.llm.hosts import LLMConfig
    return value <= 0 or value == int(LLMConfig.DEFAULT_MAX_TOKENS)


def resolve(url: str, model: str, messages: List[Dict], tools: Optional[List[Dict]] = None,
            requested=None, *, purpose: Optional[str] = None, stream: bool = True) -> int:
    """The output budget to send; 0 = send none (server default). Never raises."""
    try:
        explicit = not _unset(requested)
        setting = cap_setting(url, model)
        fixed = setting if isinstance(setting, int) else 0
        local = _auto_applies(url, model)
        if explicit:
            value = int(requested)
            return min(value, fixed) if fixed else value
        if purpose is None:
            purpose = current_purpose(stream=stream)
        uncapped = setting == C.MODEL_OUTPUT_CAP_NONE and agent_purpose(purpose)
        if uncapped and not local:
            return 0
        if not local and not fixed:
            return int(requested or 0) if requested is not None else 0
        from src.models.context import cached_context_length
        from src.models.generation_budget import fit_local_output_default, fit_output_token_budget
        window = cached_context_length(url, model)
        wanted = fixed or (window if uncapped and window else purpose_cap(purpose))
        if local:
            from src.models.llm.request_shape import _is_ninfer
            return int(fit_local_output_default(wanted, window, messages, tools,
                                                window_reported=_is_ninfer(url, model)) or 0)
        return int(fit_output_token_budget(wanted, window, messages, tools) if window else wanted)
    except Exception:
        logger.debug("output cap not resolved", exc_info=True)
        try:
            return max(0, int(requested or 0))
        except (TypeError, ValueError):
            return 0


def apply(payload: Dict, url: str, model: str, messages: List[Dict], tools: Optional[List[Dict]] = None,
          requested=None, *, stream: bool = True) -> None:
    """Set the payload's max_tokens / max_completion_tokens from ``resolve`` (or leave it out)."""
    budget = resolve(url, model, messages, tools, requested, stream=stream)
    from src.models.llm.model_rules import _uses_max_completion_tokens
    tok_key = "max_completion_tokens" if _uses_max_completion_tokens(model) else "max_tokens"
    payload.pop("max_tokens", None)
    payload.pop("max_completion_tokens", None)
    if budget and budget > 0:
        payload[tok_key] = int(budget)
