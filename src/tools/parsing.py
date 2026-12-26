"""Regex parsing of tool calls from LLM text: fences, [TOOL_CALL], XML <invoke>, more."""

import ast
import bisect
import json
import logging
import re
import shlex
import warnings
from typing import Iterable, List, Optional, Tuple

from src.tools.types import ToolBlock, TOOL_TAGS
from src.trust.security import BUILTIN_EMAIL_TOOLS

logger = logging.getLogger(__name__)


_TOOL_BLOCK_RE = re.compile(
    r"```(" + "|".join(TOOL_TAGS) + r")(?![\w-])"
    r"[ \t]*([{\[][^\n]*?)?[ \t]*(?=\r?\n|```)\r?\n?([\s\S]*?)```",
    re.IGNORECASE,
)


def _tool_block_re(additional_tool_names: Optional[Iterable[str]] = None):
    if not additional_tool_names:
        return _TOOL_BLOCK_RE
    extra = {
        name
        for raw_name in additional_tool_names
        if isinstance(raw_name, str)
        and (name := raw_name.strip())
        and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]{0,63}", name)
    }
    if not extra:
        return _TOOL_BLOCK_RE
    tags = sorted(
        set(TOOL_TAGS) | extra | {"json", "function_name"},
        key=lambda value: (-len(value), value),
    )
    return re.compile(
        r"```(" + "|".join(re.escape(tag) for tag in tags) + r")(?![\w-])"
        r"[ \t]*([{\[][^\n]*?)?[ \t]*(?=\r?\n|```)\r?\n?([\s\S]*?)```",
        re.IGNORECASE,
    )

# Raw-code tags: same-line text is fence metadata, never args.
_CODE_FENCE_TAGS = frozenset({"bash", "python"})
_EMPTY_FENCE_INERT_TAGS = _CODE_FENCE_TAGS | {"json", "function_name"}


def _fenced_tool_call(m) -> Optional[Tuple[str, str]]:
    """(tag, content) when fence is executable call, else None. Shared by parse/strip."""
    tag = m.group(1).lower()
    inline = (m.group(2) or "").strip()
    body = (m.group(3) or "").strip()
    if not inline:
        if not body and tag in _EMPTY_FENCE_INERT_TAGS:
            return None
        return tag, body
    if tag in _CODE_FENCE_TAGS:
        return None
    # Inline args may span lines; must parse as JSON.
    content = f"{inline}\n{body}" if body else inline
    try:
        json.loads(content)
    except (ValueError, TypeError):
        return None
    return tag, content


def _strip_executed_fence(m) -> str:
    """re.sub callback: remove only fences that parse as calls."""
    return "" if _fenced_tool_call(m) is not None else m.group(0)

_TOOL_CALL_RE = re.compile(
    r"\[TOOL_CALL\]\s*\{([\s\S]*?)\}\s*\[/TOOL_CALL\]",
    re.IGNORECASE,
)
_TOOL_CALL_OPEN_RE = re.compile(r"\[TOOL_CALL\]\s*\{", re.IGNORECASE)
_TOOL_CALL_CLOSE_RE = re.compile(r"\}\s*\[/TOOL_CALL\]", re.IGNORECASE)

_XML_TOOL_CALL_RE = re.compile(
    r"<(?:[\w]+:)?(?:tool_call|function_call)>\s*([\s\S]*?)</(?:[\w]+:)?(?:tool_call|function_call)>",
    re.IGNORECASE,
)
_XML_OPEN_TOOL_CALL_RE = re.compile(
    r"<(?:[\w]+:)?(?:tool_call|function_call)>\s*([\s\S]*)\Z",
    re.IGNORECASE,
)
_XML_TOOL_CALL_OPEN_RE = re.compile(
    r"<(?:[\w]+:)?(?:tool_call|function_call)>\s*",
    re.IGNORECASE,
)
_XML_TOOL_CALL_CLOSE_RE = re.compile(
    r"</(?:[\w]+:)?(?:tool_call|function_call)>",
    re.IGNORECASE,
)
_XML_INVOKE_RE = re.compile(
    r'<invoke\s+name=["\'](\w+)["\']>\s*([\s\S]*?)</invoke>',
    re.IGNORECASE,
)
_XML_PARAM_RE = re.compile(
    r'<parameter\s+name=["\'](\w+)["\']>([\s\S]*?)</parameter>',
    re.IGNORECASE,
)
_XML_DIRECT_TOOL_RE = re.compile(
    r"<\s*([A-Za-z_][\w-]*)\s*>([\s\S]*?)</\s*\1\s*>",
    re.IGNORECASE,
)
_XML_INVOKE_OPEN_RE = re.compile(r'<invoke\s+name=["\'](\w+)["\']>\s*', re.IGNORECASE)
_XML_INVOKE_CLOSE_RE = re.compile(r'</invoke>', re.IGNORECASE)
_XML_DIRECT_OPEN_RE = re.compile(r"<\s*([A-Za-z_][\w-]*)\s*>", re.IGNORECASE)
_XML_PARAM_OPEN_RE = re.compile(r'<parameter\s+name=["\'](\w+)["\']>', re.IGNORECASE)
_XML_PARAM_CLOSE_RE = re.compile(r'</parameter>', re.IGNORECASE)
_XML_DIRECT_CLOSE_ANY_RE = re.compile(r"</\s*([A-Za-z_][\w-]*)\s*>", re.IGNORECASE)
_ARGS_BRACE_OPEN_RE = re.compile(r'args\s*(?:=>|:|=)\s*\{')
_TOOL_CODE_PARAM_OPEN_RE = re.compile(r"<(\w+)>")
_TOOL_CODE_PARAM_CLOSE_ANY_RE = re.compile(r"</(\w+)>")

# Pattern 3b: StepFun tokens leaked as text: <｜tool▁calls▁begin｜> ... <｜tool▁calls▁end｜>
# <｜tool▁call▁begin｜>tool_name<｜tool▁sep｜>{...}<｜tool▁call▁end｜>
_STEPFUN_CALL_BEGIN = "<｜tool▁call▁begin｜>"
_STEPFUN_CALL_SEP = "<｜tool▁sep｜>"
_STEPFUN_CALL_END = "<｜tool▁call▁end｜>"
_STEPFUN_CALLS_BEGIN = "<｜tool▁calls▁begin｜>"
_STEPFUN_CALLS_END = "<｜tool▁calls▁end｜>"

_TOOL_CODE_RE = re.compile(
    r"<tool_code>\s*\{([\s\S]*?)\}\s*</tool_code>",
    re.IGNORECASE,
)
_TOOL_CODE_OPEN_RE = re.compile(r"<tool_code>\s*\{", re.IGNORECASE)
_TOOL_CODE_CLOSE_RE = re.compile(r"\}\s*</tool_code>", re.IGNORECASE)

_GEMMA_TOOL_CALL_OPEN_RE = re.compile(
    r"<\|?tool_call\|?>\s*call:([\w\d_-]+)\s*\{",
    re.IGNORECASE,
)
_GEMMA_TOOL_CALL_CLOSE_RE = re.compile(
    r"\}\s*<\|?tool_call\|?>",
    re.IGNORECASE,
)

_QWEN_FUNCTION_OPEN_RE = re.compile(r"<function=([A-Za-z_][\w:.-]*)>\s*")
_QWEN_FUNCTION_CLOSE_RE = re.compile(r"</function>|</tool_call>")
_QWEN_PARAMETER_OPEN_RE = re.compile(r"<parameter=([A-Za-z_]\w*)>\s*")
_QWEN_PARAMETER_CLOSE_RE = re.compile(r"</parameter>")
_QWEN_PYTHON_ARG_KEY_RE = re.compile(r"[A-Za-z_]\w*")
_QWEN_PYTHON_ARG_VALUE_RE = re.compile(r"\s*=\s*(['\"].*?['\"]|[^,]+)")
_ANGLE_TAG_OPEN_RE = re.compile(r"<")
_NONEMPTY_ANGLE_TAG_OPEN_RE = re.compile(r"<(?=[^>])")
_ANGLE_TAG_CLOSE_RE = re.compile(r">")
_EMAIL_LOCAL_RE = re.compile(r"[\w.+-]+")
_EMAIL_ADDRESS_RE = re.compile(r"[\w.+-]+@[\w.-]+\.\w+")
_ASCII_EMAIL_LOCAL_RE = re.compile(r"[A-Za-z0-9.!#$%&\x27*+/=?^_`{|}~-]+")
_ASCII_EMAIL_ADDRESS_RE = re.compile(
    r"[A-Za-z0-9.!#$%&\x27*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
)

_FUNCTION_MODEL_OPEN_RE = re.compile(r"<function_model>\s*", re.IGNORECASE)
_FUNCTION_MODEL_CLOSE_RE = re.compile(r"</function_model>", re.IGNORECASE)
_FUNCTION_MODEL_NAME_RE = re.compile(
    r"<function_call>\s*([A-Za-z_][\w-]*)\s*</function_call>",
    re.IGNORECASE,
)
_FUNCTION_MODEL_PARAMS_OPEN_RE = re.compile(r"<parameters>\s*", re.IGNORECASE)
_FUNCTION_MODEL_PARAMS_CLOSE_RE = re.compile(r"</parameters>", re.IGNORECASE)
_QWEN_ROLE_MARKER_RE = re.compile(r"</?\|(?:assistant|assistan|user|system|tool)\|>?|</\|end\|>?", re.IGNORECASE)
_QWEN_BARE_MARKER_RE = re.compile(
    r"(?:^|[\t\r\n ])(?:/?\|end\||\|end|end\|)(?=[\t\r\n ]|$)|"
    r"(?:^|[\r\n])[ \t]*assistan(?:t)?[ \t]*(?=[\r\n]|$)",
    re.IGNORECASE,
)
_QWEN_OPEN_TOOLS_RE = re.compile(
    r"<\|open\|>\s*tools\b[\s\S]*?(?:<\|close\|>\s*message\s*<\|sep\|>|$)",
    re.IGNORECASE,
)


# Pattern 5: DeepSeek DSML leaked as content; normalized to <invoke>/<parameter>.
_DSML_PIPES = r"[｜|]+"


def _contains_explicit_tool_markup(text: str) -> bool:
    """Text has non-fenced explicit call envelope."""
    return bool(re.search(
        r"(?:\[TOOL_CALL\]|<\s*(?:[\w]+:)?(?:tool_call|function_call|invoke|tool_code)\b|"
        r"<\|?tool_call\|?>|<｜tool▁call▁begin｜>|<function_model>)",
        str(text or ""),
        re.IGNORECASE,
    ))


def _normalize_dsml(text: str) -> str:
    if not isinstance(text, str):
        return ""
    if "DSML" not in text:
        return text
    t = text
    # ``tool_calls`` and ``calls`` wrappers alike, so outer tags don't leak.
    t = re.sub(rf"<\s*{_DSML_PIPES}\s*DSML\s*{_DSML_PIPES}\s*(?:tool_calls|calls)\s*>", "<tool_call>", t, flags=re.IGNORECASE)
    t = re.sub(rf"<\s*/\s*{_DSML_PIPES}\s*DSML\s*{_DSML_PIPES}\s*(?:tool_calls|calls)\s*>", "</tool_call>", t, flags=re.IGNORECASE)
    t = re.sub(rf"<\s*{_DSML_PIPES}\s*DSML\s*{_DSML_PIPES}\s*invoke\s+name=", "<invoke name=", t, flags=re.IGNORECASE)
    t = re.sub(rf"<\s*/\s*{_DSML_PIPES}\s*DSML\s*{_DSML_PIPES}\s*invoke\s*>", "</invoke>", t, flags=re.IGNORECASE)
    t = re.sub(rf'<\s*{_DSML_PIPES}\s*DSML\s*{_DSML_PIPES}\s*parameter\s+name=(["\'][^"\']+["\'])[^>]*>',
               r"<parameter name=\1>", t, flags=re.IGNORECASE)
    t = re.sub(rf"<\s*/\s*{_DSML_PIPES}\s*DSML\s*{_DSML_PIPES}\s*parameter\s*>", "</parameter>", t, flags=re.IGNORECASE)
    return t

_TOOL_NAME_MAP = {
    "shell": "bash",
    "bash": "bash",
    "terminal": "bash",
    "command": "bash",
    "execute": "bash",
    "run": "bash",
    "python": "python",
    "code": "python",
    "search": "web_search",
    "web_search": "web_search",
    "websearch": "web_search",
    "google_search": "web_search",
    "google_search_retrieval": "web_search",
    "google_search_grounding": "web_search",
    "web_fetch": "web_fetch",
    "webfetch": "web_fetch",
    "fetch_url": "web_fetch",
    "fetch": "web_fetch",
    "read": "read_file",
    "read_file": "read_file",
    "cat": "read_file",
    "list_files": "ls",
    "list_directory": "ls",
    "write": "write_file",
    "write_file": "write_file",
    "save": "write_file",
    "apply_patch": "apply_patch",
    "patch": "apply_patch",
    "document": "update_document",
    "update_document": "update_document",
    "create_document": "create_document",
    "edit": "edit_document",
    "edit_document": "edit_document",
    "search_chats": "search_chats",
    "search_conversations": "search_chats",
    "find_chat": "search_chats",
    "read_chat": "read_chat",
    "chat_with_model": "chat_with_model",
    "ask_model": "chat_with_model",
    "chat_model": "chat_with_model",
    "create_session": "create_session",
    "new_session": "create_session",
    "list_sessions": "list_sessions",
    "send_to_session": "send_to_session",
    "message_session": "send_to_session",
    "manage_session": "manage_session",
    "session_control": "manage_session",
    "manage_memory": "manage_memory",
    "memory": "manage_memory",
    "find_automations": "find_automations",
    "automations": "find_automations",
    "list_automations": "find_automations",
    "save_automation": "save_automation",
    "automation": "save_automation",
    "create_automation": "save_automation",
    "schedule": "save_automation",
    "control_automation": "control_automation",
    "run_automation": "control_automation",
    "overnight_queue": "overnight_queue",
    "continue_later": "continue_later",
    "manage_models": "manage_models",
    "models": "manage_models",
    "ui_control": "ui_control",
    "ui": "ui_control",
    "control": "ui_control",
    "api_call": "api_call",
    "api": "api_call",
    "integration": "api_call",
    "manage_skills": "manage_skills",
    "skills": "manage_skills",
    "skill": "manage_skills",
    "suggest_document": "suggest_document",
    "suggest": "suggest_document",
    "review_document": "suggest_document",
    "manage_mcp": "manage_mcp",
    "mcp_servers": "manage_mcp",
    "manage_webhooks": "manage_webhooks",
    "webhooks": "manage_webhooks",
    "manage_tokens": "manage_tokens",
    "tokens": "manage_tokens",
    "manage_documents": "manage_documents",
    "documents": "manage_documents",
    "manage_research": "manage_research",
    "list_research": "manage_research",
    "read_research": "manage_research",
    "open_research": "manage_research",
    "delete_research": "manage_research",
    "manage_settings": "manage_settings",
    "settings": "manage_settings",
    "preferences": "manage_settings",
    **{name: name for name in ("find_wiki", "write_wiki", "organise_wiki", "file_to_wiki", "wiki_canvas")},
    "wiki": "find_wiki",
    "organize_wiki": "organise_wiki",
    "manage_bg_jobs": "manage_bg_jobs",
    "install_packages": "install_packages",
    "pip_install": "install_packages",
    "bg_jobs": "manage_bg_jobs",
    "background_jobs": "manage_bg_jobs",
}

_MISFENCED_WEB_TOOL_NAMES = {
    "web_search": "web_search",
    "websearch": "web_search",
    "google_search": "web_search",
    "google_search_retrieval": "web_search",
    "google_search_grounding": "web_search",
    "web_fetch": "web_fetch",
    "webfetch": "web_fetch",
    "fetch_url": "web_fetch",
}

# Misfenced media calls: one command, literal args, never a script.
_MISFENCED_MEDIA_TOOL_NAMES = {
    "inspect_media": "inspect_media",
    "extract_text": "extract_text",
    "transcribe_media": "transcribe_media",
    "translate_media": "inspect_media",
}
_MISFENCED_MEDIA_ALLOWED_KEYS = {
    "inspect_media": {
        "path", "file", "filename", "input", "start", "end", "duration",
        "frames", "frame_count", "sampling", "max_dimension", "query", "page", "pages",
        "timestamp", "output_path", "speed", "segments", "exports", "caption",
        "crop", "timestamp_path",
    },
    "extract_text": {"path", "file", "filename", "input", "mode", "include_layout", "min_confidence", "max_results"},
    "transcribe_media": {
        "path", "file", "filename", "input", "language", "force_language",
        "start", "end", "model", "output_path", "timestamp_precision",
        "transcription_type",
    },
}


def _parse_misfenced_media_lookup(content: str) -> Optional[ToolBlock]:
    """Recover one literal media-tool call from python/bash fence. Never runs code."""
    stripped = str(content or "").strip()
    if not stripped:
        return None

    lines = [line.strip() for line in stripped.splitlines() if line.strip()]
    lines = [line for line in lines if not line.startswith("#!")]
    if len(lines) != 1:
        return None
    candidate = lines[0]

    try:
        module = _parse_python_like_content(candidate)
    except SyntaxError:
        module = None
    if module is not None and len(module.body) == 1 and isinstance(module.body[0], ast.Expr):
        call = module.body[0].value
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name):
            raw_name = call.func.id.lower()
            tool_type = _MISFENCED_MEDIA_TOOL_NAMES.get(raw_name)
            if tool_type and len(call.args) <= 1:
                args = {}
                if call.args:
                    try:
                        args["path"] = ast.literal_eval(call.args[0])
                    except (ValueError, SyntaxError, TypeError):
                        return None
                    if not isinstance(args["path"], str) or not args["path"].strip():
                        return None
                for keyword in call.keywords:
                    if keyword.arg is None:
                        return None
                    key = keyword.arg
                    if key not in _MISFENCED_MEDIA_ALLOWED_KEYS[tool_type]:
                        return None
                    try:
                        value = ast.literal_eval(keyword.value)
                    except (ValueError, SyntaxError, TypeError):
                        return None
                    normalized_key = {
                        "file": "path",
                        "filename": "path",
                        "input": "path",
                        "frame_count": "frames",
                    }.get(key, key)
                    if normalized_key in args:
                        return None
                    args[normalized_key] = value
                if args.get("path"):
                    return ToolBlock(tool_type, json.dumps(args, ensure_ascii=False))

    # ``tool {object}``: shell never run.
    name, separator, tail = candidate.partition(" ")
    tool_type = _MISFENCED_MEDIA_TOOL_NAMES.get(name.lower()) if separator else None
    if tool_type and tail.lstrip().startswith("{"):
        try:
            arguments, consumed = json.JSONDecoder().raw_decode(tail.lstrip())
        except (TypeError, ValueError):
            arguments, consumed = None, 0
        remainder = tail.lstrip()[consumed:].strip() if consumed else tail
        if isinstance(arguments, dict) and not remainder:
            normalized = {}
            for key, value in arguments.items():
                if key not in _MISFENCED_MEDIA_ALLOWED_KEYS[tool_type]:
                    return None
                normalized["path" if key in {"file", "filename", "input"} else key] = value
            if isinstance(normalized.get("path"), str) and normalized["path"].strip():
                return ToolBlock(tool_type, json.dumps(normalized, ensure_ascii=False))

    try:
        tokens = shlex.split(candidate)
    except ValueError:
        return None
    if len(tokens) == 2:
        tool_type = _MISFENCED_MEDIA_TOOL_NAMES.get(tokens[0].lower())
        if tool_type and tokens[1].strip() and not tokens[1].startswith("-"):
            return ToolBlock(tool_type, json.dumps({"path": tokens[1]}, ensure_ascii=False))
    return None

_RAW_WEB_JSON_TOOL_RE = re.compile(
    r"\b(?:web_search|websearch|google_search|google_search_retrieval|google_search_grounding)\b",
    re.IGNORECASE,
)
_RAW_WEB_JSON_ALLOWED_KEYS = {"query", "queries", "time_filter", "freshness", "max_pages"}

_PLAIN_UI_OPEN_PANEL_RE = re.compile(
    r"(?im)^\s*(?:`{1,3})?\s*ui_control\s+open_panel\s+"
    r"(documents?|library|gallery|images?|calendar|schedule|email|inbox|mail|sessions?|chats?|history|"
    r"notes?|brain|memor(?:y|ies)|skills?|settings|preferences|themes?|appearance|models?|"
    r"tasks?|todos?|to-dos?|reminders|automations?|research|projects?|entities|contacts|archive)"
    r"((?:\s+(?:day|week|month|year|agenda)(?:\s+view)?(?:\s+\d{4}-\d{2}(?:-\d{2})?)?)?)"
    r"\s*(?:`{1,3})?\s*$"
)
_PLAIN_UI_CANDIDATE_RE = re.compile(r"ui_control", re.IGNORECASE)


def _iter_plain_ui_open_panel(text: str):
    """Line-anchored UI commands, no retry per blank line."""
    pos = 0
    while candidate := _PLAIN_UI_CANDIDATE_RE.search(text, pos):
        line_start = text.rfind("\n", 0, candidate.start()) + 1
        match = _PLAIN_UI_OPEN_PANEL_RE.match(text, line_start)
        if match is not None:
            yield match
            pos = match.end()
            continue
        newline = text.find("\n", candidate.end())
        pos = len(text) if newline < 0 else newline + 1


def _strip_plain_ui_open_panel(text: str) -> str:
    matches = list(_iter_plain_ui_open_panel(text))
    if not matches:
        return text
    out = []
    pos = 0
    for match in matches:
        out.append(text[pos:match.start()])
        pos = match.end()
    out.append(text[pos:])
    return "".join(out)


def _parse_python_like_content(content: str):
    """Parse fallback syntax without invalid-escape warnings in traces."""

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(content, mode="exec")

def _literal_string(value) -> Optional[str]:
    """String from small literal AST node, or None."""
    try:
        parsed = ast.literal_eval(value)
    except (ValueError, SyntaxError, TypeError):
        return None
    if isinstance(parsed, str):
        return parsed.strip()
    if isinstance(parsed, list):
        for item in parsed:
            if isinstance(item, str) and item.strip():
                return item.strip()
    return None


def _parse_misfenced_web_lookup(content: str) -> Optional[ToolBlock]:
    """Recover single bare web_search/web_fetch call in python/bash fence."""
    try:
        module = _parse_python_like_content(content.strip())
    except SyntaxError:
        return None
    if len(module.body) != 1 or not isinstance(module.body[0], ast.Expr):
        return None
    call = module.body[0].value
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
        return None

    mapped = _MISFENCED_WEB_TOOL_NAMES.get(call.func.id.lower())
    if mapped not in ("web_search", "web_fetch"):
        return None
    if len(call.args) > 1:
        return None

    args = {}
    if call.args:
        key = "url" if mapped == "web_fetch" else "query"
        value = _literal_string(call.args[0])
        if not value:
            return None
        args[key] = value

    allowed = {"query", "queries", "url", "time_filter", "freshness", "max_pages"}
    for keyword in call.keywords:
        if keyword.arg not in allowed:
            return None
        key = "query" if keyword.arg == "queries" else keyword.arg
        value = _literal_string(keyword.value)
        if value is not None:
            args[key] = value
            continue
        try:
            parsed = ast.literal_eval(keyword.value)
        except (ValueError, SyntaxError, TypeError):
            return None
        if key == "max_pages" and isinstance(parsed, int):
            args[key] = parsed
            continue
        return None

    if mapped == "web_search":
        query = args.get("query")
        if not query:
            return None
        payload = {"query": query}
        for key in ("time_filter", "freshness", "max_pages"):
            if key in args:
                payload[key] = args[key]
        if len(payload) == 1:
            return ToolBlock("web_search", query)
        return ToolBlock("web_search", json.dumps(payload))

    url = args.get("url")
    if not url:
        return None
    return ToolBlock("web_fetch", url)


def _parse_misfenced_read_file_lookup(content: str, *, allow_shell_style: bool = False) -> Optional[ToolBlock]:
    """Recover read_file calls in python/bash fences."""
    stripped = content.strip()
    if not stripped:
        return None

    try:
        module = _parse_python_like_content(stripped)
    except SyntaxError:
        module = None
    if module and len(module.body) == 1 and isinstance(module.body[0], ast.Expr):
        call = module.body[0].value
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name):
            if call.func.id.lower() != "read_file" or len(call.args) > 1:
                return None
            args = {}
            if call.args:
                path = _literal_string(call.args[0])
                if not path:
                    return None
                args["path"] = path
            allowed = {"path", "file", "file_path", "offset", "limit"}
            for keyword in call.keywords:
                if keyword.arg not in allowed:
                    return None
                key = "path" if keyword.arg in ("file", "file_path") else keyword.arg
                if key == "path":
                    path = _literal_string(keyword.value)
                    if not path:
                        return None
                    args["path"] = path
                    continue
                try:
                    value = ast.literal_eval(keyword.value)
                except (ValueError, SyntaxError, TypeError):
                    return None
                if not isinstance(value, int) or value < 0:
                    return None
                args[key] = value
            if not args.get("path"):
                return None
            from src.tools.schemas import function_call_to_tool_block
            return function_call_to_tool_block("read_file", json.dumps(args))

    if not allow_shell_style:
        return None
    lines = [line.strip() for line in stripped.splitlines() if line.strip()]
    if len(lines) != 1:
        return None
    match = re.fullmatch(r"read_file\s+(.+)", lines[0], re.IGNORECASE)
    if not match:
        return None
    path = match.group(1).strip()
    if not path:
        return None
    if path.startswith("{"):
        try:
            args = json.loads(path)
        except json.JSONDecodeError:
            return None
        if not isinstance(args, dict):
            return None
        normalized = {}
        raw_path = args.get("path") or args.get("file") or args.get("file_path")
        if isinstance(raw_path, str) and raw_path.strip():
            normalized["path"] = raw_path.strip()
        for key in ("offset", "limit"):
            value = args.get(key)
            if isinstance(value, int) and value >= 0:
                normalized[key] = value
        if not normalized.get("path"):
            return None
        from src.tools.schemas import function_call_to_tool_block
        return function_call_to_tool_block("read_file", json.dumps(normalized))
    if len(path) >= 2 and path[0] == path[-1] and path[0] in "'\"":
        path = path[1:-1].strip()
    if not path:
        return None
    return ToolBlock("read_file", path)


def _coerce_raw_web_query(value) -> Optional[str]:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                return item.strip()
    return None


def _raw_web_json_to_tool_block(payload) -> Optional[ToolBlock]:
    if not isinstance(payload, dict):
        return None
    if set(payload) - _RAW_WEB_JSON_ALLOWED_KEYS:
        return None

    query = _coerce_raw_web_query(payload.get("query"))
    if not query:
        query = _coerce_raw_web_query(payload.get("queries"))
    if not query:
        return None

    content = {"query": query}
    for key in ("time_filter", "freshness"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip().lower() in ("day", "week", "month", "year"):
            content[key] = value.strip().lower()

    max_pages = payload.get("max_pages")
    if isinstance(max_pages, int) and 1 <= max_pages <= 10:
        content["max_pages"] = max_pages

    if len(content) == 1:
        return ToolBlock("web_search", query)
    return ToolBlock("web_search", json.dumps(content))


def _parse_raw_web_json_lookup(text: str) -> Optional[tuple[ToolBlock, tuple[int, int]]]:
    """Recover web_search leaked as prose + bare JSON."""
    if not isinstance(text, str):
        return None

    decoder = json.JSONDecoder()
    for mention in _RAW_WEB_JSON_TOOL_RE.finditer(text):
        search_start = mention.end()
        search_end = min(len(text), search_start + 1200)
        for brace in re.finditer(r"\{", text[search_start:search_end]):
            start = search_start + brace.start()
            try:
                parsed, end = decoder.raw_decode(text[start:])
            except json.JSONDecodeError:
                continue
            block = _raw_web_json_to_tool_block(parsed)
            if block:
                return block, (start, start + end)
    return None


def _looks_like_openai_tool_call_blob(value) -> bool:
    """True for raw OpenAI-style tool-call JSON leaked as text."""
    if isinstance(value, list):
        return bool(value) and all(_looks_like_openai_tool_call_blob(item) for item in value)
    if not isinstance(value, dict):
        return False
    fn = value.get("function")
    if isinstance(fn, dict) and isinstance(fn.get("name"), str):
        return True
    return False


def _raw_openai_tool_call_to_block(value) -> Optional[ToolBlock]:
    if isinstance(value, list):
        for item in value:
            block = _raw_openai_tool_call_to_block(item)
            if block:
                return block
        return None
    if not isinstance(value, dict):
        return None
    fn = value.get("function")
    if not isinstance(fn, dict):
        return None
    name = str(fn.get("name") or "").strip()
    if not name:
        return None
    tool_type = _TOOL_NAME_MAP.get(name, name)
    raw_args = fn.get("arguments") or {}
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
    except (json.JSONDecodeError, TypeError):
        args = {}
    if not isinstance(args, dict):
        args = {}
    if "text" not in args and "tex" in args:
        args["text"] = args.get("tex")

    if tool_type.startswith("mcp__"):
        return ToolBlock(tool_type, json.dumps(args) if args else "{}")
    if name in BUILTIN_EMAIL_TOOLS:
        return ToolBlock(f"mcp__email__{name}", json.dumps(args) if args else "{}")
    if tool_type not in TOOL_TAGS:
        return None

    if tool_type == "bash":
        content = args.get("command", "")
    elif tool_type == "python":
        content = args.get("code", "")
    elif tool_type == "web_search":
        content = args.get("query", "")
        queries = args.get("queries")
        if not content and isinstance(queries, list) and queries:
            content = str(queries[0])
        elif not content and queries:
            content = str(queries)
        tf = args.get("time_filter")
        if content and isinstance(tf, str) and tf in ("day", "week", "month", "year"):
            content = json.dumps({"query": content, "time_filter": tf})
    elif tool_type == "web_fetch":
        content = args.get("url") or args.get("domain") or ""
        if content and any(args.get(k) for k in ("mode", "selector", "limit")):
            content = json.dumps(args)
    elif tool_type == "read_file":
        content = json.dumps(args) if (args.get("offset") or args.get("limit") or args.get("paths")) \
            else args.get("path", "")
    elif tool_type in ("grep", "glob", "ls", "edit_file"):
        content = json.dumps(args) if args else "{}"
    elif tool_type == "write_file":
        from src.tools.schemas import function_call_to_tool_block
        return function_call_to_tool_block(name, json.dumps(args))
    elif tool_type == "create_document":
        parts = [args.get("title", "Untitled")]
        if args.get("language"):
            parts.append(args["language"])
        parts.append(args.get("content", ""))
        content = "\n".join(parts)
    elif tool_type == "update_document":
        content = args.get("content", "")
    elif tool_type in ("edit_document", "suggest_document"):
        marker = "SUGGEST" if tool_type == "suggest_document" else "REPLACE"
        blocks = []
        for edit in args.get("suggestions" if tool_type == "suggest_document" else "edits", []) or []:
            if not isinstance(edit, dict):
                continue
            block = f'<<<FIND>>>\n{edit.get("find", "")}\n<<<{marker}>>>\n{edit.get("replace", "")}'
            if tool_type == "suggest_document":
                block += f'\n<<<REASON>>>\n{edit.get("reason", "")}'
            blocks.append(block + "\n<<<END>>>")
        content = "\n".join(blocks)
    elif tool_type == "search_chats":
        content = args.get("query", "")
        if args.get("scope"):
            content += "\nscope: " + str(args.get("scope"))
    elif tool_type == "read_chat":
        content = json.dumps({k: args[k] for k in ("session_id", "around", "start", "end", "last") if k in args})
    elif tool_type == "chat_with_model":
        content = args.get("model", "") + "\n" + args.get("message", "")
    elif tool_type == "create_session":
        content = args.get("name", "Untitled") + "\n" + args.get("model", "")
    elif tool_type == "list_sessions":
        content = args.get("filter", "")
    elif tool_type == "send_to_session":
        content = args.get("session_id", "") + "\n" + args.get("message", "")
    elif tool_type == "manage_session":
        action = args.get("action", "")
        if action == "list":
            keyword = args.get("keyword", "") or args.get("value", "")
            content = "list" + (("\n" + keyword) if keyword and keyword.lower() != "current" else "")
        else:
            content = action + "\n" + args.get("session_id", "current")
            if args.get("value"):
                content += "\n" + args["value"]
    elif tool_type == "manage_memory":
        action = args.get("action", "")
        if action == "add":
            content = "add\n" + str(args.get("text", ""))
            for key in ("kind", "scope", "subject"):
                if args.get(key):
                    content += f"\n{key}: {args[key]}"
        elif action == "edit":
            content = "edit\n" + str(args.get("memory_id", "")) + "\n" + str(args.get("text", ""))
        elif action == "delete":
            content = "delete\n" + str(args.get("memory_id", ""))
        elif action == "search":
            content = "search\n" + str(args.get("text", ""))
        elif action == "list":
            content = "list" + (("\nkind: " + str(args["kind"])) if args.get("kind") else "")
        elif action == "fold":
            content = "fold" + (("\n" + str(args["memory_id"])) if args.get("memory_id") else "")
        else:
            content = action
    elif tool_type == "ui_control":
        action = args.get("action", "")
        name_arg = args.get("name", "")
        value = args.get("value", "")
        if action == "open_panel":
            content = f"open_panel {name_arg or value}"
        elif action == "toggle":
            content = f"toggle {name_arg} {value}"
        else:
            content = action
    elif tool_type in ("find_automations", "save_automation", "control_automation", "overnight_queue",
                       "continue_later", "manage_skills", "api_call", "manage_models",
                       "manage_mcp", "manage_webhooks", "manage_tokens",
                       "manage_documents", "manage_settings",
                       "find_wiki", "write_wiki", "organise_wiki", "file_to_wiki", "wiki_canvas",
                       "manage_research", "manage_bg_jobs",
                       "install_packages"):
        content = json.dumps(args)
    elif tool_type == "get_workspace":
        content = ""
    else:
        content = json.dumps(args) if args else ""
    return ToolBlock(tool_type, str(content or ""))


def _parse_raw_openai_tool_call_json(text: str) -> Optional[ToolBlock]:
    if not isinstance(text, str) or '"function"' not in text:
        return None
    decoder = json.JSONDecoder()
    for match in re.finditer(r"[\[{]", text):
        try:
            parsed, _end = decoder.raw_decode(text[match.start():])
        except json.JSONDecodeError:
            continue
        block = _raw_openai_tool_call_to_block(parsed)
        if block:
            return block
    return None


def _strip_raw_openai_tool_call_json(text: str) -> str:
    """Strip raw JSON tool calls from display text."""
    if not isinstance(text, str) or '"function"' not in text:
        return text
    decoder = json.JSONDecoder()
    pieces = []
    pos = 0
    changed = False
    for match in re.finditer(r"[\[{]", text):
        start = match.start()
        if start < pos:
            continue
        try:
            parsed, rel_end = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        end = start + rel_end
        if not _looks_like_openai_tool_call_blob(parsed):
            continue
        pieces.append(text[pos:start])
        pos = end
        changed = True
        while pos < len(text) and text[pos] in " \t\r\n":
            pos += 1
        if pos < len(text) and text[pos] == "]":
            pos += 1
    if not changed:
        return text
    pieces.append(text[pos:])
    return "".join(pieces)


def iter_email_addresses(text: str, *, ascii_only: bool = False):
    """Find email-shaped strings in linear time."""
    local_re = _ASCII_EMAIL_LOCAL_RE if ascii_only else _EMAIL_LOCAL_RE
    address_re = _ASCII_EMAIL_ADDRESS_RE if ascii_only else _EMAIL_ADDRESS_RE
    pos = 0
    while token := local_re.search(text, pos):
        address = address_re.match(text, token.start())
        if address is not None:
            yield address.group(0)
            pos = address.end()
        else:
            pos = token.end()


def _iter_qwen_python_args(raw_args: str):
    """Match each key once, then value; linear."""
    pos = 0
    while key := _QWEN_PYTHON_ARG_KEY_RE.search(raw_args, pos):
        value = _QWEN_PYTHON_ARG_VALUE_RE.match(raw_args, key.end())
        if value is not None:
            yield key.group(0), value.group(1)
            pos = value.end()
        else:
            pos = key.end()


def _pairs_json(pairs) -> str:
    """Args object text keeping a repeated key: the converter refuses conflicting repeats, never last-wins."""
    return "{" + ", ".join(f"{json.dumps(str(k))}: {json.dumps(v, ensure_ascii=False)}" for k, v in pairs) + "}"


def _qwen_parameter_pairs(raw_body: str) -> list:
    """``<parameter=k>v</parameter>`` -> [(k, v)] in order (JSON-looking values decoded)."""
    pairs = []
    for key, raw_value in _iter_named_blocks(raw_body.rstrip(), _QWEN_PARAMETER_OPEN_RE, _QWEN_PARAMETER_CLOSE_RE):
        value = raw_value.strip()
        if value and value[0] in "[{\"":
            try:
                pairs.append((key, json.loads(value)))
                continue
            except (TypeError, json.JSONDecodeError):
                pass
        pairs.append((key, value))
    return pairs


def _qwen_function_block(name: str, raw_body: str, declared_names: dict):
    """One ``<function=name>`` body -> (block or None, give_up: unreadable, nothing else to try)."""
    from src.tools.schemas import function_call_to_tool_block
    pairs = _qwen_parameter_pairs(raw_body)
    if pairs:
        args_text = _pairs_json(pairs)
    else:
        body = _STRAY_PARAMETER_CLOSERS_RE.sub("", raw_body).strip()
        if body:
            args = _whole_json_object(body)
        elif _runs_without_arguments(_known_tool_name(name, declared_names) or name.strip().lower()):
            args = {}
        else:
            args = None
        if args is None:
            return None, True
        args_text = json.dumps(args, ensure_ascii=False)
    declared = declared_names.get(name.strip().lower())
    if declared:
        return ToolBlock(declared, args_text), False
    return function_call_to_tool_block(name.strip(), args_text), False


def _parse_qwen3_native_text_call(
    text: str,
    additional_tool_names: Optional[Iterable[str]] = None,
) -> Optional[ToolBlock]:
    """Parse Qwen3.x MLX textual call. First valid only, so duplicates run once."""
    if not isinstance(text, str) or not text.strip():
        return None

    from src.tools.schemas import function_call_to_tool_block
    declared_names = _declared_tool_name_map(additional_tool_names)

    def declared_or_builtin(name: str, args: dict) -> Optional[ToolBlock]:
        normalized_name = name.strip().lower()
        if declared_name := declared_names.get(normalized_name):
            return ToolBlock(declared_name, json.dumps(args, ensure_ascii=False))
        return function_call_to_tool_block(name.strip(), json.dumps(args))

    fn_match = next(_iter_named_blocks(
        text, _QWEN_FUNCTION_OPEN_RE, _QWEN_FUNCTION_CLOSE_RE
    ), None)
    if fn_match:
        block, give_up = _qwen_function_block(fn_match[0], fn_match[1], declared_names)
        if block:
            return block
        if give_up:
            return None

    decoder = json.JSONDecoder()
    for match in re.finditer(r"[\[{]", text):
        try:
            value, _end = decoder.raw_decode(text[match.start():])
        except json.JSONDecodeError:
            continue
        if not isinstance(value, dict):
            continue
        name = value.get("tool")
        args = value.get("parameters")
        if isinstance(name, str):
            if name.strip().lower() in declared_names and set(value) != {"tool", "parameters"}:
                continue
            if not isinstance(args, dict):
                args = {}
            block = declared_or_builtin(name, args)
            if block:
                return block
        name = value.get("function")
        args = value.get("arguments")
        if isinstance(name, str):
            if name.strip().lower() in declared_names and set(value) != {"function", "arguments"}:
                continue
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except (TypeError, json.JSONDecodeError):
                    args = {}
            if not isinstance(args, dict):
                args = {}
            block = declared_or_builtin(name, args)
            if block:
                return block

    match = re.search(r"\b([A-Za-z_][\w:.-]*)\s*\(([^()]*)\)", text)
    if match:
        name, raw_args = match.groups()
        normalized_name = name.strip().lower()
        mapped_name = _TOOL_NAME_MAP.get(normalized_name, normalized_name)
        if (
            mapped_name in TOOL_TAGS
            or mapped_name.startswith("mcp__")
            or normalized_name in BUILTIN_EMAIL_TOOLS
            or normalized_name in declared_names
        ):
            args = {}
            for key, raw_value in _iter_qwen_python_args(raw_args):
                try:
                    args[key] = ast.literal_eval(raw_value.strip())
                except (ValueError, SyntaxError):
                    args[key] = raw_value.strip().strip("'\"")
            block = declared_or_builtin(normalized_name, args)
            if block:
                return block

    names = re.findall(r"(?m)^\s*(mcp__[A-Za-z0-9_.-]+)\s*$", text)
    if names and len(set(names)) == 1:
        block = function_call_to_tool_block(names[0], "{}")
        if block:
            return block
    return None

_ASSISTANT_CALLED_RE = re.compile(r"\A\s*\[assistant called(:?)\s*([A-Za-z_][\w:.-]*)\]\s*(.*?)\s*\Z", re.DOTALL)
_STRAY_PARAMETER_CLOSERS_RE = re.compile(r"(?:\s*</parameter>)+\s*\Z")


def _known_tool_name(name: str, declared: dict) -> Optional[str]:
    """Built-in tool name, or turn-declared one (undeclared ``mcp__*`` isn't a call)."""
    normalized = str(name or "").strip().lower()
    if normalized in declared:
        return declared[normalized]
    mapped = _TOOL_NAME_MAP.get(normalized, normalized)
    if (mapped in TOOL_TAGS and not mapped.startswith("mcp__")) or normalized in BUILTIN_EMAIL_TOOLS:
        return normalized
    return None


def _runs_without_arguments(name: str) -> bool:
    """Built-in schema for ``name`` has no required param. Unknown schemas need them."""
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    for schema in FUNCTION_TOOL_SCHEMAS:
        function = schema.get("function") if isinstance(schema, dict) else None
        if isinstance(function, dict) and function.get("name") == name:
            parameters = function.get("parameters") or {}
            return not (parameters.get("required") if isinstance(parameters, dict) else None)
    return False


def _whole_json_object(raw: str) -> Optional[dict]:
    """``raw`` is exactly one JSON object."""
    raw = str(raw or "").strip()
    if not raw.startswith("{"):
        return None
    try:
        value, end = json.JSONDecoder().raw_decode(raw)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) and not raw[end:].strip() else None


def _parse_assistant_called(text: str, additional_tool_names=None) -> Optional[ToolBlock]:
    """``[assistant called: name]`` alone, optional whole-JSON args: a call. Else not."""
    m = _ASSISTANT_CALLED_RE.match(str(text or ""))
    if not m or not m.group(1):
        return None
    name = _known_tool_name(m.group(2), _declared_tool_name_map(additional_tool_names))
    rest = m.group(3)
    args = _whole_json_object(rest) if rest else ({} if name and _runs_without_arguments(name) else None)
    if not name or args is None:
        return None
    from src.tools.schemas import function_call_to_tool_block
    return function_call_to_tool_block(name, json.dumps(args, ensure_ascii=False))


def _unclosed_function_call(text: str, additional_tool_names=None):
    """Lone unclosed ``<function=name>`` + whole JSON object -> (block, start), else None."""
    text = str(text or "")
    opens = list(_QWEN_FUNCTION_OPEN_RE.finditer(text))
    if len(opens) != 1:
        return None
    m = opens[0]
    body = re.sub(r"</tool_call>\s*\Z", "", text[m.end():])
    if _QWEN_FUNCTION_CLOSE_RE.search(body):
        return None
    head = text[:m.start()].strip()
    if head and not _XML_TOOL_CALL_OPEN_RE.fullmatch(head):
        return None
    name = _known_tool_name(m.group(1), _declared_tool_name_map(additional_tool_names))
    args = _whole_json_object(body)
    if not name or args is None:
        return None
    from src.tools.schemas import function_call_to_tool_block
    block = function_call_to_tool_block(name, json.dumps(args, ensure_ascii=False))
    return (block, m.start()) if block else None


def _bare_function_markup_start(text: str) -> Optional[int]:
    """Start of reply that is only unclosed ``<function=name>`` markup; prose before -> None."""
    text = str(text or "")
    m = _QWEN_FUNCTION_OPEN_RE.search(text)
    if not m or _QWEN_FUNCTION_CLOSE_RE.search(re.sub(r"</tool_call>\s*\Z", "", text[m.end():])):
        return None
    head = text[:m.start()].strip()
    return m.start() if not head or _XML_TOOL_CALL_OPEN_RE.fullmatch(head) else None


_UNREADABLE_MARKUP_RE = re.compile(
    r"<(?:[\w]+:)?(?:tool_call|function_call)>|<function=|\[assistant called\b", re.IGNORECASE)


def unreadable_tool_markup(text: str, additional_tool_names=None) -> bool:
    """Reply is tool markup that runs nothing and shows nothing."""
    text = str(text or "")
    if not _UNREADABLE_MARKUP_RE.search(text):
        return False
    if parse_tool_blocks(text, skip_fenced=True, additional_tool_names=additional_tool_names):
        return False
    if _ASSISTANT_CALLED_RE.match(text):
        return True
    left = strip_tool_blocks(text, skip_fenced=True, additional_tool_names=additional_tool_names)
    return not re.sub(r"[\s|⁣​]+", "", left)


def _parse_tool_call_block(raw: str) -> Optional[ToolBlock]:
    """Parse [TOOL_CALL] block into ToolBlock."""
    tool_match = re.search(r'tool\s*(?:=>|:|=)\s*["\']?(\w+)["\']?', raw, re.IGNORECASE)
    if not tool_match:
        return None

    tool_name = tool_match.group(1).lower()
    mapped = _TOOL_NAME_MAP.get(tool_name) or (tool_name if tool_name in TOOL_TAGS else None)
    if not mapped:
        return None

    content = None

    cmd_match = re.search(r'--command\s+["\'](.+?)["\']', raw, re.DOTALL)
    if cmd_match:
        content = cmd_match.group(1)

    if not content:
        cmd_match = re.search(r'command\s*(?:=>|:|=)\s*["\'](.+?)["\']', raw, re.DOTALL)
        if cmd_match:
            content = cmd_match.group(1)

    if not content:
        am = _ARGS_BRACE_OPEN_RE.search(raw)
        close = raw.rfind('}')
        if am and close >= am.end():
            inner = raw[am.end():close].strip()
            inner = re.sub(r'^--?\w+\s+', '', inner)
            inner = inner.strip('\'"')
            if inner:
                content = inner

    if not content:
        for key in ("query", "path", "code", "content", "text", "file"):
            m = re.search(rf'{key}\s*(?:=>|:|=)\s*["\'](.+?)["\']', raw, re.DOTALL)
            if m:
                content = m.group(1)
                break

    if not content:
        rest = raw[tool_match.end():].strip()
        rest = re.sub(r'^[,;]\s*', '', rest)
        rest = rest.strip('{} \t\n\'"')
        if rest:
            content = rest

    if content:
        return ToolBlock(mapped, content.strip())
    return None


def _parse_xml_invoke(name, body) -> Optional[ToolBlock]:
    """Parse <invoke> via function_call_to_tool_block, like native calls."""
    tool_name = name.lower()
    pairs = [(pname, pval.strip()) for pname, pval in _iter_named_blocks(body, _XML_PARAM_OPEN_RE, _XML_PARAM_CLOSE_RE)]
    from src.tools.schemas import function_call_to_tool_block
    return function_call_to_tool_block(tool_name, _pairs_json(pairs))


def _parse_xml_direct_tool(name, body) -> Optional[ToolBlock]:
    """Parse direct XML tags in <tool_call> via canonical converter."""
    tool_name = name.lower().replace("-", "_")
    if tool_name in {"invoke", "parameter", "tool_call", "function_call"}:
        return None
    mapped = _TOOL_NAME_MAP.get(tool_name) or (tool_name if tool_name in TOOL_TAGS else None)
    if not mapped:
        return None
    body = body.strip()
    if not body:
        return None
    try:
        params = json.loads(body)
        if not isinstance(params, dict):
            params = {}
    except json.JSONDecodeError:
        if mapped == "web_search":
            params = {"query": body}
        elif mapped == "web_fetch":
            params = {"url": body}
        elif mapped == "bash":
            params = {"command": body}
        elif mapped == "python":
            params = {"code": body}
        elif mapped in ("read_file", "write_file"):
            params = {"path": body}
        else:
            params = {"content": body}
    from src.tools.schemas import function_call_to_tool_block
    return function_call_to_tool_block(mapped, json.dumps(params))


def _looks_like_json_body(body: str) -> bool:
    """True when <tool_call> body is JSON, not XML."""
    return body.lstrip()[:1] in ("{", "[")


def _parse_json_tool_call_body(body: str) -> Optional[ToolBlock]:
    """Parse bare JSON in <tool_call>. Strict: malformed -> None, not mangled."""
    stripped = body.strip()
    if not stripped.startswith("{"):
        return None
    try:
        parsed, _end = json.JSONDecoder().raw_decode(stripped)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    name = parsed.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    if "arguments" in parsed and not isinstance(parsed["arguments"], dict):
        return None
    args = parsed.get("arguments", {})
    from src.tools.schemas import duplicate_args_error, function_call_to_tool_block, _invalid_args_block
    duplicate = duplicate_args_error(stripped[:_end])  # Never last-wins
    if duplicate:
        return _invalid_args_block(name.strip().lower(), _TOOL_NAME_MAP.get(name.strip().lower(),
                                                                            name.strip().lower()), duplicate)
    return function_call_to_tool_block(name.strip().lower(), json.dumps(args))


def _iter_stepfun_tool_calls(text: str):
    """Yield StepFun token bodies without regex backtracking."""
    pos = 0
    while True:
        start = text.find(_STEPFUN_CALL_BEGIN, pos)
        if start < 0:
            return
        name_start = start + len(_STEPFUN_CALL_BEGIN)
        sep = text.find(_STEPFUN_CALL_SEP, name_start)
        if sep < 0:
            return
        end = text.find(_STEPFUN_CALL_END, sep + len(_STEPFUN_CALL_SEP))
        if end < 0:
            return
        raw_name = text[name_start:sep].strip()
        body = text[sep + len(_STEPFUN_CALL_SEP):end].strip()
        if raw_name and len(raw_name) <= 128:
            yield raw_name, body
        pos = end + len(_STEPFUN_CALL_END)


def _strip_stepfun_tool_markup(text: str) -> str:
    """Remove StepFun token blocks/wrappers via literal scans."""
    out = []
    pos = 0
    while True:
        start = text.find(_STEPFUN_CALL_BEGIN, pos)
        if start < 0:
            out.append(text[pos:])
            break
        end = text.find(_STEPFUN_CALL_END, start + len(_STEPFUN_CALL_BEGIN))
        if end < 0:
            out.append(text[pos:])
            break
        out.append(text[pos:start])
        pos = end + len(_STEPFUN_CALL_END)
    cleaned = "".join(out)
    return cleaned.replace(_STEPFUN_CALLS_BEGIN, "").replace(_STEPFUN_CALLS_END, "")


def _strip_bare_invoke_markup(text: str) -> str:
    """Remove bare <invoke> blocks without regex backtracking."""
    out = []
    pos = 0
    while True:
        start = text.lower().find("<invoke", pos)
        if start < 0:
            out.append(text[pos:])
            break
        tag_end = text.find(">", start)
        if tag_end < 0:
            out.append(text[pos:])
            break
        close = text.lower().find("</invoke>", tag_end + 1)
        if close < 0:
            out.append(text[pos:])
            break
        out.append(text[pos:start])
        pos = close + len("</invoke>")
    return "".join(out)


def _parse_stepfun_tool_call(tool_name: str, body: str) -> Optional[ToolBlock]:
    """Parse StepFun native tokens into ToolBlock."""
    tool_name = tool_name.lower().replace("-", "_").replace(".", "_")
    mapped = _TOOL_NAME_MAP.get(tool_name) or (tool_name if tool_name in TOOL_TAGS else None)
    if not mapped:
        return None
    body = (body or "").strip()
    if not body:
        return None
    try:
        params = json.loads(body)
        if not isinstance(params, dict):
            params = {}
    except json.JSONDecodeError:
        if mapped == "web_search":
            params = {"query": body}
        elif mapped == "web_fetch":
            params = {"url": body}
        elif mapped == "bash":
            params = {"command": body}
        elif mapped == "python":
            params = {"code": body}
        elif mapped in ("read_file", "write_file"):
            params = {"path": body}
        else:
            params = {"content": body}
    from src.tools.schemas import function_call_to_tool_block
    # The object text as sent (a repeated key is refused there)
    return function_call_to_tool_block(mapped, body if params and body.startswith("{") else json.dumps(params))


def _parse_tool_code_block(raw: str) -> Optional[ToolBlock]:
    """Parse <tool_code>{tool => 'name', args => '...'}</tool_code> (MiniMax)."""
    tool_match = re.search(r"tool\s*=>\s*['\"](\S+?)['\"]", raw)
    if not tool_match:
        return None
    tool_name = tool_match.group(1).lower().replace('-', '_')
    for prefix in ("mcp__", "cli_mcp_server_", "desktop_commander_", "mcp_code_executor_"):
        if tool_name.startswith(prefix):
            tool_name = tool_name[len(prefix):]
            break

    mapped = _TOOL_NAME_MAP.get(tool_name)

    args_match = re.search(r"args\s*=>\s*['\"]?\s*([\s\S]*?)\s*['\"]?\s*$", raw, re.DOTALL)
    args_body = args_match.group(1).strip().strip("'\"") if args_match else ""

    xml_pairs = [(pname, pval.strip()) for pname, pval in
                 _iter_backref_blocks(args_body, _TOOL_CODE_PARAM_OPEN_RE, _TOOL_CODE_PARAM_CLOSE_ANY_RE)]
    xml_params = dict(xml_pairs)

    if xml_params:
        from src.tools.schemas import function_call_to_tool_block
        block = function_call_to_tool_block(mapped or tool_name, _pairs_json(xml_pairs))
        if block:
            return block

    if mapped:
        if mapped == "bash":
            content = xml_params.get("command", args_body)
        elif mapped == "python":
            content = xml_params.get("code", args_body)
        elif mapped == "web_search":
            content = xml_params.get("query", args_body)
        elif mapped == "web_fetch":
            content = xml_params.get("url", args_body)
        elif mapped in ("read_file", "write_file"):
            content = xml_params.get("path", xml_params.get("file_path", args_body))
        else:
            content = "\n".join(f"{k}: {v}" for k, v in xml_params.items()) if xml_params else args_body
        if content:
            return ToolBlock(mapped, content.strip())
    elif tool_name and args_body:
        content = "\n".join(f"{k}: {v}" for k, v in xml_params.items()) if xml_params else args_body
        return ToolBlock(tool_name, content.strip())
    return None

_GEMMA_FALLBACK_KEY_RE = re.compile(r"\w++")
_GEMMA_FALLBACK_COLON_RE = re.compile(r"\s*+:")
_GEMMA_FALLBACK_BOUNDARY_RE = re.compile(r"(?<!\s)(\s*+)(?:,\s*+\w++\s*+:|})")


def _iter_gemma_fallback_items(body):
    """Permissive k:v recovery, one pass over keys/boundaries."""
    boundaries = list(_GEMMA_FALLBACK_BOUNDARY_RE.finditer(body))
    boundary_index = 0
    pos = 0
    newline = body.find("\n")
    while key := _GEMMA_FALLBACK_KEY_RE.search(body, pos):
        colon = _GEMMA_FALLBACK_COLON_RE.match(body, key.end())
        if colon is None:
            pos = key.end()
            continue
        start = colon.end()
        while start < len(body) and body[start].isspace():
            start += 1
        if start < len(body) and body[start] in "\"'":
            start += 1
        while boundary_index < len(boundaries) and boundaries[boundary_index].end(1) < start:
            boundary_index += 1
        if boundary_index == len(boundaries):
            return
        boundary = boundaries[boundary_index]
        end = max(start, boundary.start())
        if 0 <= newline < start:
            newline = body.find("\n", start)
        if newline >= 0 and newline < end:
            pos = key.end()
            continue
        capture_end = end
        if capture_end > start and body[capture_end - 1] in "\"'":
            capture_end -= 1
        yield key.group(0), body[start:capture_end].strip()
        pos = end


def _parse_gemma_tool_call(tool_name: str, body: str) -> Optional[ToolBlock]:
    """Parse Gemma call:tool_name{...} into ToolBlock."""
    tool_name = tool_name.strip().lower().replace("-", "_")
    body = body.strip()
    if not body:
        return None

    body = body.replace('<|"|>', '"').replace('<|"', '"').replace('"|>', '"')

    params = {}
    try:
        params = json.loads(body)
        if not isinstance(params, dict):
            params = {}
    except json.JSONDecodeError:
        try:
            repaired = re.sub(r'([{,]\s*)(\w+)\s*:', r'\1"\2":', body)
            params = json.loads(repaired)
            if not isinstance(params, dict):
                params = {}
        except Exception:
            params = dict(_iter_gemma_fallback_items(body))

    from src.tools.schemas import function_call_to_tool_block
    return function_call_to_tool_block(tool_name, json.dumps(params))


def _parse_function_model_call(body: str) -> Optional[ToolBlock]:
    """Parse <function_model><function_call>tool</...><parameters>...</...>."""
    name_match = _FUNCTION_MODEL_NAME_RE.search(body or "")
    if not name_match:
        return None
    tool_name = name_match.group(1).strip().lower().replace("-", "_")
    params = "{}"
    for _ms, inner_start, inner_end, _me in _iter_delimited(
        body,
        _FUNCTION_MODEL_PARAMS_OPEN_RE,
        _FUNCTION_MODEL_PARAMS_CLOSE_RE,
    ):
        params = body[inner_start:inner_end].strip() or "{}"
        break
    from src.tools.schemas import function_call_to_tool_block
    return function_call_to_tool_block(tool_name, params)


def _iter_delimited(text, open_re, close_re):
    r"""Yield ``(match_start, inner_start, inner_end, match_end)`` per pair, forward only.

    O(n) twin of ``finditer`` on ``open_re([\s\S]*?)close_re`` (ReDoS guard).
    """
    pos = 0
    while True:
        om = open_re.search(text, pos)
        if om is None:
            return
        cm = close_re.search(text, om.end())
        if cm is None:
            return
        yield om.start(), om.end(), cm.start(), cm.end()
        pos = cm.end()


def _strip_spans(text: str, spans) -> str:
    """Remove ``text[start:end]`` per ``(start, _, _, end)`` span (missing upstream helper)."""
    for span in sorted(spans, key=lambda item: item[0], reverse=True):
        start, end = span[0], span[-1]
        text = text[:start] + text[end:]
    return text


def _strip_delimited(text: str, open_re, close_re, replacement: str = "") -> str:
    """Replace every ``open_re ... close_re`` span, forward only (see _iter_delimited)."""
    spans = list(_iter_delimited(text, open_re, close_re))
    if not spans:
        return text
    out = []
    last = 0
    for match_start, _inner_start, _inner_end, match_end in spans:
        out.append(text[last:match_start])
        out.append(replacement)
        last = match_end
    out.append(text[last:])
    return "".join(out)


def strip_angle_tags(text: str, replacement: str = "", *, allow_empty: bool = False) -> str:
    """Linear replace of ``<[^>]+>`` / ``<[^>]*>``; not HTML parsing."""
    opener = _ANGLE_TAG_OPEN_RE if allow_empty else _NONEMPTY_ANGLE_TAG_OPEN_RE
    return _strip_delimited(text, opener, _ANGLE_TAG_CLOSE_RE, replacement)


def _iter_named_blocks(text, open_re, close_re):
    r"""Forward-only named-block finditer -> ``(name, body)``; O(n)."""
    pos = 0
    while True:
        om = open_re.search(text, pos)
        if om is None:
            return
        cm = close_re.search(text, om.end())
        if cm is None:
            return
        yield om.group(1), text[om.end():cm.start()]
        pos = cm.end()


def _iter_xml_invoke(text):
    """Forward-only ``<invoke name="..">...</invoke>`` scan."""
    return _iter_named_blocks(text, _XML_INVOKE_OPEN_RE, _XML_INVOKE_CLOSE_RE)


def _iter_backref_block_spans(text, open_re, close_any_re, ci=False):
    r"""Forward-only ``<tag>...</tag>`` backref finditer -> ``(name, body)``; O(n log n).

    ``ci``: case-insensitive names.
    """
    norm = (lambda s: s.lower()) if ci else (lambda s: s)
    closer_starts = {}
    closer_ends = {}
    for cm in close_any_re.finditer(text):
        k = norm(cm.group(1))
        closer_starts.setdefault(k, []).append(cm.start())
        closer_ends.setdefault(k, []).append(cm.end())
    om = open_re.search(text)
    while om is not None:
        name = om.group(1)
        k = norm(name)
        resume = om.end()
        starts = closer_starts.get(k)
        if starts:
            i = bisect.bisect_left(starts, om.end())
            if i < len(starts):
                yield name, text[om.end():starts[i]], om.start(), closer_ends[k][i]
                resume = closer_ends[k][i]
        om = open_re.search(text, resume)


def _iter_backref_blocks(text, open_re, close_any_re, ci=False):
    for name, body, _start, _end in _iter_backref_block_spans(
        text, open_re, close_any_re, ci=ci
    ):
        yield name, body


def _iter_xml_direct(text):
    """Forward-only ``_XML_DIRECT_TOOL_RE.finditer`` (see _iter_backref_blocks)."""
    return _iter_backref_blocks(text, _XML_DIRECT_OPEN_RE, _XML_DIRECT_CLOSE_ANY_RE, ci=True)


def _declared_tool_name_map(additional_tool_names: Optional[Iterable[str]]) -> dict[str, str]:
    return {
        name.lower(): name
        for raw_name in (additional_tool_names or ())
        if isinstance(raw_name, str)
        and (name := raw_name.strip())
        and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]{0,63}", name)
    }


def _unique_declared_schema_match(
    arguments: object,
    declared_names: dict[str, str],
    additional_tool_schemas: Optional[Iterable[dict]],
) -> Optional[str]:
    """One declared function whose object schema accepts every key."""
    if not isinstance(arguments, dict) or not arguments:
        return None
    argument_keys = set(arguments)
    matches: list[str] = []
    for raw_schema in additional_tool_schemas or ():
        if not isinstance(raw_schema, dict):
            continue
        function = raw_schema.get("function", raw_schema)
        if not isinstance(function, dict):
            continue
        raw_name = function.get("name")
        if not isinstance(raw_name, str):
            continue
        declared_name = declared_names.get(raw_name.strip().lower())
        parameters = function.get("parameters")
        if not declared_name or not isinstance(parameters, dict):
            continue
        properties = parameters.get("properties")
        required = parameters.get("required") or []
        if not isinstance(properties, dict) or not isinstance(required, list):
            continue
        if argument_keys <= set(properties) and set(required) <= argument_keys:
            matches.append(declared_name)
    return matches[0] if len(set(matches)) == 1 else None


def _parse_declared_direct_xml_calls(
    text: str,
    declared_names: dict[str, str],
) -> list[tuple[ToolBlock, int, int]]:
    """Parse direct XML only for request-declared tools with object args."""

    calls = []
    if not declared_names:
        return calls
    for raw_name, body, start, end in _iter_backref_block_spans(
        text, _XML_DIRECT_OPEN_RE, _XML_DIRECT_CLOSE_ANY_RE, ci=True
    ):
        declared_name = declared_names.get(raw_name.lower())
        if not declared_name:
            continue
        try:
            arguments = json.loads(body.strip())
        except (TypeError, ValueError):
            continue
        if isinstance(arguments, dict):
            calls.append((
                ToolBlock(declared_name, json.dumps(arguments, ensure_ascii=False)),
                start,
                end,
            ))
    return calls


def _parse_adjacent_declared_tool_fences(
    text: str,
    declared_names: dict[str, str],
    additional_tool_names: Optional[Iterable[str]],
) -> Optional[ToolBlock]:
    """Recover ``tool-name`` + JSON fences emitted as one textual call."""

    if not declared_names:
        return None
    matches = list(_tool_block_re(additional_tool_names).finditer(text))
    for index, match in enumerate(matches):
        call = _fenced_tool_call(match)
        if call is None:
            continue
        tag, content = call
        declared_name = declared_names.get(content.strip().lower())
        if not declared_name or tag not in {"bash", "python", "json", "function_name"}:
            continue
        if index > 0:
            previous_match = matches[index - 1]
            between = text[previous_match.end():match.start()]
            previous_call = _fenced_tool_call(previous_match)
            if not between.strip() and previous_call is not None and previous_call[0] == "json":
                try:
                    arguments = json.loads(previous_call[1])
                except (TypeError, ValueError):
                    arguments = None
                if isinstance(arguments, dict):
                    return ToolBlock(declared_name, json.dumps(arguments, ensure_ascii=False))
        tail = text[match.end():]
        if index + 1 < len(matches):
            next_match = matches[index + 1]
            if tail[:next_match.start() - match.end()].strip():
                continue
            next_call = _fenced_tool_call(next_match)
            if next_call is not None and next_call[0] == "json":
                try:
                    arguments = json.loads(next_call[1])
                except (TypeError, ValueError):
                    arguments = None
                if isinstance(arguments, dict):
                    return ToolBlock(declared_name, json.dumps(arguments, ensure_ascii=False))
        if not tail.strip():
            return ToolBlock(declared_name, "{}")
    return None


def parse_tool_blocks(
    text: str,
    skip_fenced: bool = False,
    additional_tool_names: Optional[Iterable[str]] = None,
    additional_tool_schemas: Optional[Iterable[dict]] = None,
) -> List[ToolBlock]:
    """Extract executable tool blocks from LLM text.

    `skip_fenced`: skip fences (native models); explicit markup always parsed. Each call then gets the
    native call's argument checks (src/tools/schemas.py check_text_call), so both paths refuse alike.
    """
    from src.tools.schemas import check_text_call
    return [check_text_call(b) for b in _parse_tool_blocks(text, skip_fenced, additional_tool_names,
                                                           additional_tool_schemas)]


def _parse_tool_blocks(
    text: str,
    skip_fenced: bool = False,
    additional_tool_names: Optional[Iterable[str]] = None,
    additional_tool_schemas: Optional[Iterable[dict]] = None,
) -> List[ToolBlock]:
    blocks = []

    text = _normalize_dsml(text)

    skip_fenced_for_mixed = skip_fenced or _contains_explicit_tool_markup(text)
    if not skip_fenced_for_mixed:
        additional_names = _declared_tool_name_map(additional_tool_names)
        adjacent_declared_call = _parse_adjacent_declared_tool_fences(
            text, additional_names, additional_tool_names
        )
        if adjacent_declared_call is not None:
            return [adjacent_declared_call]
        for m in _tool_block_re(additional_tool_names).finditer(text):
            call = _fenced_tool_call(m)
            if call is None:
                continue
            tag, content = call
            if not content:
                if tag in additional_names:
                    blocks.append(ToolBlock(additional_names[tag], "{}"))
                else:
                    blocks.append(ToolBlock(tag, ""))
                continue
            if tag in {"bash", "python"} and additional_names:
                raw_name, separator, raw_arguments = content.partition("\n")
                declared_name = additional_names.get(raw_name.strip().lower())
                if declared_name and separator and raw_arguments.strip():
                    blocks.append(ToolBlock(declared_name, raw_arguments.strip()))
                    continue
            if tag == "json" and additional_names:
                try:
                    flat_envelope = json.loads(content)
                except (TypeError, ValueError):
                    flat_envelope = None
                if (
                    isinstance(flat_envelope, dict)
                    and set(flat_envelope) == {"function", "arguments"}
                    and isinstance(flat_envelope.get("function"), str)
                    and isinstance(flat_envelope.get("arguments"), dict)
                    and (
                        declared_name := additional_names.get(
                            flat_envelope["function"].strip().lower()
                        )
                    )
                ):
                    blocks.append(ToolBlock(
                        declared_name,
                        json.dumps(flat_envelope["arguments"], ensure_ascii=False),
                    ))
                    continue
                if (
                    declared_name := _unique_declared_schema_match(
                        flat_envelope,
                        additional_names,
                        additional_tool_schemas,
                    )
                ):
                    blocks.append(ToolBlock(
                        declared_name,
                        json.dumps(flat_envelope, ensure_ascii=False),
                    ))
                    continue
                raw_name, separator, raw_arguments = content.partition("\n")
                declared_name = additional_names.get(raw_name.strip().lower())
                if declared_name and separator:
                    try:
                        arguments = json.loads(raw_arguments)
                    except (TypeError, ValueError):
                        arguments = None
                    if isinstance(arguments, dict):
                        blocks.append(ToolBlock(declared_name, json.dumps(arguments, ensure_ascii=False)))
                        continue
                elif declared_name:
                    tail = text[m.end():].lstrip()
                    try:
                        arguments, consumed = json.JSONDecoder().raw_decode(tail)
                    except (TypeError, ValueError):
                        arguments, consumed = None, 0
                    remainder = tail[consumed:].strip() if consumed else tail
                    if isinstance(arguments, dict) and remainder in {"", "```"}:
                        blocks.append(ToolBlock(declared_name, json.dumps(arguments, ensure_ascii=False)))
                        continue
                continue
            if '<invoke' in content:
                for inv_name, inv_body in _iter_xml_invoke(content):
                    block = _parse_xml_invoke(inv_name, inv_body)
                    if block:
                        blocks.append(block)
                # Never run raw XML as code.
                continue
            if tag in ("python", "bash"):
                block = (_parse_misfenced_media_lookup(content)
                         or _parse_misfenced_web_lookup(content)
                         or _parse_misfenced_read_file_lookup(content, allow_shell_style=(tag == "bash")))
                if block:
                    blocks.append(block)
                    continue
            blocks.append(ToolBlock(tag, content))

    if not blocks:
        for _ms, inner_start, inner_end, _me in _iter_delimited(
            text, _TOOL_CALL_OPEN_RE, _TOOL_CALL_CLOSE_RE
        ):
            block = _parse_tool_call_block(text[inner_start:inner_end])
            if block:
                blocks.append(block)

    if not blocks:
        for tool_name, body in _iter_stepfun_tool_calls(text):
            block = _parse_stepfun_tool_call(tool_name, body)
            if block:
                blocks.append(block)
        if blocks:
            return blocks
        # Wrapped <tool_call><invoke>. JSON body never XML-scanned.
        json_body_seen = False
        for _ms, inner_start, inner_end, _me in _iter_delimited(
            text, _XML_TOOL_CALL_OPEN_RE, _XML_TOOL_CALL_CLOSE_RE
        ):
            body = text[inner_start:inner_end]
            if _looks_like_json_body(body):
                json_body_seen = True
                block = _parse_json_tool_call_body(body)
                if block:
                    blocks.append(block)
                continue
            if _QWEN_FUNCTION_OPEN_RE.search(body):
                for f_name, f_body in _iter_named_blocks(body, _QWEN_FUNCTION_OPEN_RE, _QWEN_FUNCTION_CLOSE_RE):
                    block, _give_up = _qwen_function_block(
                        f_name, f_body, _declared_tool_name_map(additional_tool_names))
                    if block:
                        blocks.append(block)
                continue
            for inv_name, inv_body in _iter_xml_invoke(body):
                block = _parse_xml_invoke(inv_name, inv_body)
                if block:
                    blocks.append(block)
            if not blocks:
                for d_name, d_body in _iter_xml_direct(body):
                    block = _parse_xml_direct_tool(d_name, d_body)
                    if block:
                        blocks.append(block)
        if not blocks:
            for m in _XML_OPEN_TOOL_CALL_RE.finditer(text):
                body = m.group(1)
                if _looks_like_json_body(body):
                    # same fail-closed rule, unclosed wrapper
                    json_body_seen = True
                    block = _parse_json_tool_call_body(body)
                    if block:
                        blocks.append(block)
                    break
                for inv_name, inv_body in _iter_xml_invoke(body):
                    block = _parse_xml_invoke(inv_name, inv_body)
                    if block:
                        blocks.append(block)
                if blocks:
                    break
                for d_name, d_body in _iter_xml_direct(body):
                    block = _parse_xml_direct_tool(d_name, d_body)
                    if block:
                        blocks.append(block)
        if not blocks and not json_body_seen:
            for inv_name, inv_body in _iter_xml_invoke(text):
                block = _parse_xml_invoke(inv_name, inv_body)
                if block:
                    blocks.append(block)
        if not blocks:
            blocks.extend(
                block
                for block, _start, _end in _parse_declared_direct_xml_calls(
                    text, _declared_tool_name_map(additional_tool_names)
                )
            )

    if not blocks:
        for _ms, inner_start, inner_end, _me in _iter_delimited(
            text, _TOOL_CODE_OPEN_RE, _TOOL_CODE_CLOSE_RE
        ):
            block = _parse_tool_code_block(text[inner_start:inner_end])
            if block:
                blocks.append(block)

    if not blocks:
        for tool_name, body in _iter_named_blocks(
            text, _GEMMA_TOOL_CALL_OPEN_RE, _GEMMA_TOOL_CALL_CLOSE_RE
        ):
            block = _parse_gemma_tool_call(tool_name, "{" + body + "}")
            if block:
                blocks.append(block)

    if not blocks:
        for _ms, inner_start, inner_end, _me in _iter_delimited(
            text, _FUNCTION_MODEL_OPEN_RE, _FUNCTION_MODEL_CLOSE_RE
        ):
            block = _parse_function_model_call(text[inner_start:inner_end])
            if block:
                blocks.append(block)

    if not blocks:
        block = _parse_raw_openai_tool_call_json(text)
        if block:
            blocks.append(block)

    if not blocks:
        unclosed = _unclosed_function_call(text, additional_tool_names)
        if unclosed:
            blocks.append(unclosed[0])

    if not blocks:
        block = _parse_qwen3_native_text_call(text, additional_tool_names)
        if block:
            blocks.append(block)

    if not blocks and not skip_fenced:
        raw_web_json = _parse_raw_web_json_lookup(text)
        if raw_web_json:
            blocks.append(raw_web_json[0])

    if not blocks:
        m = next(_iter_plain_ui_open_panel(text), None)
        if m:
            blocks.append(ToolBlock("ui_control", f"open_panel {m.group(1).lower()}{m.group(2).lower()}".strip()))

    if not blocks:
        block = _parse_assistant_called(text, additional_tool_names)
        if block:
            blocks.append(block)

    return blocks


_MARKUP_TAG_RE = re.compile(
    r"<(/?)\s*(?:[\w]+:)?(tool_call|function_call|invoke|tool_code|function_model|parameters)\b[^<>]*>"
    r"|<(/?)(function|parameter)(?:=[^<>\n]*|\s+name=[^<>\n]*)?>"
    r"|\[(/?)(TOOL_CALL)\]",
    re.IGNORECASE,
)
_CODE_SPAN_RE = re.compile(r"```[\s\S]*?(?:```|\Z)|`[^`\n]+`")
_MARKUP_KIND_ALIASES = {"function_call": "tool_call"}


def _prose_spans(text: str):
    """(start, end) of text outside fenced / inline code."""
    pos = 0
    for m in _CODE_SPAN_RE.finditer(text):
        yield pos, m.start()
        pos = m.end()
    yield pos, len(text)


def _unpaired_tag_matches(text: str):
    """Tool-markup tag matches outside code with no partner: a closer with nothing open, or an opener while
    the same kind is still open (doubled / lost tags when calls are batched). An opener left open at the end
    is a cut-off tail (handled elsewhere), not one."""
    text = text if isinstance(text, str) else ""
    if "<" not in text and "[" not in text:
        return
    depth: dict = {}
    for start, end in _prose_spans(text):
        for m in _MARKUP_TAG_RE.finditer(text, start, end):
            closing = bool(m.group(1) or m.group(3) or m.group(5))
            kind = (m.group(2) or m.group(4) or m.group(6)).lower()
            kind = _MARKUP_KIND_ALIASES.get(kind, kind)
            if closing and depth.get(kind, 0) > 0:
                depth[kind] -= 1
            elif not closing and depth.get(kind, 0) == 0:
                depth[kind] = 1
            else:
                yield m


def unpaired_tool_tags(text: str) -> List[str]:
    """Unpaired tool-markup tags (see ``_unpaired_tag_matches``) -> ``["</function> x2", ...]``."""
    found: dict = {}
    for m in _unpaired_tag_matches(text):
        tag = " ".join(m.group(0).split())[:40]
        found[tag] = found.get(tag, 0) + 1
    return [f"{tag} x{n}" if n > 1 else tag for tag, n in found.items()]


def strip_stray_tool_tags(text: str) -> str:
    """Unpaired tool-markup tags removed from shown text (code untouched)."""
    text = text if isinstance(text, str) else ""
    spans = [(m.start(), m.end()) for m in _unpaired_tag_matches(text)]
    for start, end in reversed(spans):
        text = text[:start] + text[end:]
    return text


def tool_call_spans(
    text: str,
    skip_fenced: bool = False,
    additional_tool_names: Optional[Iterable[str]] = None,
    additional_tool_schemas: Optional[Iterable[dict]] = None,
) -> List[Tuple[str, Tuple[ToolBlock, ...]]]:
    """(span, blocks) for fenced calls and raw web_search JSON."""
    text = text if isinstance(text, str) else ""
    out: List[Tuple[str, Tuple[ToolBlock, ...]]] = []
    if not text:
        return out
    if not (skip_fenced or _contains_explicit_tool_markup(_normalize_dsml(text))):
        for m in _tool_block_re(additional_tool_names).finditer(text):
            if _fenced_tool_call(m) is None:
                continue
            blocks = parse_tool_blocks(
                m.group(0),
                skip_fenced=False,
                additional_tool_names=additional_tool_names,
                additional_tool_schemas=additional_tool_schemas,
            )
            if blocks:
                out.append((m.group(0), tuple(blocks)))
    if not skip_fenced:
        raw_web_json = _parse_raw_web_json_lookup(text)
        if raw_web_json:
            block, (start, end) = raw_web_json
            out.append((text[start:end], (block,)))
    return out


def executed_tool_spans(
    candidates: Iterable[Tuple[str, Iterable[ToolBlock]]],
    executed_blocks: Iterable[ToolBlock],
) -> List[str]:
    """Spans whose call ran; one block claims one span."""
    remaining = list(executed_blocks or ())
    spans: List[str] = []
    for span, blocks in candidates or ():
        hit = next((b for b in blocks if b in remaining), None)
        if hit is None:
            continue
        remaining.remove(hit)
        spans.append(span)
    return spans


def strip_tool_blocks(
    text: str,
    skip_fenced: bool = False,
    additional_tool_names: Optional[Iterable[str]] = None,
    executed_spans: Optional[Iterable[str]] = None,
) -> str:
    """Remove executable tool blocks from text for display.

    ``executed_spans`` given -> strip only those fences; ``None`` = classifier rule. `skip_fenced` must
    mirror parse_tool_blocks call.
    """
    if executed_spans is not None:
        text = text if isinstance(text, str) else ""
        for span in executed_spans:
            if span and span in text:
                text = text.replace(span, "", 1)
        skip_fenced = True
    text = _normalize_dsml(text)
    # text-call and unreadable shapes never shown.
    if _ASSISTANT_CALLED_RE.match(text):
        return ""
    bare = _bare_function_markup_start(text)
    if bare is not None:
        text = text[:bare]
    cleaned = (
        text
        if (skip_fenced or _contains_explicit_tool_markup(text))
        else _tool_block_re(additional_tool_names).sub(_strip_executed_fence, text)
    )
    cleaned = _strip_delimited(cleaned, _TOOL_CALL_OPEN_RE, _TOOL_CALL_CLOSE_RE)
    cleaned = _strip_stepfun_tool_markup(cleaned)
    cleaned = _strip_delimited(cleaned, _XML_TOOL_CALL_OPEN_RE, _XML_TOOL_CALL_CLOSE_RE)
    cleaned = _XML_OPEN_TOOL_CALL_RE.sub('', cleaned)
    cleaned = _strip_delimited(cleaned, _TOOL_CODE_OPEN_RE, _TOOL_CODE_CLOSE_RE)
    cleaned = _strip_delimited(cleaned, _GEMMA_TOOL_CALL_OPEN_RE, _GEMMA_TOOL_CALL_CLOSE_RE)
    cleaned = _strip_delimited(cleaned, _FUNCTION_MODEL_OPEN_RE, _FUNCTION_MODEL_CLOSE_RE)
    cleaned = _strip_raw_openai_tool_call_json(cleaned)
    declared_xml_calls = _parse_declared_direct_xml_calls(
        cleaned, _declared_tool_name_map(additional_tool_names)
    )
    if declared_xml_calls:
        cleaned = _strip_spans(
            cleaned,
            [(start, start, end, end) for _block, start, end in declared_xml_calls],
        )
    cleaned = _QWEN_OPEN_TOOLS_RE.sub('', cleaned)
    cleaned = _QWEN_ROLE_MARKER_RE.sub('', cleaned)
    cleaned = _QWEN_BARE_MARKER_RE.sub(' ', cleaned)
    if not skip_fenced:
        raw_web_json = _parse_raw_web_json_lookup(cleaned)
        if raw_web_json:
            _, (start, end) = raw_web_json
            cleaned = cleaned[:start] + cleaned[end:]
    cleaned = _strip_plain_ui_open_panel(cleaned)
    cleaned = _strip_bare_invoke_markup(cleaned)
    cleaned = _strip_delimited(cleaned, _QWEN_FUNCTION_OPEN_RE, _QWEN_FUNCTION_CLOSE_RE)
    cleaned = strip_stray_tool_tags(cleaned)
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
    return cleaned.strip()
