"""Agent loop tool-output summaries: notes, memory, documents, sessions, research, skills, terminal summary."""

import collections
import contextlib
import json
import re
import shlex
import hashlib
from core.jsonutil import loads_or
from itertools import count
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import quote
from src.trust.capabilities import tool_result_is_successful
from src.agent.text_scanning import iter_markdown_links
from src.agent.loop_common import (
    CALENDAR_AGENDA_ACTIONS, _read_only_shell_command, _resolved_tool_event_name, _tui_host_command_text,
)
from src.agent.loop_reply_text import _contains_email_draft_headers
from src.agent.loop_email import (
    _email_accounts_summary_from_tool_output, _email_attachment_list_requested,
    _email_attachment_summary_from_tool_output, _email_count_requested, _email_direct_listing_requested,
    _email_list_summary_from_tool_output, _email_read_summary_from_tool_output,
)


def _memory_list_summary_from_tool_output(raw: str, max_items: int = 20) -> str:
    """User-facing short form of a ``manage_memory list`` result (the terminal reply of a plain "list my
    memories" turn; the model always gets the whole result). Lines ``- [m:<id>] <text> (as of ... · <kind>
    ...)`` -> header with counts per kind + the first ``max_items`` rows linking to the Memory window."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    if re.search(r"\bno memories found\b", raw, re.IGNORECASE):
        return "No saved memories found."
    count_match = re.search(r"Found\s+(\d+)\s+memory entries", raw, re.IGNORECASE)
    if not count_match:
        return ""
    total = int(count_match.group(1))
    kinds: collections.Counter[str] = collections.Counter()
    items: list[str] = []
    for line in raw.splitlines():
        m = re.match(r"^\s*-\s+\[m:([0-9A-Za-z-]+)\]\s+(.+?)\s+\(([^()]*)\)(?:\s+\[.*\])?\s*$", line)
        if not m:
            continue
        memory_id, text, meta = m.group(1), re.sub(r"\s+", " ", m.group(2)).strip(), m.group(3)
        parts = [p.strip() for p in meta.split("·")]
        kind = parts[2] if len(parts) > 2 else "fact"
        kinds[kind] += 1
        if len(items) < max_items:
            items.append(f"- [{kind} m:{memory_id}](#memory-{quote(memory_id, safe='')}) — {text}")
    kind_text = ", ".join(f"{name} {count}" for name, count in sorted(kinds.items()))
    header = f"Memory: {total} saved entr{'y' if total == 1 else 'ies'}" + (f" ({kind_text})" if kind_text else "") + "."
    if not items:
        return header
    remaining = total - len(items)
    if remaining > 0:
        items.append(f"...and {remaining} more saved memories. [Open Memory to browse all](#memory).")
    return "\n".join([header, *items])


def _document_action_of(content: Any) -> str:
    """Tool action from JSON args, else first line."""
    try:
        args = json.loads(content or "{}")
        if isinstance(args, dict):
            return str(args.get("action") or "").lower()
    except Exception:
        pass
    return str(content or "").strip().splitlines()[0].lower() if str(content or "").strip() else ""


def _document_list_summary_from_tool_output(raw: str, max_items: int = 8) -> str:
    """manage_documents list output for chat, no LLM pass."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = raw.strip()
    if text.startswith("AI: "):
        text = text[4:].strip()
    if re.search(r"\b(no documents|0 documents|found 0)\b", text, re.IGNORECASE):
        return "No documents found."
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    heading = lines[0]
    rows = [line for line in lines[1:] if line.startswith(("-", "*"))]
    if rows:
        continuation = next(
            (
                row
                for row in rows
                if re.match(r"^[-*]\s+\.\.\.and\s+\d+\s+more\b", row, re.IGNORECASE)
            ),
            "",
        )
        real_rows = [
            row
            for row in rows
            if not re.match(r"^[-*]\s+\.\.\.and\s+\d+\s+more\b", row, re.IGNORECASE)
        ]
        clipped = real_rows[:max_items]
        if continuation:
            clipped.append(continuation)
        elif len(real_rows) > len(clipped):
            clipped.append(f"- ...and {len(real_rows) - len(clipped)} more")
        return "\n".join([heading, *clipped])
    return "\n".join(lines[: max_items + 1])


def _document_read_summary_from_tool_output(raw: str) -> str:
    """Document read output as answer body."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = raw[4:].strip() if raw.startswith("AI: ") else raw.strip()
    return text


def _session_link_from_row(row: str) -> str:
    """First session link in newline-free listing row, O(n)."""
    start = row.find("[")
    bracket = row.find("]", start + 1) if start >= 0 else -1
    link_end = -1
    id_end = -1
    while bracket >= 0:
        if bracket > start + 1 and row.startswith("(#session-", bracket + 1):
            id_start = bracket + len("](#session-")
            if id_end < id_start:
                id_end = row.find(")", id_start)
            if id_end < 0:
                break
            if id_end > id_start:
                link_end = id_end + 1
        if row[bracket - 1] != "\\":
            if link_end >= 0:
                break
            start = row.find("[", bracket + 1)
            if start < 0:
                break
        bracket = row.find("]", max(bracket + 1, start + 1))
    return row[start:link_end] if link_end >= 0 else ""


def _session_list_summary_from_tool_output(raw: str, max_items: int = 12) -> str:
    """Broad session listing, readable and terminal for small routers."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = raw.strip()
    if text.startswith("AI: "):
        text = text[4:].strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    if re.search(r"\b(no chats|no sessions|0 sessions)\b", text, re.IGNORECASE):
        return lines[0]
    rows = [line for line in lines[1:] if line.startswith("-")]
    if not rows:
        return "\n".join(lines[: max_items + 1])
    formatted_rows: list[str] = []
    for row in rows:
        link = _session_link_from_row(row)
        if link:
            meta = next(
                (match.group(1) for match in re.finditer(r"\(([^()]*)\)", row)
                 if any(marker in match.group(1)
                        for marker in ("last active", "msgs", "model", "id:"))),
                "",
            )
            active = re.search(r"last active [^)]+", meta)
            suffix = f" ({active.group(0)})" if active else ""
            formatted_rows.append(f"- {link}{suffix}")
        else:
            formatted_rows.append(row[:180].rstrip() + ("..." if len(row) > 180 else ""))
    shown = formatted_rows[:max_items]
    hidden = formatted_rows[max_items:]
    if hidden:
        shown.append(f"- ...and more sessions ({len(hidden)} hidden)")
    return "\n".join([lines[0], *shown])


def _registry_list_summary_from_tool_output(raw: str, max_items: int = 12) -> str:
    """Bound list/read registry output without another model round."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = raw[4:].strip() if raw.startswith("AI: ") else raw.strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    clipped = [
        line if len(line) <= 320 else line[:317].rstrip() + "..."
        for line in lines[: max_items + 1]
    ]
    if len(lines) > len(clipped):
        clipped.append("- ...and more")
    summary = "\n".join(clipped)
    return summary if len(summary) <= 3200 else summary[:3197].rstrip() + "..."


def _research_listing_row(line: str) -> tuple[str, str, str] | None:
    """Parse legacy research markdown row without retrying label openers."""
    if not line.startswith("-"):
        return None
    cursor = 1
    if cursor >= len(line) or not line[cursor].isspace():
        return None
    while cursor < len(line) and line[cursor].isspace():
        cursor += 1
    if cursor >= len(line) or line[cursor] != "[":
        return None
    title_start = cursor + 1
    marker = line.find("](#research-", title_start)
    while marker >= 0:
        identifier_start = marker + len("](#research-")
        close = line.find(")", identifier_start)
        if close > identifier_start:
            return line[title_start:marker], line[identifier_start:close], line[close + 1:]
        marker = line.find("](#research-", marker + 1)
    return None


def _research_list_summary_from_tool_output(raw: str, max_items: int = 6) -> str:
    """Concise saved research listings, report anchors kept."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = raw[4:].strip() if raw.startswith("AI: ") else raw.strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    if re.search(r"\b(no research|0 research|0 items)\b", text, re.IGNORECASE):
        return lines[0]
    rows: list[str] = []
    for line in lines[1:]:
        parsed_row = _research_listing_row(line)
        if parsed_row is None:
            continue
        raw_title, research_id, raw_suffix = parsed_row
        title = re.sub(r"\s+", " ", raw_title).strip()
        if len(title) > 110:
            title = title[:107].rstrip() + "..."
        suffix = re.sub(r"\s+", " ", raw_suffix).strip()
        rows.append(f"- [{title}](#research-{research_id}) {suffix}".rstrip())
        if len(rows) >= max_items:
            break
    if not rows:
        return "\n".join(lines[: max_items + 1])
    total_match = re.search(r"\((\d+)\s+items?\)", lines[0], re.IGNORECASE)
    total = int(total_match.group(1)) if total_match else len(rows)
    if total > len(rows):
        rows.append(f"- ...and {total - len(rows)} more research reports")
    return "\n".join([lines[0], *rows])


def _skill_listing_row(line: str) -> tuple[str, str | None, str | None, str | None] | None:
    """Parse legacy bold skill row; monotonic closer searches."""
    if not line.startswith("-"):
        return None
    cursor = 1
    if cursor >= len(line) or not line[cursor].isspace():
        return None
    while cursor < len(line) and line[cursor].isspace():
        cursor += 1
    if not line.startswith("**", cursor):
        return None
    name_start = cursor + 2
    closer = line.find("**", name_start)
    while closer >= 0:
        rest = closer + 2
        if rest == len(line):
            return line[name_start:closer], None, None, None
        if line[rest] == ":":
            description = line[rest + 1:].lstrip()
            return line[name_start:closer], None, None, description
        if line[rest].isspace():
            meta_start = rest
            while meta_start < len(line) and line[meta_start].isspace():
                meta_start += 1
            if meta_start < len(line) and line[meta_start] == "(":
                meta_end = line.find(")", meta_start + 1)
                while meta_end >= 0:
                    tail = meta_end + 1
                    if tail == len(line):
                        return line[name_start:closer], line[meta_start + 1:meta_end], None, None
                    if line[tail] == ":":
                        return (
                            line[name_start:closer],
                            line[meta_start + 1:meta_end],
                            None,
                            line[tail + 1:].lstrip(),
                        )
                    meta_end = line.find(")", meta_end + 1)
            elif line.startswith("[draft]", meta_start):
                tail = meta_start + len("[draft]")
                if tail == len(line):
                    return line[name_start:closer], None, "draft", None
                if tail < len(line) and line[tail] == ":":
                    return line[name_start:closer], None, "draft", line[tail + 1:].lstrip()
        closer = line.find("**", closer + 1)
    return None


def _skills_list_summary_from_tool_output(raw: str, max_items: int = 8) -> str:
    """Skill index visible without dumping full registry."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = raw[4:].strip() if raw.startswith("AI: ") else raw.strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    section = ""
    rows: list[tuple[str, str]] = []
    totals = {"Published": 0, "Drafts": 0}
    for line in lines:
        section_match = re.match(r"^##\s+(Published|Drafts)\b", line, re.IGNORECASE)
        if section_match:
            section = section_match.group(1).title()
            continue
        if not line.startswith("-"):
            continue
        label = section or "Skills"
        if label in totals:
            totals[label] += 1
        parsed_row = _skill_listing_row(line)
        if parsed_row is not None:
            raw_name, parenthesized_meta, draft_meta, _description = parsed_row
            name = re.sub(r"\s+", " ", raw_name).strip()
            meta = re.sub(r"\s+", " ", (parenthesized_meta or draft_meta or label).strip())
            rows.append((label, f"- [{name}](#skill-{quote(name, safe='')}) ({meta})"))
        else:
            rows.append((label, line[:96].rstrip() + ("..." if len(line) > 96 else "")))

    if not rows:
        clipped = lines[:max_items]
        if len(lines) > len(clipped):
            clipped.append("- ...and more skills")
        return "Available skills:\n" + "\n".join(clipped)

    shown = rows[:max_items]
    total = len(rows)
    heading_bits = []
    if totals["Published"]:
        heading_bits.append(f"{totals['Published']} published")
    if totals["Drafts"]:
        heading_bits.append(f"{totals['Drafts']} drafts")
    heading = "Available skills"
    if heading_bits:
        heading += f" ({', '.join(heading_bits)})"
    out = [heading + ":"]
    current = ""
    for label, row in shown:
        if label != current:
            out.append(f"## {label}")
            current = label
        out.append(row)
    if total > len(shown):
        out.append(
            f"...and {total - len(shown)} more skills. Open Skills to browse all."
        )
    return "\n".join(out)


def _calendar_detail_requested(text: str) -> bool:
    """Whether calendar listing answer keeps event details."""
    t = (text or "").lower()
    if not re.search(r"\b(calendar|event|events|schedule|appointment|appointments)\b", t):
        return False
    return bool(
        re.search(
            r"\b(description|descriptions|detail|details|note|notes|passphrase|phrase|where|location|agenda|about)\b",
            t,
        )
    )


def _calendar_listing_row(line: str) -> tuple[str, str, str, str] | None:
    """Parse calendar row; one pass over delimiters."""
    cursor = 0
    while cursor < len(line) and line[cursor].isspace():
        cursor += 1
    if cursor >= len(line) or line[cursor] != "-":
        return None
    cursor += 1
    if cursor >= len(line) or not line[cursor].isspace():
        return None
    while cursor < len(line) and line[cursor].isspace():
        cursor += 1
    when_start = cursor
    colon = line.find(":", when_start + 1)
    marker_from = when_start
    while colon >= 0:
        spacing = colon + 1
        if spacing < len(line) and line[spacing].isspace():
            while spacing < len(line) and line[spacing].isspace():
                spacing += 1
            if spacing < len(line) and line[spacing] == "[":
                title_start = spacing + 1
                marker = line.find("](#event-", max(title_start, marker_from))
                while marker >= 0:
                    identifier_start = marker + len("](#event-")
                    close = line.find(")", identifier_start)
                    if close > identifier_start:
                        return (
                            line[when_start:colon],
                            line[title_start:marker],
                            line[identifier_start:close],
                            line[close + 1:],
                        )
                    marker = line.find("](#event-", marker + 1)
                marker_from = len(line)
        colon = line.find(":", colon + 1)
    return None


def _calendar_list_summary_from_tool_output(
    raw: str,
    max_items: int = 20,
    include_details: bool = False,
    user_text: str = "",
) -> str:
    """find_tasks agenda output for chat, no LLM pass."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = raw[4:].strip() if raw.startswith("AI: ") else raw.strip()
    if re.search(r"\bno (?:tasks or )?events between\b", text, re.IGNORECASE):
        query = str(user_text or "").lower()
        if re.search(r"\btoday(?:'?s)?\b", query):
            return "You have no events today."
        if re.search(r"\btomorrow(?:'?s)?\b", query):
            return "You have no events tomorrow."
        return text.splitlines()[0]

    from core.timefmt import label_date_short, label_time

    def format_when(value: str) -> str:
        raw_when = re.sub(r"\s+", " ", value or "").strip()
        all_day_match = re.match(r"^(\d{4}-\d{2}-\d{2})\s*\(all day\)$", raw_when, re.IGNORECASE)
        if all_day_match:
            try:
                parsed = datetime.fromisoformat(all_day_match.group(1))
                return f"{label_date_short(parsed.date())} · All day"
            except ValueError:
                return raw_when

        parts = re.split(r"\s*->\s*", raw_when, maxsplit=1)
        if len(parts) != 2:
            return raw_when
        try:
            start = datetime.fromisoformat(parts[0].replace("Z", "+00:00"))
            end = datetime.fromisoformat(parts[1].replace("Z", "+00:00"))
            if start.tzinfo is not None:
                from src.settings.user_time import user_timezone
                start = start.astimezone(user_timezone())
                end = end.astimezone(user_timezone())
        except (TypeError, ValueError):
            return raw_when

        def time_label(dt: datetime) -> str:
            return label_time(dt, zone=dt.tzinfo or timezone.utc)

        start_date = label_date_short(start.date())
        if start.date() == end.date():
            return f"{start_date}, {time_label(start)}–{time_label(end)}"
        end_date = label_date_short(end.date())
        return f"{start_date}, {time_label(start)}–{end_date}, {time_label(end)}"

    items: list[str] = []
    current_item_idx = -1
    for line in text.splitlines():
        anchor = "event"
        if "](#event-" not in line and "](#todo-" in line:
            line, anchor = line.replace("](#todo-", "](#event-"), "todo"
        parsed_row = _calendar_listing_row(line)
        if parsed_row is None:
            if include_details and current_item_idx >= 0:
                detail = re.sub(r"\s+", " ", line).strip()
                if detail and not detail.startswith("-"):
                    items[current_item_idx] = f"{items[current_item_idx]} — {detail}"
            continue
        raw_when, raw_title, raw_event_id, raw_suffix = parsed_row
        when = re.sub(r"\s+", " ", raw_when).strip()
        title = re.sub(r"\s+", " ", raw_title).strip()
        event_id = raw_event_id.strip()
        suffix = re.sub(r"\s+", " ", raw_suffix).strip()
        label = f"[{title}](#{anchor}-{event_id}) — {format_when(when)}"
        if suffix:
            label += f" {suffix}"
        items.append(label)
        current_item_idx = len(items) - 1
    if not items:
        return ""

    total_match = re.search(r"Found\s+(\d+)\s+(?:event|item)", text, re.IGNORECASE)
    total = int(total_match.group(1)) if total_match else len(items)
    lines = [f"I found {total} calendar item{'s' if total != 1 else ''} in that range:"]
    shown = items[:max_items]
    hidden = items[max_items:]
    lines.extend(f"- {item}" for item in shown)
    if hidden:
        hidden_text = "\n".join(f"- {item}" for item in hidden)
        hidden_id = hashlib.sha1(hidden_text.encode("utf-8")).hexdigest()[:12]
        lines.append(
            f"<!-- ody-more-events:{hidden_id}\n{hidden_text}\n-->\n"
            f"[...and {len(hidden)} more events](#events-more-{hidden_id})"
        )
    elif total > len(items):
        lines.append(f"...and {total - len(items)} more events")
    return "\n".join(lines)


def _calendar_bounds_for_prompt(text: str, *, today: Any = None) -> Optional[tuple[str, str]]:
    from datetime import date, datetime, timedelta

    if today is None:
        try:
            from core.timefmt import user_today
            today_date = user_today()
        except Exception:
            today_date = date.today()
    elif isinstance(today, datetime):
        today_date = today.date()
    elif isinstance(today, date):
        today_date = today
    else:
        today_date = datetime.strptime(str(today)[:10], "%Y-%m-%d").date()

    q = re.sub(r"\s+", " ", str(text or "").lower()).strip()
    q = re.sub(r"\btodays\b", "today's", q)
    q = re.sub(r"\btomorrows\b", "tomorrow's", q)
    if not q:
        return None
    if re.search(r"\btoday\b", q) and re.search(r"\btomorrow\b", q):
        return today_date.isoformat(), (today_date + timedelta(days=2)).isoformat()
    if re.search(r"\btoday\b|\btonight\b", q):
        return today_date.isoformat(), (today_date + timedelta(days=1)).isoformat()
    if re.search(r"\btomorrow\b", q):
        day = today_date + timedelta(days=1)
        return day.isoformat(), (day + timedelta(days=1)).isoformat()
    if re.search(r"\b(?:latest|upcoming|coming up|next events?|next appointments?)\b", q):
        return today_date.isoformat(), (today_date + timedelta(days=14)).isoformat()
    month_names = {
        "january": 1, "february": 2, "march": 3, "april": 4,
        "may": 5, "june": 6, "july": 7, "august": 8,
        "september": 9, "october": 10, "november": 11, "december": 12,
    }
    for name, month in month_names.items():
        if re.search(rf"\b{name}\b", q):
            year_match = re.search(r"\b(20\d{2})\b", q)
            year = int(year_match.group(1)) if year_match else today_date.year
            start = date(year, month, 1)
            end = date(year + (1 if month == 12 else 0), 1 if month == 12 else month + 1, 1)
            return start.isoformat(), end.isoformat()
    if re.search(r"\b(?:recurring|repeat(?:ing)?|trash|travel)\b", q):
        return today_date.isoformat(), (today_date + timedelta(days=365)).isoformat()
    return today_date.isoformat(), (today_date + timedelta(days=30)).isoformat()


def _web_fetch_summary_from_tool_output(raw: str) -> str:
    """Bounded answer from web_fetch output for simple URL fetches."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    lines = [line.rstrip() for line in raw.strip().splitlines()]
    title = ""
    source = ""
    body_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if not title and stripped.startswith("#"):
            title = stripped.lstrip("#").strip()
            continue
        if stripped.lower().startswith("source:"):
            source = stripped.split(":", 1)[1].strip()
            continue
        body_lines.append(stripped)
    body = re.sub(r"\s+", " ", " ".join(body_lines)).strip()
    if len(body) > 600:
        body = body[:600].rstrip() + "..."
    if title and source:
        return f"{title}\nSource: {source}" + (f"\n\n{body}" if body else "")
    if title:
        return title + (f"\n\n{body}" if body else "")
    return body[:700] if body else ""


def _approved_result_line(output: Any) -> str:
    """First line of approved call's result, or "Done."."""
    for raw in str(output or "").splitlines():
        line = raw.strip()
        if line and not set(line) <= set("=-*_#|`"):
            return line if len(line) <= 400 else line[:399].rstrip() + "\u2026"
    return "Done."


def _ody_qwen_terminal_tool_summary(tool_event: dict[str, Any], user_text: str = "") -> str:
    """Deterministic user-facing answer for safely renderable tools."""
    tool_name = _resolved_tool_event_name(tool_event)
    output = str(tool_event.get("output") or "")
    command = str(tool_event.get("command") or "")
    action = ""
    try:
        args = json.loads(command or "{}")
        if isinstance(args, dict):
            action = str(args.get("action") or "").lower()
    except Exception:
        action = command.strip().splitlines()[0].lower()

    if tool_name == "find_tasks" and action in CALENDAR_AGENDA_ACTIONS:
        return _calendar_list_summary_from_tool_output(output, user_text=user_text)
    if tool_name == "manage_memory" and action in {"list", "index"}:
        return _memory_list_summary_from_tool_output(output)
    if tool_name == "manage_memory" and action in {"search", "find", "get", "read"}:
        return _registry_list_summary_from_tool_output(output)
    if tool_name == "manage_memory" and action in {"add", "save", "edit", "update", "delete"}:
        return output.removeprefix("AI: ").strip()
    if tool_name == "manage_documents" and action in {"list", "search", "find"}:
        return _document_list_summary_from_tool_output(output)
    if tool_name == "manage_documents" and action in {"read", "view", "open", "get"}:
        return _document_read_summary_from_tool_output(output)
    if tool_name == "manage_documents" and action in {"delete", "remove"}:
        return output.removeprefix("AI: ").strip()
    if tool_name == "create_document":
        title = command.strip().splitlines()[0].strip() if command.strip() else ""
        if title:
            return f"Created document {title}."
        return output.removeprefix("AI: ").strip()
    if tool_name in {"update_document", "edit_document"}:
        lowered = output.lower()
        if "document updated" in lowered or "edit applied" in lowered or "updated" in lowered:
            if _contains_email_draft_headers(command):
                return "Updated the active email draft."
            return "Updated the active document."
        return output.removeprefix("AI: ").strip()
    if tool_name in {"list_sessions", "search_chats"}:
        return _session_list_summary_from_tool_output(output)
    if tool_name == "manage_research":
        return _research_list_summary_from_tool_output(output)
    if tool_name == "find_entities":
        return _registry_list_summary_from_tool_output(output)
    if (tool_name, action) in {("save_automation", "create"), ("save_automation", "edit"),
                               ("control_automation", "delete"), ("control_automation", "pause"),
                               ("control_automation", "resume")} or tool_name == "automation_settings":
        return output.removeprefix("AI: ").strip()
    if tool_name == "manage_skills" and action in {"list", "index"}:
        return _skills_list_summary_from_tool_output(output)
    if tool_name in {"list_emails", "mcp__email__list_emails"}:
        if _email_count_requested(user_text):
            total_match = re.search(r"Found\s+(\d+)\s+email", output, re.IGNORECASE)
            if total_match:
                count = int(total_match.group(1))
                scope = " last week" if re.search(r"\blast\s+week\b", user_text or "", re.IGNORECASE) else ""
                return f"You have {count} email{'s' if count != 1 else ''}{scope}."
        if user_text and not _email_direct_listing_requested(user_text):
            return ""
        return _email_list_summary_from_tool_output(
            output,
            attachments_only=_email_attachment_list_requested(user_text),
            unread_requested=bool(re.search(r"\bunread\b", user_text or "", re.IGNORECASE))
            or bool(re.search(r'"unread_only"\s*:\s*true', command, re.IGNORECASE)),
        )
    if tool_name in {"search_emails", "mcp__email__search_emails"}:
        if user_text and not _email_direct_listing_requested(user_text):
            return ""
        return _email_list_summary_from_tool_output(
            output,
            attachments_only=_email_attachment_list_requested(user_text),
        )
    if tool_name in {"list_email_accounts", "mcp__email__list_email_accounts"}:
        return _email_accounts_summary_from_tool_output(output)
    if tool_name in {"read_email", "mcp__email__read_email"}:
        return _email_read_summary_from_tool_output(output)
    if tool_name in {"download_attachment", "mcp__email__download_attachment"}:
        return _email_attachment_summary_from_tool_output(output)
    if tool_name in {"scan_email_unsubscribes", "mcp__email__scan_email_unsubscribes"}:
        lowered = output.lower()
        if "failed" not in lowered and "error" not in lowered:
            return output.strip()
    if tool_name in {"unsubscribe_email", "mcp__email__unsubscribe_email"}:
        lowered = output.lower()
        if "failed" not in lowered and "error" not in lowered:
            return output.strip()
    if tool_name == "web_fetch":
        return _web_fetch_summary_from_tool_output(output)
    if tool_name == "web_search":
        return ""
    if tool_name in {"send_email", "mcp__email__send_email"}:
        lowered = output.lower()
        if "draft staged" in lowered or "nothing has been sent" in lowered:
            return "Draft staged for approval. Nothing has been sent yet."
        if "sent" in lowered:
            return "Email sent."
    if tool_name in {"draft_email", "mcp__email__draft_email", "draft_email_reply", "mcp__email__draft_email_reply"}:
        if re.search(r"\bcreated\b.+\b(?:email|reply|compose)\s+draft\b", output, re.IGNORECASE):
            return "Created an email draft document for review."
    if tool_name in {"reply_to_email", "mcp__email__reply_to_email"}:
        if "staged for approval" in output.lower():
            return "Reply staged for approval. Nothing has been sent yet."
        if "replied" in output.lower():
            return "Replied to the email."
    if tool_name in {"manage_email", "mcp__email__manage_email"}:
        lowered = output.lower()
        if "failed" not in lowered and "error" not in lowered:
            return output.strip()
    if tool_name == "ui_control":
        if (tool_event.get("held") or tool_event.get("unrunnable") or tool_event.get("blocked")
                or tool_event.get("error") or tool_event.get("exit_code") not in (None, 0)):
            return ""
        lowered_command = command.lower()
        if "open_panel" in lowered_command:
            panel = "panel"
            with contextlib.suppress(Exception):
                parsed = json.loads(command or "{}")
                if isinstance(parsed, dict):
                    panel = str(parsed.get("panel") or parsed.get("name") or panel)
            if panel == "panel":
                match = re.search(r"open_panel\s+([a-z_]+)", lowered_command)
                if match:
                    panel = match.group(1)
            return f"The {panel.replace('_', ' ')} panel is open."
        if any(token in lowered_command for token in ("set_theme", "create_theme", "set_layout", "toggle")):
            return output.removeprefix("AI: ").strip() or "Done."
    if tool_name in {
        "manage_settings",
        "manage_mcp",
        "manage_webhooks",
        "manage_bg_jobs",
    } and action == "list":
        return output.removeprefix("AI: ").strip()
    if tool_name == "host_shell":
        command = ""
        parsed = loads_or(command, {}, type=object)
        parsed = loads_or(str(tool_event.get("command") or ""), {}, type=object)
        if isinstance(parsed, dict):
            command = str(parsed.get("command") or parsed.get("cmd") or "").strip()
        body = output.strip()
        if command and body:
            return f"```bash\n$ {command}\n{body}\n```"
        if body:
            return body
    if tool_name == "bash" and _read_only_shell_command(command):
        shell_command = _tui_host_command_text(command)
        body = output.strip()
        if re.match(r"^\s*ls\b", shell_command, re.IGNORECASE):
            listing_names = []
            for line in body.splitlines():
                if re.match(r"^[bcdlps-][rwxStTs-]{9}\s", line.strip()):
                    parts = line.split(maxsplit=8)
                    if len(parts) == 9:
                        listing_names.append(parts[-1].split(" -> ", 1)[0])
            if listing_names and set(listing_names).issubset({".", ".."}):
                try:
                    argv = shlex.split(shell_command)
                except ValueError:
                    argv = []
                paths = [arg for arg in argv[1:] if not arg.startswith("-")]
                target = paths[-1] if paths else "The directory"
                return f"`{target}` is empty." if paths else "The directory is empty."
        if body:
            return f"```text\n{body}\n```"
    if tool_name in {"ls", "list_files"}:
        body = output.removeprefix("AI: ").strip()
        if body:
            return f"```text\n{body}\n```"
    if tool_name == "manage_models" and action in {"", "models"}:
        lines = output.removeprefix("AI: ").strip().splitlines()
        max_lines = 24
        if len(lines) > max_lines:
            lines = lines[:max_lines] + [
                f"... {len(lines) - max_lines} more models omitted; use the model picker or ask for a provider/model prefix."
            ]
        return "\n".join(lines).strip()
    return ""


def _tui_verified_coding_summary(tool_events: list[dict[str, Any]]) -> str:
    """Stable final summary from completed workspace tool events."""
    changed: list[str] = []
    verification: list[str] = []
    for event in tool_events or []:
        tool = _resolved_tool_event_name(event)
        raw = str(event.get("command") or "").strip()
        args = loads_or(raw, {})
        if tool in {"write_file", "edit_file", "apply_patch"}:
            path = str(args.get("path") or "").strip()
            if path and path not in changed and tool_result_is_successful(event):
                changed.append(path)
        if tool == "host_shell":
            command = str(
                event.get("requested_command")
                or args.get("command")
                or raw
            ).strip()
            if re.search(
                r"(?:pytest|npm\s+(?:run\s+)?test|make\s+test|go\s+test|cargo\s+test)",
                command,
                re.IGNORECASE,
            ):
                status = "passed" if event.get("exit_code") == 0 else "failed"
                verification.append(f"`{command}` {status}")
    lines = ["Done."]
    if changed:
        lines.extend(["", "Changed:", *[f"- `{path}`" for path in changed]])
    if verification:
        lines.extend(["", "Verification:", *[f"- {item}" for item in verification[-2:]]])
    return "\n".join(lines)


def _tui_coding_failure_summary(tool_events: list[dict[str, Any]]) -> str:
    """Coding turn that mutated files but never verified."""
    return (
        f"{_tui_verified_coding_summary(tool_events)}\n\n"
        "The model provider stopped before verification completed. "
        "Retry to continue from the current workspace state."
    )


def _latest_email_action_needs_followup(user_text: str, tool_records: list[dict]) -> bool:
    """True when list_emails only locates a requested action."""
    text = user_text or ""
    if not re.search(r"\b(?:latest|last|newest|most recent)\b", text, re.IGNORECASE):
        return False
    if not re.search(
        r"\b(?:open|read|show|display|view|draft|write|compose|reply|respond|send|archive|delete|trash|remove)\b",
        text,
        re.IGNORECASE,
    ):
        return False
    for record in tool_records or []:
        if record.get("tool_name") not in {"list_emails", "mcp__email__list_emails"}:
            continue
        result = record.get("result") or {}
        if tool_result_is_successful(result):
            return True
    return False
