"""``reason`` the model gave with an exact call (cross-folder writes); reviewer reads it."""
from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from typing import Any

from src import constants as C

FILE_TOOLS = frozenset({"read_file", "write_file", "edit_file", "apply_patch", "ls", "glob", "grep",
                        "extract_archive", "extract_text", "inspect_media", "transcribe_media"})
from src.constants import SANDBOX_SHELL_TOOLS  # noqa: E402
REASON_TOOLS = FILE_TOOLS | SANDBOX_SHELL_TOOLS
REASON_ARG = "reason"

_REASONS: "OrderedDict[str, str]" = OrderedDict()
_REASONS_MAX = 512
_REASONS_LOCK = threading.Lock()


def _reason_key(tool: Any, content: Any) -> str:
    return hashlib.sha256(f"{tool}\0{content}".encode("utf-8", "replace")).hexdigest()


def clean_reason(value: Any) -> str:
    text = " ".join(str(value or "").split())
    return text[:C.CROSS_FOLDER_REASON_MAX_CHARS]


def note_reason(tool: Any, content: Any, reason: Any) -> None:
    text = clean_reason(reason)
    if not text or tool not in REASON_TOOLS:
        return
    with _REASONS_LOCK:
        key = _reason_key(tool, content)
        _REASONS[key] = text
        _REASONS.move_to_end(key)
        while len(_REASONS) > _REASONS_MAX:
            _REASONS.popitem(last=False)


def reason_for(tool: Any, content: Any) -> str:
    """``reason`` given with this exact call ("" = none)."""
    with _REASONS_LOCK:
        hit = _REASONS.get(_reason_key(tool, content))
    if hit:
        return hit
    if isinstance(content, str) and content.lstrip().startswith("{"):
        try:
            args = json.loads(content)
        except ValueError:
            return ""
        if isinstance(args, dict):
            return clean_reason(args.get(REASON_ARG))
    return ""


def pop_reason(tool_type: str, args: Any) -> str:
    """Strip ``reason`` from native call args (tools never see it)."""
    if tool_type not in REASON_TOOLS or not isinstance(args, dict) or REASON_ARG not in args:
        return ""
    return clean_reason(args.pop(REASON_ARG))
