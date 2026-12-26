"""Context settings (Settings > Agent Tools > Context).

Read at use time; broken value = default.
"""
from __future__ import annotations

from typing import Any, Dict

from src import constants as C


def value(key: str) -> Any:
    """Checked value of ``key`` (default if unset / broken)."""
    from src.settings.schema import read
    return read(key)


def flag(key: str) -> bool:
    return bool(value(key))


def number(key: str) -> int:
    try:
        return int(value(key))
    except (TypeError, ValueError):
        from src.settings.store import DEFAULT_SETTINGS
        return int(DEFAULT_SETTINGS[key])


def auto_input_percent() -> int:
    """Auto budget, % of the window: a step past where compaction starts, so trimming is the last resort."""
    from src.agent.context.compactor import auto_compact_threshold_percent
    return min(C.CONTEXT_AUTO_INPUT_MAX_PERCENT, auto_compact_threshold_percent() + C.COMPACTION_IN_TURN_EXTRA_PERCENT)


def input_budget(context_length: int, requested_reserve: int = 1024) -> Dict[str, Any]:
    """Agent input budget for window (0 = unknown).

    Returns {mode, budget, trim_window, reserve, small, keep_fixed}; mode off / set / auto / fallback.
    Fallback (window unknown): ``budget`` is room for history only; fixed parts never cut (``keep_fixed``).
    """
    from src.agent.context.budget import compute_input_token_budget, compute_trim_context_window
    try:
        window = max(0, int(context_length or 0))
    except (TypeError, ValueError):
        window = 0
    budget_mode = str(value("agent_input_token_budget_mode") or "auto")
    if budget_mode == "off":
        return {"mode": "off", "budget": 0, "trim_window": 0, "reserve": 0, "small": False, "keep_fixed": False}
    explicit = budget_mode == "fixed"
    soft = number("agent_input_token_budget") if explicit else C.CONTEXT_INPUT_BUDGET_FALLBACK
    budget = compute_input_token_budget(
        soft, window, explicit,
        headroom=auto_input_percent() / 100,
    )
    reserve = max(0, int(requested_reserve or 0))
    small_limit = number("context_small_window_tokens")
    small = 0 < window <= small_limit
    if small:
        share = number("context_small_window_input_percent") / 100
        budget = min(budget, max(C.CONTEXT_SMALL_WINDOW_MIN_INPUT, int(window * share)))
        reserve = max(reserve, C.CONTEXT_SMALL_WINDOW_RESERVE)
    trim_window, reserve = compute_trim_context_window(budget, window, reserve)
    mode = "set" if explicit else ("auto" if window > 0 else "fallback")
    return {"mode": mode, "budget": int(budget), "trim_window": int(trim_window), "reserve": int(reserve),
            "small": small, "keep_fixed": mode == "fallback"}


ELSEWHERE = (
    ("skill_max_injected", "Settings > Memory & Skills"),
    ("entity_context", "Settings > Memory & Skills > Entities"),
)


def effective(context_length: int, *, model: str = "") -> Dict[str, Any]:
    """Context settings for window (0 = unknown)."""
    from src.agent.context.compactor import compaction_start_percent, summary_ceiling
    from src.settings.sections import label_of
    try:
        window = max(0, int(context_length or 0))
    except (TypeError, ValueError):
        window = 0
    threshold = compaction_start_percent(window)
    out: Dict[str, Any] = {
        "window": window,
        "model": str(model or ""),
        "input": input_budget(window),
        "headroom_percent": auto_input_percent(),
        "auto_compact": flag("context_auto_compact"),
        "compact_at_percent": round(threshold),
        "compact_at_tokens": int(window * threshold / 100) if window else 0,
        "summary_max_tokens": summary_ceiling(window, C.COMPACTION_BUDGET_CAP),
        "keep_recent_tokens": int(window * number("context_compact_keep_recent_percent") / 100) if window else 0,
        "local_max_tokens": C.LOCAL_OUTPUT_CAP_AGENT,
        "local_side_max_tokens": C.LOCAL_OUTPUT_CAP_OTHER,
        "elsewhere": [],
    }
    from src.tools.budget import for_window
    tb = for_window(window)
    out["tools"] = {"result_chars": tb.result_chars, "step_chars": tb.step_chars,
                    "read_chars": tb.read_chars, "mcp_chars": tb.mcp_chars}
    for key, where in ELSEWHERE:
        try:
            current = value(key)
        except KeyError:
            continue
        out["elsewhere"].append({"key": key, "label": label_of(key), "value": current, "where": where})
    return out
