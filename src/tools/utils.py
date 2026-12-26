"""Leaf tool helpers. Only src.constants imported (cycle)."""

import json
from contextlib import contextmanager
from contextvars import ContextVar

from src.constants import TOOL_RESULT_MAX_CHARS

_mcp_manager = None
_upload_handler = None


def set_mcp_manager(manager):
    global _mcp_manager
    _mcp_manager = manager

def get_mcp_manager():
    return _mcp_manager


def set_upload_handler(handler):
    """Register UploadHandler without app imports."""
    global _upload_handler
    _upload_handler = handler


def get_upload_handler():
    return _upload_handler

_SPILL_HOOK = None


def register_spill_hook(hook) -> None:
    global _SPILL_HOOK
    _SPILL_HOOK = hook


_OUTPUT_CAP_HOOK = None


def register_output_cap_hook(hook) -> None:
    global _OUTPUT_CAP_HOOK
    _OUTPUT_CAP_HOOK = hook


def _output_cap() -> int:
    """Default output cap, read per call."""
    if _OUTPUT_CAP_HOOK is not None:
        try:
            return max(1, int(_OUTPUT_CAP_HOOK()))
        except Exception:
            pass
    return TOOL_RESULT_MAX_CHARS


def _truncate(text: str, limit: int | None = None, *, capture_cut: int | None = None) -> str:
    """Truncate to *limit* chars with note. Always returns str. ``capture_cut``: the capture stopped at this
    many chars (the command printed more), so a spill note says the file holds only that much."""
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    if limit is None:
        limit = _output_cap()
    if len(text) > limit:
        if _SPILL_HOOK is not None:
            try:
                spilled = _SPILL_HOOK(text, limit, capture_cut=capture_cut)
            except Exception:
                spilled = None
            if spilled is not None:
                return spilled
        return text[:limit] + f"\n... (truncated, {len(text)} chars total; {len(text) - limit} not shown and not saved)"
    return text


_ARG_EXCERPT_CHARS = 60


def _json_type_name(value) -> str:
    if isinstance(value, list):
        return "list"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if value is None:
        return "null"
    return type(value).__name__


def _bad_json_message(content: str, exc: Exception) -> str:
    reason = getattr(exc, "msg", None) or str(exc)
    pos = getattr(exc, "pos", None)
    text = content if isinstance(content, str) else str(content)
    if isinstance(pos, int) and len(text) > _ARG_EXCERPT_CHARS:
        start = max(0, min(pos - _ARG_EXCERPT_CHARS // 2, len(text) - _ARG_EXCERPT_CHARS))
    else:
        start = 0
    excerpt = text[start:start + _ARG_EXCERPT_CHARS].replace("\n", " ")
    where = f" at char {pos}" if isinstance(pos, int) else ""
    return f"Invalid JSON arguments: {reason}{where} near {excerpt!r}"


INVALID_ARGS_MARKER = "# outis: invalid arguments: "


def invalid_args_content(message: str) -> str:
    return INVALID_ARGS_MARKER + " ".join(str(message or "invalid arguments").split())


def cut_off_args(block):
    """invalid-args block of a reply cut by the output cap names the cap (model resends smaller)."""
    reason = invalid_args_refusal(getattr(block, "content", None))
    if reason is None:
        return block
    return block._replace(content=invalid_args_content(
        "The reply hit the output limit and cut this call off. Send it again in smaller parts "
        "(for a long file: write the first part, then append the rest in further calls). " + reason))


def invalid_args_refusal(content) -> "str | None":
    """Model-ready error for invalid-args block, else None."""
    if (isinstance(content, str) and content.startswith(INVALID_ARGS_MARKER)
            and "\n" not in content and "\r" not in content):
        return content[len(INVALID_ARGS_MARKER):].strip() or "invalid arguments"
    return None


# Messages of tool_args refusals in the current call (execution.execute_tool_block binds a list)
_ARGS_ERRORS: ContextVar = ContextVar("tool_args_errors", default=None)


def tool_args(content, *, text_key=None, allowed=None, fallback=None) -> dict:
    """Tool-call args (JSON object text or dict) -> dict (copy).

    ``text_key``: plain text (not starting with ``{``) becomes ``{text_key: text}``.
    ``allowed``: other keys raise. Raises ValueError with model-ready message on bad JSON / non-object,
    unless ``fallback(text)`` is given: its dict stands in for input that is not a JSON object
    (None keeps the error). A raised message is noted for the dispatcher (``invalid_input``).
    """
    try:
        return _tool_args(content, text_key=text_key, allowed=allowed, fallback=fallback)
    except ValueError as exc:
        seen = _ARGS_ERRORS.get()
        if seen is not None:
            seen.append(str(exc))
        raise


@contextmanager
def args_errors_seen():
    """Fresh list of tool_args refusals for one tool call (nested calls get their own)."""
    seen: list = []
    token = _ARGS_ERRORS.set(seen)
    try:
        yield seen
    finally:
        _ARGS_ERRORS.reset(token)


def _tool_args(content, *, text_key=None, allowed=None, fallback=None) -> dict:
    if isinstance(content, (bytes, bytearray)):
        content = content.decode("utf-8", errors="replace")
    if fallback is not None:
        try:
            return _tool_args(content, text_key=text_key, allowed=allowed)
        except ValueError:
            args = fallback(tool_text(content))
            if args is None:
                raise
            return _tool_args(dict(args), allowed=allowed)
    if content is None:
        args = {}
    elif isinstance(content, str):
        text = content.strip()
        if text_key and text and not text.startswith("{"):
            return {text_key: text}
        try:
            args = json.loads(text) if text else {}
        except (json.JSONDecodeError, TypeError) as e:
            raise ValueError(_bad_json_message(content, e)) from None
        if args is None:
            args = {}
    elif isinstance(content, dict):
        args = dict(content)
    else:
        args = content
    if not isinstance(args, dict):
        raise ValueError(f"arguments must be a JSON object, got {_json_type_name(args)}")
    if len(args) == 1 and isinstance(args.get("body"), dict) and "action" in args["body"]:
        args = dict(args["body"])
    if allowed is not None:
        unknown = sorted(str(k) for k in args if k not in allowed)
        if unknown:
            raise ValueError(f"unknown argument(s): {', '.join(unknown)}; allowed: {', '.join(sorted(allowed))}")
    return args


def tool_text(content) -> str:
    """Raw tool input as stripped text (dict / list as JSON); for text-mode tools."""
    if content is None:
        return ""
    if isinstance(content, (bytes, bytearray)):
        content = content.decode("utf-8", errors="replace")
    if not isinstance(content, str):
        try:
            content = json.dumps(content, ensure_ascii=False)
        except (TypeError, ValueError):
            content = str(content)
    return content.strip()


# trust of a result's text: own = owner's / app's own data (arms nothing); untrusted = outside text; neutral =
# no flag (the gate decides)
TOOL_TRUST = ("own", "untrusted", "neutral")


def tool_ok(output, *, trust: str, **extra) -> dict:
    """Success result with its trust flag stated."""
    if trust not in TOOL_TRUST:
        raise ValueError(f"trust must be one of {TOOL_TRUST}")
    out = {"output": output, "exit_code": 0, **extra}
    if trust == "own":
        out["own_data_result"] = True
    elif trust == "untrusted":
        out["untrusted_content"] = True
    return out


def tool_err(message, *, trust: str, prefix: str = "", **extra) -> dict:
    """Error result; ``prefix`` e.g. ``"time_calc: "``. Only ``untrusted`` flags it (errors read no data)."""
    if trust not in TOOL_TRUST:
        raise ValueError(f"trust must be one of {TOOL_TRUST}")
    out = {"error": f"{prefix}{message}", "exit_code": 1, **extra}
    if trust == "untrusted":
        out["untrusted_content"] = True
    return out


from core.tool_errors import invalid_args  # noqa: E402,F401

