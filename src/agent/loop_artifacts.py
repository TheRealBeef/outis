"""Agent loop workspace mutation tracking and artifact recovery."""

import json
import re
from core.jsonutil import loads_or
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set
from src.constants import SHELL_TOOLS
from src.models.text_helpers import strip_closed_think_blocks
from src.agent.evidence import EvidenceLedger, command_has_mutation_effect, command_is_validation
from src.trust.prompt_security import untrusted_context_message
from src.trust.capabilities import tool_result_is_successful
from src.tools.types import ToolBlock
from src.tools.parsing import strip_tool_blocks
from src.agent.loop_common import (
    _SHELL_MEDIA_ARTIFACT_SUFFIXES, _binary_artifact_path, _is_pdf_web_fetch_event, _read_only_shell_command,
    _tui_host_command_text,
)
from src.agent.loop_evidence_requests import (
    _direct_source_media_extraction_requested, _explicit_local_media_inputs, _local_media_needs_web_lookup,
)


def _status_only_shell_command(content: str) -> bool:
    """Shell commands that only print/check status."""
    text = str(content or "").strip()
    if text.startswith("{"):
        payload = loads_or(text, {}, type=object)
        if isinstance(payload, dict):
            text = str(payload.get("command") or payload.get("cmd") or "").strip()
    if not text or any(marker in text for marker in (">", "`", "$(")) or re.search(r"(?<!\|)\|(?!\|)", text):
        return False
    command = re.compile(
        r"(?:echo|printf|test|true|false|:|exit)\b[^;&|]*"
        r"(?:\s*(?:&&|\|\||;)\s*(?:echo|printf|test|true|false|:|exit)\b[^;&|]*)*",
        re.IGNORECASE,
    )
    return bool(command.fullmatch(text))


def _blocked_status_tool_round(tool_blocks: list[Any], text: str) -> bool:
    """True for blocked claim followed only by status/no-op commands."""
    statement = strip_closed_think_blocks(str(text or "")).strip()
    if not statement or re.search(r"\bnot\s+(?:blocked|stuck|finished)\b", statement, re.I):
        return False
    blocked_claim = re.search(
        r"\b(?:blocked|cannot|can't|unable|not available|not possible|cannot proceed|"
        r"no source|no way|not buildable|impossible)\b",
        statement,
        re.I,
    )
    if not blocked_claim or not tool_blocks:
        return False
    return all(
        block.tool_type in {"bash", "host_shell"}
        and _status_only_shell_command(block.content)
        for block in tool_blocks
    )


def _false_unavailable_tool_claim(text: str, selected_tools: Optional[Set[str]]) -> str:
    """Selected tool model falsely claimed unavailable."""
    if not text or not selected_tools:
        return ""
    plain = strip_closed_think_blocks(strip_tool_blocks(str(text))).lower()
    if not re.search(
        r"\b(?:don'?t|do not|can'?t|cannot|unable|no)\b.{0,90}"
        r"\b(?:tool|tools|access|available|loaded|enabled|integration)\b",
        plain,
        re.I | re.S,
    ):
        return ""
    checks = (
        ("find_tasks", r"\b(?:calendar|event|meeting|appointment|schedule|reminder|tasks?|to-?dos?)\b"),
        ("change_task", r"\b(?:calendar|event|meeting|appointment|schedule|reminder|tasks?|to-?dos?)\b"),
        ("save_automation", r"\b(?:task|scheduled|recurring|automation|job)\b"),
        ("web_search", r"\b(?:web|search|internet|online|look\s+up)\b"),
        ("web_fetch", r"\b(?:url|website|page|fetch|link)\b"),
        ("manage_documents", r"\b(?:document|documents|doc|library)\b"),
        ("manage_memory", r"\b(?:memory|memories|remembered)\b"),
    )
    selected = set(selected_tools or set())
    for tool, domain_re in checks:
        if tool in selected and re.search(domain_re, plain, re.I):
            return tool
    if selected & {
        "list_emails",
        "read_email",
        "search_emails",
        "mcp__email__list_emails",
        "mcp__email__read_email",
        "mcp__email__search_emails",
    } and re.search(r"\b(?:email|emails|mail|inbox|message|messages)\b", plain, re.I):
        return "email"
    return ""


def _read_only_inspection_tool_round(tool_blocks: list[Any]) -> bool:
    """True when tool batch only gathers facts."""
    if not tool_blocks:
        return False
    read_only_tools = {
        "read_file", "grep", "glob", "ls", "list_files", "search_files",
        "file_search", "find", "host_shell",
    }
    for block in tool_blocks:
        tool_type = str(getattr(block, "tool_type", "") or "").strip().lower()
        content = getattr(block, "content", "")
        if tool_type in {"bash", "host_shell"}:
            if not _read_only_shell_command(content):
                return False
        elif tool_type not in read_only_tools:
            return False
    return True


def _workspace_mutation_tool_block(block: Any) -> bool:
    """True when terminal tool block can create/change artifact."""

    tool_type = str(getattr(block, "tool_type", "") or "").strip().lower()
    if tool_type in {"write_file", "edit_file", "apply_patch"}:
        return True
    if tool_type == "inspect_media":
        payload = loads_or(getattr(block, "content", ""), {}, type=object)
        if not isinstance(payload, dict):
            return False
        if str(payload.get("output_path") or "").strip():
            return True
        exports = payload.get("exports")
        return bool(
            isinstance(exports, list)
            and any(
                isinstance(item, dict)
                and str(item.get("output_path") or "").strip()
                for item in exports
            )
        )
    if tool_type in {"bash", "host_shell", "python"}:
        return command_has_mutation_effect(getattr(block, "content", ""))
    return False


def _failed_workspace_mutation_attempts(
    tool_blocks: Sequence[Any],
    tool_result_records: Sequence[dict[str, Any]],
) -> int:
    """Count failed artifact mutations even in mixed batches."""
    return sum(
        1
        for block, record in zip(tool_blocks, tool_result_records)
        if _workspace_mutation_tool_block(block)
        and not tool_result_is_successful(record.get("result") or {})
    )


def _workspace_pre_mutation_verification_block(block: Any) -> bool:
    """True for one bounded baseline check before existing-file edit."""

    tool_type = str(getattr(block, "tool_type", "") or "").strip().lower()
    if tool_type not in {"bash", "host_shell", "python"}:
        return False
    return command_is_validation(_tui_host_command_text(getattr(block, "content", "")))


def _workspace_mutation_signature(block: Any) -> Optional[tuple[str, str]]:
    """Stable signature for one effectful workspace mutation."""

    if not _workspace_mutation_tool_block(block):
        return None
    tool_type = str(getattr(block, "tool_type", "") or "").strip().lower()
    content = str(getattr(block, "content", "") or "").strip()
    if content.startswith("{"):
        parsed = loads_or(content, None)
        if isinstance(parsed, dict):
            content = json.dumps(parsed, sort_keys=True, separators=(",", ":"))
    return tool_type, content


def _record_successful_workspace_mutation(
    signatures: Set[tuple[str, str]],
    block: Any,
    result: Mapping[str, Any],
) -> bool:
    """Record every successful mutation, any tool type."""

    if not tool_result_is_successful(result):
        return False
    signature = _workspace_mutation_signature(block)
    if signature is None:
        return False
    signatures.add(signature)
    return True


def _workspace_file_mutation_paths(block: Any) -> Set[str]:
    """Explicit workspace paths targeted by native file mutation."""

    tool_type = str(getattr(block, "tool_type", "") or "").strip().lower()
    raw = str(getattr(block, "content", "") or "")
    if tool_type in {"write_file", "edit_file"}:
        payload = loads_or(raw, {}, type=object)
        if raw.lstrip().startswith("{") and isinstance(payload, dict):
            path = str(payload.get("path") or payload.get("file_path") or "").strip()
            return {path} if path.startswith("/workspace/") else set()
        if tool_type == "write_file":
            path = raw.split("\n", 1)[0].strip()
            return {path} if path.startswith("/workspace/") else set()
        return set()
    if tool_type == "apply_patch":
        return {
            path.strip()
            for path in re.findall(r"^\*\*\* (?:Add|Update|Delete) File:\s*(.+)$", raw, re.MULTILINE)
            if path.strip().startswith("/workspace/")
        }
    return set()


def _evidenced_workspace_mutation_paths(
    tool_events: Iterable[Mapping[str, Any]],
    requirements: Any,
    *,
    round_num: int,
) -> Set[str]:
    """Successful artifact paths evidenced this round."""

    ledger = EvidenceLedger.from_tool_events(tool_events, requirements)
    return {
        event.artifact_path
        for event in ledger.events
        if getattr(event.kind, "value", "") == "artifact_mutation"
        and event.success
        and event.authoritative
        and event.round == round_num
        and event.artifact_path.startswith("/workspace/")
    }


def _workspace_inspection_tool_block(block: Any) -> bool:
    """True for terminal tools that inspect without mutating."""

    tool_type = str(getattr(block, "tool_type", "") or "").strip().lower()
    return tool_type in {
        "bash",
        "host_shell",
        "python",
        "read_file",
        "web_search",
        "web_fetch",
        "inspect_media",
        "transcribe_media",
        "grep",
        "glob",
        "ls",
        "list_files",
        "search_files",
        "file_search",
        "find",
    }


def _read_only_repeat_limit(block: Any) -> int:
    """Bound exact repeated observations; legit rechecks allowed."""

    return 1 if _workspace_inspection_tool_block(block) else 0


def _redundant_read_should_block(
    previous: Optional[Mapping[str, Any]],
    block: Any,
    mutation_epoch: int,
) -> bool:
    """Per-tool observation bound within unchanged state."""

    limit = _read_only_repeat_limit(block)
    return bool(
        previous
        and limit > 0
        and previous.get("mutation_epoch") == mutation_epoch
        and previous.get("count", 1) >= limit
        and not _workspace_mutation_tool_block(block)
    )


def _artifact_recovery_messages(
    messages: Sequence[Dict[str, Any]],
    tool_events: Sequence[Dict[str, Any]],
    missing_artifacts: Sequence[str],
) -> List[Dict[str, Any]]:
    """Clean artifact-creation branch keeping gathered evidence."""

    latest_direct_user = -1
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if message.get("role") != "user":
            continue
        metadata = message.get("metadata") or {}
        if not (metadata.get("trusted") is False and metadata.get("source")):
            latest_direct_user = index
            break
    if latest_direct_user >= 0:
        recovered = [dict(message) for message in messages[:latest_direct_user + 1]]
    else:
        recovered = [
            dict(message)
            for message in messages
            if message.get("role") == "system"
        ]

    recovery_text = "\n".join(
        str(message.get("content") or "")
        for message in messages
        if isinstance(message, dict)
    )
    source_media_extraction = _direct_source_media_extraction_requested(
        recovery_text,
        missing_artifacts,
    )

    if source_media_extraction:
        latest_working_note = ""
        for message in reversed(messages[latest_direct_user + 1:]):
            if not isinstance(message, dict) or message.get("role") != "assistant":
                continue
            candidate = strip_closed_think_blocks(strip_tool_blocks(
                str(message.get("content") or "")
            )).strip()
            if candidate:
                latest_working_note = candidate[-2400:]
                break
        if latest_working_note:
            recovered.append(untrusted_context_message(
                "model-generated visual working notes retained for source-media recovery; "
                "these are candidate hypotheses, not independent pixel evidence",
                latest_working_note,
            ))

    evidence_parts: List[str] = []
    remaining = 8000
    for event in reversed(list(tool_events)):
        if event.get("exit_code") != 0:
            continue
        output = str(event.get("output") or "").strip()
        if not output:
            continue
        command = str(event.get("command") or event.get("tool") or "").strip()
        entry = f"Command: {command[:500]}\nResult:\n{output}"
        if len(entry) > remaining:
            entry = entry[:remaining]
        evidence_parts.append(entry)
        remaining -= len(entry)
        if remaining <= 0:
            break
    if evidence_parts:
        recovered.append(untrusted_context_message(
            "successful workspace evidence retained for artifact recovery",
            "\n\n---\n\n".join(reversed(evidence_parts)),
        ))

    missing = ", ".join(str(path) for path in missing_artifacts)
    text_artifact_missing = any(
        not _binary_artifact_path(str(path))
        for path in missing_artifacts
    )
    binary_artifact_missing = any(
        _binary_artifact_path(str(path))
        for path in missing_artifacts
    )
    shell_media_artifact_missing = any(
        Path(str(path or "")).suffix.lower() in _SHELL_MEDIA_ARTIFACT_SUFFIXES
        for path in missing_artifacts
    )
    transformed_local_media_missing = bool(
        shell_media_artifact_missing
        and _explicit_local_media_inputs(recovery_text)
        and not source_media_extraction
    )
    existing_plot_script = ""
    for event in reversed(list(tool_events)):
        if not isinstance(event, Mapping) or event.get("exit_code") != 0:
            continue
        tool_name = str(event.get("tool") or "").strip().lower()
        command = str(event.get("command") or "").strip()
        candidate = ""
        if tool_name == "write_file" and command:
            candidate = command.splitlines()[0].strip()
        elif tool_name == "edit_file":
            payload = loads_or(command, {}, type=object)
            if isinstance(payload, Mapping):
                candidate = str(payload.get("path") or "").strip()
        if (
            candidate.startswith("/workspace/")
            and candidate.casefold().endswith(".py")
            and re.search(r"\b(?:matplotlib|plotly|seaborn)\b", command, re.I)
        ):
            existing_plot_script = candidate
            break
    if source_media_extraction:
        valid_action = (
            "native source-media export call: use `inspect_media` with the exact "
            "required `output_path`; use `timestamp`/`exports` for stills or "
            "`start`/`end`/`segments` for video. Preserve source pixels—do not "
            "synthesize, redraw, or approximate the requested artifact in Python. "
        )
    elif transformed_local_media_missing:
        valid_action = (
            "native Bash audio/video transformation call: use `ffmpeg` or `sox` "
            "against the named local input and write the exact required output "
            f"artifact(s): {missing}. Preserve both audio and video streams when "
            "the request concerns both; do not inspect or search again first. "
        )
    elif binary_artifact_missing and existing_plot_script:
        valid_action = (
            "Python execution call: the plotting script is already present at "
            f"`{existing_plot_script}`. Execute it now with the native `python` tool "
            "(for example, use `runpy.run_path` on that workspace path) so it writes "
            f"the missing artifact(s): {missing}. Do not rewrite the script, reread "
            "the PDF, or inspect again before executing it. "
        )
    elif binary_artifact_missing:
        valid_action = (
            "Python synthesis call: use the native `python` tool now to generate the "
            f"missing artifact(s): {missing} from the retained evidence. Do not "
            "rewrite completed CSV/text files or inspect/search again first. "
        )
    elif text_artifact_missing:
        valid_action = (
            "workspace mutation call: `write_file`, `edit_file`, or `apply_patch`. "
            "Do not use `python` until every text/table artifact has been written; "
            "Python is only valid later for chart/image generation from retained data. "
        )
    else:
        valid_action = (
            "workspace mutation call: `write_file`, `edit_file`, `apply_patch`, "
            "or `python` when code must generate a chart/image. "
        )
    artifact_kind_guidance = (
        "These are source-media extracts, not generated charts or illustrations. "
        if source_media_extraction
        else (
            "These are transformed local-media outputs, not Python-generated "
            "charts or native source-media exports. "
            if transformed_local_media_missing
            else (
                "For `.png` chart artifacts, use `python` with the available retained "
                "data to write the image directly; do not inspect or search again first. "
            )
        )
    )
    recovered.append({
        "role": "system",
        "content": (
            "Artifact recovery mode is active. The repetitive inspection tail was "
            "removed, while the original request, loaded inputs, relevant skills, "
            "and bounded successful evidence were retained. Required artifact "
            f"evidence is missing for: {missing}. The only valid next action is a "
            f"{valid_action}"
            f"{artifact_kind_guidance}"
            "For a direct, untransformed image/video extract from local media, use "
            "`inspect_media` with `output_path`; for one video assembled from several "
            "untransformed ranges, pass `segments=[{start, end}, ...]` together with "
            "that single video `output_path` (do not put video paths in `exports`). "
            "For audio/video transformations, follow the Bash instruction above. "
            "Otherwise create a minimal complete artifact now "
            "from the retained evidence. "
            "Do not inspect, install packages, test, or answer before the write."
        ),
    })
    return recovered


_ARTIFACT_UNOFFERED_RECOVERY_LIMIT = 3


def _artifact_unoffered_recovery_exhausted(attempts: int) -> bool:
    """Bound recovery rounds that keep requesting tools outside contract."""

    return attempts >= _ARTIFACT_UNOFFERED_RECOVERY_LIMIT


def _artifact_source_evidence_ready(
    tool_events: Sequence[Mapping[str, Any]],
    user_text: str,
) -> bool:
    """Whether artifact task acquired usable source evidence (snippets alone don't count)."""

    stop_words = {
        "about", "after", "all", "among", "analysis", "are", "based", "between",
        "both", "calculate", "compare", "create", "data", "direct", "extract",
        "find", "from", "into", "is", "locate", "model", "models", "need", "online",
        "paper", "please", "read", "save", "score", "scores", "source", "specific",
        "the", "their", "then", "these", "this", "using", "with", "you",
    }

    # Named concrete detail must appear in fetched body.
    detail_markers = {
        "accuracy", "appendix", "architecture", "benchmark", "compute", "comparison",
        "cost", "costs", "dataset", "datasets", "efficiency", "energy", "en-de",
        "f1", "figure", "figures", "flops", "latency", "metric", "metrics",
        "parameters", "precision", "ratio", "recall", "results", "section", "table",
        "tables", "throughput", "training", "values",
    }
    strong_detail_markers = {
        "accuracy", "appendix", "benchmark", "compute", "comparison", "cost", "costs",
        "dataset", "datasets", "efficiency", "energy", "f1", "figure", "figures",
        "flops", "latency", "metric", "metrics", "parameters", "precision", "ratio",
        "recall", "results", "section", "table", "tables", "throughput", "values",
    }

    def _tokens(value: str) -> set[str]:
        return {
            token
            for token in re.findall(r"[a-z0-9][a-z0-9.+-]{2,}", value.casefold())
            if token not in stop_words
        }

    requested_tokens = _tokens(str(user_text or ""))
    external_verification_required = _local_media_needs_web_lookup(user_text)
    for event in tool_events or ():
        if not isinstance(event, Mapping) or event.get("exit_code") not in (None, 0):
            continue
        tool_name = str(event.get("tool") or "").strip().lower()
        output = str(event.get("output") or "").strip()
        if not output:
            continue
        if _is_pdf_web_fetch_event(event) and not external_verification_required:
            return True
        if tool_name == "inspect_media" and re.search(
            r"\bPDF has \d+ pages?\b", output, re.IGNORECASE
        ) and not external_verification_required:
            return True
        if tool_name == "web_fetch" and len(output) >= 800:
            fetched_tokens = _tokens(output[:20000])
            topic_overlap = requested_tokens & fetched_tokens
            requested_details = requested_tokens & detail_markers
            detail_overlap = requested_details & fetched_tokens
            requested_strong_details = requested_tokens & strong_detail_markers
            strong_detail_overlap = requested_strong_details & fetched_tokens
            source_detail_ready = (
                len(strong_detail_overlap) >= 2
                if "table" in requested_strong_details
                else bool(strong_detail_overlap)
            )
            if len(topic_overlap) >= 2 and (
                not requested_details or detail_overlap
            ) and (
                not requested_strong_details or source_detail_ready
            ):
                return True
    return False


def _artifact_has_current_inspection(
    tool_events: Sequence[Mapping[str, Any]],
    required_artifacts: Sequence[str],
) -> bool:
    """Whether successful inspection of requested artifact follows latest edit."""
    if not required_artifacts:
        return False

    latest_mutation = -1
    for index, event in enumerate(tool_events):
        if not isinstance(event, Mapping):
            continue
        exit_code = event.get("exit_code")
        successful = exit_code == 0 or (
            exit_code is None and not event.get("error")
        )
        if not successful:
            continue
        tool = str(event.get("tool") or "")
        command = str(event.get("command") or "")
        if tool in {"write_file", "edit_file", "apply_patch"} or (
            tool in SHELL_TOOLS
            and command_has_mutation_effect(command)
        ):
            latest_mutation = index
    if latest_mutation < 0:
        return False

    for event in tool_events[latest_mutation + 1:]:
        if not isinstance(event, Mapping):
            continue
        exit_code = event.get("exit_code")
        successful = exit_code == 0 or (
            exit_code is None and not event.get("error")
        )
        if not successful:
            continue
        tool = str(event.get("tool") or "")
        if tool not in {
            "read_file", "inspect_media",
            "bash", "python", "host_shell",
        }:
            continue
        command = str(event.get("command") or "")
        normalized = command.replace("file://", "")
        if any(
            artifact in normalized or Path(artifact).name in normalized
            for artifact in required_artifacts
        ):
            return True
    return False


def _artifact_acquisition_recovery_messages(
    messages: Sequence[Dict[str, Any]],
    tool_events: Sequence[Dict[str, Any]],
    missing_artifacts: Sequence[str],
    *,
    user_text: str = "",
) -> List[Dict[str, Any]]:
    """Recovery prompt for blocked online acquisition before writing."""

    latest_direct_user = -1
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if message.get("role") != "user":
            continue
        metadata = message.get("metadata") or {}
        if not (metadata.get("trusted") is False and metadata.get("source")):
            latest_direct_user = index
            break
    if latest_direct_user >= 0:
        recovered = [dict(message) for message in messages[:latest_direct_user + 1]]
    else:
        recovered = [
            dict(message)
            for message in messages
            if message.get("role") == "system"
        ]

    evidence_parts: List[str] = []
    remaining = 5000
    for event in reversed(list(tool_events)):
        if event.get("exit_code") != 0:
            continue
        if event.get("tool") in {"write_file", "edit_file", "apply_patch"}:
            continue
        output = str(event.get("output") or "").strip()
        if not output:
            continue
        command = str(event.get("command") or event.get("tool") or "").strip()
        entry = f"Command: {command[:500]}\nResult:\n{output}"
        if len(entry) > remaining:
            entry = entry[:remaining]
        evidence_parts.append(entry)
        remaining -= len(entry)
        if remaining <= 0:
            break
    if evidence_parts:
        recovered.append(untrusted_context_message(
            "successful source evidence retained for acquisition recovery",
            "\n\n---\n\n".join(reversed(evidence_parts)),
        ))

    missing = ", ".join(str(path) for path in missing_artifacts)
    if _local_media_needs_web_lookup(user_text):
        next_action = (
            "The local document evidence is not enough because the user also "
            "requested external verification. The only valid next action is "
            "`web_search` to discover an official publication/venue source, "
            "followed by `web_fetch` for the relevant result. Do not call "
            "`web_fetch` on the PDF again unless the missing fact is inside the PDF. "
        )
    else:
        next_action = (
            "The only valid next action is source acquisition with `web_fetch` "
            "(with query for an online PDF) or `web_search`. "
        )
    recovered.append({
        "role": "system",
        "content": (
            "Native acquisition recovery is active. A shell/Python HTTP download "
            "was blocked because native web/PDF tools are available. Required "
            f"artifact evidence is still missing for: {missing}. The only valid "
            f"next step is source acquisition. {next_action}Do not use "
            "Python, shell, or workspace write tools until a native source tool "
            "returns the needed evidence. Do not estimate missing values."
        ),
    })
    return recovered


def _artifact_body_from_synthesis(response: str) -> str:
    """Usable raw artifact body, rejecting another action promise."""

    raw = strip_closed_think_blocks(str(response or "")).strip()
    fenced = re.fullmatch(r"```(?:[\w.+-]+)?\s*\n([\s\S]*?)\n```", raw)
    if fenced:
        body = fenced.group(1).strip()
    else:
        body = strip_closed_think_blocks(strip_tool_blocks(raw)).strip()
    if not body:
        return ""
    unfinished = re.search(
        r"(?:^|\n)\s*(?:let me|i'?ll|i will|i need to|i should|i must|"
        r"we need to|we should|we must|going to|let's)\s+"
        r"(?:check|find|inspect|look|open|read|search|verify|run|use|write|create)\b",
        body,
        re.IGNORECASE,
    )
    if unfinished and len(body) < 400:
        return ""
    return body


def _artifact_body_matches_target(body: str, target: str) -> bool:
    """Reject prose handoffs that can't be target format."""

    candidate = str(body or "").lstrip()
    suffix = Path(str(target or "")).suffix.lower()
    if not candidate:
        return False
    if suffix in {".html", ".htm"}:
        probe = candidate[:2048].casefold()
        return bool(re.search(
            r"<(?:!doctype\s+html|html\b|head\b|body\b|main\b|div\b|canvas\b|svg\b|style\b|script\b)",
            probe,
        ))
    if suffix == ".json":
        try:
            json.loads(candidate)
        except (json.JSONDecodeError, TypeError, ValueError):
            return False
    return True


def _artifact_mutation_surface_for_missing(
    missing_artifacts: Sequence[str],
    *,
    local_media_derivation: bool = False,
    source_media_extraction: bool = False,
) -> Set[str]:
    """Tool types that can progress missing artifacts."""

    if source_media_extraction:
        surface = {"inspect_media"}
        if any(not _binary_artifact_path(str(path)) for path in missing_artifacts):
            surface.add("write_file")
        return surface
    if not missing_artifacts:
        return {
            "write_file",
            "edit_file",
            "apply_patch",
            "python",
            "inspect_media",
        }
    if any(not _binary_artifact_path(str(path)) for path in missing_artifacts):
        surface = {
            "write_file",
            "edit_file",
            "apply_patch",
            "python",
        }
        if local_media_derivation and any(
            _binary_artifact_path(str(path)) for path in missing_artifacts
        ):
            surface.add("inspect_media")
            if any(
                Path(str(path or "")).suffix.lower() in _SHELL_MEDIA_ARTIFACT_SUFFIXES
                for path in missing_artifacts
            ):
                surface.add("bash")
        return surface
    surface = {
        "write_file",
        "edit_file",
        "apply_patch",
        "python",
    }
    if local_media_derivation:
        surface.add("inspect_media")
        if any(
            Path(str(path or "")).suffix.lower() in _SHELL_MEDIA_ARTIFACT_SUFFIXES
            for path in missing_artifacts
        ):
            surface.add("bash")
    return surface


def _artifact_recovery_capability_floor(
    *,
    local_media_derivation: bool = False,
) -> Set[str]:
    """Keep required read/verification capabilities during artifact recovery."""

    floor: Set[str] = set()
    if local_media_derivation:
        floor.update({"inspect_media", "read_file"})
    return floor


def _force_answer_keeps_artifact_tools(
    *,
    force_answer: bool,
    artifact_recovery_enabled: bool,
    artifact_creation_requested: bool,
    missing_artifacts: Sequence[str],
    correction_available: bool = False,
    post_correction_verification_available: bool = False,
    convergence_sent: bool = False,
) -> bool:
    """Keep tools when forced finalization would lose artifact."""

    return bool(
        force_answer
        and artifact_recovery_enabled
        and artifact_creation_requested
        and (
            tuple(missing_artifacts or ())
            or (
                not convergence_sent
                and (
                    correction_available
                    or post_correction_verification_available
                )
            )
        )
    )


def _artifact_calls_are_verification_only(tool_blocks: Sequence[Any]) -> bool:
    """True only when non-empty artifact batch has no mutation."""

    return bool(
        tool_blocks
        and not any(_workspace_mutation_tool_block(block) for block in tool_blocks)
    )


def _post_correction_verification_available(
    *, correction_seen: bool, tool_used: bool, mutation_seen: bool
) -> bool:
    """Exactly one verification action after artifact correction."""

    return bool(correction_seen and not tool_used and not mutation_seen)


def _completed_artifact_acquisition_tools_to_remove() -> Set[str]:
    """Drop source acquisition after mutation, keep verification; research artifacts converge."""

    return {"web_fetch", "web_search"}


def _artifact_mutation_route_surface(
    *,
    mutation_surface: Set[str],
    capability_floor: Set[str],
    available_surface: Set[str],
    disabled_tools: Set[str],
    hard_blocked_tools: Set[str],
    native_terminal_runtime: bool,
) -> Set[str]:
    """Recovery tools without stale acquisition clamp; external runtimes keep caller surface."""
    desired = set(mutation_surface) | set(capability_floor)
    if native_terminal_runtime:
        return desired - set(disabled_tools) - set(hard_blocked_tools)
    return desired & set(available_surface)


def _request_scoped_allowed_tool_names(
    external_schemas: Sequence[Mapping[str, Any]],
    offered_schemas: Sequence[Mapping[str, Any]],
    *,
    native_terminal_runtime: bool,
) -> Set[str]:
    """Executable names for external contract plus native offerings."""
    names = {
        str(schema.get("function", {}).get("name") or schema.get("name") or "")
        for schema in external_schemas
        if isinstance(schema, Mapping)
    }
    if native_terminal_runtime:
        names.update(
            str(schema.get("function", {}).get("name") or schema.get("name") or "")
            for schema in offered_schemas
            if isinstance(schema, Mapping)
        )
    names.discard("")
    return names


def _empty_action_tool_hint(offered_tools: Iterable[str]) -> str:
    """Recovery tool hint naming only schema tools."""
    offered = {str(name) for name in (offered_tools or ()) if name}
    ordered = []
    for name in (
        "host_shell", "bash", "python", "read_file", "ls",
        "edit_file", "apply_patch", "write_file",
    ):
        if name in offered and name not in ordered:
            ordered.append(name)
    if not ordered:
        return " Use one of the tools actually available in this round."
    return (
        " Choose the appropriate tool from the tools actually available now: "
        + ", ".join(ordered)
        + "."
    )


def _source_media_text_companion_recovery_tools(
    missing_artifacts: Sequence[str],
    *,
    recovery_active: bool,
) -> Set[str]:
    """Only text writer beside provenance-safe media extraction."""

    if not recovery_active:
        return set()
    if any(not _binary_artifact_path(str(path)) for path in missing_artifacts):
        return {"write_file"}
    return set()


def _bounded_local_media_inspection_blocks(
    tool_blocks: Sequence[Any],
    *,
    local_media_turn: bool,
    already_used: int,
    limit: int = 2,
) -> tuple[list[Any], int]:
    """Tiny native visual-read budget during artifact recovery."""

    remaining = max(int(limit) - int(already_used), 0)
    if not local_media_turn or remaining <= 0 or not tool_blocks:
        return [], 0
    if any(
        str(getattr(block, "tool_type", "") or "").strip().lower()
        != "inspect_media"
        for block in tool_blocks
    ):
        return [], 0
    candidates = [
        block
        for block in tool_blocks
        if str(getattr(block, "tool_type", "") or "").strip().lower()
        == "inspect_media"
        and not _workspace_mutation_tool_block(block)
    ]
    if not candidates:
        return [], 0
    allowed = candidates[:remaining]
    return allowed, len(allowed)


def _bounded_local_pdf_inspection_blocks(
    tool_blocks: Sequence[Any],
    *,
    local_pdf_turn: bool,
    already_used: int,
    limit: int = 2,
) -> tuple[list[Any], int]:
    """Compat wrapper for local-PDF-only callers."""

    return _bounded_local_media_inspection_blocks(
        tool_blocks,
        local_media_turn=local_pdf_turn,
        already_used=already_used,
        limit=limit,
    )


def _svg_render_recovery_blocks(
    missing_artifacts: Sequence[str],
    available_tools: Set[str],
    disabled_tools: Set[str],
    tool_events: Sequence[Mapping[str, Any]],
) -> Optional[list[ToolBlock]]:
    """One native SVG-to-PNG follow-through for missing raster target."""
    if (
        "inspect_media" not in set(available_tools or set())
        or "inspect_media" in set(disabled_tools or set())
    ):
        return None
    target = next(
        (
            str(path).strip()
            for path in missing_artifacts
            if Path(str(path).strip()).suffix.lower()
            in {".png", ".jpg", ".jpeg", ".webp"}
        ),
        "",
    )
    if not target:
        return None

    svg_source = ""
    for event in reversed(list(tool_events or ())):
        if not isinstance(event, Mapping) or event.get("exit_code") != 0:
            continue
        tool = str(event.get("tool") or "").strip().lower()
        command = str(event.get("command") or "")
        candidate = ""
        if tool == "write_file":
            candidate = command.splitlines()[0].strip() if command else ""
        elif tool == "edit_file":
            payload = loads_or(command, {}, type=object)
            if isinstance(payload, Mapping):
                candidate = str(payload.get("path") or "").strip()
        elif tool == "apply_patch":
            match = re.search(
                r"^\*\*\* (?:Add|Update) File:\s*(?P<path>[^\n]+)$",
                command,
                re.MULTILINE,
            )
            candidate = match.group("path").strip() if match else ""
        if Path(candidate).suffix.lower() == ".svg":
            svg_source = candidate
            break
    if not svg_source:
        return None
    return [ToolBlock(
        "inspect_media",
        json.dumps({
            "path": svg_source,
            "output_path": target,
            "query": "render the completed SVG as the requested raster artifact",
        }),
    )]


def _artifact_synthesis_messages(
    recovery_messages: Sequence[Dict[str, Any]],
    target: str,
) -> List[Dict[str, Any]]:
    """Tool-free artifact request from original payload and evidence."""

    retained = [
        dict(message)
        for message in recovery_messages
        if message.get("role") == "user"
    ]
    return [
        {
            "role": "system",
            "content": (
                "Your entire response will be saved verbatim as a UTF-8 file. "
                "Write the complete finished file body using only the supplied "
                "request and evidence. Do not include a code fence, plan, commentary, "
                "or statement about future work."
            ),
        },
        *retained,
        {
            "role": "user",
            "content": f"Return only the complete contents for `{target}` now.",
        },
    ]


def _artifact_generator_execution_block(
    tool_events: Sequence[Mapping[str, Any]],
    missing_artifacts: Sequence[str],
    offered_tools: Set[str],
) -> Optional[ToolBlock]:
    """Run already-written generator before synthesizing artifact prose."""

    if "python" not in set(offered_tools or ()):
        return None
    normalized_missing = [
        str(path).strip() for path in missing_artifacts if str(path).strip()
    ]

    def _mutated_script(event: Mapping[str, Any]) -> str:
        tool_name = str(event.get("tool") or "").strip().lower()
        command = str(event.get("command") or "").strip()
        candidate = ""
        if tool_name == "write_file" and command:
            candidate = command.splitlines()[0].strip()
        elif tool_name == "edit_file":
            payload = loads_or(command, {}, type=object)
            if isinstance(payload, Mapping):
                candidate = str(payload.get("path") or "").strip()
        elif tool_name == "apply_patch":
            match = re.search(
                r"^\*\*\* (?:Add|Update) File:\s*(?P<path>[^\n]+)$",
                command,
                re.MULTILINE,
            )
            candidate = match.group("path").strip() if match else ""
        return candidate if (
            candidate.startswith("/workspace/")
            and candidate.casefold().endswith(".py")
        ) else ""

    events = [event for event in (tool_events or ()) if isinstance(event, Mapping)]
    generator_candidates: list[str] = []
    for event in events:
        if event.get("exit_code") != 0:
            continue
        candidate = _mutated_script(event)
        command = str(event.get("command") or "")
        if candidate and any(
            path in command or Path(path).name in command
            for path in normalized_missing
        ):
            generator_candidates.append(candidate)

    for candidate in reversed(list(dict.fromkeys(generator_candidates))):
        latest_mutation = max(
            (
                index for index, event in enumerate(events)
                if event.get("exit_code") == 0
                and _mutated_script(event) == candidate
            ),
            default=-1,
        )
        failed_after_mutation = any(
            index > latest_mutation
            and event.get("exit_code") != 0
            and str(event.get("tool") or "").strip().lower() in {"python", "bash"}
            and candidate in str(event.get("command") or "")
            for index, event in enumerate(events)
        )
        if failed_after_mutation:
            continue
        return ToolBlock(
            "python",
            "import runpy\n"
            f"runpy.run_path({json.dumps(candidate)}, run_name='__main__')",
        )
    return None


def _failed_artifact_generator_repair_reads(
    tool_blocks: Sequence[ToolBlock],
    tool_events: Sequence[Mapping[str, Any]],
) -> list[ToolBlock]:
    """One source read after artifact generator execution fails."""
    if len(tool_blocks) != 1 or tool_blocks[0].tool_type != "read_file":
        return []
    raw = str(tool_blocks[0].content or "").strip()
    try:
        payload = json.loads(raw) if raw.startswith("{") else {}
    except (TypeError, json.JSONDecodeError):
        payload = {}
    path = str(payload.get("path") or raw.splitlines()[0]).strip().strip("`'\"")
    if not (path.startswith("/workspace/") and path.casefold().endswith(".py")):
        return []
    events = [event for event in (tool_events or ()) if isinstance(event, Mapping)]
    failed_indices = [
        index for index, event in enumerate(events)
        if event.get("exit_code") != 0
        and str(event.get("tool") or "").strip().lower() in {"python", "bash"}
        and path in str(event.get("command") or "")
    ]
    if not failed_indices:
        return []
    last_failure = max(failed_indices)
    if any(
        index > last_failure
        and event.get("exit_code") == 0
        and str(event.get("tool") or "").strip().lower() == "read_file"
        and path in str(event.get("command") or "")
        for index, event in enumerate(events)
    ):
        return []
    return list(tool_blocks)
