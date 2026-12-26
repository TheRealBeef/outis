"""Organise settings, read and checked."""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from src import constants as C
from src.settings.read import setting, setting_bool, setting_int

logger = logging.getLogger(__name__)

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def step_key(step: str) -> str:
    if step not in C.ORGANISE_STEPS:
        raise ValueError(f"unknown Organise step {step!r}")
    return f"organise_{step}_personas"


STEP_KEYS = {step: f"organise_{step}_personas" for step in C.ORGANISE_STEPS}


def clean_persona_ids(value) -> List[str]:
    """Bare persona ids, deduped, ordered. ValueError unless 1..ORGANISE_MAX_PERSPECTIVES."""
    if not isinstance(value, (list, tuple)):
        raise ValueError("must be a list of persona ids")
    out: List[str] = []
    for raw in value:
        if not isinstance(raw, str):
            raise ValueError("must be a list of persona ids")
        pid = raw.strip()
        if pid.startswith("persona:"):
            pid = pid[len("persona:"):]
        if not _ID_RE.match(pid):
            raise ValueError(f"{raw!r} is not a persona id")
        if pid not in out:
            out.append(pid)
    if not out:
        raise ValueError("needs at least one persona")
    if len(out) > C.ORGANISE_MAX_PERSPECTIVES:
        raise ValueError(f"takes at most {C.ORGANISE_MAX_PERSPECTIVES} personas")
    return out


def validate_setting(key: str, value: Any) -> Any:
    """Value to store for an ``organise_*`` key, or ValueError. Unknown keys pass."""
    if key in STEP_KEYS.values():
        try:
            return clean_persona_ids(value)
        except ValueError as exc:
            raise ValueError(f"{key} {exc}") from None
    if key in ("organise_chat_lens", "organise_harvest_email", "organise_hunk_review", "organise_inbox_filing",
               "organise_consolidate"):
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        return value
    if key == "organise_thinking":
        if not isinstance(value, str) or value.strip().lower() not in C.ORGANISE_THINKING_CHOICES:
            raise ValueError(f"{key} must be one of {', '.join(C.ORGANISE_THINKING_CHOICES)}")
        return value.strip().lower()
    ranges = {"organise_hunk_review_tokens": C.ORGANISE_HUNK_REVIEW_TOKENS_RANGE,
              "organise_call_tokens": C.ORGANISE_CALL_TOKENS_RANGE,
              "organise_batch_items": C.ORGANISE_BATCH_ITEMS_RANGE,
              "organise_review_days": (0, C.ORGANISE_REVIEW_DAYS_MAX)}
    if key in ranges:
        lo, hi = ranges[key]
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError(f"{key} must be a whole number from {lo} to {hi}")
        try:
            number = int(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"{key} must be a whole number from {lo} to {hi}") from None
        if not lo <= number <= hi:
            raise ValueError(f"{key} must be a whole number from {lo} to {hi}")
        return number
    or_zero = {"organise_stall_timeout_seconds": (C.ORGANISE_STALL_TIMEOUT_MIN, 86400, "never"),
               "organise_run_tokens": (*C.ORGANISE_RUN_TOKENS_RANGE, "no limit"),
               "organise_run_limit_seconds": (*C.ORGANISE_RUN_SECONDS_RANGE, "no limit")}
    if key in or_zero:
        lo, hi, zero = or_zero[key]
        what = f"0 ({zero}) or a whole number from {lo} to {hi}"
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError(f"{key} must be {what}")
        try:
            number = int(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"{key} must be {what}") from None
        if number != 0 and not lo <= number <= hi:
            raise ValueError(f"{key} must be {what}")
        return number
    return value


def step_persona_ids(step: str) -> List[str]:
    """Step persona ids; shipped list when stored value unusable."""
    key = step_key(step)
    try:
        return clean_persona_ids(setting(key))
    except ValueError:
        return list(C.ORGANISE_STEP_PERSONAS_DEFAULT[step])


def chat_lens_on() -> bool:
    return setting_bool("organise_chat_lens")


def harvest_email_on() -> bool:
    """``organise_harvest_email`` setting."""
    return setting_bool("organise_harvest_email")


def hunk_review_on() -> bool:
    """``organise_hunk_review`` setting."""
    return setting_bool("organise_hunk_review")


def hunk_review_tokens() -> int:
    """Per-change reviewer token cap per run."""
    return setting_int("organise_hunk_review_tokens", *C.ORGANISE_HUNK_REVIEW_TOKENS_RANGE)


def _or_zero(key: str, lo: int, hi: int) -> int:
    """Setting where 0 = no limit, else within lo..hi."""
    value = setting_int(key, 0, hi)
    return max(lo, value) if value else 0


def run_tokens() -> int:
    """Tokens one run may use; 0 = no limit."""
    return _or_zero("organise_run_tokens", *C.ORGANISE_RUN_TOKENS_RANGE)


def run_seconds() -> int:
    """Time one run may take; what is not done waits for the next one. 0 = no limit."""
    return _or_zero("organise_run_limit_seconds", *C.ORGANISE_RUN_SECONDS_RANGE)


def batch_items() -> int:
    """Pages / memories looked at in one re-check call."""
    return setting_int("organise_batch_items", *C.ORGANISE_BATCH_ITEMS_RANGE)


def review_days() -> int:
    """Days a looked-at, unchanged item rests before the next look; 0 = not again."""
    return setting_int("organise_review_days", 0, C.ORGANISE_REVIEW_DAYS_MAX)


def call_tokens() -> int:
    """``organise_call_tokens``: largest prompt one Tidy / Organise model call may send."""
    return setting_int("organise_call_tokens", *C.ORGANISE_CALL_TOKENS_RANGE)


def thinking() -> str:
    """``organise_thinking``: off | on (model's own) | low | medium | high, for Tidy / Organise / cleanup model
    calls."""
    value = str(setting("organise_thinking") or "").strip().lower()
    return value if value in C.ORGANISE_THINKING_CHOICES else C.ORGANISE_THINKING_DEFAULT


def _find(pid: str, listed: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    from src.agent.personas import registry as personas
    bare = personas.bare_id(pid).lower()
    for p in listed:
        if str(p.get("id") or "").lower() == bare:
            return p
    return None


def step_personas(step: str, preset_manager=None, *, chat_persona=None) -> List[Dict[str, Any]]:
    """Personas with ``tidy_lens`` for ``step``; chat persona first when chat lens on."""
    from src.agent.personas import registry as personas
    listed = personas.list_personas(preset_manager)
    out: List[Dict[str, Any]] = []
    if chat_persona is not None and chat_lens_on():
        lead = chat_persona if isinstance(chat_persona, dict) else _find(str(chat_persona), listed)
        if lead and personas.tidy_lens(lead):
            out.append(lead)
    for pid in step_persona_ids(step):
        p = _find(pid, listed)
        if p is None or not personas.tidy_lens(p):
            continue
        if any(str(q.get("id")) == str(p.get("id")) for q in out):
            continue
        out.append(p)
    if not out:
        # fail closed to shipped lenses
        for pid in C.ORGANISE_STEP_PERSONAS_DEFAULT[step]:
            p = _find(pid, listed)
            if p and personas.tidy_lens(p):
                out.append(p)
    return out[:C.ORGANISE_MAX_PERSPECTIVES + 1]


def consolidate_on() -> bool:
    """``organise_consolidate`` setting (near-duplicate pages written as one, no-loss checked)."""
    return setting_bool("organise_consolidate")


def inbox_filing_on() -> bool:
    """``organise_inbox_filing`` setting (nightly Inbox filing)."""
    return setting_bool("organise_inbox_filing")
