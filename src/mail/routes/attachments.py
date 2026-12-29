"""Email routes: attachment list / download / zip / inline image / import as doc."""

from core.off_loop import off_loop
import email as email_mod
import re
import io
import zipfile
import logging
import uuid
from pathlib import Path
from fastapi import Query, HTTPException, Depends, Request
from fastapi.responses import FileResponse, Response
from core.path_confinement import confine
from ..route_helpers import (
    require_owner, _q, EmailNotConfiguredError, _mail_error, _imap, _decode_header, _list_attachments_from_msg,
    _is_likely_signature_image_attachment, _extract_attachment_to_disk, _extract_text,
    attachment_extract_dir, _imap_attachment_parts, _imap_attachment_to_disk, _public_attachment_meta,
    _imap_attachments_bytes, _imap_inline_image_to_disk, _write_attachment, zip_compress_type,
)
from core.request_body import json_object
from .imap_ops import _group_uid_fetch_records, _imap_uid_fetch, _uid_from_fetch_meta
from .index import (
    _email_attachment_meta_cache_get, _email_attachment_meta_cache_parts_many,
    _email_attachment_meta_cache_put,
)

logger = logging.getLogger(__package__)


def _safe_attachment_zip_name(name: str, fallback: str) -> str:
    """Zip entry filename without traversal or empty name."""
    base = Path(str(name or "")).name.strip() or fallback
    base = re.sub(r"[\x00-\x1f\x7f]+", "_", base)
    base = base.replace("/", "_").replace("\\", "_").strip(". ") or fallback
    return base[:180] or fallback


def register(router, ctx):
    """Add attachment list / download / zip / inline image / import as doc to `router`; closure state shared via `ctx`."""
    _fixture_attachment_source = ctx._fixture_attachment_source
    _fixture_email_read = ctx._fixture_email_read

    @router.get("/attachments/{uid}")
    @off_loop
    async def list_attachments(uid: str, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """List attachments."""
        fixture = _fixture_email_read(uid, folder, owner)
        if fixture is not None and not fixture.get("error"):
            return {"attachments": fixture.get("attachments") or [], "uid": uid, "sync": {"source": "local"}}
        stored = _email_attachment_meta_cache_get(owner, account_id, folder, uid, with_parts=True)
        cached = _public_attachment_meta(stored) if stored is not None else \
            _email_attachment_meta_cache_get(owner, account_id, folder, uid)
        if cached is not None:
            _email_attachment_meta_cache_put(owner, account_id, folder, uid, "", stored if stored is not None else cached)
            return {"attachments": cached, "uid": uid, "sync": {"source": "attachment_metadata_cache"}}
        try:
            message_id = ""
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder), readonly=True)
                parts = _imap_attachment_parts(conn, uid)
                if parts is None:
                    status, msg_data = _imap_uid_fetch(conn, uid, "(BODY.PEEK[])")
                    if status != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                        return {"attachments": [], "error": "Email not found"}
                    msg = email_mod.message_from_bytes(msg_data[0][1])
                    attachments = _list_attachments_from_msg(msg)
                    message_id = msg.get("Message-ID", "")
                else:
                    attachments = parts
            _email_attachment_meta_cache_put(owner, account_id, folder, uid, message_id, attachments)
            return {"attachments": _public_attachment_meta(attachments), "uid": uid}
        except Exception as e:
            logger.error(f"Failed to list attachments for {uid}: {e}")
            return {"attachments": [], "error": _mail_error(e, folder)}

    @router.get("/attachment/{uid}/{index}")
    @off_loop
    async def download_attachment(uid: str, index: int, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Save attachment by UID + index; return file."""
        fixture_att = _fixture_attachment_source(uid, index, owner, folder)
        if fixture_att is not None:
            _row, att = fixture_att
            filename = str(att.get("filename") or f"attachment-{index}.txt")
            safe_name = re.sub(r"[^\w\s\-.]", "_", filename).strip() or f"attachment-{index}.txt"
            target_dir = attachment_extract_dir(folder, uid, owner=owner, account_id=account_id)
            target_dir.mkdir(parents=True, exist_ok=True)
            filepath = target_dir / safe_name
            filepath.write_bytes(str(att.get("content") or "").encode("utf-8"))
            return FileResponse(
                path=str(filepath),
                filename=filepath.name,
                media_type=str(att.get("content_type") or "application/octet-stream"),
            )
        try:
            target_dir = attachment_extract_dir(folder, uid, owner=owner, account_id=account_id)
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder), readonly=True)
                found, filepath = _imap_attachment_to_disk(
                    conn, uid, index, target_dir,
                    known=_email_attachment_meta_cache_get(owner, account_id, folder, uid, with_parts=True))
            if not found:
                return {"error": "Email not found"}
            if not filepath:
                return {"error": f"Attachment index {index} not found"}

            return FileResponse(
                path=str(filepath),
                filename=filepath.name,
                media_type="application/octet-stream",
            )
        except Exception as e:
            logger.error(f"Failed to download attachment {uid}/{index}: {e}")
            return {"error": _mail_error(e, folder)}

    @router.get("/attachments-download/{uid}")
    @off_loop
    async def download_all_attachments(uid: str, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Visible attachments as zip."""
        try:
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder), readonly=True)
                got, rest = _imap_attachments_bytes(
                    conn, [uid], keep=lambda att: not _is_likely_signature_image_attachment(att),
                    known=_email_attachment_meta_cache_get(owner, account_id, folder, uid, with_parts=True))
                if rest:
                    status, msg_data = _imap_uid_fetch(conn, uid, "(RFC822)")
            if rest:
                if status != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    raise HTTPException(status_code=404, detail="Email not found")
                msg = email_mod.message_from_bytes(msg_data[0][1])
                attachments = [
                    att for att in _list_attachments_from_msg(msg)
                    if not _is_likely_signature_image_attachment(att)
                ]
            else:
                attachments = [att for att, _data in got[str(uid)]]
            if not attachments:
                raise HTTPException(status_code=404, detail="No downloadable attachments")

            target_dir = attachment_extract_dir(folder, uid, owner=owner, account_id=account_id)
            zip_buf = io.BytesIO()
            used_names: dict[str, int] = {}
            with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for att, data in (got.get(str(uid)) or [(att, None) for att in attachments]):
                    idx = att.get("index")
                    if idx is None:
                        continue
                    if data is not None:
                        filepath = _write_attachment(att, data, int(idx), target_dir, decoded=True)
                    else:
                        filepath = _extract_attachment_to_disk(msg, int(idx), target_dir)
                    if not filepath or not Path(filepath).exists():
                        continue
                    fallback = f"attachment-{idx}"
                    arcname = _safe_attachment_zip_name(att.get("filename") or Path(filepath).name, fallback)
                    stem = Path(arcname).stem
                    suffix = Path(arcname).suffix
                    seen = used_names.get(arcname, 0)
                    used_names[arcname] = seen + 1
                    if seen:
                        arcname = f"{stem}-{seen + 1}{suffix}"
                    zf.write(str(filepath), arcname,
                             compress_type=zip_compress_type(arcname, att.get("content_type") or ""))
            if not zip_buf.getbuffer().nbytes:
                raise HTTPException(status_code=404, detail="No downloadable attachments")
            zip_name = _safe_attachment_zip_name(f"email-{uid}-attachments.zip", "attachments.zip")
            return Response(
                zip_buf.getvalue(),
                media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="{zip_name}"'},
            )
        except HTTPException:
            raise
        except EmailNotConfiguredError as e:
            raise HTTPException(status_code=409, detail=_mail_error(e))
        except Exception as e:
            logger.error(f"Failed to download attachments zip {uid}: {e}")
            raise HTTPException(status_code=500, detail=_mail_error(e, folder))

    @router.post("/attachments-download-bulk")
    async def download_bulk_attachments(request: Request, owner: str = Depends(require_owner)):
        """Visible attachments of selected emails as one zip."""
        payload = await json_object(request)
        return await _bulk_attachments_zip(payload, owner)

    @off_loop
    async def _bulk_attachments_zip(payload, owner: str):
        messages = payload.get("messages") if isinstance(payload, dict) else None
        if not isinstance(messages, list) or not messages:
            raise HTTPException(status_code=400, detail="No emails selected")
        if len(messages) > 250:
            raise HTTPException(status_code=400, detail="Too many emails selected")

        category = str(payload.get("category") or "").strip().lower()
        category = re.sub(r"[^a-z0-9_-]+", "-", category).strip("-")
        if category == "receipt":
            category = "receipts"
        category = category or "selected"
        selected_dates = sorted({
            str(row.get("date") or "").strip()
            for row in messages if isinstance(row, dict)
            and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row.get("date") or "").strip())
        })
        date_span = ""
        if selected_dates:
            date_span = selected_dates[0] if len(selected_dates) == 1 else f"{selected_dates[0]} - {selected_dates[-1]}"
        export_folder = f"email-attachments-{category}" + (f" ({date_span})" if date_span else "")

        zip_buf = io.BytesIO()
        used_names: dict[str, int] = {}
        added = 0
        skipped = 0

        def _add_bytes(zf: zipfile.ZipFile, folder_name: str, filename: str, data: bytes) -> None:
            nonlocal added
            clean_folder = _safe_attachment_zip_name(folder_name, "email")
            clean_file = _safe_attachment_zip_name(filename, "attachment")
            arcname = f"{export_folder}/{clean_folder}/{clean_file}"
            stem = Path(clean_file).stem
            suffix = Path(clean_file).suffix
            seen = used_names.get(arcname, 0)
            used_names[arcname] = seen + 1
            if seen:
                arcname = f"{export_folder}/{clean_folder}/{stem}-{seen + 1}{suffix}"
            zf.writestr(arcname, data, compress_type=zip_compress_type(clean_file))
            added += 1

        remote_groups: dict[tuple[str | None, str], list[tuple[str, str]]] = {}
        with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for raw in messages:
                if not isinstance(raw, dict):
                    continue
                uid = str(raw.get("uid") or "").strip()
                if not uid:
                    continue
                folder = str(raw.get("folder") or "INBOX").strip() or "INBOX"
                acct = str(raw.get("account_id") or raw.get("account") or "").strip() or None
                subject = str(raw.get("subject") or f"email-{uid}").strip() or f"email-{uid}"
                email_folder_name = f"{uid}-{subject}"[:120]

                fixture = _fixture_email_read(uid, folder, owner)
                if fixture is not None and not fixture.get("error"):
                    for att_meta in fixture.get("attachments") or []:
                        idx = att_meta.get("index")
                        if idx is None:
                            continue
                        fixture_att = _fixture_attachment_source(uid, int(idx), owner, folder)
                        if fixture_att is None:
                            continue
                        _row, att = fixture_att
                        filename = str(att.get("filename") or att_meta.get("filename") or f"attachment-{idx}.txt")
                        content = str(att.get("content") or "").encode("utf-8")
                        _add_bytes(zf, email_folder_name, filename, content)
                    continue

                remote_groups.setdefault((acct, folder), []).append((uid, email_folder_name))

            for (acct, folder), rows in remote_groups.items():
                try:
                    with _imap(acct, owner=owner) as conn:
                        conn.select(_q(folder), readonly=True)
                        for batch_start in range(0, len(rows), 20):
                            batch = rows[batch_start:batch_start + 20]
                            names_by_uid = {uid: folder_name for uid, folder_name in batch}
                            got, rest = _imap_attachments_bytes(
                                conn, [uid for uid, _ in batch],
                                keep=lambda att: not _is_likely_signature_image_attachment(att),
                                known=_email_attachment_meta_cache_parts_many(
                                    owner, acct, folder, [uid for uid, _ in batch]))
                            for uid in sorted(got, key=lambda u: int(u) if u.isdigit() else 0):
                                for att, data in got[uid]:
                                    _add_bytes(zf, names_by_uid.get(uid, f"email-{uid}"), att["filename"], data)
                            if not rest:
                                continue
                            uid_set = ",".join(rest).encode()
                            status, msg_data = _imap_uid_fetch(conn, uid_set, "(UID RFC822)")
                            if status != "OK" or not msg_data:
                                skipped += len(rest)
                                continue
                            seen_uids = set()
                            for meta_b, raw_msg in _group_uid_fetch_records(msg_data):
                                uid_num = _uid_from_fetch_meta(meta_b)
                                if not uid_num or not raw_msg:
                                    continue
                                uid = str(uid_num)
                                seen_uids.add(uid)
                                msg = email_mod.message_from_bytes(raw_msg)
                                attachments = [
                                    att for att in _list_attachments_from_msg(msg)
                                    if not _is_likely_signature_image_attachment(att)
                                ]
                                target_dir = attachment_extract_dir(folder, uid, owner=owner, account_id=acct)
                                for att in attachments:
                                    idx = att.get("index")
                                    if idx is None:
                                        continue
                                    filepath = _extract_attachment_to_disk(msg, int(idx), target_dir)
                                    if not filepath or not Path(filepath).exists():
                                        continue
                                    _add_bytes(
                                        zf,
                                        names_by_uid.get(uid, f"email-{uid}"),
                                        att.get("filename") or Path(filepath).name,
                                        Path(filepath).read_bytes(),
                                    )
                            skipped += len(rest) - len(seen_uids)
                except Exception as exc:
                    skipped += len(rows)
                    logger.warning("Bulk attachment export skipped mailbox folder=%s account=%s count=%s: %s", folder, acct, len(rows), exc)

        if added <= 0 or not zip_buf.getbuffer().nbytes:
            raise HTTPException(status_code=404, detail="No downloadable attachments in selected emails")
        logger.info("Bulk attachment export complete owner=%s messages=%s attachments=%s skipped=%s", owner, len(messages), added, skipped)
        zip_name = _safe_attachment_zip_name(f"{export_folder}.zip", "email-attachments.zip")
        return Response(
            zip_buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{zip_name}"'},
        )

    @router.get("/inline-image/{uid}")
    @off_loop
    async def inline_image(
        uid: str,
        cid: str = Query(...),
        folder: str = Query("INBOX"),
        account_id: str | None = Query(None),
        owner: str = Depends(require_owner),
    ):
        """Inline MIME image by Content-ID."""
        want = (cid or "").strip().strip("<>")
        if not want:
            raise HTTPException(status_code=400, detail="Missing image Content-ID")
        try:
            target_dir = attachment_extract_dir(folder, uid, owner=owner, account_id=account_id)
            known = _email_attachment_meta_cache_get(owner, account_id, folder, uid, with_parts=True)
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder), readonly=True)
                found, att, filepath, parts = _imap_inline_image_to_disk(conn, uid, want, target_dir, known=known)
            if parts and not any(p.get("_part") for p in known or []):
                _email_attachment_meta_cache_put(owner, account_id, folder, uid, "", parts)
            if not found:
                raise HTTPException(status_code=404, detail="Email not found")
            if att is not None:
                ct = att["content_type"]
                if not ct.lower().startswith("image/"):
                    raise HTTPException(status_code=415, detail="Content-ID is not an image")
                if not filepath:
                    raise HTTPException(status_code=404, detail="Inline image not found")
                return FileResponse(
                    path=str(filepath),
                    media_type=ct,
                    headers={"Content-Disposition": f'inline; filename="{filepath.name}"'},
                )
            raise HTTPException(status_code=404, detail="Inline image not found")
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Failed to load inline image {uid}/{want}: {e}")
            return {"error": _mail_error(e, folder)}

    @router.post("/attachment-as-doc/{uid}/{index}")
    def attachment_as_doc(uid: str, index: int, request: Request, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Open attachment in document editor; returns {doc_id}. .pdf, .docx, .txt/.md only."""
        try:
            target_dir = attachment_extract_dir(folder, uid, owner=owner, account_id=account_id)
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder), readonly=True)
                found, filepath, src_message_id = _imap_attachment_to_disk(
                    conn, uid, index, target_dir, with_message_id=True,
                    known=_email_attachment_meta_cache_get(owner, account_id, folder, uid, with_parts=True))
                src_message_id = src_message_id or ""
            if not found:
                return {"error": "Email not found"}
            if not filepath:
                return {"error": f"Attachment index {index} not found"}

            from pathlib import Path as _Path
            try:
                filepath_str = confine(str(target_dir), str(filepath))
            except (ValueError, OSError):
                logger.warning("Rejected attachment path outside extraction dir: %s", filepath)
                return {"error": "Invalid attachment path"}
            filepath = _Path(filepath_str)
            base = _Path(filepath).name
            if base.startswith("."):
                return {"error": "Invalid filename", "filename": base}
            ext = _Path(base).suffix.lower()

            import os as _os
            title = _os.path.splitext(filepath.name)[0]

            def _tag_doc_with_source(doc_id_to_tag: str):
                if not doc_id_to_tag:
                    return
                try:
                    from core.database import SessionLocal as _SL, Document as _Doc
                    _db = _SL()
                    try:
                        d = _db.query(_Doc).filter(_Doc.id == doc_id_to_tag).first()
                        if d:
                            d.source_email_uid = str(uid)
                            d.source_email_folder = folder
                            d.source_email_account_id = account_id or ""
                            d.source_email_message_id = src_message_id
                            _db.commit()
                    finally:
                        _db.close()
                except Exception as _e:
                    logger.warning(f"tag doc source-email failed: {_e}")

            from core.deps import get_current_user as _gcu
            _doc_user = _gcu(request)
            def _resolve_doc_session():
                try:
                    from core.database import SessionLocal as _SL, Session as _Sess
                    _db = _SL()
                    try:
                        _q2 = _db.query(_Sess)
                        if _doc_user:
                            _q2 = _q2.filter(_Sess.owner == _doc_user)
                        s = _q2.order_by(_Sess.updated_at.desc()).first()
                        return s.id if s else None
                    finally:
                        _db.close()
                except Exception as _e:
                    logger.warning(f"resolve doc session failed: {_e}")
                    return None
            doc_session_id = _resolve_doc_session()

            def _create_markdown_doc(content: str, summary: str):
                from core.database import SessionLocal as _SL, Document as _Doc, DocumentVersion as _DV
                doc_id = str(uuid.uuid4())
                ver_id = str(uuid.uuid4())
                _db = _SL()
                try:
                    _db.add(_Doc(
                        id=doc_id, session_id=doc_session_id, title=title,
                        language="markdown", current_content=content,
                        version_count=1, is_active=True, owner=_doc_user or None,
                    ))
                    _db.add(_DV(
                        id=ver_id, document_id=doc_id, version_number=1,
                        content=content, summary=summary, source="email",
                    ))
                    _db.commit()
                finally:
                    _db.close()
                _tag_doc_with_source(doc_id)
                return doc_id

            def _attached_email_markdown(raw_bytes: bytes):
                if not raw_bytes:
                    return f"# Attached email: {base}\n\n_(empty email attachment)_"
                try:
                    attached_msg = email_mod.message_from_bytes(raw_bytes)
                except Exception:
                    logger.exception("Failed to parse attached email %s", base)
                    return f"# Attached email: {base}\n\nCould not parse this email attachment."

                attached_subject = _decode_header(attached_msg.get("Subject", "")) or base
                attached_from = _decode_header(attached_msg.get("From", ""))
                attached_to = _decode_header(attached_msg.get("To", ""))
                attached_cc = _decode_header(attached_msg.get("Cc", ""))
                attached_date = attached_msg.get("Date", "")
                attached_body = _extract_text(attached_msg).strip()
                attached_atts = _list_attachments_from_msg(attached_msg)

                lines = [f"# Attached email: {attached_subject}", ""]
                if attached_from:
                    lines.append(f"**From:** {attached_from}")
                if attached_to:
                    lines.append(f"**To:** {attached_to}")
                if attached_cc:
                    lines.append(f"**Cc:** {attached_cc}")
                if attached_date:
                    lines.append(f"**Date:** {attached_date}")
                lines.extend(["", "## Body", "", attached_body or "_(no readable body)_"])
                if attached_atts:
                    lines.extend(["", "## Attachments", ""])
                    for att in attached_atts:
                        size = int(att.get("size") or 0)
                        size_label = f"{size} B" if size < 1024 else f"{round(size / 1024)} KB"
                        name = att.get("filename") or f"attachment_{att.get('index', '')}"
                        ctype = att.get("content_type") or "application/octet-stream"
                        lines.append(f"- {name} ({ctype}, {size_label})")
                return "\n".join(lines).strip()

            def _store_pdf_upload(src_pdf: _Path, original_name: str):
                import hashlib as _hashlib
                import shutil as _shutil
                from src.constants import UPLOAD_DIR

                from src.documents.uploads import UploadHandler
                from src.tools.utils import get_upload_handler
                handler = get_upload_handler() or UploadHandler(_os.path.dirname(UPLOAD_DIR), UPLOAD_DIR)
                upload_id = f"{uuid.uuid4().hex}.pdf"
                dest_path = _os.path.join(handler.get_upload_dir(), upload_id)
                _shutil.copyfile(str(src_pdf), dest_path)

                file_size = _os.path.getsize(dest_path)
                h = _hashlib.sha256()
                with open(dest_path, "rb") as f:
                    for chunk in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(chunk)
                file_hash = h.hexdigest()
                from core.timefmt import now_iso
                created_at = now_iso()
                safe_original = _Path(original_name or src_pdf.name).name or f"{title}.pdf"
                metadata = {
                    "id": upload_id,
                    "path": dest_path,
                    "mime": "application/pdf",
                    "size": file_size,
                    "name": safe_original,
                    "hash": file_hash,
                    "checksum_sha256": file_hash,
                    "original_name": safe_original,
                    "uploaded_at": created_at,
                    "created_at": created_at,
                    "last_accessed": created_at,
                    "client_ip": request.client.host if request.client else "email",
                    "owner": _doc_user,
                }
                try:
                    handler.index_stored_file(metadata)
                except Exception as e:
                    logger.warning("Failed to index email attachment PDF upload %s: %s", upload_id, e)
                return upload_id, dest_path

            def _create_pdf_document_from_path(pdf_path: _Path, original_name: str, body_text: str | None = None):
                from src.constants import UPLOAD_DIR
                from src.documents.pdf_forms import has_form_fields, extract_fields
                from src.documents.pdf_form_doc import (
                    save_field_schema, create_form_markdown_document, create_plain_pdf_document,
                )

                upload_id, dest_path = _store_pdf_upload(pdf_path, original_name)

                is_form = False
                try:
                    is_form = has_form_fields(dest_path)
                except Exception as e:
                    logger.warning(f"has_form_fields failed for attachment PDF: {e}")

                if is_form:
                    fields = extract_fields(dest_path)
                    save_field_schema(dest_path, fields)
                    doc_id = create_form_markdown_document(
                        session_id=doc_session_id,
                        fields=fields,
                        upload_id=upload_id,
                        title=title,
                        intro_text=None,
                    )
                else:
                    doc_id = create_plain_pdf_document(
                        session_id=doc_session_id,
                        upload_id=upload_id,
                        title=title,
                        body_text=body_text,
                    )

                if not doc_id:
                    return {"error": "Failed to create document"}
                _tag_doc_with_source(doc_id)
                return {"doc_id": doc_id, "filename": original_name}

            def _convert_docx_to_pdf(src_docx: _Path) -> _Path | None:
                import shutil as _shutil
                import subprocess as _subprocess
                import tempfile as _tempfile

                soffice = _shutil.which("soffice") or _shutil.which("libreoffice")
                if not soffice:
                    return None
                tmp_dir = _tempfile.mkdtemp(prefix="outis-docx-pdf-")
                try:
                    proc = _subprocess.run(
                        [
                            soffice,
                            "--headless",
                            "--convert-to",
                            "pdf",
                            "--outdir",
                            tmp_dir,
                            str(src_docx),
                        ],
                        stdout=_subprocess.PIPE,
                        stderr=_subprocess.PIPE,
                        text=True,
                        timeout=60,
                        check=False,
                    )
                    if proc.returncode != 0:
                        logger.info(
                            "DOCX preview conversion failed for %s: %s%s",
                            src_docx.name,
                            proc.stdout[-500:],
                            proc.stderr[-500:],
                        )
                        return None
                    out_pdf = _Path(tmp_dir) / (src_docx.stem + ".pdf")
                    if out_pdf.exists() and out_pdf.stat().st_size > 0:
                        return out_pdf
                    found = list(_Path(tmp_dir).glob("*.pdf"))
                    return found[0] if found else None
                except Exception as e:
                    logger.info("DOCX preview conversion unavailable for %s: %s", src_docx.name, e)
                    return None

            if ext == ".pdf":
                return _create_pdf_document_from_path(filepath, filepath.name)

            if ext == ".eml":
                try:
                    content = _attached_email_markdown(filepath.read_bytes())
                except Exception:
                    logger.exception("Failed to read email attachment %s", base)
                    return {"error": "Failed to read email attachment", "filename": base}
                doc_id = _create_markdown_doc(content, "Imported attached email")
                return {"doc_id": doc_id, "filename": filepath.name}

            if ext == ".docx":
                try:
                    from src.documents.markitdown_runtime import convert_to_markdown

                    content = (convert_to_markdown(str(filepath)) or "").strip()
                except Exception as e:
                    logger.warning("Failed to extract docx attachment %s: %s", base, e)
                    content = ""
                if not content:
                    return {
                        "error": "Could not extract DOCX text. Install the markitdown and python-docx packages on the server.",
                        "filename": base,
                    }

                preview_pdf = _convert_docx_to_pdf(filepath)
                if preview_pdf:
                    return _create_pdf_document_from_path(preview_pdf, f"{title}.pdf", content)

                doc_id = _create_markdown_doc(content, "Imported from DOCX")
                return {"doc_id": doc_id, "filename": filepath.name}

            if ext in (".txt", ".md", ".markdown"):
                try:
                    content = filepath.read_text(encoding="utf-8", errors="replace")
                except Exception as e:
                    # OSError text leaks extraction path
                    logger.warning("Failed to read text attachment %s: %s", base, e)
                    return {"error": "Failed to read text file", "filename": base}
                doc_id = _create_markdown_doc(content, "Imported from email attachment")
                return {"doc_id": doc_id, "filename": filepath.name}

            return {"error": f"Unsupported attachment type: {ext}", "filename": base}
        except Exception as e:
            logger.error(f"attachment-as-doc {uid}/{index} failed: {e}")
            return {"error": _mail_error(e, folder)}

    @router.post("/attachment-path/{uid}/{index}")
    @off_loop
    async def get_attachment_path(uid: str, index: int, folder: str = Query("INBOX"), account_id: str | None = Query(None), owner: str = Depends(require_owner)):
        """Extract attachment; return path for read_file."""
        fixture_att = _fixture_attachment_source(uid, index, owner, folder)
        if fixture_att is not None:
            _row, att = fixture_att
            filename = str(att.get("filename") or f"attachment-{index}.txt")
            safe_name = re.sub(r"[^\w\s\-.]", "_", filename).strip() or f"attachment-{index}.txt"
            target_dir = attachment_extract_dir(folder, uid, owner=owner, account_id=account_id)
            target_dir.mkdir(parents=True, exist_ok=True)
            filepath = target_dir / safe_name
            filepath.write_bytes(str(att.get("content") or "").encode("utf-8"))
            return {"path": str(filepath), "filename": filepath.name, "size": filepath.stat().st_size}
        try:
            target_dir = attachment_extract_dir(folder, uid, owner=owner, account_id=account_id)
            with _imap(account_id, owner=owner) as conn:
                conn.select(_q(folder), readonly=True)
                found, filepath = _imap_attachment_to_disk(
                    conn, uid, index, target_dir,
                    known=_email_attachment_meta_cache_get(owner, account_id, folder, uid, with_parts=True))
            if not found:
                return {"error": "Email not found"}
            if not filepath:
                return {"error": f"Attachment index {index} not found"}

            return {"path": str(filepath), "filename": filepath.name, "size": filepath.stat().st_size}
        except Exception as e:
            logger.error(f"Failed to get attachment path {uid}/{index}: {e}")
            return {"error": _mail_error(e, folder)}
