"""Agent loop reply text cleanup: preamble/promise trimming, model text fixes, document stream events."""

import re
from typing import Any
from src.models.text_helpers import strip_closed_think_blocks
from src.trust.capabilities import tool_result_is_successful
from src.tools.types import ToolBlock
from src.agent.text_scanning import space_delimited_fields, terminal_dot_field
from src.tools.parsing import strip_tool_blocks
from src.agent.loop_common import _visible_response_text


def _looks_like_agent_reasoning_preamble(text: str) -> bool:
    """Detect analysis/planning text leaked into visible answer."""
    value = _visible_response_text(text)
    if not value:
        return False
    lowered = value.lower()
    if lowered.startswith((
        "the user asks",
        "the user asked",
        "the user wants",
        "the user is asking",
        "user asks",
        "user asked",
        "user wants",
        "i need to ",
        "i need to first ",
        "let me ",
        "i'll ",
        "i will ",
    )):
        return True
    trailing_segment = re.split(r"(?:\n+|[.!?]\s+)", lowered)[-1]
    if re.match(
        r"(?:but\s+)?(?:now\s+)?"
        r"(?:let me|i(?:'ll| will)(?:\s+need\s+to)?|i\s+can(?:\s+now)?|i(?:'m| am)\s+(?:preparing|planning)\s+to)\s+"
        r"(?:(?:carefully|methodically|systematically|closely|further)\s+){0,2}"
        r"(?:continue|continuing|analy[sz]e|scan|check|verify|inspect|confirm|look up|fetch|open|list|search|refine|request|review|track|read|watch|(?:re-?)?examine|provide|give|state|report|answer|respond|summarize|conclude)\b"
        r"[^.!?]*+[.!?]?\s*$",
        trailing_segment,
    ):
        return True
    process_heading_re = re.compile(
        r"\s*(?:now\s+)?(?:let me|i(?:'ll| will))\s+"
        r"(?:carefully\s+|methodically\s+|systematically\s+){0,2}"
        r"(?:track|trace|inspect|review|analy[sz]e|examine|check)\b[^\n]{0,140}:\s*\n"
        r"(?:\s*[-*]\s+[^\n]{1,240}\n?){1,8}\s*$"
    )
    if any(marker in lowered for marker in ("let me", "i'll", "i will")):
        line_start = 0
        while line_start <= len(lowered):
            if process_heading_re.match(lowered, line_start):
                return True
            newline = lowered.find("\n", line_start)
            if newline < 0:
                break
            line_start = newline + 1
    first_line = lowered.splitlines()[0].strip()
    if re.search(
        r"\b(?:i need to|i should|let me|i'll(?:\s+need\s+to)?|i(?:'m| am)\s+(?:preparing|planning)\s+to)\s+"
        r"(?:(?:carefully|methodically|systematically|closely|further)\s+){0,2}"
        r"(?:analy[sz]e|scan|check|list|search|refine|request|review|track|open|create|update|delete|use|call|pull up|"
        r"read|watch|inspect|(?:re-?)?examine)\b",
        first_line,
    ):
        return True
    if re.search(
        r"(?:^|[.!?]\s+)(?:now\s+)?i\s+should\s+"
        r"(?:answer|respond|report|tell|summarize|state|present|explain|relay)\b"
        r"[^.!?\n]{0,160}[.!?]?\s*$",
        lowered,
    ):
        return True
    chinese_body = re.compile(
        r"(?:我需要|需要先|让我|先|接下来(?:我)?(?:会|要)?).{0,12}"
        r"(?:查看|检查|读取|分析|继续|使用|调用)"
    )
    if chinese_body.match(value):
        return True
    pos = 0
    boundary_pattern = re.compile(r"[。！？\n]")
    while boundary := boundary_pattern.search(value, pos):
        candidate = boundary.end()
        while candidate < len(value) and value[candidate].isspace():
            candidate += 1
        if chinese_body.match(value, candidate):
            return True
        pos = max(candidate, boundary.end())
    return False


def _strip_trailing_done(text: str) -> str:
    """Drop terminal Done. and whitespace; linear scan."""
    trimmed = text.rstrip()
    return trimmed[:-5].rstrip() if trimmed.lower().endswith("done.") else text


def _strip_trailing_answer_promise(text: str) -> str:
    """Keep factual answer, drop trailing self-instruction."""

    value = str(text or "").strip()
    if not value:
        return value
    match = re.fullmatch(
        r"(?is)(?P<answer>.+?[.!?])\s+"
        r"(?:(?:now\s+)?i|we)\s+should\s+(?:now\s+)?"
        r"(?:report|tell|answer|respond|summarize|state|present|explain|relay)\b"
        r"[^.!?\n]{0,160}[.!?]?",
        value,
    )
    if not match:
        return value
    answer = match.group("answer").strip()
    return answer if len(answer) >= 12 else value


def _space_field_leaders(patterns, flags=re.IGNORECASE):
    return [(re.compile(pattern, flags), minimum) for pattern, minimum in patterns]


def _payload_fields(value, grammar, flags=re.IGNORECASE):
    """Scan finite command payload grammars without whitespace partitions."""
    simple = [(r"\s++", 1)]
    the = [(r"\s++the\s++", 1), *simple]
    if grammar == "note_update":
        leaders = simple
        separator = r"(?<!\s)(\s++)so\s++its\s++content\s++is(?=\s)"
        quoted = re.compile(r"\s++['\"]([^'\"]+)['\"]", flags)
        def tail(match):
            result = quoted.match(value, match.end())
            return result.groups() if result else None
    elif grammar == "email_mutation":
        leaders = [
            (r"\s++(?:all|every|the)\s*+my\s++", 1),
            (r"\s++(?:all|every|the)\s*+", 0),
            (r"\s++my\s++", 1), *simple,
        ]
        separator = r"(?<!\s)(\s++)(?:emails?|mail|messages?)\b"
        tail = lambda match: ()
    elif grammar in ("checklist", "replace", "change"):
        leaders = simple
        word = "to" if grammar == "change" else "with"
        separator = rf"(?<!\s)(\s++){word}"
        if grammar == "checklist":
            last_newline = value.rfind("\n", 0, len(value) - int(value.endswith("\n")))
            tail = lambda match: terminal_dot_field(value, match.end(), last_newline=last_newline)
        else:
            markers = list(re.finditer(r"(?<!\s)(\s++)(?:in|and|then|before)\b|[.;]|$", value, flags))
            marker_index = 0
            previous_start = -1
            newline = value.find("\n")
            def tail(match):
                nonlocal marker_index, previous_start, newline
                start = match.end()
                if start >= len(value) or not value[start].isspace():
                    return None
                cursor = start
                while cursor < len(value) and value[cursor].isspace():
                    cursor += 1
                if start < previous_start:
                    marker_index = 0
                    newline = value.find("\n")
                previous_start = start
                while marker_index < len(markers) and markers[marker_index].start() <= cursor:
                    marker_index += 1
                if 0 <= newline < cursor:
                    newline = value.find("\n", cursor)
                if marker_index < len(markers):
                    end = markers[marker_index].start()
                    if newline < 0 or newline >= end:
                        return (value[cursor:end],)
                prior = marker_index - 1
                if prior >= 0:
                    marker = markers[prior]
                    if marker.start() <= cursor and (
                        marker.start() == cursor or marker.end(1) == cursor
                    ):
                        candidate = cursor - (2 if marker.group(1) else 1)
                        while candidate > start and value[candidate] == "\n":
                            candidate -= 1
                        if candidate > start:
                            return (value[candidate:candidate + 1],)
                return None
    elif grammar == "tag":
        leaders = the
        separator = r"(?<!\s)(\s++)tag\s++to(?=\s)"
        tag = re.compile(r"\s++#?([a-z][a-z0-9_-]{1,30})\b", flags)
        def tail(match):
            result = tag.match(value, match.end())
            return result.groups() if result else None
    elif grammar == "remaining_checklist":
        leaders = the
        separator = r"(?<!\s)(\s++)checklist\b"
        tail = lambda match: ()
    else:
        raise ValueError(f"Unknown payload grammar: {grammar}")
    return space_delimited_fields(value, _space_field_leaders(leaders, flags), re.compile(separator, flags), tail)


def _has_successful_tool_evidence(tool_events: list[dict[str, Any]], tool_name: str) -> bool:
    """True when current turn already ran exact tool successfully."""
    wanted = str(tool_name or "")
    wanted_norm = wanted.removeprefix("mcp__").split("__")[-1]
    for event in tool_events or []:
        if not isinstance(event, dict):
            continue
        raw = str(event.get("tool") or "")
        norm = raw.removeprefix("mcp__").split("__")[-1]
        if raw not in {wanted, wanted_norm} and norm not in {wanted, wanted_norm}:
            continue
        if event.get("exit_code") not in (None, 0):
            continue
        output = str(event.get("output") or event.get("results") or event.get("response") or "")
        if re.search(r"\b(?:Error:|Traceback|Exception|failed)\b", output, re.IGNORECASE):
            continue
        return True
    return False


_DOC_MODEL_ARTIFACT_RE = re.compile(
    r"(?:\|end\|)+\|?assistan(?:t)?\|?"
    r"|\|assistan(?:t)?\|"
    r"|<\|im_start\|>\s*assistant"
    r"|<\|im_end\|>",
    re.IGNORECASE,
)


def _strip_doc_model_artifacts(text: str) -> str:
    return _DOC_MODEL_ARTIFACT_RE.sub("", text or "")


_ODY_QWEN_TEXT_FIXES = (
    (re.compile(r"\bpublic domain ar\b", re.IGNORECASE), "public domain art"),
    (re.compile(r"\bThe Me Open Access\b"), "The Met Open Access"),
    (re.compile(r"\bthe Me Open Access\b"), "the Met Open Access"),
    (re.compile(r"\bAr Institute of Chicago\b"), "Art Institute of Chicago"),
    (re.compile(r"\bassistan\b", re.IGNORECASE), "assistant"),
    (re.compile(r"\bdon'\b", re.IGNORECASE), "don't"),
    (re.compile(r"\bcan'\b", re.IGNORECASE), "can't"),
    (re.compile(r"\bwon'\b", re.IGNORECASE), "won't"),
    (re.compile(r"\blates\b", re.IGNORECASE), "latest"),
    (re.compile(r"\baccoun\b", re.IGNORECASE), "account"),
    (re.compile(r"\bconten\b", re.IGNORECASE), "content"),
    (re.compile(r"\bdocumen\b", re.IGNORECASE), "document"),
    (re.compile(r"\breques\b", re.IGNORECASE), "request"),
    (re.compile(r"\bnex\b", re.IGNORECASE), "next"),
    (re.compile(r"\btex\b", re.IGNORECASE), "text"),
    (re.compile(r"\bsen\b", re.IGNORECASE), "sent"),
    (re.compile(r"\bsecre\b", re.IGNORECASE), "secret"),
    (re.compile(r"\bAnalys\b"), "Analyst"),
    (re.compile(r"\bAugus\b"), "August"),
    (re.compile(r"\bbu\b", re.IGNORECASE), "but"),
    (re.compile(r"\bmigh\b", re.IGNORECASE), "might"),
    (re.compile(r"\bdifferen\b", re.IGNORECASE), "different"),
    (re.compile(r"\bpoin\b", re.IGNORECASE), "point"),
    (re.compile(r"\bmos\b", re.IGNORECASE), "most"),
    (re.compile(r"\bjus\b", re.IGNORECASE), "just"),
    (re.compile(r"\bBes\b"), "Best"),
    (re.compile(r"\bstar\b", re.IGNORECASE), "start"),
    (re.compile(r"\bge\b", re.IGNORECASE), "get"),
    (re.compile(r"\ble\b", re.IGNORECASE), "let"),
    (re.compile(r"\bwha\b", re.IGNORECASE), "what"),
    (re.compile(r"\btha\b", re.IGNORECASE), "that"),
)


def _normalize_ody_qwen_text_artifacts(text: str, *, strip_edges: bool = True) -> str:
    """Fix dropped-final-letter artifacts from small odysseus-qwen LoRAs."""
    if not text:
        return text
    fixed = text
    # Qwen router checkpoints leak tokenizer delimiters.
    fixed = re.sub(r"\|(?:start|end)\|", "", fixed)
    fixed = re.sub(r"\bHi!HowcanIhelpyou\?", "Hi! How can I help you?", fixed)
    fixed = re.sub(
        r"\bCanyouclarifywhichlinksyoumean\?",
        "Can you clarify which links you mean?",
        fixed,
    )
    fixed = re.sub(
        r"\bWhichlocalprojecshouldIlisfilesfor\?",
        "Which local project should I list files for?",
        fixed,
    )
    fixed = re.sub(r"\bDone\.\s*Done\.\s*$", "Done.", fixed)
    for pattern, replacement in _ODY_QWEN_TEXT_FIXES:
        if replacement is None:
            continue
        fixed = pattern.sub(replacement, fixed)
    return fixed.strip() if strip_edges else fixed


_ODY_QWEN_LEAKED_TOOL_TEXT_RE = re.compile(
    r"(<\s*+(?:/\s*+)?(?:function|parameter|tool_call)\b"
    r"|\bmanage_(?:notes|calendar|memory|documents|contact)\s*\("
    r"|\"function\"\s*:\s*\"(?:manage_|mcp__)"
    r"|mcp__email__"
    r")",
    re.IGNORECASE,
)
_ODY_QWEN_LINE_TOOL_TEXT_RE = re.compile(
    r"(?:function|parameter)\s*=|(?:web_search|web_fetch)\s*:",
    re.IGNORECASE,
)


def _looks_like_ody_qwen_leaked_tool_text(text: str) -> bool:
    value = str(text or "")
    if _ODY_QWEN_LEAKED_TOOL_TEXT_RE.search(value):
        return True
    line_start = 0
    while line_start <= len(value):
        candidate = line_start
        while candidate < len(value) and value[candidate].isspace():
            candidate += 1
        if _ODY_QWEN_LINE_TOOL_TEXT_RE.match(value, candidate):
            return True
        newline = value.find("\n", candidate)
        if newline < 0:
            return False
        line_start = newline + 1
    return False


def _contains_email_draft_headers(text: str) -> bool:
    """Legacy To/Subject/footer shape; ordered fixed scans."""
    to_match = re.search(r"\bTo:", text, re.IGNORECASE)
    if to_match is None:
        return False
    subject = re.search(r"\bSubject:", text[to_match.end() + 1:], re.IGNORECASE)
    if subject is None:
        return False
    subject_end = to_match.end() + 1 + subject.end()
    return text.find("\n---", subject_end + 1) >= 0


_DOC_TOOL_TRUNCATED_FENCE_RE = re.compile(
    r"```(create|update|edit|edi|suggest)_documen(?!t)(?=\s|\n|```)",
    re.IGNORECASE,
)


def _document_stream_events(block: ToolBlock) -> list[dict]:
    """Editor stream events only after document tool succeeded."""
    if block.tool_type == "create_document":
        lines = block.content.strip().split("\n")
        title = lines[0].strip() if lines else "Untitled"
        language = ""
        content_start = 1
        if (
            len(lines) > 1
            and len(lines[1].strip()) < 20
            and lines[1].strip().isalpha()
        ):
            language = lines[1].strip()
            content_start = 2
        content = "\n".join(lines[content_start:]) if len(lines) > content_start else ""
        events = [
            {
                "type": "doc_stream_open",
                "title": title,
                "language": language,
            }
        ]
        if content:
            events.append({"type": "doc_stream_delta", "content": content})
        return events
    if block.tool_type == "update_document":
        return [
            {"type": "doc_stream_open", "title": "", "language": ""},
            {"type": "doc_stream_delta", "content": block.content.strip()},
        ]
    return []


def _substantive_answer_after_failed_tools(
    text: str,
    tool_result_records: list[dict[str, Any]],
) -> bool:
    """Malformed trailing tool batch must not overwrite substantial answer."""
    visible = strip_closed_think_blocks(str(text or "")).strip()
    if len(visible) < 400 or not tool_result_records:
        return False
    trailing_sentence = re.split(r"(?<=[.!?])\s+", visible)[-1].strip()
    if _is_tool_preamble(trailing_sentence):
        return False
    return all(
        not tool_result_is_successful(record.get("result") or {})
        for record in tool_result_records
    )


def _is_tool_preamble(text: str) -> bool:
    """Short transitional prose that only announces a tool call."""
    visible = strip_closed_think_blocks(strip_tool_blocks(str(text or ""))).strip()
    visible = re.sub(r"^</think>\s*", "", visible, flags=re.IGNORECASE).strip()
    if (
        not visible
        or len(visible) > 180
        or sum(visible.count(mark) for mark in (".", "!", "?")) > 1
        or "```" in visible
    ):
        return False
    if re.fullmatch(
        r"(?:the\s+)?user\s+(?:asks|asked|is asking|wants|requested)\b[^\n]{0,140}[:.!]?",
        visible,
        re.IGNORECASE,
    ):
        return True
    return bool(re.fullmatch(
        r"(?:now\s+)?(?:let me|i['’]?ll|i will|i['’]?m\s+(?:preparing|planning)\s+to|i am\s+(?:preparing|planning)\s+to|i['’]?m|i am|i need to|we need to|i should|"
        r"we should|i must|we must|going to|let's)\s+"
        r"(?:now\s+)?"
        r"(?:(?:carefully|methodically|systematically|closely|further)\s+){0,2}"
        r"(?:(?:try|attempt)(?:\s+to|\s+(?:a|another)(?:\s+different)?)\s+)?"
        r"(?:continue|continuing|check|fetch|read|watch|inspect|examine|analy[sz]e|verify|scan|re-?scan|refine|request|review|track|trace|look\s+(?:at|up)|search|find|query|"
        r"view|run|test|use|open|get|pull|grab|call|visit|navigate|extract|export|render|save)\b"
        r"[^\n]{0,260}[:.!]?",
        visible,
        re.IGNORECASE,
    ))
