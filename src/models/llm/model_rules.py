import re
from typing import Dict, Optional


_MAX_COMPLETION_TOKENS_MODELS = {"o1", "o3", "o4", "gpt-4.5", "gpt-5"}


def _uses_max_completion_tokens(model: str) -> bool:
    if not model:
        return False
    m = model.lower()
    return any(m.startswith(p) or f"/{p}" in m for p in _MAX_COMPLETION_TOKENS_MODELS)


_FIXED_TEMPERATURE_MODELS = ("o1", "o3", "o4", "gpt-5", "kimi-for-coding")


def _restricts_temperature(model: str) -> bool:
    if not model:
        return False
    m = model.lower()
    return any(m.startswith(p) or f"/{p}" in m for p in _FIXED_TEMPERATURE_MODELS)


def _moonshot_rejects_custom_temperature(provider: str, model: str) -> bool:
    """Official Moonshot API fixes temperature for model."""
    if provider != "moonshot" or not isinstance(model, str):
        return False
    model_id = model.lower().rsplit("/", 1)[-1]
    return bool(re.match(r"^kimi-k2\.(?:5|6)(?:$|[-_:])", model_id))


def _omit_temperature(provider: str, model: str) -> bool:
    """Use provider default temperature."""
    return _restricts_temperature(model) or _moonshot_rejects_custom_temperature(
        provider, model
    )


def _anthropic_rejects_temperature(model: str) -> bool:
    """Native Anthropic model rejects sampling fields (Claude 4.7+)."""
    if not isinstance(model, str) or not model:
        return False
    if "mythos-preview" in model.lower():
        return True
    # word-anchored family; dates never versions; missing minor = .0
    match = re.search(
        r"(?<![a-z])(?:opus|sonnet|haiku|fable|mythos)[-_]?(\d{1,2})(?!\d)(?:[-_.](\d{1,2})(?!\d))?", model.lower()
    )
    if not match:
        return False
    major = int(match.group(1))
    minor = int(match.group(2)) if match.group(2) else 0
    return (major, minor) >= (4, 7)


def _apply_mistral_reasoning_default(payload: Dict, provider: str, model: str,
                                     reasoning_effort: Optional[str]) -> None:
    """Thinking Auto on a Mistral thinking model sends AUTO_REASONING_EFFORT."""
    if provider == "mistral" and _supports_thinking(model) and not reasoning_effort:
        from src.constants import AUTO_REASONING_EFFORT
        payload["reasoning_effort"] = AUTO_REASONING_EFFORT


def _default_reasoning_effort(url: str, model: str, reasoning_effort: Optional[str],
                              thinking_mode: Optional[str]) -> Optional[str]:
    """level-less call uses model's Models window default."""
    if reasoning_effort:
        return reasoning_effort
    from src.models.reasoning_effort import route_default_level
    return route_default_level(url, model, thinking_mode)


_THINKING_MODEL_PATTERNS = (
    "qwen3", "qwen4", "qwq", "deepseek-r1", "deepseek-reasoner", "deepseek-v4",
    "minimax", "m2-reap", "gemma", "stepfun", "step-3", "step3",
    "magistral", "mistral-small", "mistral-medium",
)


def _supports_thinking(model: str) -> bool:
    if not model:
        return False
    m = model.lower()
    return any(p in m for p in _THINKING_MODEL_PATTERNS)
