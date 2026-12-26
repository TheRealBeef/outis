"""ReDoS bound for agent_loop think-block stripping (closed blocks only)."""

import time

from src.models.text_helpers import strip_closed_think_blocks as _strip_think_blocks


_BUDGET_S = 4.0


# ── equivalence with the original regex ───────────────────────────────────


# ── ReDoS bound ───────────────────────────────────────────────────────────

def test_many_openers_no_closer_is_linear():
    hostile = "<think>" * 60_000 + "x"
    start = time.perf_counter()
    out = _strip_think_blocks(hostile)
    elapsed = time.perf_counter() - start
    assert out == hostile
    assert elapsed < _BUDGET_S, f"took {elapsed:.2f}s (expected linear)"
