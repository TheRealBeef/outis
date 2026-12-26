"""Runtime profiles for odysseus-qwen model family."""

from pathlib import PurePosixPath
import re


AJAX_C375_MODEL_ID = "ajax_c375"
TRIAL55_BASE_MODEL_ID = "odysseus-qwen3.5-heretic-trial55-base"
_ODYSSEUS_TOOL_PROFILE_TOKEN = re.compile(
    r"(?:^|[^a-z0-9])(?:odysseus|ajax)(?:[^a-z0-9]|$)",
    re.IGNORECASE,
)


def model_id_leaf(value: object) -> str:
    """Normalize model id, keep provider/path aliases."""

    normalized = str(value or "").strip().lower().rstrip("/")
    return PurePosixPath(normalized).name


def is_odysseus_tool_profile_model(value: object) -> bool:
    """Whether model opts into odysseus-qwen tool runtime."""

    return bool(_ODYSSEUS_TOOL_PROFILE_TOKEN.search(model_id_leaf(value)))


def is_odysseus_merged_tools_model(value: object) -> bool:
    """Alias for odysseus-qwen tool runtime profile."""

    return is_odysseus_tool_profile_model(value)


def uses_odysseus_progressive_thinking(value: object) -> bool:
    """Models whose Qwen thinking is picked from turn surface."""

    return is_odysseus_tool_profile_model(value)


def supports_user_thinking_toggle(value: object) -> bool:
    """Whether chat UI may show thinking on/off switch."""
    leaf = model_id_leaf(value)
    if not leaf or uses_odysseus_progressive_thinking(leaf):
        return False
    if leaf.startswith(("gpt", "o1", "o3", "o4")):
        return False
    return any(pattern in leaf for pattern in (
        "kimi-k2.5", "kimi-k2.6", "kimi-k3",
        "qwen3", "qwen4", "qwq", "deepseek-r1", "deepseek-reasoner",
        "minimax", "m2-reap", "gemma", "stepfun", "step-3", "step3",
        "magistral", "mistral-small", "mistral-medium",
    ))
