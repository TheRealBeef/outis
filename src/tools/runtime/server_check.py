""""Server check" notes, server facts about a turn.

Note = ``{kind, label, detail, items}``; item = ``{text}`` + optional
``args``, ``result``, ``why``, ``call_id``, ``mark``. Plain text; UI escapes.
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable, Mapping, Sequence
from core.jsonutil import loads_or

ARGS_CHARS = 120
RESULT_CHARS = 120
SENTENCE_CHARS = 200
WHY_CHARS = 200
ITEMS_PER_NOTE = 10
PREVIEW_CHARS = 2000
READBACK_CHARS = 60000

SERVER_CHECK_EVENT = "server_check"
SERVER_CHECK_METADATA = "server_check"

_SEP = " › "
_LABEL = "Server check · "

_NOTE_ORDER = ("change_not_seen", "unverified_change", "change_failed", "change_unknown", "change_confirmed")
_CHANGE_DETAIL = {
    "change_confirmed": "A later read from {services} in this turn shows these changes.",
    "change_not_seen": "A later read from {services} in this turn doesn't show these changes as made. "
                       "Open {services} to check, or ask me to check it.",
    "unverified_change": "No read from {services} in this turn showed these changes, so Outis can't "
                         "confirm they took effect. Open {services} to confirm, or ask me to check it.",
    "change_failed": "The tool said it failed, but part of the change may still have happened. "
                     "Open {services} to check, or ask me to check it.",
    "change_unknown": "Outis couldn't tell whether these took effect. Open {services} to confirm, "
                      "or ask me to check it.",
}
_CHANGE_LABEL = {
    "change_confirmed": "{n} confirmed by read-back",
    "change_not_seen": "{n} not seen in read-back",
    "unverified_change": "{n} not double-checked",
    "change_failed": "{n} reported a failure",
    "change_unknown": "{n} with unknown outcome",
}
_CHANGE_ITEM = {
    "change_confirmed": "{tool} said it succeeded; {read} shows it",
    "change_not_seen": "{tool} said it succeeded; {read} doesn't show it",
    "unverified_change": "{tool} said it succeeded",
    "change_failed": "{tool} reported a failure; it may have partly happened.",
    "change_unknown": "{tool} outcome unknown; it may or may not have happened.",
}
_RESULT_KEYS = ("id", "status", "title", "name", "message", "url", "count")
_GENERIC = frozenset({
    "mcp", "api", "call", "tool", "create", "get", "set", "update", "delete", "send", "list", "add",
    "remove", "edit", "manage", "run", "the", "and", "for", "with", "new", "local", "file", "write",
    "read", "post", "put", "patch", "make", "do", "use",
})
_ARG_TARGET_KEYS = ("integration", "service", "url", "endpoint", "server", "path", "file", "to", "topic")


def clip(text: Any, limit: int) -> str:
    """One line, at most ``limit`` chars (ellipsis marks cut)."""
    from core.text_clip import clip as _clip
    return _clip(text, limit, flat=True)


def _redact(value: Any) -> Any:
    from src.trust.approvals.decision_log import redact
    return redact(value)


def _redact_text(value: Any) -> str:
    from src.trust.approvals.decision_log import redact_text
    return redact_text(value)


def server_name(server_id: str) -> str:
    """MCP display name for server, else raw id."""
    try:
        from src.tools.utils import get_mcp_manager
        manager = get_mcp_manager()
        name = getattr(manager, "_server_display_name", None) if manager is not None else None
        return str(name(server_id) if callable(name) else server_id) or server_id
    except Exception:
        return server_id


def tool_label(tool: str) -> tuple[str, str]:
    """``(label, service)``: ``mcp__<server>__<tool>`` -> "<Server name> › <tool>"."""
    tool = str(tool or "tool")
    parts = tool.split("__", 2)
    if len(parts) == 3 and parts[0] == "mcp" and parts[1] and parts[2]:
        service = server_name(parts[1])
        return service + _SEP + parts[2], service
    return tool, tool


def _scalar(value: Any, limit: int = 40) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return str(value)
    text = clip(value, limit)
    return f"'{text}'" if (" " in text or not text) else text


def summarize_args(arguments: Any, limit: int = ARGS_CHARS) -> str:
    """Short redacted "key value, key 'two words'" arg summary."""
    raw = arguments if isinstance(arguments, (dict, list)) else str(arguments or "").strip()
    data = raw
    if isinstance(raw, str):
        if not raw or raw == "{}":
            return ""
        try:
            data = json.loads(raw)
        except ValueError:
            return clip(_redact_text(raw), limit)
    if not isinstance(data, dict):
        return clip(_redact_text(json.dumps(data, ensure_ascii=False, default=str)), limit)
    parts = []
    for key, value in _redact(data).items():
        if value in (None, "", [], {}):
            continue
        name = str(key).replace("_", " ")
        if isinstance(value, dict):
            shown = "{…}"
        elif isinstance(value, list):
            shown = (", ".join(_scalar(v, 20) for v in value[:3]) + (", …" if len(value) > 3 else "")
                     if all(not isinstance(v, (dict, list)) for v in value) else f"{len(value)} items")
        else:
            shown = _scalar(value)
        parts.append(f"{name} {shown}")
    return clip(", ".join(parts), limit)


def _short_id(value: Any) -> str:
    text = str(value)
    return text[:6] + "…" if len(text) > 12 else text


def summarize_result(text: Any, limit: int = RESULT_CHARS) -> str:
    """Short redacted reply snippet ("returned id 6f2a91…, status ok")."""
    value = str(text or "").strip()
    if not value:
        return ""
    try:
        data = json.loads(value)
    except ValueError:
        data = None
    for _ in range(2):
        if isinstance(data, dict) and len(data) == 1 and isinstance(next(iter(data.values())), (dict, list)):
            data = next(iter(data.values()))
    if isinstance(data, list):
        return clip(f"returned {len(data)} item" + ("" if len(data) == 1 else "s"), limit)
    if isinstance(data, dict):
        data = _redact(data)
        picked = [(k, data[k]) for k in _RESULT_KEYS
                  if k in data and not isinstance(data[k], (dict, list)) and data[k] not in (None, "")]
        if not picked:
            picked = [(k, v) for k, v in data.items() if not isinstance(v, (dict, list)) and v not in (None, "")][:3]
        if not picked:
            return clip("returned " + ", ".join(list(map(str, data))[:4]), limit)
        shown = [f"{k} {_short_id(v) if k == 'id' else _scalar(v, 40)}" for k, v in picked[:4]]
        return clip("returned " + ", ".join(shown), limit)
    return clip(_redact_text(value.splitlines()[0] if value.splitlines() else value), limit)


def result_preview(result: Mapping[str, Any], *, tool: str = "") -> dict[str, Any]:
    """Bounded raw result text kept for notes; MCP also keeps longer ``readback_text``."""
    output = next((result.get(key) for key in ("output", "stdout", "result", "response")
                   if isinstance(result.get(key), str) and result.get(key).strip()), "")
    preview = {
        "output": str(output)[:PREVIEW_CHARS],
        "error": str(result.get("error") or result.get("stderr") or "")[:PREVIEW_CHARS],
        "approval_required": bool(result.get("approval_required")),
    }
    if str(tool or "").startswith("mcp__"):
        preview["readback_text"] = str(output)[:READBACK_CHARS]
    return preview


def action_details(actions: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """Per action id: tool, args, call id, outcome, result preview."""
    details = {}
    for ordinal, action in enumerate(actions or (), 1):
        action_id = getattr(action, "action_id", "")
        if not action_id:
            continue
        outcome = getattr(action, "outcome", None) or {}
        preview = getattr(action, "_server_check_preview", None) or {}
        details[action_id] = {
            "tool": getattr(action, "tool", "") or getattr(action, "proposed_tool", ""),
            "arguments": getattr(action, "arguments", "") or getattr(action, "proposed_arguments", ""),
            "call_id": getattr(action, "call_id", "") or "",
            "finished": bool(outcome),
            "success": bool(outcome.get("success")),
            "blocked": bool(outcome.get("blocked")),
            "ordinal": ordinal,
            **preview,
        }
    return details


def _item(text: str, detail: Mapping[str, Any] | None = None, *, why: str = "") -> dict[str, str]:
    item = {"text": clip(text, SENTENCE_CHARS + 20)}
    detail = detail or {}
    args = summarize_args(detail.get("arguments"))
    if args:
        item["args"] = args
    result = summarize_result(detail.get("output") or detail.get("error"))
    if result:
        item["result"] = result
    if why:
        item["why"] = clip(why, WHY_CHARS)
    if detail.get("call_id"):
        item["call_id"] = clip(detail["call_id"], 120)
    return item


def _services(names: list[str]) -> str:
    names = list(dict.fromkeys(n for n in names if n))
    if not names:
        return "the service"
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def effect_notes(ledger) -> list[dict[str, Any]]:
    """One note per unverified-effect kind; read-back may confirm or contradict."""
    from src.tools.runtime.effects import ExecutionOutcome
    details = getattr(ledger, "action_details", None) or {}
    groups: dict[str, list[tuple[dict, str]]] = {kind: [] for kind in _NOTE_ORDER}
    seen = set()
    for entry in ledger.unverified_external_effects():
        execution = entry["assessment"].execution
        kind = ("unverified_change" if execution is ExecutionOutcome.REPORTED_SUCCESS
                else "change_failed" if execution is ExecutionOutcome.FAILED else "change_unknown")
        label, service = tool_label(str(entry.get("tool") or "external operation"))
        detail = details.get(entry["assessment"].action_id) or {}
        readback = None
        if kind == "unverified_change":
            readback = readback_status(detail or {"tool": entry.get("tool"), "ordinal": entry.get("ordinal")},
                                       details)
            if readback is not None:
                kind = "change_confirmed" if readback[0] == "confirmed" else "change_not_seen"
        if readback is not None:
            item = _item(_CHANGE_ITEM[kind].format(tool=label, read=tool_label(readback[1])[0]), detail)
        else:
            item = _item(_CHANGE_ITEM[kind].format(tool=label), detail)
        key = (kind, tuple(sorted(item.items())))
        if key in seen:
            continue
        seen.add(key)
        groups[kind].append((item, service))
    notes = []
    for kind in _NOTE_ORDER:
        rows = groups[kind]
        if not rows:
            continue
        notes.append({
            "kind": kind,
            "label": _LABEL + _CHANGE_LABEL[kind].format(n=_plural(len(rows), "change")),
            "detail": _CHANGE_DETAIL[kind].format(services=_services([service for _, service in rows])),
            "items": [item for item, _ in rows[:ITEMS_PER_NOTE]],
        })
    return notes


_ID_KEYS = ("id", "uid", "uuid", "task_id", "taskId", "event_id", "eventId", "item_id", "itemId",
            "message_id", "messageId", "note_id", "noteId", "page_id", "pageId", "key", "slug")
_TITLE_KEYS = ("title", "name", "subject", "summary")
_REMOVE_TOKENS = frozenset({"delete", "remove", "archive", "cancel", "trash", "purge", "destroy"})
READBACK_MIN_TOKEN = 4
READBACK_MIN_ID = 6
_MISS_REPLY = re.compile(r"\b(?:not found|no such|does ?n[o']t exist|could not find|couldn't find|unknown (?:task|id|item)|"
                         r"404|invalid id)\b", re.I)
_MISS_TEXT_MAX_CHARS = 200
READBACK_TITLE_CHARS = 80
# id wrappers; nested owners never
_RECORD_WRAPPERS = ("data", "result", "task", "item", "record", "event", "page", "note", "message", "items",
                    "tasks", "results")
_EMPTY_REPLIES = frozenset({"", "[]", "{}", "null", "none"})


def _server_of(tool: str) -> str:
    parts = str(tool or "").split("__", 2)
    return parts[1] if len(parts) == 3 and parts[0] == "mcp" else ""


def _is_read_tool(tool: str) -> bool:
    try:
        from src.tools.utils import get_mcp_manager
        manager = get_mcp_manager()
        if manager is not None and _server_of(tool) in (getattr(manager, "_tools", None) or {}):
            return bool(manager.tool_is_readonly(tool))
    except Exception:
        pass
    from src.mcp_host.manager import _effect_name_reads_only
    return _effect_name_reads_only({"name": str(tool).split("__", 2)[-1]})


def _own_ids(record: Mapping[str, Any]) -> list[str]:
    return [str(v) for v in (record.get(key) for key in _ID_KEYS)
            if isinstance(v, (str, int)) and not isinstance(v, bool)]


def _walk_ids(data: Any, depth: int = 0):
    """Ids of record(s) in ``data``: own id keys, else wrapper records'."""
    if depth > 2:
        return
    if isinstance(data, dict):
        own = _own_ids(data)
        if own:
            yield from own
            return
        for key in _RECORD_WRAPPERS:
            if isinstance(data.get(key), (dict, list)):
                yield from _walk_ids(data[key], depth + 1)
    elif isinstance(data, list):
        for value in data[:5]:
            yield from _walk_ids(value, depth + 1)


def readback_tokens(detail: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """``(ids, titles)`` identifying change target: ids from reply/args, titles from args."""
    ids, titles = [], []
    for source in (loads_or(detail.get("readback_text") or detail.get("output"), None), loads_or(detail.get("arguments"), None)):
        ids.extend(v for v in _walk_ids(source) if len(v) >= READBACK_MIN_ID)
    args = loads_or(detail.get("arguments"), None)
    if isinstance(args, dict):
        for key in _TITLE_KEYS:
            value = args.get(key)
            if isinstance(value, str) and len(value.strip()) >= READBACK_MIN_TOKEN:
                titles.append(value.strip())
    return list(dict.fromkeys(ids)), list(dict.fromkeys(titles))


def _match_texts(text: str) -> list[str]:
    """Casefolded ``text`` plus JSON re-serialised without escapes."""
    text = str(text or "")
    out = [text.casefold()]
    data = loads_or(text, None)
    if data is not None:
        out.append(json.dumps(data, ensure_ascii=False).casefold())
    return out


def token_in(token: str, text: str) -> bool:
    """Word-boundary, case-insensitive match; long tokens match by prefix."""
    token = str(token or "").strip().casefold()
    if not token:
        return False
    if len(token) > READBACK_TITLE_CHARS:
        pattern = r"(?<![\w-])" + re.escape(token[:READBACK_TITLE_CHARS])
    else:
        pattern = r"(?<![\w-])" + re.escape(token) + r"(?![\w-])"
    return any(re.search(pattern, t) is not None for t in _match_texts(text))


def _changed_values(detail: Mapping[str, Any]) -> list[str]:
    """String values update call set (not ids); read must show them to confirm."""
    args = loads_or(detail.get("arguments"), None)
    if not isinstance(args, dict):
        return []
    out = []
    for key, value in args.items():
        if key in _ID_KEYS or key.lower().endswith(("id", "ids")):
            continue
        if isinstance(value, str) and len(value.strip()) >= READBACK_MIN_TOKEN:
            out.append(value.strip())
    return out


def _is_miss_reply(text: str) -> bool:
    """Reply reports miss/error (JSON error/404 or short text). Listings never."""
    data = loads_or(text, None)
    if data is not None:
        return isinstance(data, dict) and bool(
            data.get("error") or data.get("errors")
            or data.get("status") in (404, "404") or data.get("code") in (404, "404"))
    text = str(text or "").strip()
    return len(text) <= _MISS_TEXT_MAX_CHARS and bool(_MISS_REPLY.search(text))


def _is_empty_reply(text: str) -> bool:
    data = loads_or(text, None)
    if isinstance(data, (list, dict)) and not data:
        return True
    return str(text or "").strip().casefold() in _EMPTY_REPLIES


def _records(data: Any, depth: int = 0):
    """Every dict in JSON reply (depth-limited)."""
    if depth > 4:
        return
    if isinstance(data, dict):
        yield data
        for value in data.values():
            yield from _records(value, depth + 1)
    elif isinstance(data, list):
        for value in data[:200]:
            yield from _records(value, depth + 1)


_LIST_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s")


def _text_records(text: str) -> list[str]:
    """Text reply records: blank-line blocks; list-item block = one per item."""
    out = []
    for block in re.split(r"\n\s*\n", text):
        lines = [line for line in block.splitlines() if line.strip()]
        if len(lines) > 1 and sum(bool(_LIST_LINE.match(line)) for line in lines) >= 2:
            out.extend(lines)
        elif lines:
            out.append(block)
    return out


def record_texts(text: str, ids: Sequence[str], titles: Sequence[str]) -> list[str]:
    """Reply parts that are changed record: JSON with matching id (else title), or text records."""
    data = loads_or(text, None)
    if data is not None:
        out = []
        for record in _records(data):
            own = _own_ids(record)
            hit = (any(token_in(t, " ".join(own)) for t in ids) if ids
                   else any(isinstance(record.get(k), str) and token_in(t, record[k])
                            for t in titles for k in _TITLE_KEYS))
            if hit:
                out.append(json.dumps(record, ensure_ascii=False))
        return out
    tokens = ids or titles
    return [r for r in _text_records(str(text or "")) if any(token_in(t, r) for t in tokens)]


_CREATE_TOKENS = frozenset({"create", "add", "new", "insert", "make"})


def change_action(tool: str) -> str:
    """"create" | "delete" | "change" from tool-name verbs."""
    words = set(re.split(r"[^a-z0-9]+", str(tool or "").split("__", 2)[-1].lower()))
    if words & _REMOVE_TOKENS:
        return "delete"
    return "create" if words & _CREATE_TOKENS else "change"


def confirmed_changes(ledger) -> list[dict[str, Any]]:
    """Read-back-confirmed changes: ``{action_id, action, service, tool, ordinal, ids, titles}``."""
    cached = getattr(ledger, "_readback_confirmed", None)
    if cached is not None:
        return cached
    from src.tools.runtime.effects import ExecutionOutcome
    details = getattr(ledger, "action_details", None) or {}
    confirmed = []
    for entry in ledger.unverified_external_effects():
        if entry["assessment"].execution is not ExecutionOutcome.REPORTED_SUCCESS:
            continue
        action_id = entry["assessment"].action_id
        detail = details.get(action_id) or {"tool": entry.get("tool"), "ordinal": entry.get("ordinal")}
        status = readback_status(detail, details)
        if status is None or status[0] != "confirmed":
            continue
        ids, titles = readback_tokens(detail)
        tool = str(detail.get("tool") or entry.get("tool") or "")
        confirmed.append({"action_id": action_id, "action": change_action(tool), "tool": tool,
                          "ordinal": detail.get("ordinal"),
                          "service": tool_label(tool)[1], "ids": ids, "titles": titles})
    try:
        ledger._readback_confirmed = confirmed
    except AttributeError:
        pass
    return confirmed


def unconfirmed_external_effects(ledger) -> list[dict[str, Any]]:
    """unverified_external_effects minus read-back confirmed."""
    done = {c["action_id"] for c in confirmed_changes(ledger)}
    return [e for e in ledger.unverified_external_effects() if e["assessment"].action_id not in done]


def readback_status(detail: Mapping[str, Any], details: Mapping[str, Mapping[str, Any]]):
    """``("confirmed" | "not_seen", read_tool)`` from later same-server reads, or None.

    Presentation only; assessment unchanged.
    """
    tool = str(detail.get("tool") or "")
    server, ordinal = _server_of(tool), detail.get("ordinal")
    if not server or type(ordinal) is not int:
        return None
    ids, titles = readback_tokens(detail)
    if not ids and not titles:
        return None
    same_server = sorted((d for d in details.values()
                          if type(d.get("ordinal")) is int and d.get("success") and d.get("tool") != tool
                          and _server_of(d.get("tool")) == server and _is_read_tool(d.get("tool"))),
                         key=lambda d: d["ordinal"])
    reads = [d for d in same_server if d["ordinal"] > ordinal]
    if not reads:
        return None

    def text_of(read):
        return str(read.get("readback_text") or read.get("output") or "")

    def shows(text):
        return any(token_in(t, text) for t in ids) or (not ids and any(token_in(t, text) for t in titles))

    action = change_action(tool)
    if action == "delete":
        listed_before = {(d.get("tool"), str(d.get("arguments") or "")) for d in same_server
                         if d["ordinal"] < ordinal and shows(text_of(d)) and not _is_miss_reply(text_of(d))}
        relevant = []
        for read in reads:
            text = text_of(read)
            targeted = any(token_in(t, str(read.get("arguments") or "")) for t in ids)
            if targeted:
                relevant.append(read)
                if _is_miss_reply(text) or _is_empty_reply(text) or (loads_or(text, None) is not None and not shows(text)):
                    return "confirmed", str(read.get("tool"))
                continue
            if (read.get("tool"), str(read.get("arguments") or "")) not in listed_before or _is_miss_reply(text):
                continue
            relevant.append(read)
            if not shows(text):
                return "confirmed", str(read.get("tool"))
        return ("not_seen", str(relevant[-1].get("tool"))) if relevant else None

    values = _changed_values(detail) if action == "change" else []
    if action == "change":
        before = [r for d in same_server if d["ordinal"] < ordinal and not _is_miss_reply(text_of(d))
                  for r in record_texts(text_of(d), ids, titles)]
        values = [v for v in values if not any(token_in(v, r) for r in before)]
        if not values:
            return None
    usable = [r for r in reads if not _is_miss_reply(text_of(r))]
    if not usable:
        return None
    for read in usable:
        text = text_of(read)
        if action != "change":
            if shows(text):
                return "confirmed", str(read.get("tool"))
        elif any(token_in(v, record) for record in record_texts(text, ids, titles) for v in values):
            return "confirmed", str(read.get("tool"))
    return "not_seen", str(usable[-1].get("tool"))


_WORD = re.compile(r"[a-z0-9][a-z0-9.-]{2,}")


def _tokens(text: str) -> set[str]:
    return {w.strip(".-") for w in _WORD.findall(str(text or "").casefold())} - _GENERIC - {""}


def _action_keys(detail: Mapping[str, Any]) -> set[str]:
    tool = str(detail.get("tool") or "")
    keys = _tokens(tool.replace("__", " ").replace("_", " "))
    label, service = tool_label(tool)
    if service != tool:
        keys |= _tokens(service)
    try:
        args = json.loads(detail.get("arguments") or "")
    except (TypeError, ValueError):
        args = None
    if isinstance(args, dict):
        for key in _ARG_TARGET_KEYS:
            value = args.get(key)
            if isinstance(value, str) and value:
                keys |= _tokens(value.replace("/", " ").replace(":", " "))
                keys.add(value.rsplit("/", 1)[-1].casefold())
    return keys - {"http", "https", "www", "com"}


def _failure_words(detail: Mapping[str, Any]) -> str:
    """'was blocked: <reason>' / 'was held for approval' / 'failed: <error>'."""
    error = summarize_result(detail.get("error") or detail.get("output"), 100)
    if detail.get("approval_required"):
        return "was held for approval"
    if detail.get("blocked"):
        return "was blocked" + (f": {error}" if error else "")
    return "failed" + (f": {error}" if error else "")


def unsuccessful_actions(ledger) -> list[dict[str, Any]]:
    details = getattr(ledger, "action_details", None) or {}
    return [d for d in details.values() if d.get("finished") and not d.get("success")]


def _missing_evidence(kind: str, scope: str, statement: str, ledger, *, incomplete: str = "") -> tuple[str, dict]:
    """Plain-words missing evidence for unbacked claim, plus call it points at."""
    words = _tokens(statement)
    paths = [m.group().rstrip(".") for m in re.finditer(r"[\w./-]+\.[A-Za-z0-9]{1,8}\b", scope)]
    for detail in unsuccessful_actions(ledger):
        keys = _action_keys(detail)
        arguments = str(detail.get("arguments") or "")
        if (keys & words) or any(path and path in arguments for path in paths):
            label, _ = tool_label(detail.get("tool"))
            return f"{label} {_failure_words(detail)}", detail
    details = getattr(ledger, "action_details", None) or {}
    for entry in ledger.unverified_external_effects():
        detail = details.get(entry["assessment"].action_id) or {"tool": entry.get("tool")}
        if _action_keys(detail) & words:
            label, _ = tool_label(str(entry.get("tool") or ""))
            return f"{label} said it succeeded, but Outis can't confirm the change", detail
    if kind == "metric":
        return "no test run in this turn reported these numbers", {}
    if kind == "test":
        return "no passing test run in this turn", {}
    if kind == "mutation":
        if paths:
            return "no file write to " + ", ".join(dict.fromkeys(paths)) + " in this turn", {}
        return "no matching successful change in this turn", {}
    if kind == "execution":
        return "no executed command in this turn backs it", {}
    if kind == "terminal":
        return (incomplete.rstrip(".") if incomplete else "nothing in this turn finished successfully"), {}
    return "no tool result in this turn backs it", {}


MARK_CHARS = 600
_MD_LINK = re.compile(r"!?\[([^\]\n]*)\]\([^)\n]*\)")
_MD_LEAD = re.compile(r"^\s*(?:#{1,6}\s+|>\s*|[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+)+")
_MD_EMPHASIS = re.compile(r"(\*\*|__|~~|`+|(?<![\w*])\*(?=\S)|(?<=\S)\*(?![\w*]))")


def mark_text(statement: str) -> str:
    """Statement as bubble shows it (markdown stripped, spaces collapsed); '' if too long."""
    text = _MD_LINK.sub(r"\1", str(statement or ""))
    text = "\n".join(_MD_LEAD.sub("", line) for line in text.splitlines())
    text = " ".join(_MD_EMPHASIS.sub("", text).split())
    return text if len(text) <= MARK_CHARS else ""


def claims_note(flagged: list[dict[str, str]], ledger, *, incomplete: str = "") -> dict[str, Any] | None:
    """Note quoting unbacked statements."""
    items = []
    for row in flagged[:ITEMS_PER_NOTE]:
        why, detail = _missing_evidence(row.get("kind", ""), row.get("scope", ""), row.get("statement", ""),
                                        ledger, incomplete=incomplete)
        item = {"text": "“" + clip(row.get("statement", ""), SENTENCE_CHARS) + "”", "why": clip(why, WHY_CHARS)}
        mark = mark_text(row.get("statement", ""))
        if mark:
            item["mark"] = mark
        if detail.get("call_id"):
            item["call_id"] = clip(detail["call_id"], 120)
        items.append(item)
    if not items:
        return None
    many = len(flagged) != 1
    return {
        "kind": "unverified_claims",
        "label": _LABEL + _plural(len(flagged), "unverified claim"),
        "detail": ("Not sure these happened: no tool result in this turn shows them." if many else
                   "Not sure this happened: no tool result in this turn shows it."),
        "items": items,
    }


def incomplete_note(reason: str, missing: Iterable[str], ledger) -> dict[str, Any]:
    items = [{"text": "Missing: " + clip(path, SENTENCE_CHARS)} for path in list(missing)[:ITEMS_PER_NOTE]]
    for detail in unsuccessful_actions(ledger)[:ITEMS_PER_NOTE]:
        label, _ = tool_label(detail.get("tool"))
        item = {"text": clip(f"{label} {_failure_words(detail)}", SENTENCE_CHARS)}
        args = summarize_args(detail.get("arguments"))
        if args:
            item["args"] = args
        if detail.get("call_id"):
            item["call_id"] = clip(detail["call_id"], 120)
        items.append(item)
    reason = clip(reason, WHY_CHARS).rstrip(".")
    return {
        "kind": "incomplete",
        "label": _LABEL + "Not finished",
        "detail": (reason[:1].upper() + reason[1:] + ".") if reason else "The task is not finished.",
        "items": items,
    }


def model_error_note(message: str) -> dict[str, Any]:
    """Failed plain chat turn: server reason plus Retry."""
    detail = clip(str(message or "Model request failed"), WHY_CHARS).rstrip(".") + "."
    return {"kind": "incomplete", "label": _LABEL + "Model error", "detail": detail,
            "items": [], "actions": ["retry"]}


def verification_note(facts: list[str], verified: bool) -> dict[str, Any]:
    return {
        "kind": "verification",
        "label": _LABEL + ("Verified" if verified else "Not verified"),
        "detail": clip(" ".join(facts), 400),
        "items": [],
    }


def cutoff_note() -> dict[str, Any]:
    """Last round hit output limit (``length``); answer may end mid-sentence."""
    return {
        "kind": "cut_off",
        "label": _LABEL + "Answer cut off",
        "detail": ("The model hit its output limit while writing this answer, so the end may be "
                   "missing. Continue picks up where it stopped; raising the model's max output "
                   "tokens avoids it next time."),
        "items": [],
        "actions": ["continue"],
    }


def stalled_note(rounds: int) -> dict[str, Any]:
    """Turn ended after ``rounds`` reasoning-only rounds in a row."""
    return {
        "kind": "incomplete",
        "label": _LABEL + "Stopped without acting",
        "detail": (f"Stopped after {rounds} rounds without acting: the model reasoned but made no "
                   "tool call and wrote no answer. Continue resumes the task."),
        "items": [],
        "actions": ["continue"],
    }
