"""Reasoning effort: one picker, every provider that takes it.

Our levels mapped per route to wire format; missing level -> nearest at or below.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from src.constants import (
    NINFER_FAMILY_REASONING_LEVEL_MAP,
    NINFER_REASONING_LEVELS,
    REASONING_PROBE_TIMEOUT_SECONDS,
    REASONING_PROBE_TTL_SECONDS,
)

logger = logging.getLogger(__name__)

STANDARD_REASONING_LEVELS = ["low", "medium", "high", "xhigh", "max", "ultra"]
_LEVEL_RANK = {name: i for i, name in enumerate(STANDARD_REASONING_LEVELS)}
_NATIVE_RANK = {"none": -2, "minimal": -1, "low": 0, "medium": 1, "high": 2, "xhigh": 3, "max": 4}

ANTHROPIC_THINKING_BUDGETS = {
    "low": 2048, "medium": 6144, "high": 12288, "xhigh": 24576, "max": 32768, "ultra": 49152,
}
_ANTHROPIC_MIN_BUDGET = 1024
_ANTHROPIC_ANSWER_ROOM = 1024

_MODEL_REASONING_CATALOG: dict[str, dict[str, Any]] = {
    "gpt-6-astra": {"default_reasoning_level": "low"},
    "gpt-5.6-sol": {"default_reasoning_level": "low"},
    "gpt-5.6-terra": {"default_reasoning_level": "medium"},
    "gpt-5.6-luna": {"default_reasoning_level": "medium"},
    "gpt-5.5": {"default_reasoning_level": "medium"},
    "gpt-5.4": {"default_reasoning_level": "medium"},
}

STYLE_OPENAI = "openai_effort"
STYLE_OPENROUTER = "openrouter"
STYLE_ANTHROPIC_EFFORT = "anthropic_effort"
STYLE_ANTHROPIC_BUDGET = "anthropic_budget"
STYLE_DEEPSEEK = "deepseek"
STYLE_OLLAMA_THINK = "ollama_think"
STYLE_LOCAL = "local_effort"


def _leaf(model: str) -> str:
    return str(model or "").strip().lower().split("/")[-1]


def _host_is(url: str, *domains: str) -> bool:
    try:
        host = (urlparse(url or "").hostname or "").lower()
    except ValueError:
        return False
    return any(host == d or host.endswith("." + d) for d in domains)


def _port(url: str) -> Optional[int]:
    try:
        return urlparse(url or "").port
    except ValueError:
        return None


def map_level(level: str, ladder: List[str]) -> Optional[str]:
    """Provider value for our level: highest at or below, else provider's lowest."""
    rank = _LEVEL_RANK.get(str(level or "").lower())
    if rank is None or not ladder:
        return None
    ranked = sorted(ladder, key=lambda v: _NATIVE_RANK.get(v, 0))
    below = [v for v in ranked if _NATIVE_RANK.get(v, 0) <= rank]
    return below[-1] if below else ranked[0]


# ── model families (hosted APIs) ──────────────────────────────────────────

def _openai_ladder(model: str) -> Optional[List[str]]:
    leaf = _leaf(model)
    if re.match(r"^o[134](?:$|[-_.])", leaf):
        return ["low", "medium", "high"]
    m = re.match(r"^gpt-(\d+)(?:\.(\d+))?", leaf)
    if m:
        major, minor = int(m.group(1)), int(m.group(2) or 0)
        if major >= 6 or (major == 5 and minor >= 2):
            return ["low", "medium", "high", "xhigh"]
        if major == 5:
            if "chat" in leaf:
                return None
            return ["minimal", "low", "medium", "high"]
        return None
    if "codex" in leaf:
        return ["low", "medium", "high", "xhigh"]
    if leaf.startswith("gpt-oss"):
        return ["low", "medium", "high"]
    return None


_CLAUDE_NEW = re.compile(r"claude-(opus|sonnet|haiku|fable|mythos)-(\d+)(?:-(\d{1,2}))?(?!\d)")
_CLAUDE_OLD = re.compile(r"claude-(\d)-(\d)-(opus|sonnet|haiku)")


def anthropic_reasoning(model: str) -> Optional[Dict[str, Any]]:
    """Claude effort shape: {"style", "ladder", "always_on"} or None."""
    leaf = _leaf(model)
    m = _CLAUDE_NEW.search(leaf)
    if m:
        family, major, minor = m.group(1), int(m.group(2)), int(m.group(3) or 0)
        five = ["low", "medium", "high", "xhigh", "max"]
        if family in {"fable", "mythos"} or major >= 5:
            return {"style": STYLE_ANTHROPIC_EFFORT, "ladder": five, "always_on": True}
        if major == 4 and minor >= 7:
            return {"style": STYLE_ANTHROPIC_EFFORT, "ladder": five, "always_on": False}
        if major == 4 and minor == 6:
            return {"style": STYLE_ANTHROPIC_EFFORT, "ladder": ["low", "medium", "high", "max"],
                    "always_on": False}
        if major == 4:
            return {"style": STYLE_ANTHROPIC_BUDGET, "ladder": [], "always_on": False}
        return None
    m = _CLAUDE_OLD.search(leaf)
    if m and (int(m.group(1)), int(m.group(2))) >= (3, 7):
        return {"style": STYLE_ANTHROPIC_BUDGET, "ladder": [], "always_on": False}
    return None


def _is_harmony(model: str) -> bool:
    return "gpt-oss" in str(model or "").lower()


def _is_mistral_reasoner(model: str) -> bool:
    leaf = _leaf(model)
    return any(p in leaf for p in ("magistral", "mistral-small", "mistral-medium"))


def _openrouter_name_guess(model: str) -> bool:
    leaf = _leaf(model)
    return bool(_openai_ladder(model) or anthropic_reasoning(model)
                or any(p in leaf for p in ("gemini-2.5", "gemini-3", "grok", "deepseek-r1", "deepseek-v4",
                                            "qwen3", "qwen4", "magistral", "kimi-k2-thinking", "glm-4.6", "glm-5")))


# ── probe evidence (local servers, OpenRouter catalog) ────────────────────

_EVIDENCE: Dict[tuple, tuple] = {}
_OPENROUTER: Dict[str, Any] = {"at": -1.0, "models": None}
_PROBING: set = set()
_lock = threading.Lock()
_Thread = threading.Thread


def _root(url: str) -> str:
    try:
        from src.models.hosts import host_root
        return host_root(url)
    except Exception:
        return (url or "").rstrip("/")


def _is_local(url: str) -> bool:
    try:
        from src.models.context import is_local_endpoint
        return bool(is_local_endpoint(url))
    except Exception:
        return False


def cached_evidence(url: str, model: str) -> Optional[Dict[str, Any]]:
    """Probe evidence for (server, model), or None."""
    if _host_is(url, "openrouter.ai"):
        models = _OPENROUTER.get("models")
        if models is None:
            return None
        params = models.get(str(model or ""))
        if params is None:
            return {"known": False}
        return {"known": True, "effort": bool({"reasoning", "reasoning_effort"} & set(params))}
    hit = _EVIDENCE.get((_root(url), str(model or "")))
    return dict(hit[1]) if hit else None


def _evidence_fresh(url: str, model: str) -> bool:
    if _host_is(url, "openrouter.ai"):
        return time.monotonic() - _OPENROUTER["at"] < REASONING_PROBE_TTL_SECONDS
    hit = _EVIDENCE.get((_root(url), str(model or "")))
    return bool(hit) and time.monotonic() - hit[0] < REASONING_PROBE_TTL_SECONDS


def _needs_probe(url: str) -> bool:
    return _host_is(url, "openrouter.ai") or _is_local(url) or _is_host_url(url)


def _is_host_url(url: str) -> bool:
    """user-run machine, also when endpoint keyed (is_local_endpoint calls that proxy)."""
    try:
        from src.models.hosts import is_host_url
        return bool(is_host_url(url))
    except Exception:
        return False


def _probe_client():
    import httpx
    return httpx.AsyncClient(timeout=httpx.Timeout(REASONING_PROBE_TIMEOUT_SECONDS))


async def probe_reasoning_support(url: str, model: str, headers: Optional[Dict] = None) -> Optional[Dict[str, Any]]:
    """Ask server what model takes; cached REASONING_PROBE_TTL_SECONDS."""
    if not _needs_probe(url) or _evidence_fresh(url, model):
        return cached_evidence(url, model)
    hdrs = {k: v for k, v in dict(headers or {}).items() if isinstance(v, str)}
    if not _host_is(url, "openrouter.ai") and not any(k.lower() == "authorization" for k in hdrs):
        from src.models.hosts import probe_headers
        hdrs.update(await asyncio.to_thread(probe_headers, url))
    async with _probe_client() as client:
        if _host_is(url, "openrouter.ai"):
            models: Dict[str, List[str]] = {}
            try:
                r = await client.get("https://openrouter.ai/api/v1/models", headers=hdrs)
                for item in (r.json().get("data") or []) if r.status_code == 200 else []:
                    if isinstance(item, dict) and item.get("id"):
                        models[str(item["id"])] = [str(p) for p in item.get("supported_parameters") or []]
            except Exception as exc:
                logger.debug("OpenRouter catalog fetch failed: %s", exc)
            _OPENROUTER.update(at=time.monotonic(), models=models or _OPENROUTER.get("models"))
            return cached_evidence(url, model)
        root = _root(url)
        evidence: Dict[str, Any] = {"server": None, "thinking": None, "effort_template": None}
        answered = False
        try:
            r = await client.post(f"{root}/api/show", json={"model": model}, headers=hdrs)
            answered = True
            data = r.json() if r.status_code == 200 else None
            if isinstance(data, dict) and isinstance(data.get("capabilities"), list):
                evidence["server"] = "ollama"
                evidence["thinking"] = "thinking" in [str(c).lower() for c in data["capabilities"]]
        except Exception:
            pass
        if evidence["server"] is None and answered:
            try:
                r = await client.get(f"{root}/props", headers=hdrs)
                data = r.json() if r.status_code == 200 else None
                template = data.get("chat_template") if isinstance(data, dict) else None
                if isinstance(template, str) and template:
                    evidence["server"] = "llamacpp"
                    evidence["effort_template"] = "reasoning_effort" in template
                    evidence["thinking"] = evidence["effort_template"] or "enable_thinking" in template
            except Exception:
                pass
        if evidence["server"] is None and answered:
            try:
                r = await client.get(f"{root}/v1/models", headers=hdrs)
                data = r.json() if r.status_code == 200 else None
                entries = data.get("data") if isinstance(data, dict) else None
                ninfer_models = [m for m in entries or [] if isinstance(m, dict)
                                 and str(m.get("owned_by") or "").lower() == "ninfer"]
                if ninfer_models:
                    evidence.update(server="ninfer", thinking=True, effort_template=True,
                                    levels=ninfer_levels(url, model), vision=_ninfer_row_vision(ninfer_models, url, model))
            except Exception:
                pass
        key = (root, str(model or ""))
        if not answered:
            # No answer: keep old evidence, don't cache
            old = _EVIDENCE.get(key)
            return dict(old[1]) if old else None
        _EVIDENCE[key] = (time.monotonic(), evidence)
        return dict(evidence)


def _ninfer_row_vision(rows: List[Dict[str, Any]], url: str, model: str) -> bool:
    tail = str(model or "").split("/")[-1]
    row = next((m for m in rows if str(m.get("id") or "").split("/")[-1] == tail), None) \
        or next((m for m in rows if tail and tail in (m.get("aliases") or [])), None)
    if row is None and len(rows) == 1 and not model:
        row = rows[0]
    mods = (row or {}).get("modalities")
    if isinstance(mods, dict) and isinstance(mods.get("vision"), bool):
        return mods["vision"]
    return bool(_view_vision(url, model))


def _view_vision(url: str, model: str) -> Optional[bool]:
    try:
        from src.models.hosts import ninfer_model_vision_for_url
        return ninfer_model_vision_for_url(url, model)
    except Exception:
        return None


_QUEUE: List[tuple] = []
_WORKER: Dict[str, Any] = {"thread": None}


def schedule_probe(url: str, model: str, headers: Optional[Dict] = None) -> None:
    """Queue probe (one worker, one at a time) when evidence missing or stale."""
    if not _needs_probe(url) or _evidence_fresh(url, model):
        return
    key = ("openrouter", "") if _host_is(url, "openrouter.ai") else (_root(url), str(model or ""))
    with _lock:
        if key in _PROBING:
            return
        _PROBING.add(key)
        _QUEUE.append((key, url, model, headers))
        worker = _WORKER["thread"]
        if worker is not None and worker.is_alive():
            return
        worker = _Thread(target=_drain_probe_queue, name="reasoning-probe", daemon=True)
        _WORKER["thread"] = worker
    worker.start()


def _drain_probe_queue() -> None:
    while True:
        with _lock:
            if not _QUEUE:
                _WORKER["thread"] = None
                return
            key, url, model, headers = _QUEUE.pop(0)
        try:
            asyncio.run(probe_reasoning_support(url, model, headers))
        except Exception as exc:
            logger.debug("Reasoning probe failed for %s: %s", model, exc)
        finally:
            with _lock:
                _PROBING.discard(key)


def forget_evidence(url: str) -> None:
    """Drop probe evidence for server behind ``url`` (e.g. --vision changed)."""
    root = _root(url)
    for key in [k for k in _EVIDENCE if k[0] == root]:
        _EVIDENCE.pop(key, None)


def clear_probe_cache() -> None:
    _EVIDENCE.clear()
    _LEARNED_EFFORT.clear()
    _FORCED_ROUTES.clear()
    _OPENROUTER.update(at=-1.0, models=None)


# ── host-declared levels ──────────────────────────────────────────────────

NINFER_LEVELS = NINFER_REASONING_LEVELS
_REJECTED_EFFORT_FALLBACK = {"high": "xhigh", "max": "xhigh", "minimal": "low"}
_LEARNED_EFFORT: Dict[Tuple[str, str], Dict[str, str]] = {}
_NINFER_TEMPLATE_KWARGS = ("enable_thinking", "reasoning_effort", "preserve_thinking")


def host_reasoning_levels(url: Optional[str]) -> List[str]:
    """Host-set reasoning values (the Models window, the host's Server tab), ladder order; [] = detect."""
    if not url:
        return []
    try:
        from src.models.hosts import clean_reasoning_levels, host_option_for_url
        return clean_reasoning_levels(host_option_for_url(url, "reasoning_levels"))
    except Exception:
        return []


def ninfer_model_levels(url: Optional[str], model: str) -> List[str]:
    """Efforts ``model``'s own template takes on a NInfer host (one router serves Qwen3.8 and Qwen4, whose ladders
    differ): the profile view's row / family; [] unknown."""
    if not url:
        return []
    try:
        from src.models.hosts import ninfer_model_reasoning_levels_for_url
        return list(ninfer_model_reasoning_levels_for_url(url, model) or [])
    except Exception:
        return []


def ninfer_family_level_map(url: Optional[str], model: str) -> Dict[str, str]:
    """The levels ``model``'s template renders as another (Qwen4: medium as high, minimal as low)."""
    if not url:
        return {}
    try:
        from src.models.hosts import ninfer_model_family_for_url
        return dict(NINFER_FAMILY_REASONING_LEVEL_MAP.get(ninfer_model_family_for_url(url, model) or "") or {})
    except Exception:
        return {}


def ninfer_levels(url: Optional[str], model: str, fallback: Optional[List[str]] = None) -> List[str]:
    """Efforts ``model``'s template takes on a NInfer host: its own (ninfer_model_levels), else ``fallback``, else
    the host default."""
    return list(ninfer_model_levels(url, model) or fallback or NINFER_LEVELS)


def _host_runtime(url: str) -> str:
    """Host runtime: set one, else cached detection ("" unknown). No network."""
    try:
        from src.models.hosts import _STATUS, host_key, host_option_for_url
        runtime = str(host_option_for_url(url, "runtime") or "")
        if runtime:
            return runtime
        key = host_key(url)
        for _exp, status in list(_STATUS.values()):
            if key and status.get("key") == key and status.get("runtime"):
                return str(status["runtime"])
    except Exception:
        pass
    return ""


def _level_map(ladder: List[str]) -> Dict[str, str]:
    """"high" -> "xhigh" on ladder with xhigh but no high (NInfer)."""
    return {"high": "xhigh"} if "high" not in ladder and "xhigh" in ladder else {}


def learned_effort(url: str, value: Optional[str], model: str = "") -> Optional[str]:
    """Learned replacement for ``value`` on this server and model, else ``value``."""
    if not value:
        return value
    return (_LEARNED_EFFORT.get((_root(url), _leaf(model))) or {}).get(str(value), value)


def retry_payload_for_rejected_effort(payload: Dict[str, Any], url: str, status: int,
                                      body: str) -> Optional[Dict[str, Any]]:
    """Retry payload after 400 ``reasoning_effort_not_supported`` (effort mapped) or
    ``response_format_not_supported`` (NInfer-all without ``--structured-output``: sent without it,
    remembered per host + model); also a refused reasoning switch (``_refuses_thinking_off``). None = nothing to retry."""
    if status == 400 and isinstance(payload.get("reasoning"), dict) and _refuses_thinking_off(body):
        model = str(payload.get("model") or "")
        _THINKING_ALWAYS_ON.add((_root(url), _leaf(model)))
        logger.info("Server %s model %s always reasons; sending without the switch", _root(url), model)
        return {k: v for k, v in payload.items() if k != "reasoning"}
    if status == 400 and payload.get("response_format") is not None \
            and _error_code(body) == "response_format_not_supported":
        model = str(payload.get("model") or "")
        _NO_STRUCTURED.add((_root(url), model))
        logger.info("Server %s model %s has no structured output; sending without response_format",
                    _root(url), model)
        return {k: v for k, v in payload.items() if k != "response_format"}
    if status != 400 or "reasoning_effort_not_supported" not in str(body or ""):
        return None
    kwargs = payload.get("chat_template_kwargs") if isinstance(payload.get("chat_template_kwargs"), dict) else {}
    sent = str(payload.get("reasoning_effort") or kwargs.get("reasoning_effort") or "").lower()
    replacement = _REJECTED_EFFORT_FALLBACK.get(sent)
    if not replacement:
        return None
    model = _leaf(str(payload.get("model") or ""))
    _LEARNED_EFFORT.setdefault((_root(url), model), {})[sent] = replacement
    logger.info("Server %s model %s rejects reasoning_effort=%s; sending %s", _root(url), model, sent, replacement)
    out = dict(payload)
    if "reasoning_effort" in out:
        out["reasoning_effort"] = replacement
    if kwargs.get("reasoning_effort"):
        out["chat_template_kwargs"] = {**kwargs, "reasoning_effort": replacement}
    return out


_THINKING_ALWAYS_ON: set = set()  # (host root, model) pairs that refused thinking off


def _refuses_thinking_off(body: Any) -> bool:
    """400 of a model whose reasoning cannot be turned off (OpenRouter gives a sentence, no code)."""
    try:
        err = json.loads(body).get("error") if isinstance(body, str) else None
    except (ValueError, AttributeError):
        return False
    return isinstance(err, dict) and str(err.get("message") or "").strip().lower().startswith("reasoning is mandatory")


def thinking_off_ok(url: str, model: str = "") -> bool:
    return (_root(url), _leaf(model)) not in _THINKING_ALWAYS_ON


_NO_STRUCTURED: set = set()  # (host root, model) pairs that refused response_format


def _error_code(body: Any) -> str:
    try:
        err = json.loads(body).get("error") if isinstance(body, str) else None
    except (ValueError, AttributeError):
        return ""
    return str(err.get("code") or "") if isinstance(err, dict) else ""


def structured_output_ok(url: str, model: str = "") -> bool:
    """Host + model not known to refuse ``response_format`` (structured output is per request)."""
    return (_root(url), str(model or "")) not in _NO_STRUCTURED


def structured_output_supported(url: str, model: str) -> bool:
    """Send ``response_format`` to this route: NInfer, the model's profile does not turn ``structured_output`` off
    (contract first value on), and no 400 remembered for it."""
    if not structured_output_ok(url, model) or not is_ninfer_route(url, model):
        return False
    try:
        from src.models.hosts import cached_model_setting_for_url
        return cached_model_setting_for_url(url, model, "structured_output") is not False
    except Exception:
        return True


def is_ninfer_route(url: str, model: str) -> bool:
    """Route host is NInfer (runtime or probe)."""
    return bool(url) and (_host_runtime(url) == "ninfer"
                          or (cached_evidence(url, model) or {}).get("server") == "ninfer"
                          or _root_server(url) == "ninfer")


def _root_server(url: str) -> str:
    """Server kind any model's probe found at ``url``'s root (a host property: a model switch on the
    same router is NInfer from its first request)."""
    root = _root(url)
    for (r, _m), (_at, ev) in list(_EVIDENCE.items()):
        if r == root and isinstance(ev, dict) and ev.get("server"):
            return str(ev["server"])
    return ""


def ninfer_preserve_thinking(url: str, model: str) -> bool:
    """NInfer ``preserve_thinking`` on: the model tab's Keep earlier thinking when set, else the host option
    (auto/on). Same choice the request sends (``request_shape._apply_model_thinking``), so the saved-turn
    replay and the template agree."""
    if not is_ninfer_route(url, model):
        return False
    try:
        from src.models.hosts import host_option_for_url, model_preserve_thinking_for_url
        keep = model_preserve_thinking_for_url(url, model)
        if keep is not None:
            return keep
        return host_option_for_url(url, "preserve_thinking") != "off"
    except Exception:
        return True


def keep_thinking_default(url: str, model: str) -> bool:
    """What Keep earlier thinking's Auto means for ``model`` on ``url`` (the Models window label): NInfer: the
    Server tab's choice; other routes: whether the provider takes reasoning back."""
    if is_ninfer_route(url, model):
        try:
            from src.models.hosts import host_option_for_url
            return host_option_for_url(url, "preserve_thinking") != "off"
        except Exception:
            return True
    from src.constants import THINKING_REPLAY_PROVIDERS
    try:
        return _provider(str(url or "")) in THINKING_REPLAY_PROVIDERS
    except Exception:
        return False


def replay_thinking(url: str, model: str) -> bool:
    """Earlier thinking goes back in the request, exactly as generated, on every round and turn (else never: the
    bytes of a sent row never change). NInfer: always (its ``preserve_thinking`` tells the template whether
    to render closed turns' reasoning). Other routes: the model tab's Keep earlier thinking when set, else
    whether the provider takes ``reasoning_content`` back (``THINKING_REPLAY_PROVIDERS``)."""
    if is_ninfer_route(url, model):
        return True
    try:
        from src.models.hosts import model_preserve_thinking_for_url
        keep = model_preserve_thinking_for_url(url, model)
    except Exception:
        keep = None
    return keep if keep is not None else keep_thinking_default(url, model)


def ninfer_vision(url: str, model: str) -> bool:
    """NInfer serves ``model`` with --vision: the host's fresh word on that model, else probe evidence
    (``modalities.vision``); False if unknown."""
    live = _view_vision(url, model)
    if live is not None:
        return live
    return bool((cached_evidence(url, model) or {}).get("vision"))


def harmonize_ninfer_payload(payload: Dict[str, Any], url: str, model: str) -> None:
    """NInfer-safe thinking switches on NInfer route."""
    if is_ninfer_route(url, model):
        _harmonize_ninfer(payload)


def _harmonize_ninfer(payload: Dict[str, Any]) -> None:
    """One thinking switch for NInfer (mismatch -> 400 ``conflicting_template_option``)."""
    kwargs = payload.get("chat_template_kwargs")
    kwargs = dict(kwargs) if isinstance(kwargs, dict) else {}
    effort = str(payload.get("reasoning_effort") or kwargs.get("reasoning_effort") or "").lower()
    off = effort == "none" or kwargs.get("enable_thinking") is False or payload.get("enable_thinking") is False
    if off or effort:
        kwargs.pop("enable_thinking", None)
        kwargs.pop("reasoning_effort", None)
        payload.pop("enable_thinking", None)
        payload.pop("reasoning_effort", None)
    if off:
        payload["enable_thinking"] = False
    elif effort:
        payload["reasoning_effort"] = effort
    elif isinstance(kwargs.get("enable_thinking"), bool):
        # top-level only, can't conflict
        payload["enable_thinking"] = kwargs.pop("enable_thinking")
    kwargs = {k: v for k, v in kwargs.items() if k in _NINFER_TEMPLATE_KWARGS and v is not None}
    if kwargs:
        payload["chat_template_kwargs"] = kwargs
    else:
        payload.pop("chat_template_kwargs", None)


# ── per-route profile ─────────────────────────────────────────────────────

def _provider(url: str) -> str:
    if not url:
        return ""
    from src.models.llm_core import _detect_provider, _is_ollama_openai_compat_url
    provider = _detect_provider(url)
    if provider == "openai":
        if _host_is(url, "openai.com"):
            return "openai"
        if _host_is(url, "x.ai"):
            return "xai"
        if _host_is(url, "deepseek.com"):
            return "deepseek"
        if _is_ollama_openai_compat_url(url) and _port(url) == 11434:
            return "ollama-v1"
        return "local" if _is_local(url) else "openai-compatible"
    return provider


def _guess_provider(model: str) -> str:
    """Provider for bare model id."""
    if anthropic_reasoning(model):
        return "anthropic"
    if _is_harmony(model):
        return "local"
    if _openai_ladder(model):
        return "openai"
    if "deepseek-v4" in _leaf(model):
        return "deepseek"
    if _is_mistral_reasoner(model):
        return "mistral"
    return ""


def reasoning_profile(model: str, url: Optional[str] = None, *, forced: bool = False) -> Optional[Dict[str, Any]]:
    """Route effort shape: {"style", "ladder", "provider", ...} or None."""
    provider = _provider(url) if url else _guess_provider(model)
    leaf = _leaf(model)
    three = ["low", "medium", "high"]
    if provider == "openai":
        ladder = _openai_ladder(model)
        return {"style": STYLE_OPENAI, "ladder": ladder, "provider": provider} if ladder else None
    if provider == "anthropic":
        info = anthropic_reasoning(model)
        return {**info, "provider": provider} if info else None
    if provider == "openrouter":
        ev = cached_evidence(url, model) if url else None
        supported = ev["effort"] if ev and ev.get("known") else _openrouter_name_guess(model)
        if supported or forced:
            return {"style": STYLE_OPENROUTER, "ladder": ["minimal", "low", "medium", "high", "xhigh"],
                    "provider": provider}
        return None
    if provider == "mistral":
        if _is_mistral_reasoner(model) or forced:
            return {"style": STYLE_OPENAI, "ladder": three, "provider": provider}
        return None
    if provider == "deepseek":
        if "deepseek-v4" in leaf:
            return {"style": STYLE_DEEPSEEK, "ladder": ["high", "max"], "provider": provider}
        return None
    if provider == "xai":
        if "grok-3-mini" in leaf:
            return {"style": STYLE_OPENAI, "ladder": ["low", "high"], "provider": provider}
        return {"style": STYLE_OPENAI, "ladder": three, "provider": provider} if forced else None
    if provider == "groq":
        if _is_harmony(model) or forced:
            return {"style": STYLE_OPENAI, "ladder": three, "provider": provider}
        return None
    if provider in {"ollama", "ollama-v1"}:
        ev = cached_evidence(url, model) if url else None
        thinking = ev.get("thinking") if ev else None
        graded = _is_harmony(model) and thinking is not False
        if graded or forced:
            style = STYLE_OLLAMA_THINK if provider == "ollama" else STYLE_OPENAI
            return {"style": style, "ladder": three, "provider": provider}
        return None
    if provider in {"local", "openai-compatible"}:
        ev = cached_evidence(url, model) if url else None
        ninfer = bool(ev and ev.get("server") == "ninfer") or (bool(url) and _host_runtime(url) == "ninfer")
        levels = ninfer_model_levels(url, model) if ninfer else []
        levels = levels or (host_reasoning_levels(url) if url else [])
        if not levels and ninfer:
            levels = ninfer_levels(url, model, (ev or {}).get("levels"))
        if levels:
            style = STYLE_LOCAL if provider == "local" and not ninfer else STYLE_OPENAI
            fam_map = {k: v for k, v in ninfer_family_level_map(url, model).items() if v in levels} if ninfer else {}
            return {"style": style, "ladder": levels, "provider": provider,
                    "server": "ninfer" if ninfer else None, "level_map": {**_level_map(levels), **fam_map},
                    "template_map": fam_map}
        if ev and ev.get("server") == "ollama":
            graded = _is_harmony(model) and ev.get("thinking") is not False
            return {"style": STYLE_OPENAI, "ladder": three, "provider": "ollama-v1"} if graded or forced else None
        if (ev and ev.get("effort_template")) or _is_harmony(model) or forced:
            style = STYLE_LOCAL if provider == "local" else STYLE_OPENAI
            return {"style": style, "ladder": three, "provider": provider}
        return None
    return None


# ── per-model defaults (the Models window) ────────────────────────────────

_FORCED_ROUTES: set = set()


THINKING_DEFAULT_CHOICES = ("off", "on", *STANDARD_REASONING_LEVELS)


def model_default_choice(endpoint_id: Optional[str], model: str) -> Optional[str]:
    """the Models window Thinking default ("off" / "on" / level), or None."""
    if not endpoint_id:
        return None
    try:
        from src.models.hosts import model_reasoning_defaults
        choice = model_reasoning_defaults(endpoint_id).get(str(model or ""))
    except Exception:
        return None
    return choice if choice in THINKING_DEFAULT_CHOICES else None


def model_default_level(endpoint_id: Optional[str], model: str, url: Optional[str] = None) -> Optional[str]:
    level = model_default_choice(endpoint_id, model)
    if level not in _LEVEL_RANK:
        return None
    if url:
        _FORCED_ROUTES.add((_root(url), str(model or "")))
    return level


def route_default_level(url: Optional[str], model: str,
                        thinking_mode: Optional[str] = None) -> Optional[str]:
    """The Models window default for URL+model-only calls; None when thinking off."""
    if not url or not str(model or "").strip():
        return None
    if str(thinking_mode or "").strip().lower() == "off":
        return None
    try:
        from src.models.hosts import _endpoint_rows, host_key, load_all_options
        ids = [ep_id for ep_id, opts in load_all_options().items()
               if str(model) in ((opts or {}).get("reasoning_defaults") or {})]
        if not ids:
            return None
        key = host_key(url)
        for ep in _endpoint_rows(ids):
            if key and host_key(getattr(ep, "base_url", "") or "") == key:
                return model_default_level(ep.id, model, url)
    except Exception as exc:
        logger.debug("Per-model reasoning default lookup failed: %s", exc)
    return None


def _catalog_default(model: str) -> Optional[str]:
    slug = (model or "").strip().casefold()
    for name, meta in _MODEL_REASONING_CATALOG.items():
        if name.casefold() == slug or name.casefold() == _leaf(model):
            return meta["default_reasoning_level"]
    return None


def _rejected_with_tools(model: str, url: Optional[str]) -> bool:
    """Hosted OpenAI gpt-5.x refuses effort with tools; picker level skips tool turns."""
    if url and (not _host_is(url, "openai.com") or "/responses" in url):
        return False
    if not url and _guess_provider(model) != "openai":
        return False
    from src.models.llm_core import _model_disallows_reasoning_effort_with_chat_tools
    return _model_disallows_reasoning_effort_with_chat_tools(model)


def model_reasoning_metadata(model: str, url: Optional[str] = None,
                             endpoint_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Picker metadata: default, levels with provider values, style. None without control."""
    if not (model or "").strip():
        return None
    default = model_default_level(endpoint_id, model, url)
    profile = reasoning_profile(model, url, forced=bool(default))
    if not profile:
        return None
    no_tools = _rejected_with_tools(model, url)
    groups = []
    for level in STANDARD_REASONING_LEVELS:
        native = provider_value(profile, level)
        if native is not None and groups and groups[-1][0] == native:
            groups[-1][1].append(level)
        else:
            groups.append((native, [level]))
    levels = []
    for native, names in groups:
        effort = native if native in names else names[0]
        desc = f"Sends {native}" if native is not None else ""
        ruled = [n for n in names if (profile.get("template_map") or {}).get(n) == native and n != native]
        if desc and ruled:
            desc += f"; the model's template renders {' and '.join(ruled)} as {native}"
        if desc and no_tools:
            desc += " (chat only; agent turns with tools send none)"
        levels.append({"effort": effort, "description": desc,
                       "aliases": [n for n in names if n != effort]})
    return {
        "default_reasoning_level": default or _catalog_default(model),
        "model_default": default,
        "supported_reasoning_levels": levels,
        "reasoning_style": profile["style"],
        "applies_with_tools": not no_tools,
    }


def provider_value(profile: Dict[str, Any], level: str) -> Any:
    if profile["style"] == STYLE_ANTHROPIC_BUDGET:
        budget = ANTHROPIC_THINKING_BUDGETS.get(level)
        return f"a {budget}-token thinking budget" if budget else None
    mapped = (profile.get("level_map") or {}).get(level)
    return mapped or map_level(level, profile.get("ladder") or [])


def supports_reasoning_effort(model: str, effort: str, url: Optional[str] = None,
                              endpoint_id: Optional[str] = None) -> bool:
    if str(effort or "").lower() not in _LEVEL_RANK:
        return False
    return model_reasoning_metadata(model, url, endpoint_id) is not None


def validate_reasoning_effort(model: str, effort: Optional[str], url: Optional[str] = None,
                              endpoint_id: Optional[str] = None) -> Optional[str]:
    """Effort if route takes it; None for default/empty/unsupported."""
    clean = str(effort or "").strip().lower()
    if clean in {"", "default"}:
        return None
    return clean if supports_reasoning_effort(model, clean, url, endpoint_id) else None


def resolve_reasoning_effort(model: str, effort: Optional[str], url: Optional[str] = None,
                             endpoint_id: Optional[str] = None) -> Optional[str]:
    """Turn level: chosen, else the Models window default, else None (provider default)."""
    chosen = validate_reasoning_effort(model, effort, url, endpoint_id)
    return chosen or model_default_level(endpoint_id, model, url)


def resolve_chat_thinking(model: str, session_mode: Optional[str], url: Optional[str] = None,
                          endpoint_id: Optional[str] = None, *, request_mode: Optional[str] = None,
                          request_effort: Optional[str] = None) -> tuple:
    """(thinking_mode, reasoning_effort) for chat turn. Request, else chat ``thinking_mode``, else model Thinking
    default.
    """
    from src.models.profiles import supports_user_thinking_toggle
    effort = str(request_effort or "").strip().lower()
    mode = str(request_mode or "").strip().lower()
    if effort and effort != "default":
        choice = f"effort:{effort}"
    elif mode in {"on", "off"}:
        choice = mode
    else:
        choice = str(session_mode or "").strip().lower()
    if choice not in {"on", "off"} and not choice.startswith("effort:"):
        choice = model_default_choice(endpoint_id, model) or ""
        if choice in _LEVEL_RANK:
            choice = f"effort:{choice}"
    if choice == "off":
        return "off", None
    toggle = supports_user_thinking_toggle(model)
    level = validate_reasoning_effort(model, choice[7:], url, endpoint_id) if choice.startswith("effort:") else None
    level = level or model_default_level(endpoint_id, model, url)
    if level:
        return ("on" if toggle else None), level
    if choice == "on" and toggle:
        return "on", None
    return (None if toggle else "off"), None


def thinking_metadata(model: str, url: Optional[str] = None,
                      endpoint_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Thinking control metadata (chip, popover); None without switch or levels."""
    from src.models.profiles import supports_user_thinking_toggle
    meta = model_reasoning_metadata(model, url, endpoint_id)
    toggle = bool((model or "").strip()) and supports_user_thinking_toggle(model)
    if not meta and not toggle:
        return None
    out = dict(meta or {"default_reasoning_level": None, "model_default": None,
                        "supported_reasoning_levels": [], "reasoning_style": None,
                        "applies_with_tools": True})
    style = out.get("reasoning_style")
    profile = reasoning_profile(model, url, forced=bool(out.get("model_default"))) if style else None
    off_styles = {STYLE_ANTHROPIC_BUDGET, STYLE_OPENROUTER, STYLE_DEEPSEEK}
    out["thinking_toggle"] = toggle
    out["can_turn_off"] = bool(toggle or style in off_styles or (
        style == STYLE_ANTHROPIC_EFFORT and profile and not profile.get("always_on")))
    out["thinking_default"] = model_default_choice(endpoint_id, model) or ""
    return out


# ── request building (called from src/models/llm_core.py) ─────────────────

def _continues_tool_turn(messages: Optional[List[Dict]]) -> bool:
    """Request answers tool results? (Anthropic tool turn needs thinking block.)"""
    for msg in reversed(messages or []):
        role = msg.get("role")
        if role == "tool":
            return True
        if role == "user":
            content = msg.get("content")
            return isinstance(content, list) and any(
                isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
        if role == "assistant":
            return False
    return False


def apply_reasoning_effort(payload: Dict[str, Any], url: str, model: str, effort: Optional[str],
                           *, thinking_mode: Optional[str] = None) -> Optional[str]:
    """Write chosen level into ``payload`` in route format.
    Returns provider value sent, or None. No control / unknown level: payload untouched.
    """
    sent = _apply_reasoning_effort_level(payload, url, model, effort, thinking_mode=thinking_mode)
    if not url:
        return sent
    for holder in (payload, payload.get("chat_template_kwargs")):
        if isinstance(holder, dict) and holder.get("reasoning_effort"):
            holder["reasoning_effort"] = learned_effort(url, holder["reasoning_effort"], model)
    if sent:
        sent = learned_effort(url, sent, model)
    if is_ninfer_route(url, model):
        if str(thinking_mode or "").strip().lower() == "off":
            payload["reasoning_effort"] = "none"
        _harmonize_ninfer(payload)
    return sent


def _apply_reasoning_effort_level(payload: Dict[str, Any], url: str, model: str, effort: Optional[str],
                                  *, thinking_mode: Optional[str] = None) -> Optional[str]:
    level = str(effort or "").strip().lower()
    if str(thinking_mode or "").strip().lower() == "off":
        # Off sends no level (would re-enable thinking)
        ev = cached_evidence(url, model) if url and _provider(url) == "ollama" else None
        if ev and ev.get("thinking") is True:
            payload["think"] = False
        return None
    if level not in _LEVEL_RANK:
        return None
    if payload.get("tools") and _rejected_with_tools(model, url):
        return None
    forced = (_root(url), str(model or "")) in _FORCED_ROUTES
    profile = reasoning_profile(model, url, forced=forced)
    if not profile:
        return None
    style = profile["style"]
    ladder = profile.get("ladder") or []
    if style == STYLE_ANTHROPIC_BUDGET:
        if _continues_tool_turn(payload.get("messages")):
            return None
        max_tokens = int(payload.get("max_tokens") or 0)
        budget = min(ANTHROPIC_THINKING_BUDGETS[level], max_tokens - _ANTHROPIC_ANSWER_ROOM)
        if budget < _ANTHROPIC_MIN_BUDGET:
            return None
        payload["thinking"] = {"type": "enabled", "budget_tokens": budget}
        payload.pop("temperature", None)
        return str(budget)
    native = provider_value(profile, level)
    if native is None:
        return None
    if style == STYLE_ANTHROPIC_EFFORT:
        config = payload.get("output_config") if isinstance(payload.get("output_config"), dict) else {}
        payload["output_config"] = {**config, "effort": native}
        if not profile.get("always_on") and not _continues_tool_turn(payload.get("messages")):
            payload["thinking"] = {"type": "adaptive"}
            payload.pop("temperature", None)
    elif style == STYLE_OPENROUTER:
        payload["reasoning"] = {"effort": native}
    elif style == STYLE_DEEPSEEK:
        if str(thinking_mode or "").lower() == "off":
            return None
        payload["thinking"] = {"type": "enabled"}
        payload["reasoning_effort"] = native
    elif style == STYLE_OLLAMA_THINK:
        payload["think"] = native
    elif style == STYLE_LOCAL:
        payload["reasoning_effort"] = native
        kwargs = payload.get("chat_template_kwargs")
        payload["chat_template_kwargs"] = {**(kwargs if isinstance(kwargs, dict) else {}),
                                           "reasoning_effort": native}
    else:
        payload["reasoning_effort"] = native
        if profile.get("provider") == "ollama-v1":
            payload.pop("think", None)
    return native
