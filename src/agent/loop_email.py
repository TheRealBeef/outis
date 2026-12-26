"""Agent loop email evidence: list/read summaries, title links, draft context."""

import html
import json
import re
from core.jsonutil import loads_or
from src.documents import email_draft
from datetime import datetime, timezone
from typing import Any, Dict, List
from src.constants import MANAGE_EMAIL_MESSAGE_ACTIONS
from src.trust.capabilities import tool_result_is_successful
from src.tools.types import ToolBlock
from src.tools.parsing import strip_angle_tags
from src.agent.loop_common import _resolved_tool_event_name


def _collapse_repeated_email_singletons(
    tool_blocks: list[ToolBlock],
) -> list[ToolBlock]:
    """Merge repeated manage_email calls (same action, folder, account) into one over all UIDs."""

    if len(tool_blocks) < 2:
        return tool_blocks
    if any(block.tool_type not in {"manage_email", "mcp__email__manage_email"} for block in tool_blocks):
        return tool_blocks

    parsed: list[dict[str, Any]] = []
    for block in tool_blocks:
        try:
            args = json.loads(block.content or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            return tool_blocks
        if not isinstance(args, dict) or args.get("all_unread"):
            return tool_blocks
        uids = args.get("uids")
        if isinstance(uids, (str, int)):
            uids = [uids]
        if not isinstance(uids, list) or not uids:
            return tool_blocks
        parsed.append({**args, "uids": [str(uid) for uid in uids]})

    keys = {
        (str(args.get("action") or ""), str(args.get("folder") or "INBOX"), str(args.get("account") or ""))
        for args in parsed
    }
    if len(keys) != 1:
        return tool_blocks
    action, folder, account = next(iter(keys))
    if action not in MANAGE_EMAIL_MESSAGE_ACTIONS:
        return tool_blocks
    merged: dict[str, Any] = {"action": action, "uids": [], "folder": folder}
    for args in parsed:
        merged["uids"].extend(uid for uid in args["uids"] if uid not in merged["uids"])
    if account:
        merged["account"] = account
    return [ToolBlock("mcp__email__manage_email", json.dumps(merged))]


def _email_list_summary_from_tool_output(
    raw: str,
    max_items: int = 10,
    *,
    attachments_only: bool = False,
    unread_requested: bool = False,
) -> str:
    """list_emails output for chat, no LLM pass."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    account_errors = bool(re.search(r"\[EMAIL ACCOUNT ERRORS:", raw, re.IGNORECASE))
    if account_errors and not re.search(r"^\s*\d+\.\s+\*\*", raw, re.MULTILINE):
        return (
            "I couldn't check the inbox because one or more email accounts are "
            "currently unavailable. No reliable empty-inbox result was returned."
        )
    if (not account_errors
            and re.search(r"\b(no emails?|found 0 email|0 email)\b", raw, re.IGNORECASE)):
        return "No emails found."

    parsed: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in raw.splitlines():
        m = re.match(r"^\s*\d+\.\s+\*\*(.*?)\*\*\s*$", line)
        if m:
            if current:
                parsed.append(current)
            current = {"subject": re.sub(r"\s+", " ", m.group(1)).strip()}
            continue
        if current is None:
            continue
        fm = re.match(r"^\s*From:\s*(.+?)\s*$", line)
        if fm:
            current["from"] = re.sub(r"\s+", " ", fm.group(1)).strip()
            continue
        dm = re.match(r"^\s*Date:\s*(.+?)\s*$", line)
        if dm:
            current["date"] = re.sub(r"\s+", " ", dm.group(1)).strip()
            continue
        um = re.match(r"^\s*UID:\s*(.+?)\s*$", line)
        if um:
            current["uid"] = re.sub(r"\s+", " ", um.group(1)).strip()
            continue
        am = re.match(r"^\s*Account:\s*(.+?)\s*$", line)
        if am:
            current["account"] = re.sub(r"\s+", " ", am.group(1)).strip()
            continue
        atm = re.match(r"^\s*Attachments?:\s*(.+?)\s*$", line, re.IGNORECASE)
        if atm:
            current["attachments"] = re.sub(r"\s+", " ", atm.group(1)).strip()
            continue
        sm = re.match(r"^\s*Summary:\s*(.+?)\s*$", line)
        if sm:
            current["summary"] = re.sub(r"\s+", " ", sm.group(1)).strip()
            continue
    if current:
        parsed.append(current)

    if attachments_only:
        parsed = [item for item in parsed if item.get("attachments")]

    if not parsed:
        if attachments_only:
            return "No emails with attachments found."
        return ""
    total_match = re.search(r"Found\s+(\d+)\s+email", raw, re.IGNORECASE)
    raw_total = int(total_match.group(1)) if total_match else len(parsed)
    total = len(parsed) if attachments_only else raw_total
    account_context = bool(re.search(r"\[EMAIL ACCOUNT CONTEXT:", raw))
    if unread_requested and account_context and not attachments_only:
        grouped: dict[str, list[dict[str, str]]] = {}
        for item in parsed:
            account = item.get("account") or "Mailbox"
            grouped.setdefault(account, []).append(item)
        lines = [f"You have {total} unread email{'s' if total != 1 else ''} across {len(grouped)} account{'s' if len(grouped) != 1 else ''}:"]
        display_limit = max_items if total > 20 else max(max_items, total)
        shown = 0
        for account, account_items in grouped.items():
            if shown >= display_limit:
                break
            lines.append("")
            lines.append(f"**{account} — {len(account_items)} unread**")
            for item in account_items:
                if shown >= display_limit:
                    break
                lines.append(f"- {_format_email_summary_item(item, include_account=False)}")
                shown += 1
        if total > shown:
            lines.append(f"- ...and {total - shown} more")
        return "\n".join(lines)
    if attachments_only:
        items = [_format_email_attachment_summary_item(item) for item in parsed[:max_items]]
        heading = (
            "Latest email with attachments:"
            if total == 1
            else f"Latest emails with attachments ({total}):"
        )
    else:
        items = [_format_email_summary_item(item) for item in parsed[:max_items]]
        heading = "Here is your latest email:" if total == 1 else f"Here are your emails ({total}):"
    lines = [heading]
    lines.extend(f"{idx}. {item}" for idx, item in enumerate(items, start=1))
    if total > len(items):
        lines.append(f"- ...and {total - len(items)} more")
    return "\n".join(lines)


def _format_email_summary_item(item: dict[str, str], *, include_account: bool = True) -> str:
    subject = item.get("subject") or "(no subject)"
    uid = str(item.get("uid") or "").strip()
    if uid:
        label = str(subject).replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
        subject = f"[{label}](#email-{uid})"
    parts = [subject]
    if item.get("from"):
        parts.append(f"from {item['from']}")
    if item.get("date"):
        parts.append(item["date"])
    if uid:
        parts.append(f"UID {uid}")
    text = " — ".join(parts)
    if include_account and item.get("account"):
        text += f"\n  Account: {item['account']}"
    if item.get("attachments"):
        text += f"\n  Attachments: {item['attachments']}"
    return text


def _email_subject_uid_pairs_from_tool_output(raw: str) -> list[tuple[str, str]]:
    """Subject/UID pairs from email list/search/read output."""
    if not isinstance(raw, str) or not raw.strip():
        return []
    pairs: list[tuple[str, str]] = []
    current_subject = ""
    current_uid = ""

    def flush_current() -> None:
        nonlocal current_subject, current_uid
        subject = re.sub(r"\s+", " ", current_subject or "").strip()
        uid = re.sub(r"\s+", " ", current_uid or "").strip()
        if subject and uid:
            pairs.append((subject, uid))
        current_subject = ""
        current_uid = ""

    for line in raw.splitlines():
        list_match = re.match(r"^\s*\d+\.\s+\*\*(.*?)\*\*\s*$", line)
        if list_match:
            flush_current()
            current_subject = list_match.group(1).strip()
            continue
        subject_match = re.match(r"^\s*\*\*Subject:\*\*\s*(.*?)\s*$", line)
        if subject_match:
            flush_current()
            current_subject = subject_match.group(1).strip()
            continue
        uid_match = re.match(r"^\s*(?:\*\*)?UID(?:\*\*)?:\s*(.+?)\s*$", line)
        if uid_match:
            current_uid = uid_match.group(1).strip()
            continue
    flush_current()
    return pairs


def _linkify_email_titles_from_tool_events(answer: str, tool_events: list[dict[str, Any]]) -> str:
    """Add #email links to synthesized answers from latest email tool data."""
    text = str(answer or "")
    if not text.strip() or not tool_events:
        return text
    subject_to_uid: dict[str, str] = {}
    for event in tool_events or []:
        if _resolved_tool_event_name(event) not in {
            "list_emails",
            "mcp__email__list_emails",
            "search_emails",
            "mcp__email__search_emails",
            "read_email",
            "mcp__email__read_email",
        }:
            continue
        if not tool_result_is_successful(event):
            continue
        for subject, uid in _email_subject_uid_pairs_from_tool_output(event.get("output") or ""):
            if len(subject.strip()) < 3:
                continue
            subject_to_uid.setdefault(subject, uid)
    if not subject_to_uid:
        return text

    subjects = sorted(subject_to_uid, key=len, reverse=True)
    linked_lines: list[str] = []
    for line in text.splitlines():
        if "#email-" in line:
            linked_lines.append(line)
            continue
        updated = line
        for subject in subjects:
            if subject not in updated:
                continue
            uid = subject_to_uid[subject]
            label = subject.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
            link = f"[{label}](#email-{uid})"
            bold_pattern = re.compile(rf"\*\*{re.escape(subject)}\*\*")
            if bold_pattern.search(updated):
                updated = bold_pattern.sub(f"**{link}**", updated, count=1)
                break
            updated = updated.replace(subject, link, 1)
            break
        linked_lines.append(updated)
    return "\n".join(linked_lines)


def _friendly_email_date(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    from core.timefmt import label_date_short, label_time, to_user
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = to_user(parsed)
    except Exception:
        try:
            parsed = datetime.fromisoformat(text[:19])
        except Exception:
            return text
    return f"{label_date_short(parsed.date())}, {label_time(parsed, zone=parsed.tzinfo or timezone.utc)}"


def _strip_terminal_delimited_value(
    text: str,
    opener: str,
    closer: str,
    *,
    required: str = "",
    allow_empty: bool = False,
) -> str:
    """Drop one flat terminal ``opener...closer`` region, O(n)."""
    trimmed = text.rstrip()
    if not trimmed.endswith(closer):
        return text
    previous_closer = trimmed.rfind(closer, 0, len(trimmed) - len(closer))
    opener_at = trimmed.find(opener, previous_closer + len(closer))
    if opener_at < 0:
        return text
    inner = trimmed[opener_at + len(opener):-len(closer)]
    if (not allow_empty and not inner) or (required and required not in inner):
        return text
    return trimmed[:opener_at].rstrip()


def _email_sender_name(value: str) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if not text:
        return ""
    text = _strip_terminal_delimited_value(text, "(", ")", required="@").strip()
    text = _strip_terminal_delimited_value(text, "<", ">", allow_empty=True).strip()
    return text or str(value or "").strip()


def _email_account_label(value: str) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if not text:
        return ""
    return _strip_terminal_delimited_value(text, "<", ">").strip() or text


def _format_email_attachment_summary_item(item: dict[str, str]) -> str:
    subject = item.get("subject") or "(no subject)"
    uid = str(item.get("uid") or "").strip()
    if uid:
        label = str(subject).replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
        subject = f"[{label}](#email-{uid})"

    meta: list[str] = []
    sender = _email_sender_name(item.get("from") or "")
    if sender:
        meta.append(sender)
    friendly_date = _friendly_email_date(item.get("date") or "")
    if friendly_date:
        meta.append(friendly_date)
    account = _email_account_label(item.get("account") or "")
    if account:
        meta.append(account)

    files = [
        part.strip()
        for part in str(item.get("attachments") or "").split(",")
        if part.strip()
    ]
    file_text = ", ".join(f"`{name}`" for name in files) if files else "`attachment`"
    suffix = f" — {' — '.join(meta)}" if meta else ""
    return f"{subject}{suffix}\n   Files: {file_text}"


def _email_attachment_list_requested(user_text: str) -> bool:
    text = str(user_text or "")
    return bool(re.search(r"\battachments?\b|\battached\b|\bpdfs?\b|\bfiles?\b", text, re.IGNORECASE))


def _email_read_summary_from_tool_output(raw: str) -> str:
    """read_email output for chat, no second LLM round."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    subject = from_ = date = uid = ""
    body_lines: list[str] = []
    in_body = False
    for line in raw.splitlines():
        if line.strip() == "---":
            in_body = True
            continue
        if in_body:
            body_lines.append(line)
            continue
        m = re.match(r"^\*\*Subject:\*\*\s*(.*)$", line)
        if m:
            subject = re.sub(r"\s+", " ", m.group(1)).strip()
            continue
        m = re.match(r"^\*\*From:\*\*\s*(.*)$", line)
        if m:
            from_ = re.sub(r"\s+", " ", m.group(1)).strip()
            continue
        m = re.match(r"^\*\*Date:\*\*\s*(.*)$", line)
        if m:
            date = re.sub(r"\s+", " ", m.group(1)).strip()
            continue
        m = re.match(r"^\*\*UID:\*\*\s*(.*)$", line)
        if m:
            uid = re.sub(r"\s+", " ", m.group(1)).strip()
            continue
    if not any((subject, from_, date, uid, body_lines)):
        return ""
    lines = [f"Email: {subject or '(no subject)'}"]
    meta = []
    if from_:
        meta.append(f"From: {from_}")
    if date:
        meta.append(f"Date: {date}")
    if uid:
        meta.append(f"UID: {uid}")
    lines.extend(meta)
    body = "\n".join(body_lines).strip()
    if body:
        cleaned_lines = []
        skipping_headers = True
        for body_line in body.splitlines():
            stripped = body_line.strip()
            if skipping_headers and (
                not stripped
                or re.match(
                    r"^(?:From|To|Cc|Bcc|Subject|Message-ID|In-Reply-To|References|Date):\s*",
                    stripped,
                    re.IGNORECASE,
                )
            ):
                continue
            skipping_headers = False
            cleaned_lines.append(body_line)
        body = "\n".join(cleaned_lines).strip()
    if body:
        if len(body) > 1200:
            body = body[:1200].rstrip() + "\n..."
        lines.append("")
        lines.append(body)
    return "\n".join(lines)


def _email_attachment_summary_from_tool_output(raw: str) -> str:
    """download_attachment output for chat, no second LLM round."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    if raw.strip().lower().startswith("error:"):
        return raw.strip()

    filename = path = size = ""
    content_lines: list[str] = []
    in_content = False
    for line in raw.splitlines():
        if in_content:
            content_lines.append(line)
            continue
        m = re.match(r"^Attachment downloaded to:\s*`?(.+?)`?\s*$", line)
        if m:
            path = m.group(1).strip()
            continue
        m = re.match(r"^Filename:\s*(.+?)\s*$", line)
        if m:
            filename = m.group(1).strip()
            continue
        m = re.match(r"^Size:\s*(.+?)\s*$", line)
        if m:
            size = m.group(1).strip()
            continue
        if line.strip() == "Content:":
            in_content = True
            continue

    lines = []
    if filename:
        lines.append(f"Attachment: {filename}")
    if size:
        lines.append(f"Size: {size}")
    content = "\n".join(content_lines).strip()
    if content:
        if len(content) > 1600:
            content = content[:1600].rstrip() + "\n..."
        if lines:
            lines.append("")
        lines.append(content)
    elif path:
        lines.append(f"Downloaded to: {path}")
    return "\n".join(lines).strip()


def _email_read_summaries_from_tool_events(tool_events: list[dict[str, Any]]) -> list[str]:
    summaries: list[str] = []
    for event in tool_events or []:
        if _resolved_tool_event_name(event) not in {"read_email", "mcp__email__read_email"}:
            continue
        if not tool_result_is_successful(event):
            continue
        summary = _email_read_summary_from_tool_output(event.get("output") or "")
        if summary:
            summaries.append(summary)
    return summaries


def _strip_horizontal_space_before_lf(text: str) -> str:
    """Drop spaces/tabs before LF without failed suffix retries."""
    out = []
    pos = 0
    while (newline := text.find("\n", pos)) >= 0:
        trim_at = newline
        while trim_at > pos and text[trim_at - 1] in " \t":
            trim_at -= 1
        out.append(text[pos:trim_at])
        out.append("\n")
        pos = newline + 1
    out.append(text[pos:])
    return "".join(out)


def _email_read_evidence_from_tool_output(raw: str, *, max_body_chars: int = 6000) -> str:
    """Bounded plain-text evidence for final email lookup synthesis."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = raw.strip()
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(?:p|div|li|tr|h[1-6])\s*>", "\n", text, flags=re.IGNORECASE)
    text = strip_angle_tags(text)
    text = html.unescape(text)
    text = _strip_horizontal_space_before_lf(text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > max_body_chars:
        text = text[:max_body_chars].rstrip() + "\n[...email truncated]"
    return text


def _email_lookup_request_from_messages(messages: list[dict], last_user: str) -> str:
    """Latest request, previous user turn before it as context (no wording test)."""
    current = str(last_user or "").strip()
    skipped = False
    for message in reversed(messages or []):
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        metadata = message.get("metadata")
        if isinstance(metadata, dict) and metadata.get("trusted") is False:
            continue
        content = message.get("content")
        candidate = content.strip() if isinstance(content, str) else ""
        if not skipped and candidate == current:
            skipped = True
            continue
        if candidate and candidate != current:
            return f"{candidate}\n{current}".strip() if current else candidate
        break
    return current


def _email_fact_lookup_requested(user_text: str) -> bool:
    """Fact extraction from mail vs displaying the email."""
    text = str(user_text or "").strip()
    if not text:
        return False
    if re.search(
        r"\b(?:open|show|display|read)\b.{0,24}\b(?:email|message|thread|it|them)\b",
        text,
        re.IGNORECASE,
    ):
        return False
    return bool(re.search(
        r"\b(?:find|locate|which|where|what|when|who|how much|address|amount|date|deadline|"
        r"reservation|invoice|receipt|property|contract|attachment|said|say|mention|contained?)\b",
        text,
        re.IGNORECASE,
    ))


_EMAIL_TERMINAL_ACTION_TOOLS = {
    "draft_email",
    "mcp__email__draft_email",
    "draft_email_reply",
    "mcp__email__draft_email_reply",
    "send_email",
    "mcp__email__send_email",
    "reply_to_email",
    "mcp__email__reply_to_email",
}


def _email_lookup_needs_post_synthesis(
    user_text: str,
    tool_events: list[dict[str, Any]],
) -> bool:
    """Skip redundant lookup synthesis after completed email action."""
    if not _email_fact_lookup_requested(user_text):
        return False
    return not any(
        _resolved_tool_event_name(event) in _EMAIL_TERMINAL_ACTION_TOOLS
        and tool_result_is_successful(event)
        for event in (tool_events or [])
    )


def _email_attachment_summaries_from_tool_events(tool_events: list[dict[str, Any]]) -> list[str]:
    summaries: list[str] = []
    for event in tool_events or []:
        if _resolved_tool_event_name(event) not in {"download_attachment", "mcp__email__download_attachment"}:
            continue
        if not tool_result_is_successful(event):
            continue
        summary = _email_attachment_summary_from_tool_output(event.get("output") or "")
        if summary:
            summaries.append(summary)
    return summaries


def _email_compact_summary_from_read_summaries(summaries: list[str], user_text: str = "") -> str:
    items: list[dict[str, str]] = []
    for summary in summaries:
        lines = summary.splitlines()
        subject = from_ = date = uid = ""
        body_start = 0
        for idx, line in enumerate(lines):
            if line.startswith("Email: "):
                subject = line.removeprefix("Email: ").strip()
            elif line.startswith("From: "):
                from_ = line.removeprefix("From: ").strip()
            elif line.startswith("Date: "):
                date = line.removeprefix("Date: ").strip()
            elif line.startswith("UID: "):
                uid = line.removeprefix("UID: ").strip()
            elif not line.strip():
                body_start = idx + 1
                break
        body = "\n".join(lines[body_start:]).strip() if body_start else ""
        body = re.sub(r"\s+", " ", body).strip()
        body = re.sub(r"(?i)\bplease capture the action, deadline, and owner if present\..*?$", "", body).strip()
        body = re.sub(r"(?i)\breference item \d+ in the follow-up notes\.", "", body).strip()
        body = re.sub(r"\s+", " ", body).strip()
        if len(body) > 180:
            body = body[:180].rsplit(" ", 1)[0].rstrip() + "..."
        items.append({
            "subject": subject or "(no subject)",
            "from": from_,
            "date": date,
            "uid": uid,
            "body": body,
        })
    if not items:
        return ""
    noun = "emails" if len(items) != 1 else "email"
    scope = "latest "
    if re.search(r"\blast\s+week\b", user_text or "", re.IGNORECASE):
        scope = "last week's "
    elif re.search(r"\blast\s+month\b", user_text or "", re.IGNORECASE):
        scope = "last month's "
    elif re.search(r"\blast\s+year\b", user_text or "", re.IGNORECASE):
        scope = "last year's "
    lines = [f"Summary of your {scope}{noun}:"]
    for item in items:
        subject = item["subject"]
        uid = item.get("uid", "").strip()
        title = f"[{subject}](#email-{uid})" if uid else subject
        meta = []
        if item.get("from"):
            meta.append(f"from {item['from']}")
        if item.get("date"):
            meta.append(item["date"])
        prefix = " -- ".join(meta)
        body = item.get("body") or "No body text was returned."
        if prefix:
            lines.append(f"- {title} -- {prefix}: {body}")
        else:
            lines.append(f"- {title}: {body}")
    return "\n".join(lines)


def _email_summary_requested(text: str) -> bool:
    return bool(re.search(r"\b(?:summari[sz]e|summary|tldr|recap|brief|rundown)\b", str(text or ""), re.IGNORECASE))


def _email_count_requested(text: str) -> bool:
    return bool(re.search(r"\b(?:how\s+many|count|number\s+of|total)\b.{0,60}\b(?:emails?|messages?|mail)\b|\b(?:emails?|messages?|mail)\b.{0,60}\b(?:how\s+many|count|number\s+of|total)\b", str(text or ""), re.IGNORECASE))


def _email_direct_listing_requested(text: str) -> bool:
    q = str(text or "").strip().lower()
    if not q:
        return False
    if _email_summary_requested(q) or _email_count_requested(q):
        return False
    if re.search(r"\b(?:urgent|important|priority|spam|junk|phishing|unsubscribe|attachment\s+content|what\s+does|what\s+did|say|said|says)\b", q):
        return False
    return bool(
        re.search(r"\b(?:show|list|display|view)\b.{0,50}\b(?:my\s+)?(?:inbox|emails?|mail|messages)\b", q)
        or re.search(r"\b(?:what(?:'s|\s+is|\s+are)?|check)\b.{0,30}\b(?:my\s+)?(?:inbox|emails?|mail|messages)\b", q)
        or re.search(r"\b(?:latest|newest|recent|last\s+\d+)\s+(?:emails?|messages|mail)\b", q)
        or re.search(r"\b(?:emails?|messages|mail)\s+(?:from\s+)?(?:today|yesterday|last\s+week|last\s+month|last\s+year)\b", q)
    )


def _email_urgent_summary_from_read_summaries(summaries: list[str]) -> str:
    items: list[dict[str, str | int]] = []
    for summary in summaries:
        lines = summary.splitlines()
        subject = from_ = date = uid = ""
        body_start = 0
        for idx, line in enumerate(lines):
            if line.startswith("Email: "):
                subject = line.removeprefix("Email: ").strip()
            elif line.startswith("From: "):
                from_ = line.removeprefix("From: ").strip()
            elif line.startswith("Date: "):
                date = line.removeprefix("Date: ").strip()
            elif line.startswith("UID: "):
                uid = line.removeprefix("UID: ").strip()
            elif not line.strip():
                body_start = idx + 1
                break
        body = "\n".join(lines[body_start:]).strip() if body_start else ""
        haystack = f"{subject}\n{body}".lower()
        score = 0
        reasons: list[str] = []
        if re.search(r"\bdeadline\b|\btomorrow\b|\bby\s+\d{1,2}:?\d{0,2}\b", haystack):
            score += 40
            reasons.append("has a deadline")
        if re.search(r"\baction needed\b|\bplease review\b|\bsend\b|\bconfirm\b", haystack):
            score += 30
            reasons.append("asks for action")
        if re.search(r"\bbefore sending\b|\bsanity-check\b|\bwider team\b", haystack):
            score += 25
            reasons.append("blocks an outbound send")
        if re.search(r"\bchanged\b|\blatest version\b|\bnumbers\b", haystack):
            score += 15
            reasons.append("may affect dependent work")
        if not reasons:
            reasons.append("needs follow-up")
        items.append({
            "subject": subject or "(no subject)",
            "from": from_,
            "date": date,
            "uid": uid,
            "score": score,
            "reason": "; ".join(dict.fromkeys(reasons)),
        })
    if not items:
        return ""
    items.sort(key=lambda item: int(item.get("score") or 0), reverse=True)
    lines = ["Most urgent emails I found:"]
    for idx, item in enumerate(items, start=1):
        subject = str(item.get("subject") or "(no subject)")
        uid = str(item.get("uid") or "").strip()
        title = f"[{subject}](#email-{uid})" if uid else subject
        meta = []
        if item.get("from"):
            meta.append(f"from {item['from']}")
        if item.get("date"):
            meta.append(str(item["date"]))
        if item.get("reason"):
            meta.append(str(item["reason"]))
        lines.append(f"{idx}. {title} — " + " — ".join(meta))
    return "\n".join(lines)


def _email_accounts_summary_from_tool_output(raw: str, max_items: int = 8) -> str:
    """list_email_accounts output, no second model round."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = raw[4:].strip() if raw.startswith("AI: ") else raw.strip()
    rows: list[str] = []
    current = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m = re.match(r"^-\s+\*\*(.*?)\*\*(.*)$", stripped)
        if m:
            if current:
                rows.append(current)
                if len(rows) >= max_items:
                    break
            current = re.sub(r"\s+", " ", (m.group(1) + m.group(2)).strip())
            continue
        if current and stripped.lower().startswith("email:"):
            email = stripped.split(":", 1)[1].strip()
            if email and email not in current:
                current = f"{current} <{email}>"
    if current and len(rows) < max_items:
        rows.append(current)
    if not rows:
        return text.splitlines()[0] if text else ""
    total_match = re.search(r"Found\s+(\d+)\s+email account", text, re.IGNORECASE)
    total = int(total_match.group(1)) if total_match else len(rows)
    lines = [f"Email accounts ({total}):"]
    lines.extend(f"- {row}" for row in rows)
    if total > len(rows):
        lines.append(f"- ...and {total - len(rows)} more")
    return "\n".join(lines)


_EMAIL_CONTEXT_TOOL_NAMES = {
    "mcp__email__list_emails",
    "mcp__email__read_email",
    "mcp__email__download_attachment",
        "mcp__email__search_emails",
        "mcp__email__scan_spam",
        "mcp__email__list_email_accounts",
        "mcp__email__manage_email",
    "mcp__email__reply_to_email",
    "mcp__email__draft_email",
    "mcp__email__draft_email_reply",
    "list_emails",
    "read_email",
    "download_attachment",
    "search_emails",
    "scan_spam",
    "list_email_accounts",
    "manage_email",
    "reply_to_email",
    "draft_email",
    "draft_email_reply",
}


def _has_recent_email_tool_context(messages: List[Dict], *, max_messages: int = 8) -> bool:
    """True when latest turn follows recent email tool output."""
    seen_latest_user = False
    checked = 0
    for message in reversed(messages):
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        if role == "user" and not seen_latest_user:
            seen_latest_user = True
            continue
        if not seen_latest_user:
            continue
        checked += 1
        if checked > max_messages:
            break
        metadata = message.get("metadata")
        if isinstance(metadata, dict):
            raw_events = metadata.get("tool_events")
            if isinstance(raw_events, list):
                for event in raw_events:
                    if isinstance(event, dict) and _resolved_tool_event_name(event) in _EMAIL_CONTEXT_TOOL_NAMES:
                        return True
        text = str(message.get("content") or "")
        if re.search(r"\bUID:\s*\d+\b", text) and re.search(r"\b(?:From|Subject):\b", text):
            return True
        if re.search(r"\(#email-\d+\)|#email-\d+\b", text):
            return True
    return False


def _tool_block_matches_event_args(block: ToolBlock, event: dict[str, Any]) -> bool:
    if block.tool_type != _resolved_tool_event_name(event) and not (
        block.tool_type.removeprefix("mcp__email__")
        == _resolved_tool_event_name(event).removeprefix("mcp__email__")
    ):
        return False
    try:
        block_args = json.loads(str(block.content or "{}"))
        event_args = json.loads(str(event.get("command") or "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        return str(block.content or "").strip() == str(event.get("command") or "").strip()
    return block_args == event_args


def _email_state_bulk_terminal_summary(tool_events: list[dict[str, Any]], user_text: str = "") -> str:
    """Summarize reversible manage_email state changes, no model flourish."""
    labels = {
        "done": "marked as done",
        "undone": "marked as not done",
        "favorite": "marked as favorite",
        "unfavorite": "removed from favorites",
        "unarchive": "moved back to the inbox",
        "read": "marked as read",
        "unread": "marked as unread",
    }
    actions: set[str] = set()
    uids: set[str] = set()
    for event in tool_events or []:
        if _resolved_tool_event_name(event) not in {"manage_email", "mcp__email__manage_email"}:
            continue
        output = str(event.get("output") or "")
        if not output.startswith("Done") or re.search(r"\bfailed\b|\berror\b", output, re.IGNORECASE):
            continue
        args = loads_or(str(event.get("command") or ""), {}, type=object)
        if not isinstance(args, dict):
            continue
        action = str(args.get("action") or "").lower().strip()
        if action not in labels:
            return ""
        raw = args.get("uids")
        if isinstance(raw, (str, int)):
            raw = [raw]
        event_uids = {str(uid).strip() for uid in (raw or []) if str(uid or "").strip()}
        if not event_uids:
            return ""
        actions.add(action)
        uids |= event_uids

    if len(actions) != 1:
        return ""
    phrase = labels[next(iter(actions))]
    if len(uids) == 1:
        return f"Done. The email is {phrase}."

    scope = ""
    if re.search(r"\blast\s+week\b", user_text or "", re.IGNORECASE):
        scope = " from last week"
    elif re.search(r"\blast\s+month\b", user_text or "", re.IGNORECASE):
        scope = " from last month"
    elif re.search(r"\blast\s+year\b", user_text or "", re.IGNORECASE):
        scope = " from last year"
    return f"Done. {len(uids)} emails{scope} are {phrase}."


def _email_reply_draft_requested(text: str) -> bool:
    value = str(text or "")
    if re.search(r"\b(?:send|sent|send\s+now|reply\s+and\s+send)\b", value, re.IGNORECASE):
        return False
    if re.search(r"\b(?:reply|respond|write\s+back)\b", value, re.IGNORECASE) and re.search(
        r"\b(?:saying|say|that|with)\b",
        value,
        re.IGNORECASE,
    ):
        return True
    return bool(
        re.search(r"\b(?:draft|write|compose|open|start)\b", value, re.IGNORECASE)
        and re.search(r"\b(?:reply|response|respond|write\s+back)\b", value, re.IGNORECASE)
    )


def _email_reply_suggestion_requested(text: str) -> bool:
    value = str(text or "")
    return bool(
        re.search(r"\b(?:suggest|recommend|propose|help\s+me\s+(?:answer|respond|reply)|how\s+should\s+i\s+(?:answer|respond|reply))\b", value, re.IGNORECASE)
        and re.search(r"\b(?:reply|response|respond|answer|write\s+back|email)\b", value, re.IGNORECASE)
    )


def _build_active_email_draft_reply_content(raw: str, reply_text: str) -> str:
    """Keep compose headers/history while inserting reply."""
    phrase = str(reply_text or "").strip().strip("\"' .")
    if not phrase:
        return str(raw or "")
    if not phrase.endswith((".", "!", "?")):
        phrase += "."
    current = str(raw or "")
    reply_body = f"Hi,\n\n{phrase}\n"
    if email_draft.SEPARATOR not in current:
        return current.rstrip() + "\n\n" + reply_body
    return email_draft.replace_reply(current, reply_body)


def _compact_email_draft_context(raw: str, *, max_own_chars: int = 1200, max_history_chars: int = 1200) -> str:
    """Compact email compose document for prompt."""
    text = raw or ""
    if email_draft.SEPARATOR not in text:
        return text[:3500] + ("\n...[truncated]" if len(text) > 3500 else "")
    header, body = text.split(email_draft.SEPARATOR, 1)
    own, history = email_draft.split_history(body)
    if len(own) > max_own_chars:
        own = own[:max_own_chars].rstrip() + "\n...[draft body truncated]"
    if len(history) > max_history_chars:
        history = history[:max_history_chars].rstrip() + "\n...[quoted history truncated; full history is preserved by the app]"
    if history:
        body_out = (
            f"{own}\n\n" if own else ""
        ) + (
            "QUOTED HISTORY EXCERPT FOR CONTEXT ONLY -- do not rewrite or include this excerpt in your tool output; "
            "the app preserves the full quoted thread below the reply automatically.\n"
            f"{history}"
        )
    else:
        body_out = own
    return header.rstrip() + email_draft.SEPARATOR + body_out.strip()
