"""Tool argument-error result shared by every layer (trust, tools)."""
from __future__ import annotations

from src.constants import TOOL_INVALID_INPUT_KEY, TOOL_TRANSIENT_KEY


def invalid_args(message, *, prefix: str = "", **extra) -> dict:
    """Argument error returned before anything ran (the message says what to fix).
    Carries ``invalid_input`` so the agent loop does not count it as a failed round.
    Not for errors after work started, missing data, or authority / policy refusals."""
    return {"error": f"{prefix}{message}", "exit_code": 1, **extra, TOOL_INVALID_INPUT_KEY: True}


def transient(result: dict) -> dict:
    """Mark a failure a later retry may cure (timeout, unreachable host, dropped link); returns ``result``.
    The agent loop never counts it as a failed round. Not for refusals or bad arguments."""
    result[TOOL_TRANSIENT_KEY] = True
    return result
