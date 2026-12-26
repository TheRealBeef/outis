"""Email routes: selected messages as .eml, or a zip of them."""

from core.off_loop import off_loop
from core.request_body import json_object
from core.timefmt import to_user, user_today
import email.policy
import email.utils
import logging
import re
import tempfile
import unicodedata
import zipfile
from datetime import datetime
from email.message import EmailMessage
from email.parser import HeaderParser
from urllib.parse import quote
from fastapi import HTTPException, Depends, Request
from fastapi.responses import Response, StreamingResponse
from src.constants import (
    MAIL_EXPORT_BATCH_BYTES, MAIL_EXPORT_BATCH_MESSAGES, MAIL_EXPORT_MAX_MESSAGES,
    MAIL_EXPORT_MESSAGE_MAX_BYTES, MAIL_EXPORT_NAME_BYTES, MAIL_EXPORT_SPOOL_BYTES, MAIL_EXPORT_TOTAL_MAX_BYTES,
)
from ..imap_common import resolve_mail_folder as _resolve_mail_folder
from ..route_helpers import (
    require_owner, _assert_owns_account, _decode_header, _fetch_groups, _imap, _mail_error, _q,
)
from .imap_ops import _mail_folder_role_hint

logger = logging.getLogger(__package__)

_NOT_FOUND = "not found in this folder"
_HEADER_END = re.compile(rb"\r?\n\r?\n")


def _mb(size: int) -> str:
    return f"{size / 1024 ** 2:.0f} MB"


def _selection(payload) -> list[tuple[str | None, str, str, str]]:
    """Checked (account id, folder, uid, subject) rows, repeats dropped."""
    rows = payload.get("messages") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise HTTPException(400, "No emails selected")
    if len(rows) > MAIL_EXPORT_MAX_MESSAGES:
        raise HTTPException(400, f"Select at most {MAIL_EXPORT_MAX_MESSAGES} emails to export")
    out: dict = {}
    for row in rows:
        row = row if isinstance(row, dict) else {}
        uid = str(row.get("uid") or "").strip()
        folder = str(row.get("folder") or "INBOX").strip()
        # SECURITY: both go into IMAP commands
        if not re.fullmatch(r"[0-9]{1,10}", uid) or any(unicodedata.category(c) == "Cc" for c in folder):
            raise HTTPException(400, "Invalid email selection")
        account = str(row.get("account_id") or "").strip() or None
        subject = " ".join(str(row.get("subject") or "").split())[:200]
        out.setdefault((account, folder, uid), (account, folder, uid, subject))
    return list(out.values())


def _file_name(raw: bytes, used: set[str]) -> str:
    """Unused "2026-11-16 Subject.eml" from the message's own headers."""
    end = _HEADER_END.search(raw)
    text = raw[:end.end()] if end else raw
    try:
        head = HeaderParser().parsestr(text.decode("utf-8"))
    except UnicodeDecodeError:
        head = HeaderParser().parsestr(text.decode("latin-1"))
    try:
        day = to_user(email.utils.parsedate_to_datetime(str(head.get("Date") or ""))).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        day = "undated"
    subject = _decode_header(head.get("Subject") or "") or "no subject"
    subject = "".join(" " if unicodedata.category(c)[0] in "CZ" else "_" if c in '<>:"/\\|?*' else c for c in subject)
    subject = " ".join(subject.split()).encode()[:MAIL_EXPORT_NAME_BYTES].decode(errors="ignore").strip(". ")
    stem = f"{day} {subject or 'no subject'}"
    name, n = f"{stem}.eml", 1
    while name.casefold() in used:
        n += 1
        name = f"{stem} ({n}).eml"
    used.add(name.casefold())
    return name


def _disposition(name: str) -> str:
    plain = name.encode("ascii", "replace").decode().replace("?", "_")
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


def _fixture_bytes(row: dict) -> bytes:
    msg = EmailMessage(policy=email.policy.SMTP)
    msg["From"] = email.utils.formataddr((row.get("from_name") or "", row.get("from_address") or ""))
    msg["To"] = str(row.get("to") or "")
    msg["Subject"] = " ".join(str(row.get("subject") or "").split())
    try:
        msg["Date"] = email.utils.format_datetime(datetime.fromisoformat(row.get("date") or ""))
    except ValueError:
        pass
    msg.set_content(str(row.get("body") or ""))
    return msg.as_bytes()


def _batches(uids: list[str], sizes: dict[str, int]):
    """UIDs split by count and bytes per FETCH."""
    batch: list[str] = []
    total = 0
    for uid in uids:
        if batch and (len(batch) >= MAIL_EXPORT_BATCH_MESSAGES or total + sizes[uid] > MAIL_EXPORT_BATCH_BYTES):
            yield batch
            batch, total = [], 0
        batch.append(uid)
        total += sizes[uid]
    if batch:
        yield batch


class _Export:
    """One export run: size budget, and what was left out."""

    def __init__(self, add):
        self.add = add  # (raw bytes) -> None
        self.count = 0
        self.total = 0
        self.left_out: list[tuple[str, str]] = []

    def skip(self, row, reason: str) -> None:
        self.left_out.append((row[3] or f"Email {row[2]}", reason))

    def refusal(self, size: int, planned: int = 0) -> str:
        if size > MAIL_EXPORT_MESSAGE_MAX_BYTES:
            return f"{_mb(size)}, over the limit of {_mb(MAIL_EXPORT_MESSAGE_MAX_BYTES)} for one email"
        if self.total + planned + size > MAIL_EXPORT_TOTAL_MAX_BYTES:
            return f"over the limit of {_mb(MAIL_EXPORT_TOTAL_MAX_BYTES)} for one export"
        return ""

    def take(self, row, raw: bytes) -> None:
        reason = self.refusal(len(raw))
        if reason:
            return self.skip(row, reason)
        self.add(raw)
        self.count += 1
        self.total += len(raw)

    def mailbox(self, account: str | None, folder: str, owner: str, rows: list) -> None:
        """All ``rows`` of one folder, read-only."""
        pending = {row[2]: row for row in rows}
        try:
            with _imap(account, owner=owner) as conn:
                self._fetch(conn, folder, pending)
        except Exception as exc:
            logger.warning("Email export: folder %s not read (%s)", folder, type(exc).__name__)
            for row in pending.values():
                self.skip(row, _mail_error(exc, folder))

    def _fetch(self, conn, folder: str, pending: dict) -> None:
        if conn.select(_q(folder), readonly=True)[0] != "OK":
            resolved = _resolve_mail_folder(conn, folder, role=_mail_folder_role_hint(folder))
            if resolved == folder or conn.select(_q(resolved), readonly=True)[0] != "OK":
                for uid in list(pending):
                    self.skip(pending.pop(uid), f"could not open folder {folder}")
                return
        sizes: dict[str, int] = {}
        found: set[str] = set()
        for items in _fetch_groups(conn, ",".join(pending), "(UID RFC822.SIZE)"):
            uid, size = str(items.get("UID") or ""), str(items.get("RFC822.SIZE") or "")
            found.add(uid)
            if uid in pending and size.isdigit():
                sizes[uid] = int(size)
        planned = 0
        for uid in list(pending):
            if uid in sizes:
                reason = self.refusal(sizes[uid], planned)
            else:
                reason = "the mail server gave no size" if uid in found else _NOT_FOUND
            if reason:
                self.skip(pending.pop(uid), reason)
            else:
                planned += sizes[uid]
        for batch in _batches(list(pending), sizes):
            for items in _fetch_groups(conn, ",".join(batch), "(UID BODY.PEEK[])"):
                uid, raw = str(items.get("UID") or ""), items.get("BODY[]")
                if uid in pending and isinstance(raw, (bytes, bytearray)) and raw:
                    self.take(pending.pop(uid), bytes(raw))
            for uid in batch:
                if uid in pending:
                    self.skip(pending.pop(uid), "the mail server did not send it")


def _stream(spool):
    with spool:
        while chunk := spool.read(1024 * 1024):
            yield chunk


def register(router, ctx):
    """Add the message export to `router`; closure state shared via `ctx`."""
    _fixture_email_read = ctx._fixture_email_read

    @router.post("/messages-download-bulk")
    async def download_bulk_messages(request: Request, owner: str = Depends(require_owner)):
        """Selected emails: one as .eml, several as a zip."""
        return await _bulk_messages(await json_object(request), owner)

    @off_loop
    async def _bulk_messages(payload, owner: str):
        rows = _selection(payload)
        groups: dict = {}
        fixtures = []
        for row in rows:
            fixture = _fixture_email_read(row[2], row[1], owner)
            if fixture is None:
                groups.setdefault(row[:2], []).append(row)
            else:
                fixtures.append((row, fixture))
        for account in {key[0] for key in groups if key[0]}:
            _assert_owns_account(account, owner)

        single: list[bytes] = []
        used: set[str] = set()
        spool = tempfile.SpooledTemporaryFile(max_size=MAIL_EXPORT_SPOOL_BYTES)
        try:
            with zipfile.ZipFile(spool, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                run = _Export(single.append if len(rows) == 1 else lambda raw: zf.writestr(_file_name(raw, used), raw))
                for row, fixture in fixtures:
                    if fixture.get("error"):
                        run.skip(row, _NOT_FOUND)
                    else:
                        run.take(row, _fixture_bytes(fixture))
                for (account, folder), group in groups.items():
                    run.mailbox(account, folder, owner, group)
                if run.left_out:
                    zf.writestr("Left out.txt", "".join(f"{name}: {why}\r\n" for name, why in run.left_out))
            if not run.count:
                raise HTTPException(422, f"Nothing exported: {run.left_out[0][1]}")
            headers = {"X-Outis-Exported": str(run.count), "X-Outis-Left-Out": str(len(run.left_out))}
            if single:
                spool.close()
                headers["Content-Disposition"] = _disposition(_file_name(single[0], used))
                return Response(single[0], media_type="message/rfc822", headers=headers)
            headers["Content-Length"] = str(spool.seek(0, 2))
            spool.seek(0)
        except BaseException:
            spool.close()
            raise
        headers["Content-Disposition"] = _disposition(f"emails {user_today().isoformat()}.zip")
        return StreamingResponse(_stream(spool), media_type="application/zip", headers=headers)
