"""The email-draft document format, one reader/writer.

Shape: header lines (To:, Subject:, ...), ``SEPARATOR``, then the body: the user's own
reply, then the quoted history. History starts at the earliest of HISTORY_MARKERS,
an ``On ... wrote:`` line or a ``>`` quote line. Used by the mail MCP server, the agent
loop and the document tools so all three cut a draft the same way.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

SEPARATOR = "\n---\n"
PREVIOUS_MARKER = "---------- Previous message ----------"
HISTORY_MARKERS = (PREVIOUS_MARKER, "-----Original Message-----", "----- Original Message -----")
STUB_TITLES = frozenset({"new email", "new mail", "new message"})
PROTECTED_HEADERS = ("In-Reply-To", "References", "X-Source-UID", "X-Source-Folder",
                     "X-Attachments", "X-Forward-Attachments")
HEADER_LINE_RE = re.compile(
    r"^(To|Cc|Bcc|Subject|In-Reply-To|References|X-Source-UID|X-Source-Folder|X-Attachments"
    r"|X-Forward-Attachments):", re.I)
WROTE_LINE_RE = re.compile(r"^On .+ wrote:\s*$")
_WROTE_RE = re.compile(r"(?m)^On .+ wrote:\s*$")
_QUOTE_RE = re.compile(r"(?m)^>")
_TO_RE = re.compile(r"(?im)^To:")
_SUBJECT_RE = re.compile(r"(?im)^Subject:")
_HEAD_CHARS = 400


def is_email_draft(text: str = "", title: str = "", language: Optional[str] = None) -> bool:
    """Email language, a "New email" stub title, or To: and Subject: header lines."""
    if (language or "") == "email" or (title or "").strip().lower() in STUB_TITLES:
        return True
    s = (text or "").lstrip()
    head = s.split(SEPARATOR, 1)[0] if SEPARATOR in s else s[:_HEAD_CHARS]
    return bool(_TO_RE.search(head) and _SUBJECT_RE.search(head))


def split(text: str) -> Tuple[str, str]:
    """(header, body) at the first separator; no separator -> (text, "")."""
    text = text or ""
    if SEPARATOR not in text:
        return text.strip(), ""
    header, body = text.split(SEPARATOR, 1)
    return header.rstrip(), body.strip()


def history_start(body: str) -> int:
    """Index where quoted history starts in ``body``; -1 when none."""
    body = body or ""
    starts = [i for i in (body.find(m) for m in HISTORY_MARKERS) if i >= 0]
    for rx in (_WROTE_RE, _QUOTE_RE):
        m = rx.search(body)
        if m:
            starts.append(m.start())
    return min(starts) if starts else -1


def split_history(body: str) -> Tuple[str, str]:
    """(own reply, quoted history) of a draft body."""
    body = body or ""
    idx = history_start(body)
    if idx < 0:
        return body.strip(), ""
    return body[:idx].strip(), body[idx:].strip()


def join(header: str, body: str, history: str = "") -> str:
    """Draft text from its parts; history after a blank line."""
    own, history = (body or "").strip(), (history or "").strip()
    text = f"{own}\n\n{history}" if own and history else (own or history)
    return (header or "").rstrip() + SEPARATOR + text


def merge_headers(old_header: str, new_header: str) -> str:
    """``new_header`` plus the protected lines of ``old_header`` it lacks."""
    lines = [ln for ln in (new_header or "").splitlines() if ln.strip()]
    present = {ln.split(":", 1)[0].strip().lower() for ln in lines if ":" in ln}
    protected = {h.lower() for h in PROTECTED_HEADERS}
    for old_line in (old_header or "").splitlines():
        if ":" not in old_line:
            continue
        key = old_line.split(":", 1)[0].strip().lower()
        if key in protected and key not in present:
            lines.append(old_line)
            present.add(key)
    return "\n".join(lines).rstrip()


def replace_reply(content: str, reply: str) -> str:
    """``content`` with its own reply replaced; header and quoted history kept.
    No separator -> ``reply`` alone."""
    if SEPARATOR not in (content or ""):
        return reply or ""
    header, body = (content or "").split(SEPARATOR, 1)
    _own, history = split_history(body)
    return join(header, reply, history)
