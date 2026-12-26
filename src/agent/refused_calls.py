"""No resending calls already refused this turn."""
from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

REFUSED_FAILURE_KINDS = frozenset({
    "request_authority_denied", "turn_contract_denied", "resource_identity_denied",
    "reviewer_blocked", "approval_denied", "policy_denied",
})
# repeats after first refusal before stop
REPEAT_LIMIT = 2


@dataclass
class _Registry:
    refused: dict = field(default_factory=dict)
    stop: bool = False


_ACTIVE: ContextVar[_Registry | None] = ContextVar("refused_calls", default=None)


@contextmanager
def bind_refused_calls():
    token = _ACTIVE.set(_Registry())
    try:
        yield
    finally:
        _ACTIVE.reset(token)


def _key(tool, content) -> tuple[str, str]:
    raw = content
    if isinstance(content, str):
        try:
            raw = json.loads(content)
        except (ValueError, TypeError):
            raw = content.strip()
    try:
        canon = json.dumps(raw, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        canon = str(raw)
    return str(tool or ""), canon


def is_refusal(result) -> bool:
    if not isinstance(result, dict):
        return False
    return bool(result.get("blocked")) or str(result.get("failure_kind") or "") in REFUSED_FAILURE_KINDS


def repeated_result(tool, content) -> tuple[str, dict] | None:
    """Short-circuit result for call already refused this turn, else None."""
    registry = _ACTIVE.get()
    if registry is None:
        return None
    entry = registry.refused.get(_key(tool, content))
    if entry is None:
        return None
    entry["repeats"] += 1
    if entry["repeats"] >= REPEAT_LIMIT:
        registry.stop = True
        message = (f"This exact {tool} call was already refused in this turn ({entry['reason']}) and has "
                   "been resent again. Stop calling tools: tell the user what was refused and why.")
    else:
        message = (f"This exact {tool} call was already refused in this turn ({entry['reason']}). It was "
                   "not run again. Don't resend it unchanged: change the call, use the right tool, or "
                   "tell the user.")
    return f"{tool}: BLOCKED (repeated)", {
        "error": message, "exit_code": 1, "blocked": True,
        "failure_kind": "repeated_refused_call", "repeat_count": entry["repeats"],
    }


def record(tool, content, result) -> None:
    registry = _ACTIVE.get()
    if registry is None or not is_refusal(result):
        return
    if str(result.get("failure_kind") or "") == "repeated_refused_call":
        return
    reason = str(result.get("error") or "refused").strip().splitlines()[0][:200]
    registry.refused.setdefault(_key(tool, content), {"reason": reason, "repeats": 0})


def stop_requested() -> bool:
    registry = _ACTIVE.get()
    return bool(registry and registry.stop)
