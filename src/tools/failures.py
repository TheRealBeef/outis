"""one-line failed-tool reasons for no-answer fallback."""
import json
from typing import Any


def short_reason(output: Any, limit: int = 240) -> str:
    """Tool output error in one line: JSON error/message/detail, else first line."""
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except ValueError:
            pass
    if isinstance(output, dict):
        output = output.get("error") or output.get("message") or output.get("detail") or ""
    lines = [ln.strip() for ln in str(output or "").splitlines() if ln.strip()]
    reason = lines[0] if lines else "no error message"
    from core.text_clip import clip
    return clip(reason, limit)


def no_answer_text(failures: list) -> str:
    """``["tool: reason", ...]`` -> message for turn ending with no answer."""
    if len(failures) == 1:
        return f"No answer: {failures[0]}"
    return "No answer. These steps failed:\n" + "\n".join("- " + f for f in failures[-5:])
