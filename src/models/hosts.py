"""Model hosts: health, models, slots, load / unload.

Token never sent to browser or logged.
"""

from __future__ import annotations

import asyncio
from core.off_loop import spawn
from src.constants import LEGACY_ENV_PREFIX
from src.constants import ROLE_LOADED_ROLES
import json
import logging
import os
import re
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from src.constants import (
    KV_ADMISSION_MAX_WAIT_DEFAULT,
    MODEL_SAMPLING_RANGES,
    MODEL_HOST_ACTION_TIMEOUT_SECONDS,
    MODEL_HOST_CONTROL_MAX_PORT,
    MODEL_HOST_CONTROL_BASE,
    MODEL_HOST_CONTROL_TIMEOUT_SECONDS,
    MODEL_HOST_PROFILE_BOOL_KEYS,
    MODEL_HOST_PROFILE_FIT_PATH,
    MODEL_HOST_PROFILE_FIT_TIMEOUT_SECONDS,
    MODEL_HOST_PROFILE_HISTORY_MAX,
    MODEL_HOST_PROFILE_VIEW_REFRESH_SECONDS,
    MODEL_HOST_GPU_PROCESSES_MAX,
    MODEL_HOST_RESERVES_MAX,
    MODEL_HOST_PROFILE_INT_KEYS,
    MODEL_HOST_FAMILY_LIMITS,
    MODEL_HOST_PROFILE_ENUMS,
    MODEL_HOST_PROFILE_LIMITS,
    MODEL_HOST_PROFILE_MODELS_MAX,
    MODEL_HOST_MODEL_ACTIONS,
    MODEL_HOST_MODEL_PATH,
    MODEL_HOST_HISTORY_FORGET_PATH,
    MODEL_HOST_HISTORY_RESTORE_PATH,
    MODEL_HOST_MODEL_STATES,
    MODEL_HOST_PROFILE_PATH,
    MODEL_HOST_PROFILE_STR_KEYS,
    MODEL_HOST_PROFILE_WORD,
    MODEL_HOST_RUNTIME_SLEEP_PATH,
    MODEL_HOST_RUNTIME_STATUS_PATH,
    MODEL_HOST_START_FAILURES,
    MODEL_HOST_RUNTIME_STOP_PATH,
    MODEL_HOST_RUNTIME_START_PATH,
    MODEL_HOST_RUNTIME_PHASES,
    MODEL_HOST_VISION_MAX_TOKENS,
    MODEL_HOST_CONTROL_WAKE_SECONDS,
    MODEL_HOST_IDLE_UNLOAD_MAX_MINUTES,
    MODEL_HOST_MAINTENANCE_SECONDS,
    MODEL_HOST_MAX_CONTEXT,
    MODEL_HOST_WAKE_MAX_SECONDS,
    PRESERVE_THINKING_CHOICES,
    QWEN_ROUTE_THINKING_MODES,
    MODEL_HOST_PROBE_TIMEOUT_SECONDS,
    MODEL_HOST_RUNTIME_TTL_SECONDS,
    MODEL_HOST_STATUS_TTL_SECONDS,
    MODEL_HOST_STATUS_IDLE_TTL_SECONDS,
    MODEL_HOST_STATUS_IDLE_AFTER_SECONDS,
    MODEL_HOSTS_FILE,
)

logger = logging.getLogger(__name__)

RUNTIMES = ("auto", "lmstudio", "llamacpp", "ninfer", "ollama", "vllm", "openai")
RUNTIME_LABELS = {
    "lmstudio": "LM Studio", "llamacpp": "llama.cpp", "ollama": "Ollama",
    "vllm": "vLLM", "openai": "OpenAI-compatible", "auto": "Detect",
    "ninfer": "NInfer",
}
ROLES = ("main", "utility", "lookout", "reviewer", "task", "vision", "image", "research", "teacher", "embeddings")
ROLE_LABELS = {
    "main": "Main", "utility": "Utility", "lookout": "Lookout", "reviewer": "Approval reviewer", "task": "Automations & jobs",
    "vision": "Vision", "image": "Image", "research": "Research", "teacher": "Teacher",
    "embeddings": "Embeddings",
}
ROLE_HELP = {
    "main": "New chats and the agent. Fallbacks are tried in order when it is down or busy, before any reply text.",
    "utility": "Titles, summaries, tidy-ups.",
    "lookout": "The side reviewer that reads along.",
    "reviewer": "Rates held tool calls in Auto-review. Fallbacks are tried in order; then the chat's own model.",
    "task": "Automations, memory jobs and document jobs.",
    "vision": "Describes photos for models that cannot see.",
    "image": "Makes images (Gallery, the image tool).",
    "research": "Research runs.",
    "teacher": "A stronger model the agent can ask when it is stuck.",
    "embeddings": "Memory, document and wiki search vectors. Changing it re-indexes them.",
}
ROLE_SETTING_KEYS = {
    "main": ("default_endpoint_id", "default_model"),
    "utility": ("utility_endpoint_id", "utility_model"),
    "lookout": ("lookout_endpoint_id", "lookout_model"),
    "reviewer": ("reviewer_endpoint_id", "reviewer_model"),
    "task": ("task_endpoint_id", "task_model"),
    "vision": ("vision_endpoint_id", "vision_model"),
    "image": ("image_endpoint_id", "image_model"),
    "research": ("research_endpoint_id", "research_model"),
    "teacher": ("teacher_endpoint_id", "teacher_model"),
}
ROLE_ON_SWITCH = {"image": "image_gen_enabled", "vision": "vision_enabled"}
ROLE_FALLBACK_KEYS = {
    "main": "main_model_fallbacks",
    "utility": "utility_model_fallbacks",
    "vision": "vision_model_fallbacks",
    "reviewer": "reviewer_model_fallbacks",
}
PROBLEM_STATES = ("down", "waking", "error", "full")

DEFAULT_OPTIONS: Dict[str, Any] = {
    "runtime": "auto",
    "keepalive": False,
    "idle_unload_minutes": 0,
    "wake_proxy": False,
    "strict_role_order": False,
    "api_key_env": "",
    "aliases": {},
    "reasoning_defaults": {},
    "context_window": 0,
    "wake_timeout_seconds": 0,
    "reasoning_levels": "",
    "preserve_thinking": "auto",
    "qwen_route_thinking": "auto",
    "control_port": 0,
    "vision_max_tokens": 0,
    "room_margin_mib": -1,
    "output_caps": {},
    "model_slots": {},
    "model_preserve_thinking": {},
    "thinking_budgets": {},
    "sampling": {},
    "kv_pool_tokens": 0,
    "cache_wait": True,
    "cache_wait_max_seconds": KV_ADMISSION_MAX_WAIT_DEFAULT,
}
HOST_REASONING_VALUES = ("minimal", "low", "medium", "high", "xhigh", "max")
MODEL_ALIAS_MAX_CHARS = 80
MODEL_ALIAS_MAX_COUNT = 500

_STARTED = time.time()


# ── options file ──────────────────────────────────────────────────────────

_opts_lock = threading.Lock()
_opts_cache: Tuple[float, Dict[str, Dict[str, Any]]] = (-1.0, {})


def load_all_options() -> Dict[str, Dict[str, Any]]:
    """{endpoint_id: options} (defaults filled)."""
    global _opts_cache
    try:
        mtime = os.path.getmtime(MODEL_HOSTS_FILE)
    except OSError:
        return {}
    if _opts_cache[0] == mtime:
        return {k: dict(v) for k, v in _opts_cache[1].items()}
    try:
        with open(MODEL_HOSTS_FILE, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        raw = {}
    hosts = raw.get("hosts") if isinstance(raw, dict) else None
    out: Dict[str, Dict[str, Any]] = {}
    for ep_id, opts in (hosts or {}).items():
        if isinstance(opts, dict):
            out[str(ep_id)] = _clean_options({**DEFAULT_OPTIONS, **opts})
    _opts_cache = (mtime, out)
    return {k: dict(v) for k, v in out.items()}


def host_options(ep_id: str) -> Dict[str, Any]:
    return load_all_options().get(str(ep_id or ""), dict(DEFAULT_OPTIONS))


_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,63}$")
# Allowlisted names only, so app provider keys can't be sent.
ENV_NAME_PREFIX = "MODEL_HOST_"
ENV_NAME_SUFFIX = "_MODEL_TOKEN"
ENV_NAME_RULE = f"an upper-case name starting with {ENV_NAME_PREFIX} or ending in {ENV_NAME_SUFFIX}"
_ENV_DENY_PREFIXES = ("OUTIS_", LEGACY_ENV_PREFIX)  # Legacy env never leaks


def valid_env_name(name: Any) -> bool:
    """Token var name made for model hosts (MODEL_HOST_* / *_MODEL_TOKEN, upper)."""
    value = str(name or "")
    if not _ENV_NAME_RE.match(value) or value.startswith(_ENV_DENY_PREFIXES):
        return False
    return ((value.startswith(ENV_NAME_PREFIX) and len(value) > len(ENV_NAME_PREFIX))
            or (value.endswith(ENV_NAME_SUFFIX) and len(value) > len(ENV_NAME_SUFFIX)))


def _clean_options(opts: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(DEFAULT_OPTIONS)
    runtime = str(opts.get("runtime") or "auto").strip().lower()
    out["runtime"] = runtime if runtime in RUNTIMES else "auto"
    out["keepalive"] = bool(opts.get("keepalive"))
    out["wake_proxy"] = bool(opts.get("wake_proxy"))
    out["strict_role_order"] = bool(opts.get("strict_role_order"))
    try:
        minutes = int(opts.get("idle_unload_minutes") or 0)
    except (TypeError, ValueError):
        minutes = 0
    out["idle_unload_minutes"] = max(0, min(MODEL_HOST_IDLE_UNLOAD_MAX_MINUTES, minutes))
    env = str(opts.get("api_key_env") or "").strip()
    out["api_key_env"] = env if valid_env_name(env) else ""
    out["aliases"] = _clean_aliases(opts.get("aliases"))
    out["reasoning_defaults"] = _clean_reasoning_defaults(opts.get("reasoning_defaults"))
    out["context_window"] = _clamped_int(opts.get("context_window"), MODEL_HOST_MAX_CONTEXT)
    out["wake_timeout_seconds"] = _clamped_int(opts.get("wake_timeout_seconds"), MODEL_HOST_WAKE_MAX_SECONDS)
    out["reasoning_levels"] = ",".join(clean_reasoning_levels(opts.get("reasoning_levels")))
    choice = str(opts.get("preserve_thinking") or "auto").strip().lower()
    out["preserve_thinking"] = choice if choice in PRESERVE_THINKING_CHOICES else "auto"
    route = str(opts.get("qwen_route_thinking") or "auto").strip().lower()
    out["qwen_route_thinking"] = route if route in QWEN_ROUTE_THINKING_MODES else "auto"
    out["control_port"] = _clamped_int(opts.get("control_port"), MODEL_HOST_CONTROL_MAX_PORT)
    out["vision_max_tokens"] = _clamped_int(opts.get("vision_max_tokens"), MODEL_HOST_VISION_MAX_TOKENS)
    try:
        margin = int(opts.get("room_margin_mib", -1))
    except (TypeError, ValueError):
        margin = -1
    from src.constants import ROOM_MARGIN_MAX_MIB
    out["room_margin_mib"] = -1 if margin < 0 else min(margin, ROOM_MARGIN_MAX_MIB)
    out["output_caps"] = _clean_output_caps(opts.get("output_caps"))
    out["model_slots"] = _clean_model_slots(opts.get("model_slots"))
    out["model_preserve_thinking"] = _clean_model_preserve(opts.get("model_preserve_thinking"))
    out["thinking_budgets"] = _clean_thinking_budgets(opts.get("thinking_budgets"))
    out["sampling"] = _clean_sampling(opts.get("sampling"))
    from src.constants import MODEL_HOST_KV_POOL_MAX
    out["kv_pool_tokens"] = _clamped_int(opts.get("kv_pool_tokens"), MODEL_HOST_KV_POOL_MAX)
    out["cache_wait"] = opts.get("cache_wait") not in (False, "false", "off", "0")
    from src.constants import KV_ADMISSION_MAX_WAIT_MAX, KV_ADMISSION_MAX_WAIT_MIN
    wait = _clamped_int(opts.get("cache_wait_max_seconds"), KV_ADMISSION_MAX_WAIT_MAX)
    out["cache_wait_max_seconds"] = max(KV_ADMISSION_MAX_WAIT_MIN, wait) if wait else KV_ADMISSION_MAX_WAIT_DEFAULT
    return out


def _clamped_int(value: Any, high: int) -> int:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        number = 0
    return max(0, min(high, number))


def clean_reasoning_levels(raw: Any) -> List[str]:
    """Known host effort values, ladder order."""
    items = raw if isinstance(raw, (list, tuple)) else re.split(r"[\s,]+", str(raw or ""))
    wanted = {str(v or "").strip().lower() for v in items}
    return [v for v in HOST_REASONING_VALUES if v in wanted]


_OPTION_FOR_URL: Dict[Tuple[str, str, str], Tuple[float, Any]] = {}


def host_option_for_url(url: str, key: str) -> Any:
    """Option ``key`` of host serving ``url`` if non-default, else None. Never raises."""
    from src.constants import HOST_OPTION_CACHE_SECONDS
    try:
        default = DEFAULT_OPTIONS.get(key)
        ids = {ep_id: opts.get(key) for ep_id, opts in load_all_options().items()
               if (opts or {}).get(key) not in (None, default)}
        if not ids or not url:
            return None
        target = host_key(url)
        if not target:
            return None
        cache_key = (target, str(key), repr(sorted(ids.items(), key=lambda kv: kv[0])))
        hit = _OPTION_FOR_URL.get(cache_key)
        now = time.monotonic()
        if hit and now - hit[0] < HOST_OPTION_CACHE_SECONDS:
            return hit[1]
        found = None
        for ep in _endpoint_rows(ids):
            if host_key(getattr(ep, "base_url", "") or "") == target:
                found = ids.get(str(ep.id))
                break
        if len(_OPTION_FOR_URL) > 256:
            _OPTION_FOR_URL.clear()
        _OPTION_FOR_URL[cache_key] = (now, found)
        return found
    except Exception:
        logger.debug("host option lookup failed", exc_info=True)
    return None


def _clean_reasoning_defaults(raw: Any) -> Dict[str, str]:
    from src.models.reasoning_effort import THINKING_DEFAULT_CHOICES
    out: Dict[str, str] = {}
    if not isinstance(raw, dict):
        return out
    for mid, level in raw.items():
        mid, level = str(mid or "").strip(), str(level or "").strip().lower()
        if mid and level in THINKING_DEFAULT_CHOICES:
            out[mid] = level
        if len(out) >= MODEL_ALIAS_MAX_COUNT:
            break
    return out


def model_reasoning_defaults(ep_id: str) -> Dict[str, str]:
    """{model id: Thinking default} of endpoint."""
    return dict((load_all_options().get(str(ep_id or "")) or {}).get("reasoning_defaults") or {})


def set_model_reasoning_default(ep_id: str, model_id: str, level: str) -> Dict[str, str]:
    """Set or clear ("" / "default") model's Thinking default."""
    from src.models.reasoning_effort import THINKING_DEFAULT_CHOICES
    model_id = str(model_id or "").strip()
    if not model_id:
        raise ValueError("model is required")
    level = str(level or "").strip().lower()
    if level not in ("", "default", *THINKING_DEFAULT_CHOICES):
        raise ValueError(f"thinking default must be one of {', '.join(THINKING_DEFAULT_CHOICES)}")
    defaults = model_reasoning_defaults(ep_id)
    if level in ("", "default"):
        defaults.pop(model_id, None)
    else:
        defaults[model_id] = level
    return save_host_options(ep_id, {"reasoning_defaults": defaults}).get("reasoning_defaults") or {}


def _clean_output_caps(raw: Any) -> Dict[str, Any]:
    from src.constants import LOCAL_MAX_TOKENS_FLOOR, MODEL_OUTPUT_CAP_MAX, MODEL_OUTPUT_CAP_NONE
    out: Dict[str, Any] = {}
    if not isinstance(raw, dict):
        return out
    for mid, cap in raw.items():
        mid = str(mid or "").strip()
        if cap == MODEL_OUTPUT_CAP_NONE:
            if mid:
                out[mid] = MODEL_OUTPUT_CAP_NONE
            if len(out) >= MODEL_ALIAS_MAX_COUNT:
                break
            continue
        try:
            cap = int(cap or 0)
        except (TypeError, ValueError):
            cap = 0
        if mid and cap > 0:
            out[mid] = max(LOCAL_MAX_TOKENS_FLOOR, min(MODEL_OUTPUT_CAP_MAX, cap))
        if len(out) >= MODEL_ALIAS_MAX_COUNT:
            break
    return out


def model_output_caps(ep_id: str) -> Dict[str, Any]:
    """{model id: fixed Max output tokens or "none" (No cap)} of endpoint (absent = Auto)."""
    return dict((load_all_options().get(str(ep_id or "")) or {}).get("output_caps") or {})


def set_model_output_cap(ep_id: str, model_id: str, cap: Any) -> Dict[str, Any]:
    """Set a model's fixed Max output tokens, No cap ("none"), or clear it (0 / "" / "auto" = Auto)."""
    from src.constants import LOCAL_MAX_TOKENS_FLOOR, MODEL_OUTPUT_CAP_MAX, MODEL_OUTPUT_CAP_NONE
    model_id = str(model_id or "").strip()
    if not model_id:
        raise ValueError("model is required")
    text = str(cap if cap is not None else "").strip().lower()
    caps = model_output_caps(ep_id)
    if text in ("", "0", "auto"):
        caps.pop(model_id, None)
    elif text == MODEL_OUTPUT_CAP_NONE:
        caps[model_id] = MODEL_OUTPUT_CAP_NONE
    else:
        try:
            number = int(text)
        except ValueError:
            raise ValueError("max output tokens must be a whole number, Auto or none")
        if not LOCAL_MAX_TOKENS_FLOOR <= number <= MODEL_OUTPUT_CAP_MAX:
            raise ValueError(f"max output tokens must be {LOCAL_MAX_TOKENS_FLOOR}-{MODEL_OUTPUT_CAP_MAX}, Auto or none")
        caps[model_id] = number
    return save_host_options(ep_id, {"output_caps": caps}).get("output_caps") or {}


def _clean_model_slots(raw: Any) -> Dict[str, int]:
    from src.constants import MODEL_SLOTS_MAX
    out: Dict[str, int] = {}
    if not isinstance(raw, dict):
        return out
    for mid, n in raw.items():
        mid = str(mid or "").strip()
        try:
            n = int(n or 0)
        except (TypeError, ValueError):
            n = 0
        if mid and n > 0:
            out[mid] = min(MODEL_SLOTS_MAX, n)
        if len(out) >= MODEL_ALIAS_MAX_COUNT:
            break
    return out


def model_slot_overrides(ep_id: str) -> Dict[str, int]:
    """{model id: parallel slots} of endpoint (absent = host-reported)."""
    return dict((load_all_options().get(str(ep_id or "")) or {}).get("model_slots") or {})


def set_model_slots(ep_id: str, model_id: str, value: Any) -> Dict[str, int]:
    """Set a model's parallel slots, or clear it (0 / "" / "auto" = what the host reports)."""
    from src.constants import MODEL_SLOTS_MAX
    model_id = str(model_id or "").strip()
    if not model_id:
        raise ValueError("model is required")
    text = str(value if value is not None else "").strip().lower()
    slots = model_slot_overrides(ep_id)
    if text in ("", "0", "auto"):
        slots.pop(model_id, None)
    else:
        try:
            number = int(text)
        except ValueError:
            raise ValueError("parallel slots must be a whole number or Auto")
        if not 1 <= number <= MODEL_SLOTS_MAX:
            raise ValueError(f"parallel slots must be 1-{MODEL_SLOTS_MAX} or Auto")
        slots[model_id] = number
    return save_host_options(ep_id, {"model_slots": slots}).get("model_slots") or {}


def _clean_model_preserve(raw: Any) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for mid, v in (raw.items() if isinstance(raw, dict) else ()):
        mid, v = str(mid or "").strip(), str(v or "").strip().lower()
        if mid and v in ("on", "off"):
            out[mid] = v
        if len(out) >= MODEL_ALIAS_MAX_COUNT:
            break
    return out


def _clean_thinking_budgets(raw: Any) -> Dict[str, int]:
    from src.constants import LOCAL_MAX_TOKENS_FLOOR, MODEL_OUTPUT_CAP_MAX
    out: Dict[str, int] = {}
    for mid, n in (raw.items() if isinstance(raw, dict) else ()):
        mid = str(mid or "").strip()
        try:
            n = int(n or 0)
        except (TypeError, ValueError):
            n = 0
        if mid and n > 0:
            out[mid] = max(LOCAL_MAX_TOKENS_FLOOR, min(MODEL_OUTPUT_CAP_MAX, n))
        if len(out) >= MODEL_ALIAS_MAX_COUNT:
            break
    return out


def sampling_value(field: str, value: Any) -> Any:
    """A generation setting's checked value; ValueError when it is no number in range."""
    if field not in MODEL_SAMPLING_RANGES:
        raise ValueError(f"unknown generation setting: {field}")
    low, high, whole = MODEL_SAMPLING_RANGES[field]
    label = field.replace("_", " ")
    problem = ValueError(f"{label} must be a {'whole ' if whole else ''}number from {low:g} to {high:g}")
    if isinstance(value, bool):
        raise problem
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise problem from None
    if not low <= number <= high or (whole and number != int(number)):
        raise problem
    return int(number) if whole else number


def _clean_sampling(raw: Any) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for mid, fields in (raw.items() if isinstance(raw, dict) else ()):
        mid = str(mid or "").strip()
        clean = {}
        for field, value in (fields.items() if isinstance(fields, dict) else ()):
            try:
                clean[field] = sampling_value(field, value)
            except ValueError:
                continue
        if mid and clean:
            out[mid] = clean
        if len(out) >= MODEL_ALIAS_MAX_COUNT:
            break
    return out


def set_model_sampling(ep_id: str, model_id: str, fields: Any) -> Dict[str, Dict[str, Any]]:
    """Change a model's generation settings; None / "" clears a field (server's own), unnamed fields stay."""
    model_id = str(model_id or "").strip()
    if not model_id:
        raise ValueError("model is required")
    if not isinstance(fields, dict):
        raise ValueError("generation settings must be an object")
    current = dict((load_all_options().get(str(ep_id or "")) or {}).get("sampling") or {})
    values = dict(current.get(model_id) or {})
    for field, value in fields.items():
        if field in MODEL_SAMPLING_RANGES and (value is None or value == ""):
            values.pop(field, None)
        else:
            values[field] = sampling_value(field, value)
    if values:
        current[model_id] = values
    else:
        current.pop(model_id, None)
    return save_host_options(ep_id, {"sampling": current}).get("sampling") or {}


def model_sampling_for_url(url: str, model: str) -> Dict[str, Any]:
    """The generation settings of ``model`` on ``url``'s host (a copy); {} = all server's own."""
    found = host_option_for_url(url, "sampling") if url and model else None
    return dict(found.get(str(model)) or {}) if isinstance(found, dict) else {}


def set_model_preserve_thinking(ep_id: str, model_id: str, value: Any) -> Dict[str, str]:
    """Set a model's Keep earlier thinking ("on" / "off"), or clear it ("" / "auto" = the host's choice)."""
    model_id = str(model_id or "").strip()
    if not model_id:
        raise ValueError("model is required")
    text = str(value if value is not None else "").strip().lower()
    if text not in PRESERVE_THINKING_CHOICES and text != "":
        raise ValueError(f"keep earlier thinking must be one of {', '.join(PRESERVE_THINKING_CHOICES)}")
    current = dict((load_all_options().get(str(ep_id or "")) or {}).get("model_preserve_thinking") or {})
    if text in ("", "auto"):
        current.pop(model_id, None)
    else:
        current[model_id] = text
    return save_host_options(ep_id, {"model_preserve_thinking": current}).get("model_preserve_thinking") or {}


def set_model_thinking_budget(ep_id: str, model_id: str, value: Any) -> Dict[str, int]:
    """Set a model's thinking budget cap, or clear it (0 / "" / "auto" = Auto from the output cap)."""
    from src.constants import LOCAL_MAX_TOKENS_FLOOR, MODEL_OUTPUT_CAP_MAX
    model_id = str(model_id or "").strip()
    if not model_id:
        raise ValueError("model is required")
    text = str(value if value is not None else "").strip().lower()
    current = dict((load_all_options().get(str(ep_id or "")) or {}).get("thinking_budgets") or {})
    if text in ("", "0", "auto"):
        current.pop(model_id, None)
    else:
        try:
            number = int(text)
        except ValueError:
            raise ValueError("thinking budget must be a whole number or Auto")
        if not LOCAL_MAX_TOKENS_FLOOR <= number <= MODEL_OUTPUT_CAP_MAX:
            raise ValueError(f"thinking budget must be {LOCAL_MAX_TOKENS_FLOOR}-{MODEL_OUTPUT_CAP_MAX} or Auto")
        current[model_id] = number
    return save_host_options(ep_id, {"thinking_budgets": current}).get("thinking_budgets") or {}


def model_preserve_thinking_for_url(url: str, model: str) -> Optional[bool]:
    """The model tab's Keep earlier thinking for ``model`` on ``url``'s host; None = not set (host choice)."""
    found = host_option_for_url(url, "model_preserve_thinking") if url and model else None
    v = found.get(str(model)) if isinstance(found, dict) else None
    return None if v is None else v == "on"


def model_thinking_budget_for_url(url: str, model: str) -> int:
    """The model tab's thinking budget for ``model`` on ``url``'s host; 0 = Auto."""
    found = host_option_for_url(url, "thinking_budgets") if url and model else None
    try:
        return int(found.get(str(model)) or 0) if isinstance(found, dict) else 0
    except (TypeError, ValueError):
        return 0


def _server_lanes(url: str, model: str) -> Optional[int]:
    """A server-profile model's own concurrent requests (its NInfer lanes; last view), else None."""
    try:
        n = cached_model_setting_for_url(url, model, "concurrency")
    except Exception:
        return None
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else None


def model_slots_for_url(url: str, model: Optional[str] = None) -> int:
    """the Models window parallel slots for ``model`` on ``url``'s host; 0 = ask the host.

    A model with its own server settings (NInfer catalogue): its concurrent requests, one setting for both
    (an old Parallel slots override is ignored). No model: the smallest override set on that host (never
    over-admits). Never raises."""
    if url and model:
        lanes = _server_lanes(url, str(model))
        if lanes:
            return lanes
    found = host_option_for_url(url, "model_slots") if url else None
    if not isinstance(found, dict) or not found:
        return 0
    try:
        if model:
            return int(found.get(str(model)) or 0)
        vals = [int(v) for m, v in found.items() if int(v or 0) > 0 and not _server_lanes(url, str(m))]
        return min(vals) if vals else 0
    except (TypeError, ValueError):
        return 0


def _clean_aliases(raw: Any) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not isinstance(raw, dict):
        return out
    for mid, name in raw.items():
        mid = str(mid or "").strip()
        name = " ".join(str(name or "").split())[:MODEL_ALIAS_MAX_CHARS]
        if mid and name and name != mid:
            out[mid] = name
        if len(out) >= MODEL_ALIAS_MAX_COUNT:
            break
    return out


def model_aliases(ep_id: str) -> Dict[str, str]:
    """{model id: alias} of endpoint."""
    return dict((load_all_options().get(str(ep_id or "")) or {}).get("aliases") or {})


def set_model_alias(ep_id: str, model_id: str, alias: str) -> Dict[str, str]:
    """Set or clear (empty ``alias``) model display name."""
    model_id = str(model_id or "").strip()
    if not model_id:
        raise ValueError("model is required")
    aliases = model_aliases(ep_id)
    name = " ".join(str(alias or "").split())[:MODEL_ALIAS_MAX_CHARS]
    if name and name != model_id:
        aliases[model_id] = name
    else:
        aliases.pop(model_id, None)
    return save_host_options(ep_id, {"aliases": aliases}).get("aliases") or {}


def save_host_options(ep_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
    """Merge ``updates`` into host options. ValueError on bad value."""
    if "runtime" in updates and str(updates["runtime"] or "auto").strip().lower() not in RUNTIMES:
        raise ValueError(f"runtime must be one of {', '.join(RUNTIMES)}")
    if "preserve_thinking" in updates and str(updates["preserve_thinking"] or "auto").strip().lower() not in PRESERVE_THINKING_CHOICES:
        raise ValueError(f"preserve_thinking must be one of {', '.join(PRESERVE_THINKING_CHOICES)}")
    if "qwen_route_thinking" in updates and str(updates["qwen_route_thinking"] or "auto").strip().lower() not in QWEN_ROUTE_THINKING_MODES:
        raise ValueError(f"qwen_route_thinking must be one of {', '.join(QWEN_ROUTE_THINKING_MODES)}")
    env = updates.get("api_key_env")
    if env not in (None, "") and not valid_env_name(str(env).strip()):
        raise ValueError(f"The token variable must be {ENV_NAME_RULE}.")
    from core.atomic_io import atomic_write_json
    with _opts_lock:
        current = load_all_options()
        merged = _clean_options({**current.get(str(ep_id), DEFAULT_OPTIONS),
                                 **{k: v for k, v in updates.items() if k in DEFAULT_OPTIONS}})
        current[str(ep_id)] = merged
        _write_options(current, atomic_write_json)
    invalidate(ep_id)
    _NO_RUNTIME_CONTROL.pop(str(ep_id), None)
    return dict(merged)


def forget_host(ep_id: str) -> None:
    """Drop deleted endpoint's options and cached status."""
    from core.atomic_io import atomic_write_json
    with _opts_lock:
        current = load_all_options()
        if current.pop(str(ep_id), None) is not None:
            _write_options(current, atomic_write_json)
    invalidate(ep_id)
    from src.models import autofit, presets
    autofit.forget(ep_id)
    presets.forget_host(ep_id)


def _write_options(hosts: Dict[str, Dict[str, Any]], writer) -> None:
    global _opts_cache
    folder = os.path.dirname(MODEL_HOSTS_FILE)
    if folder:
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            pass
    writer(MODEL_HOSTS_FILE, {"hosts": hosts}, indent=2)
    _opts_cache = (-1.0, {})
    _OPTION_FOR_URL.clear()


# ── tokens ────────────────────────────────────────────────────────────────

def env_api_key(ep_id: str) -> Optional[str]:
    """Token from host env var, when named and set."""
    name = host_options(ep_id).get("api_key_env") or ""
    if not valid_env_name(name):
        return None
    value = (os.environ.get(name) or "").strip()
    return value or None


def key_source(ep: Any) -> Dict[str, Any]:
    """Token source, no token: {"source", "env", "env_present"}."""
    opts = host_options(getattr(ep, "id", ""))
    env = opts.get("api_key_env") or ""
    present = bool(env and (os.environ.get(env) or "").strip())
    if (getattr(ep, "api_key", None) or "").strip():
        source = "stored"
    elif env and present:
        source = "env"
    else:
        source = "none"
    return {"source": source, "env": env, "env_present": present}


def host_api_key(ep: Any) -> Optional[str]:
    stored = (getattr(ep, "api_key", None) or "").strip()
    return stored or env_api_key(getattr(ep, "id", ""))


def mask_secrets(text: Any, secrets: Iterable[Optional[str]]) -> str:
    """``text`` with secrets replaced by ***."""
    out = str(text or "")
    for secret in secrets:
        if secret and len(secret) >= 4:
            out = out.replace(secret, "***")
    return out


# ── URLs ──────────────────────────────────────────────────────────────────

def host_root(url: str) -> str:
    """Server root of endpoint URL."""
    from src.models.endpoints import normalize_base
    base = normalize_base(url or "")
    if "/v1" in base:
        base = base.split("/v1", 1)[0]
    for suffix in ("/api",):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    return base.rstrip("/")


def host_key(url: str) -> str:
    """scheme://host:port of endpoint URL, for host matching."""
    try:
        parsed = urlparse(host_root(url))
    except ValueError:
        return ""
    if not parsed.scheme or not parsed.hostname:
        return ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return f"{parsed.scheme}://{parsed.hostname.lower()}:{port}{parsed.path.rstrip('/')}"


# ── HTTP ──────────────────────────────────────────────────────────────────

def _make_client(timeout: float) -> httpx.AsyncClient:
    """HTTP client for probes / actions (tests mock transport)."""
    return httpx.AsyncClient(timeout=timeout, follow_redirects=False)


class Unreachable(Exception):
    """Host didn't answer: ``state`` "down" or "waking"."""

    def __init__(self, state: str, detail: str):
        super().__init__(detail)
        self.state = state
        self.detail = detail


class ActionError(Exception):
    """Load / unload refused or unsupported (``supported`` False)."""

    def __init__(self, message: str, *, supported: bool = True, status: int = 400):
        super().__init__(message)
        self.supported = supported
        self.status = status


def _headers(api_key: Optional[str]) -> Dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def probe_headers(url: str) -> Dict[str, str]:
    """Probe auth header for host serving ``url``; {} without. Never raises."""
    try:
        target = host_key(url or "")
        if not target:
            return {}
        for ep in _endpoint_rows():
            if host_key(getattr(ep, "base_url", "") or "") == target:
                key = host_api_key(ep)
                if key:
                    return _headers(key)
    except Exception:
        logger.debug("probe header lookup failed", exc_info=True)
    return {}


_WAKING_WORDS = ("wak", "sleep", "starting", "boot", "resum")


async def _request(client: httpx.AsyncClient, method: str, url: str, headers: Dict[str, str],
                   **kw) -> httpx.Response:
    try:
        return await client.request(method, url, headers=headers, **kw)
    except httpx.ConnectTimeout:
        raise Unreachable("down", "no answer (connection timed out)")
    except (httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout):
        raise Unreachable("waking", "connected, no answer yet (asleep or starting)")
    except httpx.ConnectError:
        raise Unreachable("down", "connection refused")
    except httpx.HTTPError as exc:
        raise Unreachable("down", type(exc).__name__)


async def _get_json(client, url, headers) -> Tuple[int, Any, str]:
    resp = await _request(client, "GET", url, headers)
    text = resp.text or ""
    try:
        data = resp.json()
    except ValueError:
        data = None
    return resp.status_code, data, text


def _is_error_body(data: Any) -> bool:
    """LM Studio and some proxies answer unknown paths 200 + {"error"}."""
    return isinstance(data, dict) and "error" in data and len(data) <= 2


def _int(value: Any) -> Optional[int]:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _model(mid: str, **kw) -> Dict[str, Any]:
    entry = {"id": mid, "loaded": None, "state": None, "context_length": None,
             "max_context_length": None, "type": None, "instances": []}
    entry.update({k: v for k, v in kw.items() if v is not None})
    return entry


# ── runtime adapters ──────────────────────────────────────────────────────

class _Adapter:
    name = "openai"
    can_load = False
    can_unload = False

    async def detect(self, client, root, headers, cache) -> Optional[dict]:
        return None

    async def status(self, client, root, headers, info) -> Dict[str, Any]:
        raise NotImplementedError

    def capabilities(self, info) -> Dict[str, bool]:
        return {"load": self.can_load, "unload": self.can_unload,
                "switch": self.can_load and self.can_unload}

    async def load(self, client, root, headers, info, model) -> Dict[str, Any]:
        raise ActionError(f"{RUNTIME_LABELS.get(self.name, self.name)} has no API to load a model.", supported=False)

    async def unload(self, client, root, headers, info, model) -> Dict[str, Any]:
        raise ActionError(f"{RUNTIME_LABELS.get(self.name, self.name)} has no API to unload a model.", supported=False)


async def _cached_get(cache, client, url, headers):
    if url not in cache:
        try:
            cache[url] = await _get_json(client, url, headers)
        except Unreachable:
            cache[url] = (0, None, "")
    return cache[url]


async def _openai_models(client, root, headers) -> List[Dict[str, Any]]:
    status, data, _text = await _get_json(client, f"{root}/v1/models", headers)
    if status != 200 or not isinstance(data, dict):
        return []
    out = []
    for item in data.get("data") or []:
        if isinstance(item, dict) and item.get("id"):
            out.append(_model(str(item["id"]), max_context_length=_int(item.get("max_model_len"))))
    return out


class OpenAIAdapter(_Adapter):
    name = "openai"

    async def status(self, client, root, headers, info):
        return {"models": await _openai_models(client, root, headers)}


_PARALLEL_KEYS = ("parallel", "n_parallel", "num_parallel", "max_parallel",
                  "max_concurrent_predictions", "maxConcurrentPredictions", "parallel_slots")


class LMStudioAdapter(_Adapter):
    name = "lmstudio"

    async def detect(self, client, root, headers, cache):
        status, data, _ = await _cached_get(cache, client, f"{root}/api/v1/models", headers)
        if status == 200 and isinstance(data, dict) and isinstance(data.get("models"), list) \
                and all(isinstance(m, dict) and "key" in m for m in data["models"][:5]):
            return {"api": "v1"}
        status, data, _ = await _cached_get(cache, client, f"{root}/api/v0/models", headers)
        if status == 200 and isinstance(data, dict) and isinstance(data.get("data"), list) \
                and any(isinstance(m, dict) and "state" in m for m in data["data"][:5]):
            return {"api": "v0"}
        return None

    def capabilities(self, info):
        rest = (info or {}).get("api") == "v1"
        return {"load": rest, "unload": rest, "switch": rest}

    async def status(self, client, root, headers, info):
        if (info or {}).get("api") == "v1":
            status, data, _ = await _get_json(client, f"{root}/api/v1/models", headers)
            if status == 200 and isinstance(data, dict) and isinstance(data.get("models"), list):
                return self._from_v1(data["models"])
        status, data, _ = await _get_json(client, f"{root}/api/v0/models", headers)
        if status == 200 and isinstance(data, dict) and isinstance(data.get("data"), list):
            return self._from_v0(data["data"])
        return {"models": await _openai_models(client, root, headers)}

    @staticmethod
    def _from_v1(items):
        models, slots_total = [], None
        for item in items:
            if not isinstance(item, dict) or not item.get("key"):
                continue
            instances = [i for i in (item.get("loaded_instances") or []) if isinstance(i, dict)]
            ctx = None
            for inst in instances:
                cfg = inst.get("config") if isinstance(inst.get("config"), dict) else {}
                ctx = ctx or _int(cfg.get("context_length") or cfg.get("contextLength"))
                for key in _PARALLEL_KEYS:
                    n = _int(cfg.get(key))
                    if n:
                        slots_total = (slots_total or 0) + n
                        break
            models.append(_model(
                str(item["key"]), loaded=bool(instances), state="loaded" if instances else "not-loaded",
                context_length=ctx, max_context_length=_int(item.get("max_context_length")),
                type=item.get("type"), display=item.get("display_name"),
                instances=[str(i.get("id") or item["key"]) for i in instances]))
        out: Dict[str, Any] = {"models": models}
        if slots_total:
            out["slots"] = {"total": slots_total, "busy": None, "source": "LM Studio parallel setting"}
        return out

    @staticmethod
    def _from_v0(items):
        models = []
        for item in items:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            state = str(item.get("state") or "") or None
            models.append(_model(
                str(item["id"]), loaded=state == "loaded", state=state,
                context_length=_int(item.get("loaded_context_length")),
                max_context_length=_int(item.get("max_context_length")), type=item.get("type")))
        return {"models": models}

    async def load(self, client, root, headers, info, model):
        if (info or {}).get("api") != "v1":
            raise ActionError("This LM Studio has no load API (update LM Studio for REST /api/v1); "
                              "it loads a model on its first request.", supported=False)
        resp = await _request(client, "POST", f"{root}/api/v1/models/load", headers, json={"model": model})
        _raise_for(resp, "load")
        return {"ok": True}

    async def unload(self, client, root, headers, info, model):
        if (info or {}).get("api") != "v1":
            raise ActionError("This LM Studio has no unload API (update LM Studio for REST /api/v1).",
                              supported=False)
        _st, data, _ = await _get_json(client, f"{root}/api/v1/models", headers)
        current = self._from_v1((data or {}).get("models") or [] if isinstance(data, dict) else [])
        instances = [i for m in current["models"] if m["id"] == model for i in m["instances"]] or [model]
        for inst in instances:
            resp = await _request(client, "POST", f"{root}/api/v1/models/unload", headers,
                                  json={"instance_id": inst})
            _raise_for(resp, "unload")
        return {"ok": True, "instances": len(instances)}


class LlamaCppAdapter(_Adapter):
    """llama.cpp ``llama-server``: ``/props``, ``/slots``, ``/health``; router mode loads."""
    name = "llamacpp"

    async def detect(self, client, root, headers, cache):
        status, data, _ = await _cached_get(cache, client, f"{root}/props", headers)
        props = isinstance(data, dict) and not _is_error_body(data) and (
            "default_generation_settings" in data or "total_slots" in data or "model_path" in data)
        status_m, models, _ = await _cached_get(cache, client, f"{root}/models", headers)
        router = (status_m == 200 and isinstance(models, dict) and isinstance(models.get("data"), list)
                  and any(isinstance(m, dict) and isinstance(m.get("status"), dict) for m in models["data"][:10]))
        status_r, running, _ = await _cached_get(cache, client, f"{root}/running", headers)
        swap = status_r == 200 and isinstance(running, dict) and isinstance(running.get("running"), list)
        if props or router or swap:
            return {"router": router, "swap": swap}
        return None

    def capabilities(self, info):
        info = info or {}
        router, swap = bool(info.get("router")), bool(info.get("swap"))
        return {"load": router, "unload": router or swap, "switch": router}

    async def status(self, client, root, headers, info):
        info = info or {}
        out: Dict[str, Any] = {}
        n_ctx, total = None, None
        status, props, _ = await _get_json(client, f"{root}/props", headers)
        if status == 200 and isinstance(props, dict) and not _is_error_body(props):
            dgs = props.get("default_generation_settings") or {}
            n_ctx = _int(dgs.get("n_ctx") if isinstance(dgs, dict) else None) or _int(props.get("n_ctx"))
            total = _int(props.get("total_slots"))
        status_s, slots, _ = await _get_json(client, f"{root}/slots", headers)
        if status_s == 200 and isinstance(slots, list) and slots:
            busy = sum(1 for s in slots if isinstance(s, dict) and s.get("is_processing"))
            out["slots"] = {"total": len(slots), "busy": busy, "source": "llama.cpp /slots"}
            n_ctx = n_ctx or _int(slots[0].get("n_ctx") if isinstance(slots[0], dict) else None)
        elif total:
            out["slots"] = {"total": total, "busy": None, "source": "llama.cpp /props"}
        status_h, health, _ = await _get_json(client, f"{root}/health", headers)
        loading = status_h == 503
        if info.get("router"):
            _st, data, _ = await _get_json(client, f"{root}/models", headers)
            models = []
            for item in (data or {}).get("data") or [] if isinstance(data, dict) else []:
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                value = str(((item.get("status") or {}).get("value")) or "")
                models.append(_model(str(item["id"]), loaded=value == "loaded",
                                     state={"unloaded": "not-loaded"}.get(value, value or None)))
            out["models"] = models
        elif info.get("swap"):
            _st, running, _ = await _get_json(client, f"{root}/running", headers)
            live = {str(r.get("model")): str(r.get("state") or "") for r in (running or {}).get("running") or []
                    if isinstance(r, dict) and r.get("model")}
            models = await _openai_models(client, root, headers)
            for m in models:
                m["loaded"] = live.get(m["id"]) == "ready"
                m["state"] = "loaded" if m["loaded"] else ("loading" if m["id"] in live else "not-loaded")
            out["models"] = models
        else:
            models = await _openai_models(client, root, headers)
            for m in models:
                m["loaded"] = not loading
                m["state"] = "loading" if loading else "loaded"
                m["context_length"] = n_ctx
            out["models"] = models
        if loading:
            out["loading"] = True
        return out

    async def load(self, client, root, headers, info, model):
        if not (info or {}).get("router"):
            raise ActionError("This llama.cpp server serves one fixed model (no router mode).", supported=False)
        resp = await _request(client, "POST", f"{root}/models/load", headers, json={"model": model})
        _raise_for(resp, "load")
        return {"ok": True}

    async def unload(self, client, root, headers, info, model):
        info = info or {}
        if info.get("router"):
            resp = await _request(client, "POST", f"{root}/models/unload", headers, json={"model": model})
            _raise_for(resp, "unload")
            return {"ok": True}
        if info.get("swap"):
            resp = await _request(client, "GET", f"{root}/unload", headers)
            _raise_for(resp, "unload")
            return {"ok": True, "all": True}
        raise ActionError("This llama.cpp server serves one fixed model (no router mode).", supported=False)


class OllamaAdapter(_Adapter):
    """Ollama: ``/api/tags``, ``/api/ps``; load = empty generate, unload = ``keep_alive: 0``."""
    name = "ollama"
    can_load = True
    can_unload = True

    async def detect(self, client, root, headers, cache):
        status, data, _ = await _cached_get(cache, client, f"{root}/api/ps", headers)
        if status == 200 and isinstance(data, dict) and isinstance(data.get("models"), list) and not _is_error_body(data):
            return {}
        status, data, _ = await _cached_get(cache, client, f"{root}/api/version", headers)
        if status == 200 and isinstance(data, dict) and "version" in data and len(data) <= 3:
            return {}
        return None

    async def status(self, client, root, headers, info):
        _st, ps, _ = await _get_json(client, f"{root}/api/ps", headers)
        loaded = {}
        for item in (ps or {}).get("models") or [] if isinstance(ps, dict) else []:
            if isinstance(item, dict) and (item.get("name") or item.get("model")):
                loaded[str(item.get("name") or item.get("model"))] = item
        _st, tags, _ = await _get_json(client, f"{root}/api/tags", headers)
        names = [str(t.get("name") or t.get("model")) for t in (tags or {}).get("models") or []
                 if isinstance(tags, dict) and isinstance(t, dict) and (t.get("name") or t.get("model"))]
        for name in loaded:
            if name not in names:
                names.append(name)
        models = []
        for name in names:
            live = loaded.get(name)
            models.append(_model(name, loaded=live is not None, state="loaded" if live else "not-loaded",
                                 context_length=_int((live or {}).get("context_length"))))
        return {"models": models}

    async def load(self, client, root, headers, info, model):
        resp = await _request(client, "POST", f"{root}/api/generate", headers,
                              json={"model": model, "keep_alive": "10m"})
        _raise_for(resp, "load")
        return {"ok": True}

    async def unload(self, client, root, headers, info, model):
        resp = await _request(client, "POST", f"{root}/api/generate", headers,
                              json={"model": model, "keep_alive": 0})
        _raise_for(resp, "unload")
        return {"ok": True}


_METRIC_RE = re.compile(r"^(vllm:num_requests_(?:running|waiting))(?:\{[^}]*\})?\s+([0-9.eE+-]+)\s*$", re.M)


class VLLMAdapter(_Adapter):
    """Fixed model."""
    name = "vllm"

    async def detect(self, client, root, headers, cache):
        status, _data, text = await _cached_get(cache, client, f"{root}/metrics", headers)
        if status == 200 and "vllm:" in (text or ""):
            return {}
        return None

    async def status(self, client, root, headers, info):
        models = await _openai_models(client, root, headers)
        for m in models:
            m["loaded"], m["state"] = True, "loaded"
            m["context_length"] = m.get("max_context_length")
        out: Dict[str, Any] = {"models": models}
        try:
            resp = await _request(client, "GET", f"{root}/metrics", headers)
            text = resp.text if resp.status_code == 200 else ""
        except Unreachable:
            text = ""
        sums = {"vllm:num_requests_running": 0.0, "vllm:num_requests_waiting": 0.0}
        seen = False
        for name, value in _METRIC_RE.findall(text or ""):
            try:
                sums[name] += float(value)
                seen = True
            except ValueError:
                pass
        if seen:
            out["slots"] = {"total": None, "busy": int(sums["vllm:num_requests_running"]),
                            "waiting": int(sums["vllm:num_requests_waiting"]), "source": "vLLM /metrics"}
        return out


NINFER_UNLOAD_NEEDS_CONTROL = ("NInfer unloads by stopping its runtime, which needs the NInfer "
                               "control endpoint: set Control port and Token.")


def _ninfer_loading(status: int, data: Any) -> bool:
    """NInfer-all warmup answer: 503 ``{"error": {"code": "model_loading"}}`` on every route."""
    err = data.get("error") if isinstance(data, dict) else None
    return status == 503 and isinstance(err, dict) and err.get("code") == "model_loading"


def ninfer_lanes_from(props: Any = None, load: Any = None) -> Optional[int]:
    """None when neither answered."""
    for raw in ((props or {}).get("total_slots") if isinstance(props, dict) else None,
                ((load or {}).get("capacity") or {}).get("max_concurrency") if isinstance(load, dict) else None):
        n = _int(raw)
        if n:
            return n
    return None


def ninfer_busy_from(load: Any) -> Optional[int]:
    """None when unread."""
    req = (load or {}).get("requests") if isinstance(load, dict) else None
    v = req.get("running") if isinstance(req, dict) else None
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


_NINFER_MODEL_STATES = {"loaded": (True, "loaded"), "sleeping": (True, "sleeping"),
                        "loading": (False, "loading"), "unloading": (False, "unloading"),
                        "unloaded": (False, "not-loaded")}


class NinferAdapter(_Adapter):
    """NInfer-all, OpenAI server; one model or a router catalogue.

    Unload = stop the runtime via control endpoint; ``info["control"]`` set by caller.
    """
    name = "ninfer"

    def capabilities(self, info):
        return {"load": False, "unload": bool((info or {}).get("control")), "switch": False}

    async def unload(self, client, root, headers, info, model):
        raise ActionError(NINFER_UNLOAD_NEEDS_CONTROL, supported=False)

    async def detect(self, client, root, headers, cache):
        status, data, _ = await _cached_get(cache, client, f"{root}/v1/models", headers)
        if _ninfer_loading(status, data):
            return {}
        if status == 200 and isinstance(data, dict) and any(
                isinstance(m, dict) and str(m.get("owned_by") or "").lower() == "ninfer"
                for m in (data.get("data") or [])[:5]):
            return {}
        return None

    async def status(self, client, root, headers, info):
        """A router list (rows with ``status``) stands in for ``/health``"""
        out: Dict[str, Any] = {}
        seed = (info or {}).get("_models_seed")
        st_m, data = seed if seed else (await _get_json(client, f"{root}/v1/models", headers))[:2]
        rows = [m for m in ((data or {}).get("data") or [] if isinstance(data, dict) else [])
                if isinstance(m, dict) and m.get("id")]
        routed = st_m == 200 and bool(rows) and all(isinstance(m.get("status"), dict) for m in rows)
        loading = _ninfer_loading(st_m, data)
        if routed:
            ready = True
        else:
            status_h, health, _ = await _get_json(client, f"{root}/health", headers)
            loading = loading or _ninfer_loading(status_h, health)
            ready = status_h == 200
        if loading:
            out["loading"] = True
        per_model: Dict[str, Dict[str, Any]] = {}
        if ready:
            targets = [str(m["id"]) for m in rows if (m.get("status") or {}).get("value") == "loaded"] \
                if routed else [""]
            for key in targets:
                per_model[key] = await _ninfer_lanes(client, root, headers, key)
        models = []
        for item in rows:
            ctx = _int(item.get("context_window")) or _int(item.get("max_model_len"))
            value = (item.get("status") or {}).get("value") if isinstance(item.get("status"), dict) else None
            loaded, state = _NINFER_MODEL_STATES.get(value, (ready, "loaded" if ready else "not-loaded"))
            if not ready:
                loaded, state = False, ("loading" if out.get("loading") else "not-loaded")
            lanes = per_model.get(str(item["id"])) or (per_model.get("") if len(rows) == 1 else None)
            if ctx is None and loaded and lanes:
                ctx = lanes.get("n_ctx")
            entry = _model(str(item["id"]), loaded=loaded, state=state, context_length=ctx, max_context_length=ctx)
            mods = item.get("modalities")
            if isinstance(mods, dict) and isinstance(mods.get("vision"), bool):
                entry["vision"] = mods["vision"]
            if lanes and lanes.get("total"):
                entry["slots"] = {k: lanes[k] for k in ("total", "busy", "source") if lanes.get(k) is not None}
            models.append(entry)
        out["models"] = models
        read = [v for v in per_model.values() if v.get("total")]
        if read:
            total = sum(v["total"] for v in read)
            busy = [v["busy"] for v in read if v.get("busy") is not None]
            out["slots"] = {"total": total, "busy": min(total, sum(busy)) if busy else None,
                            "source": read[0]["source"]}
            waiting = sum(v.get("waiting") or 0 for v in read)
            if waiting > 0:
                out["slots"]["waiting"] = waiting
        return out


_NINFER_PROPS: Dict[Tuple[str, str], Tuple[int, Optional[int]]] = {}


async def _ninfer_lanes(client, root: str, headers: Dict[str, str], model: str = "") -> Dict[str, Any]:
    """``/props?model=`` (remembered per model) only when the load answer has no lanes."""
    from urllib.parse import quote
    q = f"?model={quote(model, safe='')}" if model else ""
    st, load, _ = await _get_json(client, f"{root}/v1/load{q}", headers)
    load = load if st == 200 and isinstance(load, dict) else None
    lanes, source = ninfer_lanes_from(None, load), "NInfer /v1/load"
    n_ctx = _int(((load or {}).get("capacity") or {}).get("max_context")) if load else None
    if not lanes:
        hit = _NINFER_PROPS.get((root, model))
        if hit is None:
            sp, props, _ = await _get_json(client, f"{root}/props{q}", headers)
            if sp == 200 and isinstance(props, dict) and ninfer_lanes_from(props):
                hit = (ninfer_lanes_from(props), _int((props.get("default_generation_settings") or {}).get("n_ctx")))
                _NINFER_PROPS[(root, model)] = hit
        if hit:
            lanes, source, n_ctx = hit[0], "NInfer /props", n_ctx or hit[1]
    busy = ninfer_busy_from(load)
    waiting = ((load or {}).get("requests") or {}).get("waiting") if load else None
    return {"total": lanes, "busy": min(lanes, busy) if lanes and busy is not None else None, "source": source,
            "waiting": waiting if isinstance(waiting, int) and not isinstance(waiting, bool) else None,
            "n_ctx": n_ctx}


ADAPTERS: Dict[str, _Adapter] = {
    "lmstudio": LMStudioAdapter(),
    "ninfer": NinferAdapter(),
    "ollama": OllamaAdapter(),
    "llamacpp": LlamaCppAdapter(),
    "vllm": VLLMAdapter(),
    "openai": OpenAIAdapter(),
}
_DETECT_ORDER = ("ninfer", "lmstudio", "ollama", "llamacpp", "vllm")


def _raise_for(resp: httpx.Response, what: str) -> None:
    if resp.status_code in (404, 405, 501):
        raise ActionError(f"The host has no {what} API here (HTTP {resp.status_code}).", supported=False)
    if resp.status_code >= 400:
        detail = ""
        try:
            data = resp.json()
            err = data.get("error") if isinstance(data, dict) else None
            detail = (err.get("message") if isinstance(err, dict) else err) or data.get("detail") or ""
        except Exception:
            detail = (resp.text or "")[:160]
        raise ActionError(f"The host refused to {what} (HTTP {resp.status_code}){': ' + str(detail)[:160] if detail else ''}.",
                          status=resp.status_code)
    try:
        data = resp.json()
    except ValueError:
        return
    if _is_error_body(data):
        err = data.get("error")
        message = err.get("message") if isinstance(err, dict) else err
        raise ActionError(f"The host refused to {what}: {str(message)[:160]}.")


# ── probe ─────────────────────────────────────────────────────────────────

_RUNTIME_CACHE: Dict[str, Tuple[float, str, dict]] = {}


async def detect_runtime(client, root, headers, *, force: bool = False,
                         only: Optional[str] = None,
                         seed: Optional[Dict[str, Any]] = None) -> Tuple[str, dict]:
    """(runtime, info) at ``root``, cached. ``only`` = admin-set runtime."""
    now = time.monotonic()
    ckey = f"{root}#{only or ''}"
    cached = _RUNTIME_CACHE.get(ckey)
    if cached and cached[0] > now and not force:
        return cached[1], dict(cached[2])
    cache: Dict[str, Any] = dict(seed or {})
    found: Tuple[str, dict] = ("openai", {})
    if only:
        found = (only, await ADAPTERS[only].detect(client, root, headers, cache) or {})
    else:
        for name in _DETECT_ORDER:
            info = await ADAPTERS[name].detect(client, root, headers, cache)
            if info is not None:
                found = (name, info)
                break
    _RUNTIME_CACHE[ckey] = (now + MODEL_HOST_RUNTIME_TTL_SECONDS, found[0], dict(found[1]))
    return found[0], dict(found[1])


def _problem(status: Dict[str, Any]) -> Optional[Dict[str, str]]:
    state = status.get("state")
    if state == "down":
        return {"state": "down", "text": f"{status.get('name') or 'Host'} is down: {status.get('error') or 'no answer'}"}
    if state == "error":
        return {"state": "error", "text": f"{status.get('name') or 'Host'}: {status.get('error') or 'error'}"}
    if state == "waking":
        return {"state": "waking", "text": f"{status.get('name') or 'Host'} is asleep or starting; the first answer will be slow"}
    if status.get("full"):
        slots = status.get("slots") or {}
        return {"state": "full", "text": f"{status.get('name') or 'Host'} is busy: "
                                         f"{slots.get('busy')}/{slots.get('total')} slots in use"}
    return None


async def probe_host(base_url: str, api_key: Optional[str] = None, *, runtime: str = "auto",
                     wake_proxy: bool = False, name: str = "", timeout: Optional[float] = None,
                     force_detect: bool = False, control: bool = False) -> Dict[str, Any]:
    """One live host probe. Never raises; token never in result.

    ``control``: host's NInfer control endpoint can stop the runtime (unload).
    """
    root = host_root(base_url)
    headers = _headers(api_key)
    timeout = float(timeout or MODEL_HOST_PROBE_TIMEOUT_SECONDS)
    out: Dict[str, Any] = {
        "name": name, "root": root, "state": "unknown", "latency_ms": None, "runtime": None,
        "runtime_source": None, "models": [], "loaded": [], "slots": {"total": None, "busy": None, "source": ""},
        "full": False, "loading": False, "wake": None, "capabilities": {"load": False, "unload": False, "switch": False},
        "error": None, "checked_at": time.time(),
    }
    if not root:
        out.update(state="down", error="no address")
        out["problem"] = _problem(out)
        return out
    started = time.monotonic()
    try:
        async with _make_client(timeout) as client:
            resp = await _request(client, "GET", f"{root}/v1/models", headers)
            out["latency_ms"] = round((time.monotonic() - started) * 1000)
            body = (resp.text or "")[:400].lower()
            if resp.status_code in (401, 403):
                out.update(state="error", error=f"the host refused the token (HTTP {resp.status_code})")
            elif resp.status_code in (502, 503, 504) and any(w in body for w in _WAKING_WORDS):
                out.update(state="waking", wake="waking", error=f"waking (HTTP {resp.status_code})")
            elif resp.status_code >= 500 and "loading" not in body:
                out.update(state="down", error=f"HTTP {resp.status_code}")
            else:
                out["state"] = "up"
                if wake_proxy:
                    out["wake"] = "awake"
                only = runtime if runtime in ADAPTERS else None
                try:
                    models_json = resp.json()
                except ValueError:
                    models_json = None
                name_rt, info = await detect_runtime(
                    client, root, headers, force=force_detect, only=only,
                    seed={f"{root}/v1/models": (resp.status_code, models_json, resp.text or "")})
                out["runtime_source"] = "set" if only else "detected"
                if control and name_rt == "ninfer":
                    info = {**info, "control": True}
                adapter = ADAPTERS[name_rt]
                out["runtime"] = name_rt
                out["runtime_info"] = info
                out["capabilities"] = adapter.capabilities(info)
                part = await adapter.status(client, root, headers,
                                            {**info, "_models_seed": (resp.status_code, models_json)})
                out["models"] = part.get("models") or []
                if part.get("slots"):
                    out["slots"] = part["slots"]
                out["loading"] = bool(part.get("loading")) or any(m.get("state") == "loading" for m in out["models"])
                total = _int(resp.headers.get("x-parallel-slots") or resp.headers.get("x-slots-total"))
                if total and not out["slots"].get("total"):
                    out["slots"] = {"total": total, "busy": _int(resp.headers.get("x-slots-busy")),
                                    "source": "proxy header"}
    except Unreachable as exc:
        out["latency_ms"] = round((time.monotonic() - started) * 1000)
        state = exc.state
        if state == "waking" or (wake_proxy and state == "down" and "timed out" in exc.detail):
            out.update(state="waking", wake="waking", error=exc.detail)
        else:
            out.update(state="down", error=exc.detail)
    except Exception as exc:  # adapter bug mustn't break page
        logger.warning("Host probe failed for %s: %s", root, mask_secrets(type(exc).__name__, [api_key]))
        out.update(state="down" if out["state"] == "unknown" else out["state"],
                   error=mask_secrets(f"probe failed ({type(exc).__name__})", [api_key]))
    out["error"] = mask_secrets(out["error"], [api_key]) if out["error"] else None
    out["loaded"] = [m["id"] for m in out["models"] if m.get("loaded")]
    slots = out["slots"] or {}
    total, busy = slots.get("total"), slots.get("busy")
    out["full"] = bool((total and busy is not None and busy >= total) or slots.get("waiting"))
    out["problem"] = _problem(out)
    return out


# ── cached status per endpoint ────────────────────────────────────────────

_STATUS: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_INFLIGHT: Dict[str, "asyncio.Future"] = {}


def invalidate(ep_id: Optional[str] = None) -> None:
    _OPTION_FOR_URL.clear()
    _NINFER_PROPS.clear()
    if ep_id is None:
        _STATUS.clear()
        _RUNTIME_CACHE.clear()
    else:
        _STATUS.pop(str(ep_id), None)


def cached_status(ep_id: str) -> Optional[Dict[str, Any]]:
    """Last status (maybe past TTL, ``stale`` set), or None."""
    hit = _STATUS.get(str(ep_id))
    if not hit:
        return None
    status = dict(hit[1])
    status["stale"] = hit[0] <= time.monotonic()
    return status


def cached_state(ep_id: str) -> Optional[str]:
    """Cached host state for role chains ("full" = all slots busy), or None."""
    st = cached_status(ep_id)
    if not st:
        return None
    return "full" if st.get("full") and st.get("state") == "up" else st.get("state")


def _endpoint_rows(ids: Optional[Iterable[str]] = None, *, enabled_only: bool = True) -> List[Any]:
    from core.database import ModelEndpoint, SessionLocal
    with SessionLocal() as db:
        q = db.query(ModelEndpoint)
        if enabled_only:
            q = q.filter(ModelEndpoint.is_enabled == True)  # noqa: E712
        if ids is not None:
            q = q.filter(ModelEndpoint.id.in_(list(ids)))
        rows = q.all()
        for row in rows:
            db.expunge(row)
        return rows


def is_host_endpoint(ep: Any) -> bool:
    """Self-hosted endpoint (not cloud API) serving chat/embedding models."""
    if (getattr(ep, "model_type", None) or "llm") not in ("llm", "embedding", "embeddings"):
        return False
    kind = (getattr(ep, "endpoint_kind", None) or "auto").strip().lower()
    if kind in ("api", "proxy"):
        return False
    if kind == "local":
        return True
    try:
        from src.trust.net_class import host_is_local
        return host_is_local(urlparse(getattr(ep, "base_url", "") or "").hostname)
    except Exception:
        return False


def is_host_url(url: str) -> bool:
    """Self-hosted by IP or local domain; single-label names don't count."""
    import types
    try:
        host = urlparse(url or "").hostname or ""
    except ValueError:
        return False
    if host and "." not in host and host != "localhost":
        return False
    return is_host_endpoint(types.SimpleNamespace(base_url=url or "", endpoint_kind="auto", model_type="llm"))


def _runtime_base(ep: Any) -> str:
    try:
        from src.models.endpoints import resolve_endpoint_runtime
        return resolve_endpoint_runtime(ep)[0]
    except Exception:
        return getattr(ep, "base_url", "") or ""


async def endpoint_status(ep: Any, *, force: bool = False) -> Dict[str, Any]:
    """Endpoint status, cached MODEL_HOST_STATUS_TTL_SECONDS; concurrent callers share probe."""
    ep_id = str(getattr(ep, "id", ""))
    hit = _STATUS.get(ep_id)
    if hit and hit[0] > time.monotonic() and not force:
        return dict(hit[1])
    loop = asyncio.get_running_loop()
    pending = _INFLIGHT.get(ep_id)
    if pending is not None and not pending.done() and pending.get_loop() is loop:
        return dict(await asyncio.shield(pending))
    opts = host_options(ep_id)

    async def _run():
        # Stopped NInfer answered from control endpoint; probing :1236 would start it
        status = await _runtime_control_status(ep, opts, force=force)
        if status is None:
            status = await probe_host(
                _runtime_base(ep), host_api_key(ep), runtime=opts.get("runtime") or "auto",
                wake_proxy=bool(opts.get("wake_proxy")), name=getattr(ep, "name", "") or ep_id,
                force_detect=force, control=has_runtime_control(ep))
            seen = _CONTROL_SEEN.pop(ep_id, None)
            if seen and status.get("runtime") == "ninfer":
                status.update(seen)
        _router_contexts(ep_id, status)
        _forget_on_swap(ep, ep_id, status)
        status["endpoint_id"] = ep_id
        status["key"] = host_key(getattr(ep, "base_url", "") or "")
        _STATUS[ep_id] = (time.monotonic() + _status_ttl(ep, status), status)
        return status

    task = loop.create_task(_run())
    _INFLIGHT[ep_id] = task
    try:
        return dict(await asyncio.shield(task))
    finally:
        if _INFLIGHT.get(ep_id) is task and task.done():
            _INFLIGHT.pop(ep_id, None)


def _status_ttl(ep: Any, status: Dict[str, Any]) -> float:
    """Status lifetime: longer while the host is up, idle (no lane busy, nothing loading) and unused here."""
    slots = status.get("slots") or {}
    if status.get("state") != "up" or status.get("loading") or slots.get("busy") or slots.get("waiting"):
        return MODEL_HOST_STATUS_TTL_SECONDS
    try:
        idle = seconds_since_host_use(getattr(ep, "base_url", "") or "", requests_only=True)
    except Exception:
        idle = 0.0
    return MODEL_HOST_STATUS_IDLE_TTL_SECONDS if idle >= MODEL_HOST_STATUS_IDLE_AFTER_SECONDS \
        else MODEL_HOST_STATUS_TTL_SECONDS


def _forget_on_swap(ep: Any, ep_id: str, status: Dict[str, Any]) -> None:
    """Router swap (loaded set changed): per-model probe facts (vision) of that host are stale."""
    old = (_STATUS.get(ep_id) or (0.0, {}))[1]
    if status.get("runtime") != "ninfer" or not old or sorted(old.get("loaded") or []) == sorted(status.get("loaded") or []):
        return
    try:
        from src.models.reasoning_effort import forget_evidence
        forget_evidence(getattr(ep, "base_url", "") or "")
    except Exception:
        logger.debug("probe evidence reset failed", exc_info=True)


def _router_contexts(ep_id: str, status: Dict[str, Any]) -> None:
    """Router: a model not loaded reports no window; its settings' ``max_context`` from the last
    profile read stands in (the request loads it with those settings)."""
    seen = _PROFILE_SEEN.get(ep_id) or {}
    ctx = {m.get("key") or m.get("id"): (m.get("settings") or {}).get("max_context")
           for m in seen.get("models") or [] if isinstance(m, dict)}
    for m in status.get("models") or []:
        n = ctx.get(m.get("id"))
        if isinstance(n, int) and n > 0 and not m.get("context_length"):
            m["context_length"] = m["max_context_length"] = n


def schedule_refresh(eps: Optional[Iterable[Any]] = None) -> int:
    """Background-probe missing / stale hosts. Returns count; needs running loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return 0
    rows = list(eps) if eps is not None else [e for e in _endpoint_rows() if is_host_endpoint(e)]
    now = time.monotonic()
    started = 0
    for ep in rows:
        ep_id = str(getattr(ep, "id", ""))
        hit = _STATUS.get(ep_id)
        pending = _INFLIGHT.get(ep_id)
        if (hit and hit[0] > now) or (pending is not None and not pending.done()):
            continue
        spawn(_quiet(endpoint_status(ep)), loop=loop)
        started += 1
    return started


async def _quiet(coro):
    try:
        await coro
    except Exception as exc:
        logger.debug("Background host probe failed: %s", type(exc).__name__)


async def statuses(eps: Iterable[Any], *, force: bool = False, wait: float = 0.0) -> Dict[str, Optional[Dict[str, Any]]]:
    """{ep_id: status or None}. ``wait`` > 0: wait for fresh probes; else cache + refresh."""
    rows = list(eps)
    if wait > 0 or force:
        tasks = {str(e.id): asyncio.ensure_future(endpoint_status(e, force=force)) for e in rows}
        if tasks:
            done, _pending = await asyncio.wait(list(tasks.values()), timeout=max(0.1, wait or 30.0))
        return {eid: (t.result() if t.done() and not t.exception() else cached_status(eid)) for eid, t in tasks.items()}
    schedule_refresh(rows)
    return {str(e.id): cached_status(str(e.id)) for e in rows}


def public_status(status: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Status minus internal fields (safe for any user)."""
    if not status:
        return None
    return {k: v for k, v in status.items() if k not in ("runtime_info", "root")}


def problem_lookup(owner: Optional[str] = None) -> Callable[[Optional[str]], Optional[Dict[str, Any]]]:
    """url -> {"state", "text", "endpoint_id"} or None, from cache. No network."""
    by_key: Dict[str, Dict[str, Any]] = {}
    for ep_id, (_exp, status) in list(_STATUS.items()):
        problem = status.get("problem")
        if problem and status.get("key"):
            by_key[status["key"]] = {**problem, "endpoint_id": ep_id}
    try:
        schedule_refresh()
    except Exception:
        pass
    default: Dict[str, Any] = {}

    def lookup(url: Optional[str]) -> Optional[Dict[str, Any]]:
        if not by_key:
            return None
        if not url:
            if "url" not in default:
                try:
                    from src.models.endpoints import resolve_endpoint
                    default["url"] = resolve_endpoint("task", owner=owner)[0] or ""
                except Exception:
                    default["url"] = ""
            url = default["url"]
        return by_key.get(host_key(url or "")) if url else None

    return lookup


def cached_slots_for_url(url: str, model: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Slots fresh host status reports for URL (src/automations/run_gate.py); ``model``: that model's
    own lanes when the host reports them per model (NInfer router)."""
    key = host_key(url or "")
    now = time.monotonic()
    tail = str(model or "").split("/")[-1]
    for _ep, (exp, status) in list(_STATUS.items()):
        if exp > now and status.get("key") == key:
            own = next((m.get("slots") for m in status.get("models") or [] if tail and isinstance(m, dict)
                        and str(m.get("id") or "").split("/")[-1] == tail and (m.get("slots") or {}).get("total")),
                       None)
            if own:
                return dict(own)
            slots = status.get("slots") or {}
            if slots.get("total"):
                return dict(slots)
    return None


def cached_model_state_for_url(url: str, model: str) -> Optional[str]:
    """NInfer host's last word on ``model``: loaded | sleeping | loading | not-loaded | ...; None when no
    fresh-or-parked status names it (a stopped server = not-loaded)."""
    key = host_key(url or "")
    for ep_id, (_exp, status) in list(_STATUS.items()):
        if status.get("key") != key or status.get("runtime") != "ninfer":
            continue
        states = status.get("model_states") or {}
        if model in states:
            return {"unloaded": "not-loaded"}.get(states[model], states[model])
        for m in status.get("models") or []:
            if m.get("id") == model:
                return m.get("state")
        if status.get("stopped"):
            return "not-loaded"
    return None


def cached_model_context_for_url(url: str, model: str = "") -> int:
    """Window a fresh host status reports for ``model`` on URL's host; 0 = unknown."""
    key = host_key(url or "")
    now = time.monotonic()
    tail = str(model or "").split("/")[-1]
    for _ep, (exp, status) in list(_STATUS.items()):
        if exp <= now or status.get("key") != key:
            continue
        sizes = [_int(m.get("context_length")) for m in status.get("models") or []
                 if isinstance(m, dict) and (not tail or str(m.get("id") or "").split("/")[-1] == tail)]
        sizes = [n for n in sizes if n]
        if sizes:
            return min(sizes)
    return 0


def _seen_view_for_url(url: str) -> Dict[str, Any]:
    """Last profile view of the host at ``url`` ({} none), found through the cached host status (no DB, no
    network); a stale view refreshes in the background."""
    key = host_key(url or "")
    ep_id = next((str(st.get("endpoint_id")) for _exp, st in list(_STATUS.values())
                  if key and st.get("key") == key and st.get("endpoint_id")), "")
    if not ep_id:
        return {}
    if time.monotonic() - _PROFILE_SEEN_AT.get(ep_id, 0.0) > MODEL_HOST_PROFILE_VIEW_REFRESH_SECONDS:
        _PROFILE_SEEN_AT[ep_id] = time.monotonic()
        try:
            spawn(_quiet(_refresh_view(ep_id)), loop=asyncio.get_running_loop())
        except RuntimeError:
            pass
    return _PROFILE_SEEN.get(ep_id) or {}


async def _refresh_view(ep_id: str) -> None:
    rows = await asyncio.to_thread(_endpoint_rows, [ep_id])
    if rows and has_runtime_control(rows[0]):
        await profile_state(rows[0])


def ninfer_model_vision_for_url(url: str, model: str) -> Optional[bool]:
    """Does ``model`` on the NInfer host at ``url`` take images? A loaded row of a fresh status
    (``modalities.vision``) first, else the last profile view's settings for that model (the served ones,
    else the next load's) and its components; None unknown. No network."""
    key = host_key(url or "")
    tail = str(model or "").split("/")[-1]
    now = time.monotonic()
    for _ep, (exp, status) in list(_STATUS.items()):
        if exp <= now or status.get("key") != key:
            continue
        for m in status.get("models") or []:
            if isinstance(m, dict) and str(m.get("id") or "").split("/")[-1] == tail \
                    and isinstance(m.get("vision"), bool):
                return m["vision"]
    from src.models import room_estimate as room
    view = _seen_view_for_url(url)
    row = room.find_model(view.get("models"), tail) if view else {}
    if not row:
        return None
    comps = row.get("components")
    if isinstance(comps, list) and comps and "vision" not in comps:
        return False
    served = row.get("running_settings") if isinstance(row.get("running_settings"), dict) else None
    for settings in (served, row.get("settings")):
        if isinstance(settings, dict) and isinstance(settings.get("vision"), bool):
            return settings["vision"]
    return None


def ninfer_model_reasoning_levels_for_url(url: str, model: str) -> Optional[List[str]]:
    """Efforts ``model``'s template takes on the NInfer host at ``url``: the last profile view's row
    (``reasoning_levels``, else its family's known ladder); None unknown. No network."""
    from src.constants import NINFER_FAMILY_REASONING_LEVELS
    from src.models import room_estimate as room
    view = _seen_view_for_url(url)
    row = room.find_model(view.get("models"), str(model or "").split("/")[-1]) if view else {}
    if not row:
        return None
    levels = clean_reasoning_levels(row.get("reasoning_levels")) if row.get("reasoning_levels") else []
    if levels:
        return levels
    fam = NINFER_FAMILY_REASONING_LEVELS.get(str(row.get("family") or ""))
    return list(fam) if fam else None


def ninfer_model_family_for_url(url: str, model: str) -> Optional[str]:
    """The engine family of ``model`` on the NInfer host at ``url`` (the last profile view's row); None unknown. No
    network."""
    from src.models import room_estimate as room
    view = _seen_view_for_url(url)
    row = room.find_model(view.get("models"), str(model or "").split("/")[-1]) if view else {}
    return str(row.get("family") or "") or None


def engine_kv_facts_for_url(url: str, model: str) -> Dict[str, Any]:
    """KV facts of ``model`` on the NInfer host at ``url`` from the last profile view: ``kv_tokens`` (newest
    fitting start / load record of that model; None unknown) and ``kv_lease_growth`` (the served settings,
    else the next start's)."""
    from src.models import room_estimate as room
    view = _seen_view_for_url(url)
    key = str(model or "").split("/")[-1]
    row = room.find_model(view.get("models"), key) if view else {}
    out: Dict[str, Any] = {"kv_tokens": None, "kv_lease_growth": False}
    if not row:
        return out
    recs = [r for r in _model_records(view, key, row)
            if r.get("fits") is True and r.get("source") in ("start", "load") and _int(r.get("kv_tokens"))]
    if recs:
        out["kv_tokens"] = int(max(recs, key=lambda r: str(r.get("at") or ""))["kv_tokens"])
    settings = row.get("running_settings") if isinstance(row.get("running_settings"), dict) else row.get("settings")
    out["kv_lease_growth"] = bool((settings or {}).get("kv_lease_growth"))
    return out


# ── actions ───────────────────────────────────────────────────────────────

_LAST_ACTION: Dict[str, float] = {}


async def _adapter_for(ep: Any, client) -> Tuple[_Adapter, dict, str, Dict[str, str]]:
    root = host_root(_runtime_base(ep))
    headers = _headers(host_api_key(ep))
    runtime = host_options(getattr(ep, "id", "")).get("runtime") or "auto"
    name, info = await detect_runtime(client, root, headers, only=runtime if runtime in ADAPTERS else None)
    if name == "ninfer" and has_runtime_control(ep):
        info["control"] = True
    return ADAPTERS[name], info, root, headers


async def host_action(ep: Any, action: str, model: str = "") -> Dict[str, Any]:
    """Load / unload / switch to ``model``. Raises ActionError."""
    if action not in ("load", "unload", "switch"):
        raise ActionError("action must be load, unload or switch")
    model = str(model or "").strip()
    if not model:
        raise ActionError("Which model?")
    api_key = host_api_key(ep)
    # NInfer unload = runtime stop; no detect GET (would start a stopped runtime)
    if action == "unload" and _known_ninfer(ep) and has_runtime_control(ep):
        result = {"ok": True, "action": action, "model": model, "runtime": "ninfer",
                  **await stop_runtime(ep)}
        _LAST_ACTION[host_root(_runtime_base(ep))] = time.time()
        logger.info("Host %s: unload %s (runtime stop)", getattr(ep, "name", "") or getattr(ep, "id", ""), model)
        return result
    try:
        async with _make_client(MODEL_HOST_ACTION_TIMEOUT_SECONDS) as client:
            adapter, info, root, headers = await _adapter_for(ep, client)
            caps = adapter.capabilities(info)
            if not caps.get(action):
                raise ActionError(f"{RUNTIME_LABELS.get(adapter.name, adapter.name)} on this host cannot {action} a model.",
                                  supported=False)
            result: Dict[str, Any] = {"ok": True, "action": action, "model": model, "runtime": adapter.name}
            if action == "unload" and adapter.name == "ninfer":
                result.update(await stop_runtime(ep))
            elif action == "unload":
                await adapter.unload(client, root, headers, info, model)
            elif action == "load":
                await adapter.load(client, root, headers, info, model)
            else:
                status = await adapter.status(client, root, headers, info)
                others = [m["id"] for m in status.get("models") or [] if m.get("loaded") and m["id"] != model]
                for other in others:
                    await adapter.unload(client, root, headers, info, other)
                await adapter.load(client, root, headers, info, model)
                result["unloaded"] = others
            _LAST_ACTION[root] = time.time()
    except Unreachable as exc:
        raise ActionError(f"The host did not answer: {exc.detail}.", status=502)
    except ActionError as exc:
        raise ActionError(mask_secrets(str(exc), [api_key]), supported=exc.supported, status=exc.status)
    invalidate(getattr(ep, "id", None))
    logger.info("Host %s: %s %s", getattr(ep, "name", "") or getattr(ep, "id", ""), action, model)
    return result


# ── model settings ────────────────────────────────────────────────────────

_PROFILE_WORD_RE = re.compile(rf"^{MODEL_HOST_PROFILE_WORD}$")
_PROFILE_AT_RE = re.compile(r"^[0-9T:.+\-Z ]{1,40}$")
_RUNTIME_RE = re.compile(r"^[a-z][a-z-]{0,30}$")
_BATCH_RE = re.compile(r"^[0-9A-Za-z-]{1,64}$")
_PROBLEM_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_MEMORY_INT_KEYS = ("slack_mib", "free_after_start_mib", "short_mib", "needs_mib", "available_mib",
                    "reservation_mib", "available_after_weights_mib", "kv_tokens", "text_kv_mib",
                    "workspace_mib", "cuda_graph_mib", "cuda_graph_measured_mib", "kv_headroom_mib",
                    "weights_mib", "sequence_mib", "host_cache_budget_mib", "host_kv_capacity_mib",
                    "host_state_slots", "host_state_image_mib", "device_state_slots", "gpu_total_mib",
                    "pinned_host_mib", "host_total_mib", "host_available_mib",
                    "max_context", "concurrency", "prefill_chunk", "device_snapshot_slots",
                    "total_device_state_slots", "vision_workspace_mib", "vision_handoff_mib",
                    "pinned_weight_mib", "overlay_window_mib", "minimum_reservation_mib",
                    # The engine's capacity refusal as numbers (src/models/room_refusal.py)
                    "required_bytes", "headroom_bytes", "available_bytes", "runtime_budget_bytes",
                    "snapshot_slots_from", "gpu_other_mib", "gpu_used_mib",
                    "expert_cache_mib", "kv_resident_minimum_tokens")
_MEMORY_WORD_KEYS = ("kv_capacity_mode", "cache_mode", "engine_version", "vision_residency", "engine_build",
                     "build_arch", "refusal", "startup_rule", "engine_patches")
_HOST_MEMORY_KEYS = ("total_mib", "available_mib", "pinned_mib")
_PROFILE_SEEN: Dict[str, Dict[str, Any]] = {}
_PROFILE_SEEN_AT: Dict[str, float] = {}


def control_url(ep: Any, path: str = MODEL_HOST_PROFILE_PATH) -> Optional[str]:
    """Control endpoint URL for ``path`` (host at control port), or None."""
    opts = host_options(getattr(ep, "id", ""))
    port = int(opts.get("control_port") or 0)
    if port <= 0:
        return None
    try:
        host = urlparse(host_root(getattr(ep, "base_url", "") or "")).hostname or ""
    except ValueError:
        host = ""
    if ":" in host:
        host = f"[{host}]"
    if not host:
        return None
    return f"http://{host}:{port}{MODEL_HOST_CONTROL_BASE}{path}"


def _host_asleep(ep: Any) -> bool:
    """Last probe saw host down / waking (any connect wakes it)."""
    return cached_state(str(getattr(ep, "id", ""))) in ("down", "waking")


def _wake_seconds(ep: Any) -> float:
    """Control request wait for wake proxy to wake host."""
    opts = host_options(getattr(ep, "id", ""))
    if not opts.get("wake_proxy"):
        return MODEL_HOST_CONTROL_TIMEOUT_SECONDS
    return float(opts.get("wake_timeout_seconds") or MODEL_HOST_CONTROL_WAKE_SECONDS)


async def _control_call(ep: Any, method: str, path: str, body: Optional[Dict[str, Any]] = None, *,
                        timeout: float = MODEL_HOST_CONTROL_TIMEOUT_SECONDS) -> Dict[str, Any]:
    url = control_url(ep, path)
    if not url:
        raise ActionError("This host has no control port set (Host settings > Control port).", supported=False)
    api_key = host_api_key(ep)
    if not api_key:
        raise ActionError("The control endpoint needs the host's token; set one in Options > Token.", status=400)
    try:
        async with _make_client(timeout) as client:
            kw = {"json": body} if body is not None else {}
            resp = await _request(client, method, url, _headers(api_key), **kw)
    except Unreachable as exc:
        raise ActionError(mask_secrets(f"The control endpoint did not answer ({exc.detail}). "
                                       "Is the machine awake and the control socket installed?", [api_key]),
                          status=502)
    if resp.status_code in (401, 403):
        raise ActionError("The control endpoint refused the host's token.", status=502)
    if resp.status_code in (404, 405, 501):
        raise ActionError(f"This host's control endpoint has no {MODEL_HOST_CONTROL_BASE}{path} "
                          "(update the NInfer control endpoint on the GPU machine).", supported=False, status=502)
    try:
        data = resp.json()
    except ValueError:
        data = None
    detail = data.get("error") if isinstance(data, dict) else (resp.text or "")[:200]
    detail = mask_secrets(str(detail or "no detail")[:300], [api_key])
    if resp.status_code == 400:
        raise ActionError(detail, status=400)
    if resp.status_code == 409:
        raise ActionError(f"The host is busy: {detail}", status=409)
    if resp.status_code == 504:
        raise ActionError(f"The host gave up waiting: {detail}", status=504)
    if resp.status_code >= 400 or not isinstance(data, dict):
        raise ActionError(f"The control endpoint answered HTTP {resp.status_code}: {detail}", status=502)
    return data


def clean_profile(raw: Any, *, partial: bool = True) -> Optional[Dict[str, Any]]:
    """Contract profile keys with right types; rest dropped. None for non-dict."""
    if not isinstance(raw, dict):
        return None
    out: Dict[str, Any] = {}
    for key in MODEL_HOST_PROFILE_INT_KEYS:
        v = raw.get(key)
        if isinstance(v, int) and not isinstance(v, bool):
            out[key] = v
    for key in MODEL_HOST_PROFILE_BOOL_KEYS:
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    for key in MODEL_HOST_PROFILE_STR_KEYS:
        v = raw.get(key)
        if isinstance(v, str) and _PROFILE_WORD_RE.match(v):
            out[key] = v
    return out


def profile_changes(body: Any) -> Dict[str, Any]:
    """Type-check POSTed partial profile. Raises ValueError("<key>: <why>"); ranges are the host's."""
    if not isinstance(body, dict):
        raise ValueError("Send a JSON object of profile keys to change.")
    known = set(MODEL_HOST_PROFILE_INT_KEYS) | set(MODEL_HOST_PROFILE_BOOL_KEYS) | set(MODEL_HOST_PROFILE_STR_KEYS)
    unknown = sorted(k for k in body if k not in known)
    if unknown:
        raise ValueError(f"{unknown[0]}: not a profile setting")
    for key, v in body.items():
        if key in MODEL_HOST_PROFILE_INT_KEYS and (isinstance(v, bool) or not isinstance(v, int)):
            raise ValueError(f"{key}: must be a whole number")
        if key in MODEL_HOST_PROFILE_BOOL_KEYS and not isinstance(v, bool):
            raise ValueError(f"{key}: must be true or false")
        if key in MODEL_HOST_PROFILE_STR_KEYS and not (isinstance(v, str) and _PROFILE_WORD_RE.match(v)):
            raise ValueError(f"{key}: not a valid value")
    return dict(body)


def profile_error_key(message: Any) -> str:
    """Profile key a host's 400 names (``"<key>: <why>"``), or ""."""
    head = str(message or "").split(":", 1)[0].strip()
    known = set(MODEL_HOST_PROFILE_INT_KEYS) | set(MODEL_HOST_PROFILE_BOOL_KEYS) | set(MODEL_HOST_PROFILE_STR_KEYS)
    return head if ":" in str(message or "") and head in known else ""


def _clean_numbers(raw: Dict[str, Any], keys: Iterable[str]) -> Dict[str, Any]:
    return {k: raw[k] for k in keys if isinstance(raw.get(k), int) and not isinstance(raw.get(k), bool)}


def _clean_text(value: Any, limit: int = 300) -> str:
    return _PROBLEM_CTRL_RE.sub("", value)[:limit] if isinstance(value, str) else ""


def _clean_memory(raw: Any) -> Optional[Dict[str, Any]]:
    """Start / test-fit plan. fits true / false = memory verdict; null = failed for another reason (``failure``
    options | startup, ``error`` shown; auto-fit never shrinks for it)."""
    if not isinstance(raw, dict) or not (isinstance(raw.get("fits"), bool) or "fits" in raw and raw["fits"] is None):
        return None
    out: Dict[str, Any] = {"fits": raw["fits"], **_clean_numbers(raw, _MEMORY_INT_KEYS)}
    for key in _MEMORY_WORD_KEYS:
        v = raw.get(key)
        if isinstance(v, str) and _PROFILE_WORD_RE.match(v):
            out[key] = v
    if raw.get("failure") in MODEL_HOST_START_FAILURES:
        out["failure"] = raw["failure"]
    if raw.get("error"):
        out["error"] = _clean_text(raw.get("error"))
    if raw.get("source") in ("start", "fit", "load"):
        out["source"] = raw["source"]
    if isinstance(raw.get("model"), str) and _PROFILE_WORD_RE.match(raw["model"]):
        out["model"] = raw["model"]
    if isinstance(raw.get("at"), str) and _PROFILE_AT_RE.match(raw["at"]):
        out["at"] = raw["at"]
    prof = clean_profile(raw.get("profile"))
    if prof:
        out["profile"] = prof
    res = raw.get("reserves_mib")
    if isinstance(res, dict):
        clean_res = {k: v for k, v in list(res.items())[:MODEL_HOST_RESERVES_MAX]
                     if isinstance(k, str) and _PROFILE_WORD_RE.match(k)
                     and isinstance(v, int) and not isinstance(v, bool) and v >= 0}
        if clean_res:
            out["reserves_mib"] = clean_res
    procs = raw.get("gpu_processes")
    if isinstance(procs, list):
        out["gpu_processes"] = [{"name": _clean_text(p.get("name"), 60), "type": _clean_text(p.get("type"), 4),
                                 "used_mib": p["used_mib"]} for p in procs[:MODEL_HOST_GPU_PROCESSES_MAX]
                                if isinstance(p, dict) and isinstance(p.get("used_mib"), int)]
    if out["fits"] is None and not out.get("failure"):
        out["failure"] = "startup"
    return out


def _clean_host_memory(raw: Any) -> Dict[str, Any]:
    """GPU machine's RAM: totals + ``pinned_all`` (every servable model's pinned host RAM at once:
    ``total_mib``, ``by_model`` {key: MiB}, ``room_mib``, ``warning`` text when it does not fit)."""
    if not isinstance(raw, dict):
        return {}
    out = _clean_numbers(raw, _HOST_MEMORY_KEYS)
    pa = raw.get("pinned_all")
    if isinstance(pa, dict):
        clean: Dict[str, Any] = _clean_numbers(pa, ("total_mib", "room_mib"))
        by = pa.get("by_model")
        if isinstance(by, dict):
            clean["by_model"] = {k: v for k, v in list(by.items())[:MODEL_HOST_PROFILE_MODELS_MAX]
                                 if isinstance(k, str) and _PROFILE_WORD_RE.match(k)
                                 and isinstance(v, int) and not isinstance(v, bool) and v >= 0}
        if isinstance(pa.get("warning"), str) and pa["warning"].strip():
            clean["warning"] = _clean_text(pa["warning"], 300)
        if clean:
            out["pinned_all"] = clean
    return out


def _clean_history(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    rows = (_clean_memory(r) for r in raw[:MODEL_HOST_PROFILE_HISTORY_MAX])
    return [r for r in rows if r]


def _phase(data: Dict[str, Any]) -> Dict[str, Any]:
    """Runtime phase from the control endpoint (older scripts send none: {})."""
    name = data.get("phase")
    if name not in MODEL_HOST_RUNTIME_PHASES:
        return {}
    out: Dict[str, Any] = {"phase": name, "restart_pending": data.get("restart_pending") is True}
    for key in ("restored", "restore_total"):
        if isinstance(data.get(key), int) and not isinstance(data.get(key), bool) and data[key] >= 0:
            out[key] = data[key]
    if name == "failed":
        out["start_limit"] = data.get("start_limit") is True
        if isinstance(data.get("reason"), str):
            out["reason"] = _PROBLEM_CTRL_RE.sub("", data["reason"])[:200]
    return out


def _words(raw: Any, limit: int = 16) -> List[str]:
    return [v for v in raw if isinstance(v, str) and _PROFILE_WORD_RE.match(v)][:limit] if isinstance(raw, list) else []


def _clean_model(raw: Any) -> Dict[str, Any]:
    """Catalogue model (view ``model`` / ``models`` row, status ``model``)."""
    m = raw if isinstance(raw, dict) else {}
    native = m.get("native_context")
    out: Dict[str, Any] = {
        "id": m["id"] if isinstance(m.get("id"), str) and _PROFILE_WORD_RE.match(m["id"]) else "",
        "native_context": native if isinstance(native, int) and not isinstance(native, bool) else None}
    for key in ("key", "family", "file"):
        if isinstance(m.get(key), str) and _PROFILE_WORD_RE.match(m[key]):
            out[key] = m[key]
    if isinstance(m.get("present"), bool):
        out["present"] = m["present"]
    if family_limits(out.get("family")):
        out["limits"] = family_limits(out.get("family"))
    for key in ("components", "kv_dtypes", "spec", "cache_modes"):
        if key in m:
            out[key] = _words(m.get(key))
    if isinstance(m.get("options"), list):
        out["options"] = [o for o in _words(m["options"]) if o in MODEL_HOST_PROFILE_BOOL_KEYS
                          or o in MODEL_HOST_PROFILE_INT_KEYS or o in MODEL_HOST_PROFILE_STR_KEYS]
    if isinstance(m.get("hidden_keys"), list):  # keys its family never uses (the form hides them)
        out["hidden_keys"] = _words(m["hidden_keys"], 64)
    if isinstance(m.get("reasoning_levels"), list):
        out["reasoning_levels"] = clean_reasoning_levels(m["reasoning_levels"])
    for key in ("host_experts_mib", "ngram_table_mib", "pinned_host_mib"):
        if isinstance(m.get(key), int) and not isinstance(m[key], bool) and m[key] >= 0:
            out[key] = m[key]
    for key in ("suspend", "servable", "failed", "in_server"):
        if isinstance(m.get(key), bool):
            out[key] = m[key]
    for key in ("note", "problem", "error"):
        if isinstance(m.get(key), str) and m[key]:
            out[key] = _clean_text(m[key], 200)
    if isinstance(m.get("alias"), str) and _PROFILE_WORD_RE.match(m["alias"]):
        out["alias"] = m["alias"]
    if m.get("state") in MODEL_HOST_MODEL_STATES:
        out["state"] = m["state"]
    for key in ("settings", "running_settings"):
        if isinstance(m.get(key), dict):
            out[key] = clean_profile(m[key]) or {}
    mem = _clean_memory(m.get("memory"))
    if mem:
        out["memory"] = mem
    fit = _clean_memory(m.get("last_fit"))
    if fit:
        out["last_fit"] = fit
    if isinstance(m.get("observations"), list):
        from src.constants import ROOM_OBSERVATIONS_MAX
        out["observations"] = [r for r in (_clean_memory(x) for x in m["observations"][:ROOM_OBSERVATIONS_MAX]) if r]
    if isinstance(m.get("component_mib"), dict):
        out["component_mib"] = {k: v for k, v in list(m["component_mib"].items())[:16]
                                if isinstance(k, str) and _PROFILE_WORD_RE.match(k)
                                and isinstance(v, int) and not isinstance(v, bool) and v >= 0}
    if isinstance(m.get("kv_geometry"), dict):
        out["kv_geometry"] = {k: v for k, v in m["kv_geometry"].items()
                              if k in ("full_layers", "kv_heads", "head_dim", "kv_units")
                              and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0}
    return out


def _clean_startup(raw: Any) -> Dict[str, Any]:
    """Which model a start loads: {setting, last_used: {model, at, via}, next, next_rule, current, current_rule};
    {} from an older control script."""
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {}
    for key in ("setting", "next", "next_rule", "current", "current_rule"):
        if isinstance(raw.get(key), str) and _PROFILE_WORD_RE.match(raw[key]):
            out[key] = raw[key]
    last = raw.get("last_used") if isinstance(raw.get("last_used"), dict) else {}
    if isinstance(last.get("model"), str) and _PROFILE_WORD_RE.match(last["model"]):
        out["last_used"] = {"model": last["model"], **{k: _clean_text(last[k], 40) for k in ("at", "via")
                                                        if isinstance(last.get(k), str)}}
    return out


def _clean_router(raw: Any) -> Dict[str, Any]:
    """Router block: which models the running server serves and their states; {} without one."""
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {"running": raw.get("running") is True}
    if isinstance(raw.get("default"), str) and _PROFILE_WORD_RE.match(raw["default"]):
        out["default"] = raw["default"]
    out.update(_clean_numbers(raw, ("models_max", "sleep_idle_seconds", "unload_idle_seconds")))
    for key in ("served", "loaded", "loading", "sleeping", "unloading", "failed"):
        out[key] = _words(raw.get(key), MODEL_HOST_PROFILE_MODELS_MAX)
    return out


def _clean_checks(raw: Any) -> Dict[str, Dict[str, Any]]:
    """Host's per-key rules: {type: int, min, max, step, zero?} | {type: enum, values} | {type: bool}."""
    out: Dict[str, Dict[str, Any]] = {}
    if not isinstance(raw, dict):
        return out
    known = set(MODEL_HOST_PROFILE_INT_KEYS) | set(MODEL_HOST_PROFILE_BOOL_KEYS) | set(MODEL_HOST_PROFILE_STR_KEYS)
    for key, rule in raw.items():
        if key not in known or not isinstance(rule, dict):
            continue
        kind = rule.get("type")
        if kind == "int":
            nums = _clean_numbers(rule, ("min", "max", "step"))
            if "min" in nums and "max" in nums:
                out[key] = {"type": "int", "step": 1, **nums, "zero": rule.get("zero") is True}
        elif kind == "enum":
            out[key] = {"type": "enum", "values": _words(rule.get("values"), MODEL_HOST_PROFILE_MODELS_MAX)}
        elif kind == "bool":
            out[key] = {"type": "bool"}
    return out


def _clean_engine(engine: Dict[str, Any]) -> Dict[str, Any]:
    """Engine build: image, tag (local-<commit12>[-p<hash8>]), commit, describe, built_at; patch series
    ``patch_set`` (hash8) and ``patches`` (file names) when the build carries engine patches."""
    out: Dict[str, Any] = {k: _clean_text(engine[k], 80) for k in ("image", "tag", "commit", "describe", "built_at",
                                                                     "patch_set") if isinstance(engine.get(k), str)}
    if isinstance(engine.get("patches"), list):
        out["patches"] = [_clean_text(p, 80) for p in engine["patches"][:32] if isinstance(p, str) and p]
    return out


def _profile_view(data: Dict[str, Any]) -> Dict[str, Any]:
    runtime = data.get("runtime")
    engine = data.get("engine") if isinstance(data.get("engine"), dict) else {}
    return {
        "profile": clean_profile(data.get("profile")) or {},
        "running_profile": clean_profile(data.get("running_profile")),
        "pending": bool(data.get("pending")), "running": bool(data.get("running")),
        "restarting": bool(data.get("restarting")),
        "runtime": runtime if isinstance(runtime, str) and _RUNTIME_RE.match(runtime) else "",
        "model": _clean_model(data.get("model")),
        "models": [_clean_model(m) for m in (data.get("models") or [])[:MODEL_HOST_PROFILE_MODELS_MAX]
                   if isinstance(m, dict)] if isinstance(data.get("models"), list) else [],
        "router": _clean_router(data.get("router")),
        "startup": _clean_startup(data.get("startup")),
        "kv_dtypes": _words(data.get("kv_dtypes")),
        "spec_modes": _words(data.get("spec_modes")),
        "cache_modes": _words(data.get("cache_modes")),
        "checks": _clean_checks(data.get("checks")),
        "inactive_keys": _words(data.get("inactive_keys"), 64),
        "engine": _clean_engine(engine),
        "memory": _clean_memory(data.get("memory")),
        "history": _clean_history(data.get("history")),
        "host_memory": _clean_host_memory(data.get("host_memory")),
        "profile_problems": [_PROBLEM_CTRL_RE.sub("", p)[:200] for p in (data.get("profile_problems") or [])
                             if isinstance(p, str)][:20] if isinstance(data.get("profile_problems"), list) else [],
        "phase": _phase(data),
        "gpu_memory": _clean_numbers(data["gpu_memory"], ("total_mib", "used_mib", "other_mib"))
        if isinstance(data.get("gpu_memory"), dict) else {},
    }


def _sync_vision_tokens(ep: Any, view: Dict[str, Any]) -> None:
    """Sync vision_max_tokens to server's profile; save on change."""
    prof = view.get("running_profile") if view.get("running") and view.get("running_profile") else view.get("profile")
    value = (prof or {}).get("vision_max_tokens")
    ep_id = str(getattr(ep, "id", "") or "")
    if not ep_id or isinstance(value, bool) or not isinstance(value, int) \
            or not 0 < value <= MODEL_HOST_VISION_MAX_TOKENS:
        return
    try:
        if host_options(ep_id).get("vision_max_tokens") != value:
            save_host_options(ep_id, {"vision_max_tokens": value})
            logger.info("Host %s: %s vision tokens per image", getattr(ep, "name", "") or ep_id, value)
    except Exception:
        logger.debug("vision_max_tokens save failed", exc_info=True)


def _limits(view: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Per-key form rules: the host's ``checks`` first, else ours; enums carry ``values``."""
    native = (view.get("model") or {}).get("native_context") or 0
    out: Dict[str, Dict[str, Any]] = {}
    for key, rule in MODEL_HOST_PROFILE_LIMITS.items():
        low, high, step = rule[:3]
        out[key] = {"min": low, "max": high or native, "step": step, "zero": len(rule) > 3 and rule[3]}
    for key, values in MODEL_HOST_PROFILE_ENUMS.items():
        out[key] = {"values": list(values)}
    if view.get("kv_dtypes"):
        out["kv_dtype"] = {"values": list(view["kv_dtypes"])}
    if view.get("spec_modes"):
        out["spec"] = {"values": list(view["spec_modes"])}
    if view.get("cache_modes"):
        out["cache_mode"] = {"values": list(view["cache_modes"])}
    for key, rule in (view.get("checks") or {}).items():
        if rule.get("type") == "int":
            out[key] = {"min": rule["min"], "max": rule["max"], "step": rule.get("step") or 1,
                        "zero": bool(rule.get("zero"))}
        elif rule.get("type") == "enum" and rule.get("values"):
            out[key] = {"values": list(rule["values"])}
    return out


def family_limits(family: Any) -> Dict[str, Dict[str, Any]]:
    """Ranges a family narrows beyond the control's ``checks`` (Inkling 2 prefill_chunk 512..4096); sent as the
    catalogue row's ``limits`` (the form of that model's tab lays them over the view's)."""
    return {k: {"min": lo, "max": hi, "step": step, "zero": False}
            for k, (lo, hi, step) in MODEL_HOST_FAMILY_LIMITS.get(str(family or ""), {}).items()}


def offered_options(view: Dict[str, Any], key: str) -> Optional[List[str]]:
    """Family-gated keys model ``key`` takes: its catalogue row's ``options``, else (the profile's model) the
    keys of ``checks``; None when the view does not say."""
    for m in view.get("models") or []:
        if (m.get("key") or m.get("id")) == key and isinstance(m.get("options"), list):
            return list(m["options"])
    if key == (view.get("profile") or {}).get("model") and view.get("checks"):
        return list(view["checks"])
    return None


def pair_embedding(changes: Dict[str, Any], offered: Optional[Iterable[str]]) -> Dict[str, Any]:
    """The engine refuses embedding_q4 with embedding_residency host: a change of one sends the other's matching
    value when the model takes it."""
    have = set(offered or ())
    out = dict(changes)
    if out.get("embedding_q4") is True and "embedding_residency" not in out and "embedding_residency" in have:
        out["embedding_residency"] = "device"
    if out.get("embedding_residency") == "host" and "embedding_q4" not in out and "embedding_q4" in have:
        out["embedding_q4"] = False
    return out


def _paired(ep: Any, changes: Dict[str, Any]) -> Dict[str, Any]:
    seen = _PROFILE_SEEN.get(str(getattr(ep, "id", ""))) or {}
    key = changes.get("model") or (seen.get("profile") or {}).get("model") or ""
    return pair_embedding(changes, offered_options(seen, key)) if seen else dict(changes)


def _model_records(view: Dict[str, Any], key: str, row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every record of model ``key`` the view carries (refusals included), once each."""
    out, seen = [], set()
    for r in [row.get("memory"), row.get("last_fit"), view.get("memory")] + list(row.get("observations") or []) \
            + list(view.get("history") or []):
        if not isinstance(r, dict) or (r.get("model") or (r.get("profile") or {}).get("model")) != key:
            continue
        ident = (r.get("at"), r.get("source"), r.get("fits"))
        if ident not in seen:
            seen.add(ident)
            out.append(r)
    return out


def load_check(view: Dict[str, Any], key: str, profile: Optional[Dict[str, Any]] = None,
               row: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Will ``key`` load with its settings (+ ``profile``)? {"estimate", "check": the engine's own numbers
    (src/models/room_refusal.py) or None, "warning": text or ""}."""
    from src.constants import ROOM_FAMILIES
    from src.models import room_estimate as room
    from src.models import room_refusal as rr
    row = row or room.find_model(view.get("models"), key) or {}
    prof = {**(row.get("settings") or {}), **(profile or {}), "model": key}
    est = room.estimate_room(row, prof, records=view.get("history"), gpu_total_mib=_room_gpu(view),
                             engine_build=_room_build(view), gpu_other_mib=room.gpu_other(view),
                             margin_mib=_room_margin(view))
    fam = ROOM_FAMILIES.get(row.get("family") or "")
    chk = None
    if fam and fam.get("pool"):
        comps = row.get("components") or []
        bound = rr.Bound(_model_records(view, key, row), fam, lambda p: room.drafter_of(p, comps), lambda d: None)
        chk = bound.check(prof, est.get("kv_bytes_per_token"), (view.get("gpu_memory") or {}).get("other_mib"))
    warning = ""
    if chk is not None:
        warning = "" if chk["fits"] else rr.text(key, chk)
    elif est.get("fits") is False:
        over = -est["free_mib"] if isinstance(est.get("free_mib"), int) and est["free_mib"] < 0 else None
        ctx = est.get("max_context_that_fits")
        warning = (f"{key} won't fit with these settings: the estimate is "
                   + (f"about {over:,} MiB over" if over else "over the GPU")
                   + (f"; most context that fits: {round(ctx / 1000)}k" if ctx else ""))
    return {"estimate": est, "check": chk, "warning": warning}


def _load_warnings(view: Dict[str, Any]) -> None:
    """Each catalogue model not loaded gets ``load_warning`` when its settings will not load."""
    for row in view.get("models") or []:
        key = row.get("key") or row.get("id")
        if not key or row.get("state") == "loaded" or row.get("present") is False or row.get("servable") is False:
            continue
        try:
            text = load_check(view, key)["warning"]
        except Exception:
            logger.debug("load check of %s failed", key, exc_info=True)
            continue
        if text:
            row["load_warning"] = text


def load_warning_for_url(url: str, model: str) -> str:
    """The last view's load warning of ``model`` on the host at ``url`` ("" none / unknown)."""
    try:
        ep = _endpoint_for_url(url)
    except Exception:
        return ""
    view = _PROFILE_SEEN.get(str(getattr(ep, "id", ""))) if ep is not None else None
    from src.models import room_estimate as room
    row = room.find_model((view or {}).get("models"), model) if view else {}
    return str((row or {}).get("load_warning") or "")


def cached_model_setting_for_url(url: str, model: str, key: str) -> Any:
    """``key`` of ``model`` from the last profile view of the host at ``url``: running settings, else saved
    settings; None = unknown. No network."""
    try:
        ep = _endpoint_for_url(url)
    except Exception:
        return None
    view = _PROFILE_SEEN.get(str(getattr(ep, "id", ""))) if ep is not None else None
    if not view:
        return None
    from src.models import room_estimate as room
    row = room.find_model(view.get("models"), model) or {}
    if not row and (view.get("model") or {}).get("key") == model:
        row = {"running_settings": view.get("running_profile"), "settings": view.get("profile")}
    for part in ("running_settings", "settings"):
        values = row.get(part)
        if isinstance(values, dict) and key in values:
            return values[key]
    return None


def _room_margin(view: Dict[str, Any]) -> Optional[int]:
    """The host's room_margin_mib (None = automatic), stashed in the view it was read with."""
    v = view.get("room_margin_mib")
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def _with_estimate(ep: Any, view: Dict[str, Any]) -> Dict[str, Any]:
    from src.models import profile_estimate as est
    view["room_margin_mib"] = host_options(str(getattr(ep, "id", ""))).get("room_margin_mib", -1)
    _load_warnings(view)
    _PROFILE_SEEN[str(getattr(ep, "id", ""))] = view
    _PROFILE_SEEN_AT[str(getattr(ep, "id", ""))] = time.monotonic()
    from src.models import presets as mp
    kw = {"profile": view["profile"], "memory": view["memory"], "history": view["history"]}
    out = {**view, "limits": _limits(view),
           "estimate": est.estimate({}, host_memory=view.get("host_memory"), models=view.get("models"),
                                    gpu_total_mib=_room_gpu(view), engine_build=_room_build(view),
                                    margin_mib=_room_margin(view), **kw)}

    def defaults(settings, native, memory, history, family=None):
        return est.presets(profile=settings, native_context=native, memory=memory, history=history, family=family)
    return mp.with_builtins(str(getattr(ep, "id", "") or ""), out, defaults)


def _require_control(ep: Any) -> None:
    if not control_url(ep):
        raise ActionError("This host has no control port set (Host settings > Control port).", supported=False)


async def profile_state(ep: Any, *, wake: bool = False) -> Dict[str, Any]:
    """Host server profile view, or {"asleep": True} when down and not ``wake``.

    Reading must not wake via proxy. Raises ActionError without control port.
    """
    _require_control(ep)
    asleep = _host_asleep(ep)
    if asleep and not wake:
        return {"asleep": True}
    data = await _control_call(ep, "GET", MODEL_HOST_PROFILE_PATH,
                               timeout=_wake_seconds(ep) if asleep else MODEL_HOST_CONTROL_TIMEOUT_SECONDS)
    view = _profile_view(data)
    _sync_vision_tokens(ep, view)
    if asleep:
        invalidate(getattr(ep, "id", None))
    return _with_estimate(ep, view)


async def set_profile(ep: Any, changes: Dict[str, Any], *, source: str = "user") -> Dict[str, Any]:
    """Write partial profile; server restarts if changed. Raises ActionError.

    ``source`` "user" (window, preset, Try full size again) ends an auto-fit run or reduced state;
    "autofit" = a retry step (src/models/autofit.py)."""
    _require_control(ep)
    changes = _paired(ep, changes)
    data = await _control_call(ep, "POST", MODEL_HOST_PROFILE_PATH, changes, timeout=_wake_seconds(ep))
    out = {"profile": clean_profile(data.get("profile")) or {}, "restarting": bool(data.get("restarting")),
           "running": bool(data.get("running")),
           "restart_pending": data.get("restart_pending") is True}
    sw = data.get("switched") if isinstance(data.get("switched"), dict) else None
    if sw:  # model switch: that model's last settings, keys its family refuses reset
        out["switched"] = {"from": sw["from"] if isinstance(sw.get("from"), str) else "",
                           "to": sw["to"] if isinstance(sw.get("to"), str) else "",
                           "restored": sw.get("restored") is True, "reset": _words(sw.get("reset"), 64),
                           "loading": sw.get("loading") is True}
    _sync_vision_tokens(ep, {"running": False, "profile": out["profile"]})
    # The profile's window replaces a hand-set one (it would keep beating the server's report)
    ep_id = str(getattr(ep, "id", "") or "")
    if "max_context" in changes and int(host_options(ep_id).get("context_window") or 0) > 0:
        save_host_options(ep_id, {"context_window": 0})
        out["context_cleared"] = True
    try:
        from src.models.reasoning_effort import forget_evidence
        forget_evidence(getattr(ep, "base_url", "") or "")
    except Exception:
        logger.debug("probe evidence reset failed", exc_info=True)
    invalidate(getattr(ep, "id", None))
    seen = _PROFILE_SEEN.get(str(getattr(ep, "id", "")))
    if seen:
        seen["profile"] = out["profile"]
    logger.info("Host %s: profile %s%s", getattr(ep, "name", "") or getattr(ep, "id", ""),
                ", ".join(f"{k}={v}" for k, v in sorted(changes.items())), " (restarting)" if out["restarting"] else "")
    if source == "user":
        from src.models import autofit
        autofit.forget(ep_id)
    return out


async def fit_profile(ep: Any, candidate: Dict[str, Any]) -> Dict[str, Any]:
    """Real test start of ``candidate``; stops server ~15-60 s. Returns measurement."""
    _require_control(ep)
    timeout = MODEL_HOST_PROFILE_FIT_TIMEOUT_SECONDS + (_wake_seconds(ep) if _host_asleep(ep) else 0.0)
    candidate = _paired(ep, candidate)
    data = await _control_call(ep, "POST", MODEL_HOST_PROFILE_FIT_PATH, candidate, timeout=timeout)
    rec = _clean_memory(data)
    if rec is None:
        raise ActionError("The control endpoint's fit answer had no result.", status=502)
    out = {k: v for k, v in rec.items() if k not in ("source", "at", "profile")}
    if out.get("error"):
        out["error"] = mask_secrets(out["error"], [host_api_key(ep)])
    invalidate(getattr(ep, "id", None))
    seen = _PROFILE_SEEN.get(str(getattr(ep, "id", "")))
    if seen is not None:
        from src.models import room_estimate as room
        prof = dict(seen.get("profile") or {})
        key = candidate.get("model") or prof.get("model") or ""
        if key and key != prof.get("model"):
            prof = {**prof, **((room.find_model(seen.get("models"), key) or {}).get("settings") or {}), "model": key}
        entry = {**out, "source": "fit", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 **({"model": key} if key else {}), "profile": {**prof, **candidate}}
        entry.pop("error", None)
        seen["history"] = [entry] + list(seen.get("history") or [])[:MODEL_HOST_PROFILE_HISTORY_MAX - 1]
    logger.info("Host %s: test fit %s", getattr(ep, "name", "") or getattr(ep, "id", ""),
                {True: "fits", False: "does not fit"}.get(out["fits"], f"failed ({out.get('failure')})"))
    return out


def estimate_profile(ep: Any, candidate: Dict[str, Any]) -> Dict[str, Any]:
    """VRAM estimate of ``candidate`` from last read (no request); "unknown" before."""
    from src.models import profile_estimate as est
    seen = _PROFILE_SEEN.get(str(getattr(ep, "id", ""))) or {}
    return est.estimate(candidate, profile=seen.get("profile"), memory=seen.get("memory"),
                        history=seen.get("history"), host_memory=seen.get("host_memory"),
                        models=seen.get("models"), gpu_total_mib=_room_gpu(seen), engine_build=_room_build(seen),
                        margin_mib=_room_margin(seen))


def _room_build(view: Dict[str, Any]) -> Optional[str]:
    """The running engine's build identity, tag + patch set (room estimator: same-build starts count most)."""
    from src.models.room_learn import build_ident
    eng = view.get("engine") or {}
    return build_ident(eng.get("tag"), eng.get("patch_set")) or None


def _room_gpu(view: Dict[str, Any]) -> Optional[int]:
    from src.models import room_estimate
    return room_estimate.gpu_total(view)


async def room_estimate(ep: Any, model: str, profile: Dict[str, Any]) -> Dict[str, Any]:
    """per-part GPU plan of ``profile`` for catalogue ``model`` (src/models/room_estimate.py).

    Uses the last profile view; reads one (never wakes the host) when none is cached."""
    from src.models import room_estimate as room
    seen = _PROFILE_SEEN.get(str(getattr(ep, "id", "")))
    if seen is None and control_url(ep):
        try:
            await profile_state(ep)
        except ActionError:
            pass
        seen = _PROFILE_SEEN.get(str(getattr(ep, "id", "")))
    seen = seen or {}
    key = model or (profile or {}).get("model") or (seen.get("profile") or {}).get("model") or ""
    row = room.find_model(seen.get("models"), key) or (seen.get("model") if (seen.get("model") or {}).get("id") == key
                                                       else {})
    base = dict(row.get("settings") or {}) or (dict(seen.get("profile") or {})
                                               if (seen.get("profile") or {}).get("model") == key else {})
    from src.models import profile_estimate as est
    cand = {**base, **(clean_profile(profile) or {}), "model": key}
    lc = load_check(seen, key, cand, row)
    out = dict(lc["estimate"])
    chk = lc["check"]
    if chk is not None:
        out["engine_check"] = chk
        out["fits"] = chk["fits"]
        if chk.get("max_context") is not None:
            out["max_context_that_fits"] = chk["max_context"]
        if lc["warning"]:
            out["notes"] = [lc["warning"]] + list(out.get("notes") or [])
    ram = est.host_ram(cand, seen.get("host_memory"), row=row)
    return room.with_host_ram(out, ram)


# ── NInfer runtime via control endpoint ───────────────────────────────────

_PARKED: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_NO_RUNTIME_CONTROL: Dict[str, float] = {}
_IDLE_UNSUPPORTED_LOGGED: Dict[str, str] = {}
_STOPPED_STATES = ("inactive", "failed", "deactivating")
_CONTROL_SEEN: Dict[str, Dict[str, Any]] = {}


def _residency(data: Dict[str, Any], runtime_state: str) -> Dict[str, Any]:
    """``residency`` (resident | suspended | stopped | None) + ``sleep_idle_seconds`` / ``idle_stop_seconds``."""
    out: Dict[str, Any] = {"residency": "stopped" if runtime_state in _STOPPED_STATES else None}
    if runtime_state == "active" and data.get("residency") in ("resident", "suspended", "unloaded", "loading",
                                                               "unloading"):
        out["residency"] = data["residency"]
    for key in ("sleep_idle_seconds", "unload_idle_seconds", "idle_stop_seconds"):
        v = data.get(key)
        if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            out[key] = v
    models = data.get("models")
    if runtime_state == "active" and isinstance(models, dict):
        out["model_states"] = {k: v for k, v in list(models.items())[:MODEL_HOST_PROFILE_MODELS_MAX]
                               if isinstance(k, str) and _PROFILE_WORD_RE.match(k) and v in MODEL_HOST_MODEL_STATES}
    return out


def has_runtime_control(ep: Any) -> bool:
    """Control port + token set, and endpoint not known to lack /control/status."""
    ep_id = str(getattr(ep, "id", "") or "")
    if _NO_RUNTIME_CONTROL.get(ep_id, 0.0) > time.monotonic():
        return False
    return bool(control_url(ep) and host_api_key(ep))


def _known_ninfer(ep: Any) -> bool:
    ep_id = str(getattr(ep, "id", "") or "")
    if host_options(ep_id).get("runtime") == "ninfer":
        return True
    return (cached_status(ep_id) or {}).get("runtime") == "ninfer"


def _status_shell(ep: Any) -> Dict[str, Any]:
    return {"name": getattr(ep, "name", "") or str(getattr(ep, "id", "")),
            "root": host_root(_runtime_base(ep)), "latency_ms": None, "runtime": "ninfer",
            "runtime_source": "control", "full": False, "wake": None, "error": None,
            "capabilities": NinferAdapter().capabilities({"control": True}),
            "checked_at": time.time()}


def _models_not_loaded(ep: Any, data: Dict[str, Any], state: str) -> List[Dict[str, Any]]:
    """Last probe's models (else control's model id), none loaded."""
    prev = cached_status(str(getattr(ep, "id", ""))) or {}
    out = []
    for m in prev.get("models") or []:
        if isinstance(m, dict) and m.get("id"):
            out.append(_model(str(m["id"]), loaded=False, state=state,
                              max_context_length=m.get("context_length") or m.get("max_context_length")))
    if out:
        return out
    model = data.get("model") if isinstance(data.get("model"), dict) else {}
    mid = model.get("id")
    if isinstance(mid, str) and _PROFILE_WORD_RE.match(mid):
        return [_model(mid, loaded=False, state=state, max_context_length=_int(model.get("native_context")))]
    return []


def _stopped_status(ep: Any, data: Dict[str, Any], runtime_state: str) -> Dict[str, Any]:
    prev_slots = (cached_status(str(getattr(ep, "id", ""))) or {}).get("slots") or {}
    out = _status_shell(ep)
    out.update(state="up", stopped=True, runtime_state=runtime_state, loading=False,
               models=_models_not_loaded(ep, data, "not-loaded"), loaded=[],
               slots={"total": prev_slots.get("total"), "busy": 0, "source": "NInfer control (stopped)"})
    if runtime_state == "failed":
        out["error"] = ("The NInfer runtime's last run failed; the next request starts it again "
                        "(journalctl --user -u ninfer-runtime on the GPU machine).")
    out["problem"] = None
    return out


def _starting_status(ep: Any, data: Dict[str, Any]) -> Dict[str, Any]:
    out = _status_shell(ep)
    out.update(state="waking", wake="waking", loading=True, runtime_state="activating",
               models=_models_not_loaded(ep, data, "loading"), loaded=[],
               slots={"total": None, "busy": None, "source": ""},
               error="NInfer runtime starting (model load and session restore take minutes)")
    out["problem"] = _problem(out)
    return out


def _park(ep: Any, status: Dict[str, Any], since: Optional[float] = None) -> None:
    _PARKED[str(getattr(ep, "id", ""))] = (since or time.time(), dict(status))


async def _runtime_control_status(ep: Any, opts: Dict[str, Any], *, force: bool = False) -> Optional[Dict[str, Any]]:
    """Status of a stopped / starting NInfer from its control endpoint, or None (probe normally)."""
    if (opts.get("runtime") or "auto") not in ("auto", "ninfer") or not has_runtime_control(ep):
        return None
    ep_id = str(getattr(ep, "id", ""))
    parked = _PARKED.get(ep_id)
    if parked:
        used_since = seconds_since_host_use(getattr(ep, "base_url", "") or "",
                                            requests_only=True) < time.time() - parked[0]
        if used_since:
            _PARKED.pop(ep_id, None)
        elif not force:
            return {**parked[1], "checked_at": time.time()}
    try:
        data = await _control_call(ep, "GET", MODEL_HOST_RUNTIME_STATUS_PATH,
                                   timeout=MODEL_HOST_PROBE_TIMEOUT_SECONDS)
    except ActionError as exc:
        if not exc.supported:
            _NO_RUNTIME_CONTROL[ep_id] = time.monotonic() + MODEL_HOST_RUNTIME_TTL_SECONDS
            _PARKED.pop(ep_id, None)
        return None
    state = data.get("runtime") if isinstance(data.get("runtime"), str) else ""
    if state in _STOPPED_STATES:
        status = {**_stopped_status(ep, data, state), **_residency(data, state)}
        _park(ep, status, since=parked[0] if parked and ep_id in _PARKED else None)
        return status
    _PARKED.pop(ep_id, None)
    if state == "activating":
        return {**_starting_status(ep, data), **_residency(data, state)}
    _CONTROL_SEEN[ep_id] = _residency(data, state)
    return None


def _endpoint_for_url(url: str) -> Any:
    target = host_key(url or "")
    for ep in _endpoint_rows():
        if target and host_key(getattr(ep, "base_url", "") or "") == target:
            return ep
    return None


async def control_model_state(url: str, model: str) -> Optional[str]:
    """Router state of ``model`` from ``/control/status`` (never wakes a model): loaded | sleeping | loading |
    unloaded | unloading, ``starting`` (server starting), ``stopped``; None without runtime control or an
    answer."""
    try:
        ep = await asyncio.to_thread(_endpoint_for_url, url)
    except Exception:
        return None
    if ep is None or not has_runtime_control(ep):
        return None
    try:
        data = await _control_call(ep, "GET", MODEL_HOST_RUNTIME_STATUS_PATH,
                                   timeout=MODEL_HOST_PROBE_TIMEOUT_SECONDS)
    except ActionError:
        return None
    state = data.get("runtime")
    if state in _STOPPED_STATES:
        return "stopped"
    if state == "activating":
        return "starting"
    models = data.get("models") if isinstance(data.get("models"), dict) else {}
    value = models.get(model)
    return value if value in MODEL_HOST_MODEL_STATES else None


async def stop_runtime(ep: Any) -> Dict[str, Any]:
    """Save sessions + stop NInfer runtime (POST /control/stop). Raises ActionError (409 busy)."""
    data = await _control_call(ep, "POST", MODEL_HOST_RUNTIME_STOP_PATH, {},
                               timeout=MODEL_HOST_CONTROL_TIMEOUT_SECONDS)
    state = data.get("runtime") if isinstance(data.get("runtime"), str) and _RUNTIME_RE.match(data["runtime"]) else ""
    # parked at once: next poll must not reach :1236 before control says stopped
    _park(ep, _stopped_status(ep, data, "deactivating" if data.get("stopping") else (state or "inactive")))
    invalidate(getattr(ep, "id", None))
    return {"stopping": bool(data.get("stopping")), "runtime_state": state}


async def sleep_runtime(ep: Any, model: str = "") -> Dict[str, Any]:
    """Suspend a loaded model now (POST /control/sleep; ``model`` "" = the loaded one): VRAM back,
    the next request wakes it (~2 s). Raises ActionError (409: not running, no suspend, busy)."""
    _require_control(ep)
    body = {"model": model} if model and _PROFILE_WORD_RE.match(model) else {}
    data = await _control_call(ep, "POST", MODEL_HOST_RUNTIME_SLEEP_PATH, body,
                               timeout=MODEL_HOST_CONTROL_TIMEOUT_SECONDS * 12)
    invalidate(getattr(ep, "id", None))
    residency = data.get("residency") if data.get("residency") in ("resident", "suspended") else "suspended"
    logger.info("Host %s: model put to sleep", getattr(ep, "name", "") or getattr(ep, "id", ""))
    return {"sleeping": data.get("sleeping") is True, "residency": residency,
            "model": data["model"] if isinstance(data.get("model"), str) else model}


async def model_action(ep: Any, model: str, action: str) -> Dict[str, Any]:
    """Router: preload (``load``, starts a stopped server first), ``unload`` or ``sleep`` one model
    (POST /control/model). Raises ActionError."""
    _require_control(ep)
    if action not in MODEL_HOST_MODEL_ACTIONS:
        raise ActionError(f"action: must be one of {', '.join(MODEL_HOST_MODEL_ACTIONS)}", status=400)
    if not (isinstance(model, str) and _PROFILE_WORD_RE.match(model)):
        raise ActionError("model: not a model of this host", status=400)
    data = await _control_call(ep, "POST", MODEL_HOST_MODEL_PATH, {"model": model, "action": action},
                               timeout=_wake_seconds(ep) if action == "load" else MODEL_HOST_CONTROL_TIMEOUT_SECONDS * 12)
    invalidate(getattr(ep, "id", None))
    _PARKED.pop(str(getattr(ep, "id", "")), None)
    try:
        from src.models.reasoning_effort import forget_evidence
        forget_evidence(getattr(ep, "base_url", "") or "")
    except Exception:
        logger.debug("probe evidence reset failed", exc_info=True)
    state = data.get("state") if isinstance(data.get("state"), str) and _RUNTIME_RE.match(data["state"]) else ""
    logger.info("Host %s: %s %s (%s)", getattr(ep, "name", "") or getattr(ep, "id", ""), action, model, state or "-")
    return {"model": model, "action": action, "queued": data.get("queued") is True, "state": state}


def _drop_seen_view(ep: Any) -> None:
    """Forget the last profile read: the next read (and the room estimate) takes the host's history afresh."""
    ep_id = str(getattr(ep, "id", "") or "")
    _PROFILE_SEEN.pop(ep_id, None)
    _PROFILE_SEEN_AT.pop(ep_id, None)
    invalidate(ep_id or None)


async def forget_history(ep: Any, model: str = "") -> Dict[str, Any]:
    """Move the fit history of ``model`` ("" = every model) aside on the host (POST /control/history/forget):
    the room estimator relearns from the next starts. ``batch`` undoes it (restore_history). Raises ActionError."""
    _require_control(ep)
    if model and not _PROFILE_WORD_RE.match(model):
        raise ActionError("model: not a model of this host", status=400)
    data = await _control_call(ep, "POST", MODEL_HOST_HISTORY_FORGET_PATH, {"model": model} if model else {},
                               timeout=_wake_seconds(ep))
    _drop_seen_view(ep)
    n = _int(data.get("forgotten")) or 0
    batch = data.get("batch") if isinstance(data.get("batch"), str) and _BATCH_RE.match(data["batch"]) else None
    logger.info("Host %s: fit history forgotten (%s, %d records)", getattr(ep, "name", "") or getattr(ep, "id", ""),
                model or "all models", n)
    return {"forgotten": n, "batch": batch if n else None, "model": model or None}


async def restore_history(ep: Any, batch: str) -> Dict[str, Any]:
    """Undo a forget: batch ``batch`` back into the host's history (POST /control/history/restore)."""
    _require_control(ep)
    if not (isinstance(batch, str) and _BATCH_RE.match(batch)):
        raise ActionError("batch: send the batch the forget answered", status=400)
    data = await _control_call(ep, "POST", MODEL_HOST_HISTORY_RESTORE_PATH, {"batch": batch}, timeout=_wake_seconds(ep))
    _drop_seen_view(ep)
    n = _int(data.get("restored")) or 0
    logger.info("Host %s: fit history restored (%d records)", getattr(ep, "name", "") or getattr(ep, "id", ""), n)
    return {"restored": n, "batch": batch}


async def start_runtime(ep: Any) -> Dict[str, Any]:
    """After a failed start (start limit): reset-failed + start (POST /control/start). Raises ActionError."""
    _require_control(ep)
    data = await _control_call(ep, "POST", MODEL_HOST_RUNTIME_START_PATH, {}, timeout=_wake_seconds(ep))
    invalidate(getattr(ep, "id", None))
    _PARKED.pop(str(getattr(ep, "id", "")), None)
    logger.info("Host %s: start again (start limit cleared)", getattr(ep, "name", "") or getattr(ep, "id", ""))
    return {"starting": data.get("starting") is True}


def idle_unload_support(ep: Any, status: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """{"supported": True | False | None (not known yet), "reason"} for Options > Unload when idle."""
    ep_id = str(getattr(ep, "id", "") or "")
    opts = host_options(ep_id)
    runtime = (status or {}).get("runtime") or (opts.get("runtime") if opts.get("runtime") != "auto" else None)
    if runtime == "ninfer":
        if not control_url(ep) or not host_api_key(ep):
            return {"supported": False, "reason": NINFER_UNLOAD_NEEDS_CONTROL}
        if _NO_RUNTIME_CONTROL.get(ep_id, 0.0) > time.monotonic():
            return {"supported": False, "reason": "The control endpoint has no /control/stop: update "
                                                  "the NInfer control endpoint on the GPU machine."}
        return {"supported": True, "reason": "Stops the NInfer runtime through the control endpoint "
                                             "(sessions saved); the next request starts it again."}
    if not runtime:
        return {"supported": None, "reason": "Known once the host answers."}
    if ((status or {}).get("capabilities") or {}).get("unload"):
        return {"supported": True, "reason": ""}
    return {"supported": False, "reason": f"{RUNTIME_LABELS.get(runtime, runtime)} has no API to unload a model."}


def _idle_unsupported(ep: Any, status: Optional[Dict[str, Any]]) -> bool:
    """True (logged once per reason) when idle unload cannot act on this host."""
    ep_id = str(getattr(ep, "id", "") or "")
    support = idle_unload_support(ep, status)
    if support["supported"] is not False:
        if support["supported"]:
            _IDLE_UNSUPPORTED_LOGGED.pop(ep_id, None)
        return False
    if _IDLE_UNSUPPORTED_LOGGED.get(ep_id) != support["reason"]:
        _IDLE_UNSUPPORTED_LOGGED[ep_id] = support["reason"]
        logger.warning("Idle unload set on %s but not supported: %s", getattr(ep, "name", "") or ep_id,
                       support["reason"])
    return True


# ── keepalive and idle unload ─────────────────────────────────────────────

def seconds_since_host_use(url: str, *, now: Optional[float] = None, requests_only: bool = False) -> float:
    """Seconds since this process last used host (request, load / unload, start).

    ``requests_only``: model requests only (inf when none).
    """
    now = now or time.time()
    key = host_key(url)
    latest = 0.0 if requests_only else _STARTED
    try:
        from src.models import llm_core
        for k, ts in list(getattr(llm_core, "_model_activity", {}).items()):
            if host_key(str(k).split("|", 1)[0]) == key:
                latest = max(latest, float(ts))
    except Exception:
        pass
    if requests_only:
        return max(0.0, now - latest) if latest else float("inf")
    for root, ts in list(_LAST_ACTION.items()):
        if host_key(root) == key:
            latest = max(latest, ts)
    return max(0.0, now - latest)


def _host_busy(url: str) -> bool:
    try:
        from src.models import llm_core
        key = host_key(url)
        for flight_url, count in llm_core.model_requests_in_flight().items():
            if count > 0 and host_key(flight_url) == key:
                return True
        current = getattr(llm_core, "_LOCAL_MODEL_CURRENT", {}) or {}
        for gate_key, entry in list(current.items()):
            gate = str(gate_key).rstrip("/")
            if entry and (key == gate or key.startswith(gate + "/")):
                return True
    except Exception:
        pass
    return False


async def maintenance_pass(*, now: Optional[float] = None) -> List[Dict[str, Any]]:
    """One keepalive / idle-unload round. Returns actions (tests, log)."""
    opts = {k: v for k, v in load_all_options().items()
            if v.get("keepalive") or v.get("idle_unload_minutes")}
    if not opts:
        return []
    done: List[Dict[str, Any]] = []
    for ep in _endpoint_rows(opts.keys()):
        o = opts.get(str(ep.id)) or {}
        base = getattr(ep, "base_url", "") or ""
        status = None
        if o.get("keepalive"):
            status = await endpoint_status(ep, force=True)
            done.append({"endpoint_id": ep.id, "did": "keepalive", "state": status.get("state")})
        minutes = int(o.get("idle_unload_minutes") or 0)
        if not minutes:
            continue
        # Unsupported known from cache -> no probe (probe would start a stopped NInfer)
        cached = status or cached_status(str(ep.id))
        if cached and _idle_unsupported(ep, cached):
            continue
        idle = seconds_since_host_use(base, now=now)
        if idle < minutes * 60 or _host_busy(base):
            continue
        status = status or await endpoint_status(ep)
        if _idle_unsupported(ep, status):
            continue
        slots = status.get("slots") or {}
        if status.get("state") != "up" or not status.get("loaded") or slots.get("busy"):
            continue
        if not (status.get("capabilities") or {}).get("unload"):
            continue
        for model in list(status.get("loaded") or []):
            try:
                await host_action(ep, "unload", model)
                done.append({"endpoint_id": ep.id, "did": "unload", "model": model})
                logger.info("Idle unload: %s on %s after %d min idle", model, ep.name, int(idle // 60))
            except ActionError as exc:
                done.append({"endpoint_id": ep.id, "did": "unload_failed", "model": model, "error": str(exc)})
    return done


async def maintenance_loop(interval: float = MODEL_HOST_MAINTENANCE_SECONDS) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            await maintenance_pass()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Model host maintenance failed: %s", type(exc).__name__)
        try:
            from src.models import autofit
            await autofit.tick_all()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Model auto-fit pass failed: %s", type(exc).__name__)


# ── roles ─────────────────────────────────────────────────────────────────

def _embedding_assignment(endpoints: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    try:
        from src.models.embeddings import _load_persisted_endpoint
        saved = _load_persisted_endpoint() or {}
    except Exception:
        saved = {}
    url = saved.get("url") or os.environ.get("EMBEDDING_URL", "")
    model = saved.get("model") or os.environ.get("EMBEDDING_MODEL", "")
    ep_id = ""
    if url:
        key = host_key(url)
        for eid, info in endpoints.items():
            if info.get("key") == key:
                ep_id = eid
                break
    return {"endpoint_id": ep_id, "model": model if url else "", "url_set": bool(url)}


def role_assignments(settings: Dict[str, Any], endpoints: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{role: {"endpoint_id", "model"}} as configured."""
    out = {}
    for role, (ep_key, model_key) in ROLE_SETTING_KEYS.items():
        out[role] = {"endpoint_id": str(settings.get(ep_key) or ""), "model": str(settings.get(model_key) or "")}
    out["embeddings"] = _embedding_assignment(endpoints)
    return out


def role_chain(role: str, settings: Dict[str, Any], endpoints: Dict[str, Dict[str, Any]],
               state_of: Callable[[str], Optional[str]],
               loaded_of: Optional[Callable[[str, Dict[str, Any]], Optional[Dict[str, Any]]]] = None
               ) -> Dict[str, Any]:
    """Which host serves ``role`` now, and fallbacks.

    ``loaded_of(role, settings)``: the loaded-model entry an unset role starts with
    (src/models/role_resolve.py ``loaded_target``); None = no such entry.

    Chains follow src/models/endpoints.py, src/models/task_endpoint.py.
    """
    if role not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}")
    assigned = role_assignments(settings, endpoints)

    def entry(source: str, ep_id: str, model: str) -> Dict[str, Any]:
        info = endpoints.get(ep_id) or {}
        state = state_of(ep_id) if info else None
        usable = bool(info) and bool(info.get("enabled", True)) and state not in ("down", "error") and bool(model)
        return {"source": source, "endpoint_id": ep_id, "endpoint_name": info.get("name") or "",
                "model": model, "state": state if info else "missing", "usable": usable}

    def _live(ep_id: str, info: Dict[str, Any]) -> bool:
        state = state_of(ep_id)
        if not info.get("enabled", True) or state in ("down", "error"):
            return False
        return state in ("up", "full") or info.get("has_models", True)
    any_live = any(_live(ep_id, info) for ep_id, info in endpoints.items())

    def pseudo(source: str, name: str, state: Optional[str] = "up", usable: bool = True) -> Dict[str, Any]:
        return {"source": source, "endpoint_id": "", "endpoint_name": name,
                "model": "", "state": state, "usable": usable}

    chain: List[Dict[str, Any]] = []
    if loaded_of is not None and role in ROLE_LOADED_ROLES and not assigned[role].get("endpoint_id"):
        try:
            loaded = loaded_of(role, settings)
        except Exception as exc:
            logger.debug("loaded model entry for %s failed: %s", role, type(exc).__name__)
            loaded = None
        if loaded:
            chain.append(loaded)

    def add(source: str, a: Dict[str, Any]):
        if a.get("endpoint_id"):
            chain.append(entry(source, a["endpoint_id"], a.get("model") or ""))

    def add_fallbacks(r: str):
        for fb in settings.get(ROLE_FALLBACK_KEYS[r]) or []:
            if isinstance(fb, dict) and fb.get("endpoint_id"):
                chain.append(entry(f"{r} fallback", str(fb["endpoint_id"]), str(fb.get("model") or "")))

    if role == "embeddings":
        add("embeddings", assigned["embeddings"])
        chain.append(pseudo("builtin", "Built-in embedder"))
    elif role in ("vision", "image"):
        add(role, assigned[role])
        if role == "vision":
            add_fallbacks("vision")
        chain.append(pseudo("auto", "A known model found by name", None, any_live))
    elif role == "teacher":
        add("teacher", assigned["teacher"])
    elif role == "reviewer":
        add("reviewer", assigned["reviewer"])
        add_fallbacks("reviewer")
        chain.append(pseudo("chat", "The chat's own model", None, any_live))
    else:
        if role in ("lookout", "task", "research"):
            add(role, assigned[role])
        if role in ("utility", "lookout", "task", "research"):
            add("utility", assigned["utility"])
        if role == "utility":
            add_fallbacks("utility")
        add("main", assigned["main"])
        if role == "main":
            add_fallbacks("main")
        if role == "task":
            add_fallbacks("utility")
        if role == "lookout":
            chain.append(pseudo("chat", "The chat's own model", None, any_live))
    effective = next((c for c in chain if c["usable"]), None)
    configured = chain[0] if chain and chain[0]["source"] == role else None
    loaded_entry = chain[0] if chain and chain[0]["source"] == "loaded" else None
    fallbacks = []
    if role in ROLE_FALLBACK_KEYS:
        fallbacks = [{"endpoint_id": str(fb.get("endpoint_id") or ""), "model": str(fb.get("model") or "")}
                     for fb in settings.get(ROLE_FALLBACK_KEYS[role]) or [] if isinstance(fb, dict)]
    return {"role": role, "label": ROLE_LABELS[role], "help": ROLE_HELP[role], "configured": configured,
            "chain": chain, "effective": effective, "fallbacks": fallbacks,
            "has_fallbacks": role in ROLE_FALLBACK_KEYS, "loaded": loaded_entry,
            "follows_loaded": role in ROLE_LOADED_ROLES}


def _clean_fallbacks(fallbacks: Any) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for fb in fallbacks if isinstance(fallbacks, list) else []:
        if not isinstance(fb, dict):
            continue
        ep_id, model = str(fb.get("endpoint_id") or "").strip(), str(fb.get("model") or "").strip()
        if ep_id and model and {"endpoint_id": ep_id, "model": model} not in out:
            out.append({"endpoint_id": ep_id, "model": model})
    return out[:10]


def set_role(role: str, endpoint_id: str, model: str, *, fallbacks: Any = None) -> Dict[str, Any]:
    """Point settings-backed role at ``endpoint_id`` + ``model`` (empty = unset)."""
    if role not in ROLE_SETTING_KEYS:
        raise ValueError(f"role must be one of {', '.join(ROLE_SETTING_KEYS)}")
    from src.settings.store import load_settings, save_settings, settings_lock
    ep_key, model_key = ROLE_SETTING_KEYS[role]
    with settings_lock():
        settings = dict(load_settings())
        settings[ep_key] = str(endpoint_id or "")
        settings[model_key] = str(model or "") if endpoint_id else ""
        if endpoint_id and role in ROLE_ON_SWITCH:
            settings[ROLE_ON_SWITCH[role]] = True
        if fallbacks is not None and role in ROLE_FALLBACK_KEYS:
            settings[ROLE_FALLBACK_KEYS[role]] = _clean_fallbacks(fallbacks)
        save_settings(settings)
    return {"role": role, "endpoint_id": settings[ep_key], "model": settings[model_key]}


def embeddings_url(base_url: str) -> str:
    """OpenAI-compatible embeddings URL of host."""
    return f"{host_root(base_url)}/v1/embeddings"
