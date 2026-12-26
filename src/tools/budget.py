"""Agent tool-result budget, one place.

Over ``result_chars``: full text spills, model gets head + tail + path. Caps scale down below 200k windows;
settings override (0 = auto). Round results that would cross the compaction threshold spill early, preview
sized to room.
"""
from __future__ import annotations

import contextvars
from dataclasses import dataclass
from typing import Iterable, List, Optional

from src import constants as C

_WINDOW: contextvars.ContextVar[tuple] = contextvars.ContextVar("tool_budget_window", default=(0, 0))

_CAP: contextvars.ContextVar[int] = contextvars.ContextVar("tool_budget_cap", default=0)

# self-paging results, never spilled
PAGED_RESULT_KEY = "paged"


@dataclass(frozen=True)
class ToolBudget:
    result_chars: int
    step_chars: int
    read_chars: int
    mcp_chars: int
    preview_chars: int
    window_tokens: int = 0

    def result_limit(self, tool_name: str = "") -> int:
        """Per-result size; MCP tools get MCP size."""
        name = str(tool_name or "")
        if name.startswith("mcp__") or name.startswith("mcp_") or name in C.TOOL_RESULT_MCP_ALIASES:
            return min(self.mcp_chars, self.result_chars)
        return self.result_chars


def _int(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def use_window(tokens: int, prompt_tokens: int = 0) -> contextvars.Token:
    """Bind turn's model window (tokens; 0 = unknown) and system prompt size if known."""
    return _WINDOW.set((_int(tokens), _int(prompt_tokens)))


def reset_window(token: contextvars.Token) -> None:
    try:
        _WINDOW.reset(token)
    except (ValueError, RuntimeError):
        pass


def active_window() -> int:
    return _WINDOW.get()[0]


def _setting(key: str) -> int:
    try:
        from src.agent.context.settings import number
        return max(0, int(number(key)))
    except Exception:
        return 0


def _scaled(window_chars: int, fraction: float, floor: int, cap: int, ceiling: int) -> int:
    """``window_chars x fraction`` in [floor, cap]; ``ceiling`` beats floor."""
    return min(max(min(floor, ceiling), min(int(window_chars * fraction), cap)), ceiling)


def for_window(window_tokens: int = 0, prompt_tokens: int = 0) -> ToolBudget:
    """Budget for model window (tokens; 0 = full caps). ``prompt_tokens``: system prompt size."""
    window = _int(window_tokens)
    unbounded = 1 << 62
    if window:
        chars = window * C.TOOL_BUDGET_CHARS_PER_TOKEN
        room = chars - min(_int(prompt_tokens) * C.TOOL_BUDGET_CHARS_PER_TOKEN, chars // 2)
        result_ceiling = int(room * C.TOOL_BUDGET_RESULT_WINDOW_CEILING)
        step_ceiling = int(room * C.TOOL_BUDGET_STEP_WINDOW_CEILING)
        result = _scaled(chars, C.TOOL_BUDGET_RESULT_FRACTION, C.TOOL_BUDGET_MIN_RESULT_CHARS,
                         C.TOOL_RESULT_MAX_CHARS, result_ceiling)
        step = _scaled(chars, C.TOOL_BUDGET_STEP_FRACTION, C.TOOL_BUDGET_MIN_STEP_CHARS,
                       C.TOOL_STEP_MAX_CHARS, step_ceiling)
        read = _scaled(chars, C.TOOL_BUDGET_RESULT_FRACTION, C.TOOL_BUDGET_MIN_RESULT_CHARS,
                       C.TOOL_READ_MAX_CHARS, result_ceiling)
    else:
        result, step, read = C.TOOL_RESULT_MAX_CHARS, C.TOOL_STEP_MAX_CHARS, C.TOOL_READ_MAX_CHARS
        result_ceiling = step_ceiling = unbounded
    # Fixed setting wins (0 = auto); >= quarter floor.
    fixed_result = _setting("context_tool_output_chars")
    fixed_step = _setting("context_tool_step_chars")
    fixed_read = _setting("context_read_chars")
    if fixed_result:
        result = max(min(C.TOOL_BUDGET_MIN_RESULT_CHARS // 4, result_ceiling), fixed_result)
    if fixed_step:
        step = max(min(C.TOOL_BUDGET_MIN_STEP_CHARS // 4, step_ceiling), fixed_step)
    if fixed_read:
        read = max(min(C.TOOL_BUDGET_MIN_RESULT_CHARS // 4, result_ceiling), fixed_read)
    step = max(step, result)
    return ToolBudget(
        result_chars=result,
        step_chars=step,
        read_chars=read,
        mcp_chars=min(C.TOOL_RESULT_MCP_MAX_CHARS, result),
        preview_chars=min(C.TOOL_RESULT_PREVIEW_CHARS, max(200, result // 4)),
        window_tokens=window,
    )


def use_cap(chars: int) -> contextvars.Token:
    """Cap each result at ``chars`` for this run (``reset_cap`` with the token)."""
    return _CAP.set(_int(chars))


def reset_cap(token: contextvars.Token) -> None:
    try:
        _CAP.reset(token)
    except (ValueError, RuntimeError):
        pass


def current() -> ToolBudget:
    """Budget for active turn's window (and the run's cap, if any)."""
    window, prompt = _WINDOW.get()
    budget = for_window(window, prompt)
    cap = _CAP.get()
    if not cap:
        return budget
    from dataclasses import replace
    return replace(budget, result_chars=min(budget.result_chars, cap), read_chars=min(budget.read_chars, cap),
                   mcp_chars=min(budget.mcp_chars, cap), step_chars=min(budget.step_chars, cap * 2),
                   preview_chars=min(budget.preview_chars, max(200, cap // 4)))


def is_spilled(text: str) -> bool:
    from src.tools.output_spill import SPILL_MARKER
    return SPILL_MARKER in str(text or "")


def enforce_step_budget(texts: List[str], *, keep: Iterable[int] = (),
                        budget: Optional[ToolBudget] = None) -> List[int]:
    """Spill largest step results until total fits ``step_chars``.
    Mutates ``texts``; returns replaced indexes. ``keep`` (paged) and spilled untouched.
    """
    budget = budget or current()
    limit = budget.step_chars
    sizes = [len(t or "") for t in texts]
    total = sum(sizes)
    if total <= limit:
        return []
    from src.tools.output_spill import spill_text
    kept = set(keep)
    candidates = sorted(
        (i for i, t in enumerate(texts) if i not in kept and t and not is_spilled(t)),
        key=lambda i: sizes[i], reverse=True)
    changed: List[int] = []
    for i in candidates:
        if total <= limit:
            break
        replacement = spill_text(texts[i], budget.preview_chars)
        if replacement is None or len(replacement) >= sizes[i]:
            continue
        total += len(replacement) - sizes[i]
        texts[i] = replacement
        changed.append(i)
    return changed


ROOM_SPILL_NOTE = "little room left in context"


def round_room_tokens(messages: list, *, context_length: int, threshold_percent: int,
                      extra_tokens: int = 0, pending: Iterable[dict] = ()) -> Optional[int]:
    """Tokens a round's results may add before the compaction threshold; None = unknown window.

    Same count as ``maybe_compact``: messages + ``extra_tokens`` (tool schemas) vs threshold %.
    ``pending``: messages appended with the results (assistant call message).
    """
    window = _int(context_length)
    if not window:
        return None
    from src.models.context import estimate_tokens
    limit = window * _int(threshold_percent) // 100
    used = estimate_tokens(list(messages)) + _int(extra_tokens) + estimate_tokens(list(pending))
    return limit - used - C.TOOL_ROOM_SPILL_RESERVE_TOKENS


def room_shares(sizes: dict, room: int) -> dict:
    """Token share per index when ``sizes`` overflow ``room``; whole-kept indexes absent.

    Smallest kept whole while each fits an equal share; rest split by size.
    """
    if sum(sizes.values()) <= room:
        return {}
    left = sorted(sizes, key=lambda i: (sizes[i], i))
    remaining = max(0, room)
    while left and sizes[left[0]] <= remaining / len(left):
        remaining -= sizes[left.pop(0)]
    total = sum(sizes[i] for i in left) or 1
    return {i: remaining * sizes[i] // total for i in left}


def fit_round_to_room(texts: List[str], room: Optional[int], *, keep: Iterable[int] = (),
                      tools: Iterable[str] = ()) -> List[int]:
    """Spill round results whose share of ``room`` (tokens) is short; preview sized to share.

    Mutates ``texts``; returns replaced indexes. Kept whole: ``keep`` (paged), already spilled,
    tools in ``TOOL_ROOM_SPILL_KEEP``. ``room`` None (unknown window) = no change.
    """
    if room is None or not texts:
        return []
    from src.models.context import estimate_text_tokens
    from src.tools.output_spill import _NOTE_RESERVE, spill_enabled, spill_text
    if not spill_enabled():
        return []
    names = list(tools)
    kept = set(keep)
    per_message = 4
    fixed = 0
    sizes: dict = {}
    for i, text in enumerate(texts):
        tokens = estimate_text_tokens(text or "") + per_message
        name = names[i] if i < len(names) else ""
        if (i in kept or not text or is_spilled(text) or name in C.TOOL_ROOM_SPILL_KEEP
                or len(text) <= C.TOOL_ROOM_SPILL_MIN_PREVIEW_CHARS + _NOTE_RESERVE):
            fixed += tokens
        else:
            sizes[i] = tokens
    shares = room_shares(sizes, room - fixed)
    changed: List[int] = []
    for i, share in sorted(shares.items()):
        text = texts[i]
        chars_per_token = len(text) / max(1, sizes[i])
        preview_chars = max(C.TOOL_ROOM_SPILL_MIN_PREVIEW_CHARS,
                            int((share - per_message) * chars_per_token) - _NOTE_RESERVE)
        if preview_chars >= len(text):
            continue
        replacement = spill_text(text, preview_chars, reason=ROOM_SPILL_NOTE)
        if replacement is None or len(replacement) >= len(text):
            continue
        texts[i] = replacement
        changed.append(i)
    return changed
