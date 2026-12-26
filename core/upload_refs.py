"""Upload references in stored text: id format, reference parsing, owner reservation before persisting."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from core.attachment_refs import attachment_refs_from_metadata
from src.constants import URI_SCHEME_RE

UPLOAD_ID_RE = re.compile(r"^[0-9a-fA-F]{32}(?:\.[A-Za-z0-9]+)?$")
UPLOAD_ID_TOKEN_RE = re.compile(
    r"(?<![0-9a-fA-F])([0-9a-fA-F]{32}(?:\.[A-Za-z0-9]+)?)(?![A-Za-z0-9])"
)
INTERNAL_UPLOAD_URL_RE = re.compile(
    r"(?:" + URI_SCHEME_RE + r"attachment/|/api/upload/)"
    r"([0-9a-fA-F]{32}(?:\.[A-Za-z0-9]+)?)"
    r"(?=$|[\s\"'<>\[\](){},;!?:&#]|\.(?![A-Za-z0-9]))"
)
_PDF_SOURCE_OPEN_RE = re.compile(r"<!--\s*pdf(?:_form)?_source\b", re.IGNORECASE)
_PDF_SOURCE_ID_RE = re.compile(
    r"\bupload_id=[\"']([0-9a-fA-F]{32}(?:\.[A-Za-z0-9]+)?)[\"']",
    re.IGNORECASE,
)
_ATTACHMENT_REFERENCE_OPEN_RE = re.compile(r"\[Attachment:", re.IGNORECASE)
_ATTACHMENT_REFERENCE_STOP_RE = re.compile(r"[\]\r\n]")
_ATTACHMENT_REFERENCE_TAIL_RE = re.compile(
    r"\|\s*id=([0-9a-fA-F]{32}(?:\.[A-Za-z0-9]+)?)(?:\s*\||\s*\])",
    re.IGNORECASE,
)


def _pdf_source_upload_ids(value: str) -> list[str]:
    """IDs from `<!-- pdf_source ... upload_id="<id>" ... -->` comments."""
    found: list[str] = []
    pos = 0
    while True:
        opener = _PDF_SOURCE_OPEN_RE.search(value, pos)
        if opener is None:
            return found
        close = value.find(">", opener.end())
        if close < 0:
            return found
        if value[close - 2:close] == "--":
            last = None
            for last in _PDF_SOURCE_ID_RE.finditer(value, opener.end(), close):
                pass
            if last is not None:
                found.append(last.group(1))
        pos = close + 1


def _attachment_reference_ids(value: str) -> list[str]:
    """IDs from `[Attachment: name | id=<id> | ...]` reference lines."""
    found: list[str] = []
    pos = 0
    while True:
        opener = _ATTACHMENT_REFERENCE_OPEN_RE.search(value, pos)
        if opener is None:
            return found
        stop = _ATTACHMENT_REFERENCE_STOP_RE.search(value, opener.end())
        end = stop.start() if stop else len(value)
        tail = None
        pipe = value.rfind("|", opener.end(), end)
        while pipe >= 0:
            tail = _ATTACHMENT_REFERENCE_TAIL_RE.match(value, pipe)
            if tail is not None:
                break
            pipe = value.rfind("|", opener.end(), pipe)
        if tail is None:
            pos = end
        else:
            found.append(tail.group(1))
            pos = tail.end()


def is_valid_upload_id(upload_id: str) -> bool:
    """*upload_id* matches canonical uploads.json id format."""
    return UPLOAD_ID_RE.fullmatch(upload_id or "") is not None


def extract_upload_ids(value: Any) -> set[str]:
    """Canonical upload IDs embedded in persisted URL / text."""
    if not isinstance(value, str) or not value:
        return set()
    return set(UPLOAD_ID_TOKEN_RE.findall(value))


def extract_internal_upload_ids(value: Any) -> set[str]:
    """IDs from explicit internal upload references only (no stray 32-hex)."""
    if isinstance(value, dict):
        found: set[str] = set()
        for nested in value.values():
            found.update(extract_internal_upload_ids(nested))
        return found
    if isinstance(value, (list, tuple, set)):
        found: set[str] = set()
        for nested in value:
            found.update(extract_internal_upload_ids(nested))
        return found
    if not isinstance(value, str) or not value:
        return set()
    return (
        set(INTERNAL_UPLOAD_URL_RE.findall(value))
        | set(_pdf_source_upload_ids(value))
        | set(_attachment_reference_ids(value))
    )


def reserve_upload_references(
    upload_handler: Any,
    owner: Optional[str],
    *values: Any,
) -> Optional[str]:
    """Reserve upload IDs before caller persists references. Returns first failing ID, else None."""
    if upload_handler is None:
        return None
    upload_ids: set[str] = set()
    for value in values:
        upload_ids.update(extract_internal_upload_ids(value))
    return reserve_upload_ids(upload_handler, owner, upload_ids)


def reserve_upload_ids(
    upload_handler: Any,
    owner: Optional[str],
    upload_ids: Any,
) -> Optional[str]:
    """Owner-reserve canonical IDs from trusted structured reference field."""
    if upload_handler is None:
        return None
    canonical_ids = {
        str(upload_id).strip()
        for upload_id in (upload_ids or [])
        if is_valid_upload_id(str(upload_id).strip())
    }
    for upload_id in sorted(canonical_ids):
        try:
            resolved = upload_handler.reserve_upload(
                upload_id,
                owner=owner,
                allow_admin=False,
            )
        except Exception:
            resolved = None
        if not resolved:
            return upload_id
    return None


def reserve_message_upload_references(
    upload_handler: Any,
    owner: Optional[str],
    content: Any,
    metadata: Any = None,
) -> Optional[str]:
    """Reserve explicit chat references, incl. structured attachment IDs."""
    upload_ids = extract_internal_upload_ids(content)
    if metadata not in (None, ""):
        if isinstance(metadata, str):
            metadata = json.loads(metadata)
        if not isinstance(metadata, dict):
            raise ValueError("message metadata must be a JSON object")
        upload_ids.update(extract_internal_upload_ids(metadata))
        upload_ids.update(
            str(ref.get("attachment_id") or "").strip()
            for ref in attachment_refs_from_metadata(metadata)
            if ref.get("attachment_id")
        )
    return reserve_upload_ids(upload_handler, owner, upload_ids)

