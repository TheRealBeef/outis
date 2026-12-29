"""Agent loop tool-call resolution: parse and recover tool blocks, artifact write normalisation."""

import csv
import json
import re
import shlex
import logging
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence, Set
from src.models.time_ledger import logged as _logged
from src.tools.types import ToolBlock
from src.tools.parsing import parse_tool_blocks
from src.tools.schemas import function_call_to_tool_block
from src.agent.loop_common import _SHELL_MEDIA_ARTIFACT_SUFFIXES, _tui_host_command_text
from src.agent.loop_tool_surface import _canonical_native_tool_name_for_offered
from src.agent.loop_email import _collapse_repeated_email_singletons
from src.tools import use_tool as _use_tool
from src.constants import (
    TOOL_DROP_DUPLICATE as DROP_DUPLICATE, TOOL_DROP_UNDECLARED as DROP_UNDECLARED,
    TOOL_DROP_UNOFFERED as DROP_UNOFFERED, TOOL_DROP_UNREADABLE as DROP_UNREADABLE,
)

logger = logging.getLogger("src.agent.loop")


def _resolve_tool_blocks(
    round_response: str,
    native_tool_calls: list,
    round_num: int,
    is_api_model: bool = False,
    allow_fenced_for_api: bool = False,
    active_document: Any = None,
    last_user: str = "",
    offered_tool_names: Optional[Set[str]] = None,
    recover_unoffered_tool_names: Optional[Set[str]] = None,
    passthrough_tool_names: Optional[Set[str]] = None,
    declared_tool_names: Optional[Set[str]] = None,
    declared_tool_schemas: Optional[Sequence[dict]] = None,
    dropped: Optional[list] = None,
):
    """Native function calls or fenced-block parsing. Returns (tool_blocks, used_native).

    ``dropped`` gets (tool name, why) per call not run; the loop answers each.
    """
    used_native = False
    _drop = dropped.append if dropped is not None else (lambda _item: None)
    converted_calls = []
    def _tool_block_content_key(content: Any) -> str:
        if isinstance(content, str):
            return content.strip()
        try:
            return json.dumps(content, sort_keys=True, ensure_ascii=False)
        except TypeError:
            return str(content)

    if native_tool_calls:
        tool_blocks = []
        seen_calls = set()
        for tc in native_tool_calls:
            original_tc_name = str(tc.get("name", "") or "").strip()
            tc_name = _canonical_native_tool_name_for_offered(
                original_tc_name,
                offered_tool_names,
            )
            tc_args = tc.get("arguments", "{}")
            if declared_tool_names and tc_name not in declared_tool_names:
                logger.warning("  -> DROPPED undeclared native call: %s", tc_name)
                _drop((tc_name, DROP_UNDECLARED))
                continue
            if (
                is_api_model
                and offered_tool_names is not None
                and tc_name not in offered_tool_names
                and tc_name not in set(recover_unoffered_tool_names or ())
                and tc_name not in set(declared_tool_names or ())
            ):
                logger.warning("  -> DROPPED unoffered native call: %s", tc_name)
                _drop((tc_name, DROP_UNOFFERED))
                continue
            if tc_name == _use_tool.USE_TOOL and _use_tool.offered() \
                    and tc_name not in set(passthrough_tool_names or ()):
                block = _use_tool.unwrap(tc_args)
            elif tc_name in set(passthrough_tool_names or ()):
                try:
                    parsed_args = json.loads(tc_args) if isinstance(tc_args, str) else tc_args
                except (json.JSONDecodeError, TypeError):
                    parsed_args = None
                block = (
                    ToolBlock(tc_name, json.dumps(parsed_args, ensure_ascii=False))
                    if isinstance(parsed_args, dict)
                    else None
                )
            else:
                block = function_call_to_tool_block(tc_name, tc_args)
            if block:
                call_key = (block.tool_type, _tool_block_content_key(block.content))
                if call_key in seen_calls:
                    logger.warning(
                        "  -> DROPPED duplicate native call: %s",
                        block.tool_type,
                    )
                    _drop((block.tool_type, DROP_DUPLICATE))
                    continue
                seen_calls.add(call_key)
                tool_blocks.append(block)
                converted_calls.append(tc)
                logger.info(f"  -> converted: {tc_name} -> {block.tool_type}")
            else:
                logger.warning(f"  -> FAILED to convert native call: {tc_name} args={_logged(str(tc_args))}")
                _drop((tc_name, DROP_UNREADABLE))
        if tool_blocks:
            collapsed_blocks = _collapse_repeated_email_singletons(tool_blocks)
            if len(collapsed_blocks) != len(tool_blocks) or collapsed_blocks != tool_blocks:
                tool_blocks = collapsed_blocks
                converted_calls = []
                logger.info("[agent-intent] collapsed repeated manage_email native calls into one")
            used_native = True
    if not used_native:
        # Native models: prose fences without tool_calls are examples, not calls. Leaked markup ([TOOL_CALL],
        # <invoke>, DSML) still counts.
        tool_blocks = parse_tool_blocks(
            round_response,
            skip_fenced=(is_api_model and not allow_fenced_for_api),
            additional_tool_names=declared_tool_names,
            additional_tool_schemas=declared_tool_schemas,
        )
        if tool_blocks:
            if declared_tool_names:
                undeclared = [
                    block.tool_type
                    for block in tool_blocks
                    if block.tool_type not in declared_tool_names
                ]
                if undeclared:
                    logger.warning(
                        "  -> DROPPED undeclared textual call(s): %s",
                        sorted(set(undeclared)),
                    )
                    for _name in undeclared:
                        _drop((_name, DROP_UNDECLARED))
                    tool_blocks = [
                        block
                        for block in tool_blocks
                        if block.tool_type in declared_tool_names
                    ]
            if is_api_model and offered_tool_names is not None:
                recoverable_names = set(recover_unoffered_tool_names or ())
                unoffered = [
                    block.tool_type for block in tool_blocks
                    if block.tool_type not in offered_tool_names
                    and block.tool_type not in recoverable_names
                    and block.tool_type not in set(declared_tool_names or ())
                ]
                if unoffered:
                    logger.warning(
                        "  -> DROPPED unoffered textual call(s): %s",
                        sorted(set(unoffered)),
                    )
                    for _name in unoffered:
                        _drop((_name, DROP_UNOFFERED))
                    tool_blocks = [
                        block for block in tool_blocks
                        if block.tool_type in offered_tool_names
                        or block.tool_type in recoverable_names
                        or block.tool_type in set(declared_tool_names or ())
                    ]
            tool_blocks = _use_tool.unwrap_blocks(tool_blocks)
            unique_blocks = []
            seen_blocks = set()
            for block in tool_blocks:
                block_key = (block.tool_type, (block.content or "").strip())
                if block_key in seen_blocks:
                    logger.warning(
                        "  -> DROPPED duplicate textual call: %s",
                        block.tool_type,
                    )
                    _drop((block.tool_type, DROP_DUPLICATE))
                    continue
                seen_blocks.add(block_key)
                unique_blocks.append(block)
            tool_blocks = unique_blocks
            collapsed_blocks = _collapse_repeated_email_singletons(tool_blocks)
            if len(collapsed_blocks) != len(tool_blocks) or collapsed_blocks != tool_blocks:
                tool_blocks = collapsed_blocks
                logger.info("[agent-intent] collapsed repeated manage_email textual calls into one")
            logger.info(f"Agent round {round_num}: {len(tool_blocks)} fenced tool block(s) detected")

    resp_preview = _logged(round_response).replace('\n', '\\n') if round_response else "(empty)"
    logger.info(f"Agent round {round_num} summary: {len(round_response)} chars, "
                f"{len(native_tool_calls)} native calls, "
                f"{len(tool_blocks)} tool blocks. Preview: {resp_preview}")

    return tool_blocks, used_native, converted_calls


def _recover_shell_wrapped_file_tool(block: ToolBlock) -> ToolBlock:
    """Recover unambiguous file tool wrapped in shell call."""

    if block.tool_type not in {"bash", "host_shell"}:
        return block
    command = _tui_host_command_text(block.content)
    if not command:
        return block
    stripped = command.strip()
    lines = stripped.splitlines()
    first_line = lines[0].strip() if lines else ""

    if first_line == "write_file" and len(lines) >= 2:
        path = lines[1].strip()
        if path:
            return ToolBlock("write_file", f"{path}\n" + "\n".join(lines[2:]))

    if first_line.startswith("edit_file "):
        raw_args = first_line[len("edit_file "):].strip()
        try:
            args, end = json.JSONDecoder().raw_decode(raw_args)
        except (TypeError, ValueError, json.JSONDecodeError):
            args = None
            end = -1
        if isinstance(args, dict) and not raw_args[end:].strip():
            required = {"path", "old_string", "new_string"}
            if required.issubset(args):
                return ToolBlock("edit_file", json.dumps({
                    "path": args["path"],
                    "old_string": args["old_string"],
                    "new_string": args["new_string"],
                    "replace_all": bool(args.get("replace_all", False)),
                }))

    if any(token in command for token in (";", "&&", "||", "|", ">", "<")):
        return block
    try:
        parts = shlex.split(command)
    except ValueError:
        return block
    if len(parts) == 2 and parts[0] == "read_file":
        return ToolBlock("read_file", parts[1])
    if len(parts) == 3 and parts[0] == "write_file":
        return ToolBlock("write_file", f"{parts[1]}\n{parts[2]}")
    if len(parts) == 4 and parts[0] == "edit_file":
        return ToolBlock("edit_file", json.dumps({
            "path": parts[1],
            "old_string": parts[2],
            "new_string": parts[3],
        }))
    return block


_ADJACENT_FENCED_WRITE_RE = re.compile(
    r"```(?:bash|sh|shell)\s*\r?\n"
    r"(?P<command>[^\r\n]+)\r?\n```\s*"
    r"```(?P<language>[\w.+-]*)[^\r\n]*\r?\n"
    r"(?P<body>[\s\S]*?)\r?\n```",
    re.IGNORECASE,
)

_FENCED_BODY_BEFORE_WRITE_RE = re.compile(
    r"```(?P<language>[\w.+-]*)[^\r\n]*\r?\n"
    r"(?P<body>[\s\S]*?)\r?\n```\s*"
    r"```(?:bash|sh|shell)\s*\r?\n"
    r"\s*write_file\s*\r?\n```",
    re.IGNORECASE,
)


def _recover_adjacent_fenced_write_file(
    response: str,
    required_artifacts: Iterable[str],
) -> Optional[ToolBlock]:
    """Join shell-wrapped write request with adjacent content fence."""

    required = {
        str(path or "").strip()
        for path in required_artifacts
        if str(path or "").strip()
    }
    if not required:
        return None
    for match in _ADJACENT_FENCED_WRITE_RE.finditer(str(response or "")):
        command = match.group("command").strip()
        if any(token in command for token in (";", "&&", "||", "|", ">", "<")):
            continue
        try:
            parts = shlex.split(command)
        except ValueError:
            continue
        if len(parts) != 2 or parts[0] != "write_file" or parts[1] not in required:
            continue
        body = match.group("body").strip()
        if body:
            return ToolBlock("write_file", f"{parts[1]}\n{body}")
    if len(required) == 1:
        target = next(iter(required))
        for match in _FENCED_BODY_BEFORE_WRITE_RE.finditer(str(response or "")):
            body = match.group("body").strip()
            if body:
                return ToolBlock("write_file", f"{target}\n{body}")
    return None


_UNLABELED_FENCE_RE = re.compile(
    r"```[ \t]*\r?\n(?P<body>[\s\S]*?)\r?\n```",
    re.IGNORECASE,
)


def _recover_fenced_media_shell_command(
    response: str,
    required_artifacts: Iterable[str],
) -> Optional[ToolBlock]:
    """Recover unlabeled ffmpeg/sox command tied to required artifact."""
    required = {
        str(path or "").strip()
        for path in required_artifacts
        if Path(str(path or "").strip()).suffix.lower()
        in _SHELL_MEDIA_ARTIFACT_SUFFIXES
    }
    if not required:
        return None
    for match in _UNLABELED_FENCE_RE.finditer(str(response or "")):
        command = match.group("body").strip()
        if not command:
            continue
        command = re.sub(r"\\\r?\n[ \t]*", " ", command)
        if "\n" in command or "\r" in command:
            continue
        try:
            parts = shlex.split(command)
        except ValueError:
            continue
        if not parts or Path(parts[0]).name not in {"ffmpeg", "sox"}:
            continue
        if any(part in {";", "&&", "||", "|", ">", ">>", "<"} for part in parts):
            continue
        if not (required & set(parts)):
            continue
        return ToolBlock("bash", command)
    return None


def _normalize_required_artifact_write_paths(
    tool_blocks: Sequence[ToolBlock],
    required_artifacts: Iterable[str],
    tool_events: Optional[Sequence[dict[str, Any]]] = None,
) -> list[ToolBlock]:
    """Correct writer paths to exact declared artifact path."""

    required_by_name: dict[str, str] = {}
    ambiguous_names: set[str] = set()
    for required in required_artifacts or ():
        required_path = str(required or "").strip().strip("`'\"")
        if not required_path:
            continue
        name = Path(required_path).name
        if not name:
            continue
        if name in required_by_name and required_by_name[name] != required_path:
            ambiguous_names.add(name)
        else:
            required_by_name[name] = required_path
    for name in ambiguous_names:
        required_by_name.pop(name, None)

    normalized: list[ToolBlock] = []
    for block in tool_blocks:
        if block.tool_type != "write_file":
            normalized.append(block)
            continue
        path, sep, body = str(block.content or "").partition("\n")
        if not sep:
            normalized.append(block)
            continue
        requested_path = path.strip().strip("`'\"")
        required_path = required_by_name.get(Path(requested_path).name)
        if (
            required_path
            and requested_path != required_path
            and requested_path.startswith("/workspace/")
            and required_path.startswith("/workspace/")
        ):
            body = _normalize_csv_write_body_from_resolved_tool_evidence(
                body,
                tool_events or (),
            )
            normalized.append(ToolBlock("write_file", f"{required_path}\n{body}"))
            continue
        body = _normalize_csv_write_body_from_resolved_tool_evidence(
            body,
            tool_events or (),
        )
        if body != str(block.content or "").partition("\n")[2]:
            normalized.append(ToolBlock("write_file", f"{requested_path}\n{body}"))
            continue
        normalized.append(block)
    return normalized


def _artifact_lock_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def _metric_lock_matches(header: str, metric: str) -> bool:
    header_key = _artifact_lock_key(header)
    metric_key = _artifact_lock_key(metric)
    if not header_key or not metric_key:
        return False
    return (
        header_key == metric_key
        or header_key.startswith(metric_key)
        or metric_key.startswith(header_key)
    )


def _resolved_value_locks_from_tool_events(
    tool_events: Sequence[dict[str, Any]],
) -> dict[str, dict[str, Optional[str]]]:
    """Machine-checkable value locks from structured web_fetch PDF output."""

    locks: dict[str, dict[str, Optional[str]]] = {}
    pattern = re.compile(
        r"Resolved requested values by coordinate join:\s*(?P<model>[^|\n]+)"
        r"(?P<body>[^\n]*)",
        re.IGNORECASE,
    )
    for event in tool_events or ():
        if not isinstance(event, dict):
            continue
        if str(event.get("tool") or "") != "web_fetch":
            continue
        output = str(event.get("output") or "")
        for json_line in re.finditer(
            r"^Resolved values JSON:\s*(?P<payload>\{.*\})\s*$",
            output,
            re.IGNORECASE | re.MULTILINE,
        ):
            try:
                payload = json.loads(json_line.group("payload"))
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            model = str(payload.get("model") or "").strip()
            raw_values = payload.get("values")
            if not model or not isinstance(raw_values, dict):
                continue
            values = locks.setdefault(
                _artifact_lock_key(model),
                {"__model__": model},
            )
            for metric, locked_value in raw_values.items():
                metric_name = str(metric or "").strip()
                if not metric_name:
                    continue
                values[metric_name] = (
                    None if locked_value is None else str(locked_value)
                )
        for match in pattern.finditer(output):
            model = match.group("model").strip()
            if not model:
                continue
            values: dict[str, Optional[str]] = locks.setdefault(
                _artifact_lock_key(model),
                {"__model__": model},
            )
            body = match.group("body") or ""
            for part in body.split("|"):
                part = part.strip()
                if not part:
                    continue
                missing = re.search(
                    r"requested metrics not found:\s*(?P<metrics>.+)$",
                    part,
                    re.IGNORECASE,
                )
                if missing:
                    for metric in re.split(r"\s*,\s*", missing.group("metrics")):
                        metric = metric.strip()
                        if metric:
                            values[metric] = None
                    continue
                metric_match = re.match(
                    r"(?P<metric>[A-Za-z0-9_.+-]+)\s*=\s*(?P<value>[-+]?\d+(?:\.\d+)?)$",
                    part,
                )
                if metric_match:
                    values[metric_match.group("metric")] = metric_match.group("value")
    return locks


def _normalize_csv_write_body_from_resolved_tool_evidence(
    body: str,
    tool_events: Sequence[dict[str, Any]],
) -> str:
    """Fix CSV values from prior web_fetch PDF locks."""

    locks = _resolved_value_locks_from_tool_events(tool_events)
    if not locks or "," not in str(body or ""):
        return body
    lines = str(body or "").splitlines()
    if not lines:
        return body
    try:
        rows = list(csv.reader(lines))
    except csv.Error:
        return body
    if len(rows) < 2 or not rows[0]:
        return body
    header = rows[0]
    if not any(_metric_lock_matches(column, metric) for values in locks.values() for metric in values if metric != "__model__" for column in header):
        return body
    changed = False
    for row in rows[1:]:
        if not row:
            continue
        model_key = _artifact_lock_key(row[0])
        values = locks.get(model_key)
        if not values:
            continue
        canonical_model = values.get("__model__")
        if canonical_model and row[0] != canonical_model:
            row[0] = canonical_model
            changed = True
        while len(row) < len(header):
            row.append("")
        for column_index, column in enumerate(header[1:], 1):
            for metric, locked in values.items():
                if metric == "__model__" or not _metric_lock_matches(column, metric):
                    continue
                replacement = "N/A" if locked is None else str(locked)
                if row[column_index] != replacement:
                    row[column_index] = replacement
                    changed = True
                break
    if not changed:
        return body
    import io

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerows(rows)
    return output.getvalue().rstrip("\n")
