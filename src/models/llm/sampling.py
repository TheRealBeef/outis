"""Per-model generation settings: which fields a route takes, and their place in the request."""
from typing import Any, Dict, Optional, Tuple

from src.constants import MODEL_SAMPLING_RANGES, NINFER_TOP_K_MAX
from src.models.llm.model_rules import _anthropic_rejects_temperature, _omit_temperature
from src.models.llm.providers import _detect_provider, _host_match, _is_self_hosted_openai_compatible
from src.models.llm.request_shape import ExplicitTemperature, _is_ninfer, explicit_temperature

SAMPLING_FIELDS = tuple(MODEL_SAMPLING_RANGES)
_ALL = frozenset(SAMPLING_FIELDS)
_PENALTIES = frozenset({"presence_penalty", "frequency_penalty"})
_HOSTED = frozenset({"temperature", "top_p"}) | _PENALTIES
_ANTHROPIC = frozenset({"temperature", "top_p", "top_k"})
_NO_PENALTY_PROVIDERS = frozenset({"groq", "cerebras"})

NOT_BY_PROVIDER = "Not used by this provider."
NOT_BY_MODEL = "Not used by this model."
NOT_WITH_TEMPERATURE = "Not used while a temperature is set."


def _runtime(url: str) -> str:
    from src.models.reasoning_effort import _host_runtime
    return _host_runtime(url)


def _taken(url: str, model: str) -> Tuple[frozenset, str]:
    """Fields the route takes, and why it leaves out the rest."""
    provider = _detect_provider(url)
    if provider == "anthropic":
        return (frozenset(), NOT_BY_MODEL) if _anthropic_rejects_temperature(model) else (_ANTHROPIC, NOT_BY_PROVIDER)
    if provider == "ollama":
        return _ALL, ""
    if _is_ninfer(url, model):
        return _ALL - {"repetition_penalty"}, NOT_BY_PROVIDER
    if _omit_temperature(provider, model):
        return frozenset(), NOT_BY_MODEL
    if provider == "openrouter":
        return _ALL, ""
    if _is_self_hosted_openai_compatible(url):
        # Ollama's /v1 ignores the rest
        return (_HOSTED, NOT_BY_PROVIDER) if _runtime(url) == "ollama" else (_ALL, "")
    if provider in _NO_PENALTY_PROVIDERS or _host_match(url, "x.ai"):
        return _HOSTED - _PENALTIES, NOT_BY_PROVIDER
    return _HOSTED, NOT_BY_PROVIDER


def unused_fields(url: str, model: str, values: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """{field: reason} for the fields this route does not get."""
    taken, reason = _taken(url, model)
    out = {f: reason for f in SAMPLING_FIELDS if f not in taken}
    if _detect_provider(url) == "anthropic" and "top_p" in taken and (values or {}).get("temperature") is not None:
        out["top_p"] = NOT_WITH_TEMPERATURE
    return out


def field_max(url: str, model: str, field: str) -> float:
    """Highest value the route takes; higher ones are sent as this."""
    if field == "temperature" and _detect_provider(url) == "anthropic":
        return 1.0
    if field == "top_k" and _is_ninfer(url, model):
        return NINFER_TOP_K_MAX
    return MODEL_SAMPLING_RANGES[field][1]


def describe(url: str, model: str, values: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What a model row shows: the set values, the fields not sent (with why) and lower limits of the route."""
    return {
        "sampling": dict(values or {}),
        "sampling_unused": unused_fields(url, model, values),
        "sampling_max": {f: field_max(url, model, f) for f in SAMPLING_FIELDS
                         if field_max(url, model, f) < MODEL_SAMPLING_RANGES[f][1]},
    }


def choose(url: str, model: str, temperature: Optional[float]) -> Tuple[Optional[float], Dict[str, Any]]:
    """(temperature, other fields) for one call. A plain temperature marks an internal call: nothing is added."""
    if temperature is not None and not isinstance(temperature, ExplicitTemperature):
        return temperature, {}
    from src.models.hosts import model_sampling_for_url
    values = model_sampling_for_url(url, model)
    if temperature is not None:
        values["temperature"] = temperature
    unused = unused_fields(url, model, values)
    values = {f: min(v, field_max(url, model, f)) for f, v in values.items() if f not in unused}
    return explicit_temperature(values.pop("temperature", None)), values


def _names(url: str, provider: str, field: str) -> Tuple[str, ...]:
    if field != "repetition_penalty" or provider == "openrouter":
        return (field,)
    if provider == "ollama":
        return ("repeat_penalty",)
    runtime = _runtime(url)
    if runtime in ("llamacpp", "lmstudio"):
        return ("repeat_penalty",)
    if runtime == "vllm":
        return ("repetition_penalty",)
    return ("repeat_penalty", "repetition_penalty")  # unknown server: it ignores the other name


def apply(payload: Dict[str, Any], url: str, fields: Dict[str, Any]) -> None:
    """Write ``choose``'s fields into a built payload, under the names the route knows."""
    if not fields:
        return
    provider = _detect_provider(url)
    if provider == "anthropic" and (payload.get("thinking") or {}).get("type") in ("enabled", "adaptive"):
        return
    target = payload.setdefault("options", {}) if provider == "ollama" else payload
    for field, value in fields.items():
        for name in _names(url, provider, field):
            target[name] = value
