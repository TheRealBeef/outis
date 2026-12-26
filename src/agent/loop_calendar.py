"""Agent loop calendar evidence: anchors, open-panel ranges, calendar title links."""

import contextlib
import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set
from src.trust.capabilities import tool_result_is_successful
from src.agent.text_scanning import iter_markdown_links
from src.agent.loop_common import _is_calendar_read_event


def _calendar_open_panel_snapshot_command(result: dict[str, Any]) -> str:
    """Context snapshot read after opening calendar panel."""
    if not isinstance(result, dict):
        return ""
    if result.get("ui_event") != "open_panel" or result.get("panel") != "calendar":
        return ""

    view = str(result.get("view") or "month").strip().lower()
    if view not in {"day", "week", "month", "year", "agenda"}:
        view = "month"
    target = str(result.get("target_date") or "").strip()

    try:
        from src.settings.user_time import user_timezone
        now = datetime.now(user_timezone())
    except Exception:
        now = datetime.now()

    dt = now
    if target:
        try:
            if re.match(r"^\d{4}-\d{2}$", target):
                dt = datetime.fromisoformat(f"{target}-01T00:00:00")
            elif re.match(r"^\d{4}-\d{2}-\d{2}$", target):
                dt = datetime.fromisoformat(f"{target}T00:00:00")
            else:
                parsed = datetime.fromisoformat(target.replace("Z", "+00:00"))
                dt = parsed.replace(tzinfo=None) if parsed.tzinfo else parsed
        except Exception:
            dt = now

    if view == "year":
        start = datetime(dt.year, 1, 1)
        end = datetime(dt.year + 1, 1, 1)
    elif view == "week" or view == "day":
        start = datetime(dt.year, dt.month, dt.day) - timedelta(days=dt.weekday())
        end = start + timedelta(days=7)
    elif view == "agenda":
        start = datetime(now.year, now.month, now.day)
        end = start + timedelta(days=90)
    else:
        start = datetime(dt.year, dt.month, 1)
        end = datetime(dt.year + (1 if dt.month == 12 else 0), 1 if dt.month == 12 else dt.month + 1, 1)

    return json.dumps({
        "action": "agenda",
        "start": start.strftime("%Y-%m-%dT00:00:00"),
        "end": end.strftime("%Y-%m-%dT00:00:00"),
    })


def _inherit_calendar_open_range_from_tool_events(
    result: dict[str, Any],
    tool_events: list[dict[str, Any]],
) -> None:
    """Calendar panel open after list range opens same range."""
    if not isinstance(result, dict) or not isinstance(tool_events, list):
        return
    if result.get("ui_event") != "open_panel" or result.get("panel") != "calendar":
        return
    if result.get("target_date"):
        return
    for event in reversed(tool_events):
        if not _is_calendar_read_event(event):
            continue
        try:
            args = json.loads(str(event.get("command") or "{}"))
        except Exception:
            continue
        if not isinstance(args, dict):
            continue
        start = str(args.get("start") or args.get("start_date") or "").strip()
        end = str(args.get("end") or args.get("end_date") or "").strip()
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", start)
        if not m:
            continue
        year, month, day = m.groups()
        result["target_date"] = f"{year}-{month}-{day}"
        if not result.get("view"):
            is_month_range = False
            with contextlib.suppress(Exception):
                start_dt = datetime.fromisoformat(start[:10])
                end_dt = datetime.fromisoformat(end[:10])
                expected_end = datetime(
                    start_dt.year + (1 if start_dt.month == 12 else 0),
                    1 if start_dt.month == 12 else start_dt.month + 1,
                    1,
                )
                is_month_range = start_dt.day == 1 and end_dt.date() == expected_end.date()
            result["view"] = "month" if is_month_range else "week"
        result["results"] = f"Opening calendar panel in {result['view']} view"
        return


def _fabricated_calendar_event_anchor_without_tool(text: str, relevant_tools: Any) -> bool:
    """Detect invented calendar links in a no-tool turn."""
    if not re.search(r"#event-[0-9a-fA-F-]{8,64}\b", str(text or "")):
        return False
    try:
        tools = set(relevant_tools or set())
    except TypeError:
        tools = set()
    return "find_tasks" in tools


def _calendar_anchor_was_already_persisted(text: str, history_session: Any) -> bool:
    """Allow no-tool answer citing event from recent history."""
    anchors = set(re.findall(r"#event-([0-9a-fA-F-]{8,64})\b", str(text or "")))
    if not anchors:
        return False
    history = getattr(history_session, "history", None) or getattr(history_session, "_history", None) or []
    known: set[str] = set()
    for row in history[-8:]:
        role = row.get("role") if isinstance(row, dict) else getattr(row, "role", "")
        if role != "assistant":
            continue
        content = row.get("content", "") if isinstance(row, dict) else getattr(row, "content", "")
        known.update(re.findall(r"#event-([0-9a-fA-F-]{8,64})\b", str(content or "")))
    return anchors <= known


def _calendar_anchors_found_in_list_output(text: str, tool_events: list[dict[str, Any]]) -> bool:
    """True when every cited ``#event-<uid>`` came from this turn's agenda read."""
    anchors = set(re.findall(r"#event-([0-9a-fA-F-]{8,64})\b", str(text or "")))
    if not anchors:
        return False
    seen = ""
    for event in tool_events or []:
        if not _is_calendar_read_event(event):
            continue
        if not tool_result_is_successful(event):
            continue
        rows = event.get("events") if isinstance(event.get("events"), list) else []
        seen += str(event.get("output") or "") + " " + " ".join(
            str(r.get("uid") or "") for r in rows if isinstance(r, dict))
    return all(anchor in seen for anchor in anchors)


def _drop_rejected_round_response(full_response: str, cleaned_round: str) -> str:
    """Drop supervisor-rejected round from accumulated assistant text."""
    response = str(full_response or "")
    fragment = str(cleaned_round or "")
    if not fragment:
        return response.rstrip()
    if response.endswith(fragment):
        return response[: -len(fragment)].rstrip()
    idx = response.rfind(fragment)
    if idx >= 0:
        return (response[:idx] + response[idx + len(fragment):]).rstrip()
    return response.rstrip()


def _calendar_lookup_requires_fresh_tool(
    user_text: str,
    intent_domains: Set[str],
    relevant_tools: Any,
    messages: Optional[List[Dict]] = None,
    history_session: Any = None,
) -> bool:
    """Calendar reads need fresh tool, not stale chat context."""

    if "notes_calendar_tasks" not in set(intent_domains or set()):
        return False
    value = str(user_text or "").strip().lower()
    if not value:
        return False
    if re.search(
        r"\b(?:add|create|schedule|book|move|shift|reschedule|change|update|"
        r"delete|cancel|remove|clear|rename|mark|tag|retag)\b",
        value,
    ):
        return False
    calendar_noun = re.search(
        r"\b(?:calendar|events?|meetings?|appointments?|schedule|reminders?)\b",
        value,
    )
    lookup_verb = re.search(
        r"\b(?:what|when|which|show|list|check|find|see|any|anything|do\s+i\s+have)\b",
        value,
    )
    if calendar_noun and lookup_verb:
        return True
    refs = _recent_outis_anchor_refs(messages or [], history_session)
    if (
        refs.get("event_uid")
        and lookup_verb
        and re.search(r"\b(?:it|this|that|entry|item|prep|block)\b", value)
    ):
        return True
    return bool(
        re.search(r"\b(?:do\s+i\s+have|am\s+i|any|anything)\b", value)
        and re.search(
            r"\b(?:free|busy|available|booked|today|tomorrow|tonight|"
            r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
            r"morning|afternoon|evening|night|next\s+week|this\s+week)\b",
            value,
        )
    )


def _calendar_title_uid_pairs_from_tool_event(event: dict[str, Any]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add_pair(title: Any, uid: Any) -> None:
        clean_title = re.sub(r"\s+", " ", str(title or "")).strip()
        clean_uid = str(uid or "").strip()
        if len(clean_title) < 3 or not clean_uid:
            return
        key = (clean_title, clean_uid)
        if key not in seen:
            pairs.append(key)
            seen.add(key)

    for row in event.get("events") or []:
        if not isinstance(row, dict):
            continue
        add_pair(row.get("summary") or row.get("title"), row.get("uid") or row.get("id"))

    raw = str(event.get("output") or "")
    for _start, _end, title, event_id in iter_markdown_links(raw, target_prefix="#event-"):
        add_pair(title, event_id)
    return pairs


def _linkify_calendar_titles_from_tool_events(answer: str, tool_events: list[dict[str, Any]]) -> str:
    """Add #event links to synthesized calendar answers from real tool results."""
    text = str(answer or "")
    if not text.strip() or not tool_events:
        return text
    title_to_uid: dict[str, str] = {}
    for event in tool_events or []:
        if not _is_calendar_read_event(event):
            continue
        if not tool_result_is_successful(event):
            continue
        for title, uid in _calendar_title_uid_pairs_from_tool_event(event):
            title_to_uid.setdefault(title, uid)
    if not title_to_uid:
        return text

    titles = sorted(title_to_uid, key=len, reverse=True)
    linked_lines: list[str] = []
    for line in text.splitlines():
        if "#event-" in line:
            linked_lines.append(line)
            continue
        updated = line
        for title in titles:
            if title not in updated:
                continue
            uid = title_to_uid[title]
            label = title.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
            link = f"[{label}](#event-{uid})"
            bold_pattern = re.compile(rf"\*\*{re.escape(title)}\*\*")
            if bold_pattern.search(updated):
                updated = bold_pattern.sub(f"**{link}**", updated, count=1)
                break
            updated = updated.replace(title, link, 1)
            break
        linked_lines.append(updated)
    return "\n".join(linked_lines)


def _has_successful_calendar_list_evidence(tool_events: list[dict[str, Any]]) -> bool:
    """True after successful find_tasks agenda read this turn."""
    for event in tool_events or []:
        if _is_calendar_read_event(event) and tool_result_is_successful(event):
            return True
    return False


def _recent_outis_anchor_refs(messages: List[Dict], history_session: Any = None) -> dict[str, str]:
    refs: dict[str, str] = {}
    note_re = re.compile(r"#note-([0-9a-fA-F-]{8,64})")
    event_re = re.compile(r"#event-([0-9a-fA-F-]{8,64})")
    event_link_target_re = re.compile(r"[0-9a-fA-F-]{8,64}")
    automation_re = re.compile(r"#automation-([0-9a-fA-F-]{8,64})")
    document_re = re.compile(r"(?:#document-|doc_id['\"]?\s*[:=]\s*['\"]?)([0-9a-fA-F-]{8,64})")
    memory_re = re.compile(r"(?:memory_id['\"]?\s*[:=]\s*['\"]?|Memory id:\s*)([0-9a-fA-F-]{8,64})", re.IGNORECASE)
    memory_compact_re = re.compile(r"`([0-9a-fA-F-]{8,64})`\s+—")

    candidates: list[Any] = list(messages[-12:])
    if history_session is not None:
        with contextlib.suppress(Exception):
            candidates.extend(list(getattr(history_session, "history", None) or [])[-12:])

    for message in reversed(candidates):
        fields: list[str] = []
        metadata = None
        if isinstance(message, dict):
            fields.append(str(message.get("content") or ""))
            metadata = message.get("metadata")
        else:
            fields.append(str(getattr(message, "content", "") or ""))
            metadata = getattr(message, "metadata", None)
        if isinstance(metadata, dict):
            for event in metadata.get("tool_events") or []:
                if isinstance(event, dict):
                    if "document_id" not in refs and event.get("doc_id"):
                        refs["document_id"] = str(event.get("doc_id"))
                    if "automation_id" not in refs and event.get("automation_id"):
                        refs["automation_id"] = str(event.get("automation_id"))
                    if "memory_id" not in refs and event.get("memory_id"):
                        refs["memory_id"] = str(event.get("memory_id"))
                    fields.extend([
                        str(event.get("output") or ""),
                        str(event.get("command") or ""),
                        str(event.get("doc_id") or ""),
                        str(event.get("automation_id") or ""),
                        str(event.get("memory_id") or ""),
                    ])
        text = "\n".join(fields)
        if "note_id" not in refs:
            note_match = note_re.search(text)
            if note_match:
                refs["note_id"] = note_match.group(1)
        if "event_uid" not in refs:
            event_link_match = next(iter_markdown_links(
                text, target_prefix="#event-", target_re=event_link_target_re
            ), None)
            if event_link_match:
                refs["event_title"] = event_link_match[2].split(",", 1)[0].strip()
                refs["event_uid"] = event_link_match[3]
                continue
            event_match = event_re.search(text)
            if event_match:
                refs["event_uid"] = event_match.group(1)
        if "automation_id" not in refs:
            automation_match = automation_re.search(text)
            if automation_match:
                refs["automation_id"] = automation_match.group(1)
        if "document_id" not in refs:
            document_match = document_re.search(text)
            if document_match:
                refs["document_id"] = document_match.group(1)
        if "memory_id" not in refs:
            memory_match = memory_re.search(text)
            if memory_match:
                refs["memory_id"] = memory_match.group(1)
        if "memory_id" not in refs:
            memory_compact_match = memory_compact_re.search(text)
            if memory_compact_match:
                refs["memory_id"] = memory_compact_match.group(1)
        if {"note_id", "event_uid", "automation_id", "document_id", "memory_id"}.issubset(refs):
            break
    return refs
