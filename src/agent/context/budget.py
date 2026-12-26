"""Adaptive agent input-token budget from context window. Pure."""
from src.constants import CONTEXT_INPUT_BUDGET_FALLBACK

DEFAULT_BUDGET = CONTEXT_INPUT_BUDGET_FALLBACK
DEFAULT_HEADROOM = 0.9


def _int_or_zero(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def compute_input_token_budget(
    configured: int,
    context_length: int,
    explicit: bool,
    *,
    default: int = DEFAULT_BUDGET,
    headroom: float = DEFAULT_HEADROOM,
) -> int:
    """Effective soft input-token budget.

    Explicit value honoured, clamped to window; else ``headroom`` x window; unknown window -> ``default``.
    """
    configured = _int_or_zero(configured)
    context_length = _int_or_zero(context_length)

    if explicit and configured > 0:
        return min(configured, context_length) if context_length > 0 else configured

    if context_length > 0:
        return max(1, int(context_length * headroom))

    return configured if configured > 0 else default


def bound_trim_reserve(context_window: int, requested_reserve: int) -> int:
    """Cap response reserve: half of small window stays input."""

    budget = max(0, _int_or_zero(context_window))
    reserve = max(0, _int_or_zero(requested_reserve))
    return min(reserve, budget // 2)


def compute_trim_context_window(
    input_budget: int,
    context_length: int,
    requested_reserve: int,
) -> tuple[int, int]:
    """``(trim_window, reserve)`` for ``trim_for_context``, clamped to window."""

    input_budget = max(1, _int_or_zero(input_budget))
    context_length = max(0, _int_or_zero(context_length))
    reserve_basis = context_length if context_length > 0 else input_budget
    reserve = bound_trim_reserve(reserve_basis, requested_reserve)
    trim_window = input_budget + reserve
    if context_length > 0:
        trim_window = min(trim_window, context_length)
    return max(1, trim_window), reserve

