"""Email routes: /contacts, /locate, /search."""

from core.off_loop import off_loop
import sqlite3 as _sql3
import email.header
import email.utils
import re
import logging
from datetime import datetime
from fastapi import Query, HTTPException, Depends
from ..imap_common import resolve_mail_folder as _resolve_mail_folder
from ..route_helpers import require_owner, require_user, _q, _mail_error, _imap, SCHEDULED_DB
from .imap_ops import _group_uid_fetch_records, _imap_uid_fetch, _imap_uid_search, _mail_folder_role_hint
from .index import (
    _email_imap_search_criteria, _email_index_rows, _email_index_search, _email_index_upsert,
    _parse_email_list_record,
)
from .tags import _email_tag_owner_clause

logger = logging.getLogger(__package__)


def register(router, ctx):
    """Add /contacts, /locate, /search to `router`; closure state shared via `ctx`."""
    _fixture_email_list = ctx._fixture_email_list

    @router.get("/contacts")
    @off_loop
    async def list_contacts(
        q: str = Query(""),
        limit: int = Query(20),
        owner: str = Depends(require_owner),
    ):
        """Distinct name/address pairs from email_tags for sender autocomplete."""
        ql = (q or "").strip().lower()
        try:
            conn = _sql3.connect(SCHEDULED_DB)
            owner_clause, owner_params = _email_tag_owner_clause(None, owner)
            rows = conn.execute(
                f"SELECT sender FROM email_tags WHERE sender IS NOT NULL AND sender != '' AND {owner_clause}",
                owner_params,
            ).fetchall()
            conn.close()
            seen = {}
            for (s,) in rows:
                try:
                    name, addr = email.utils.parseaddr(s or "")
                except Exception:
                    continue
                if not addr:
                    continue
                addr_l = addr.lower()
                if ql and ql not in (name or "").lower() and ql not in addr_l:
                    continue
                if addr_l in seen:
                    continue
                seen[addr_l] = {"name": (name or addr).strip(), "address": addr}
            items = list(seen.values())
            items.sort(key=lambda c: (
                0 if ql and (c["name"] or "").lower().startswith(ql) else 1,
                (c["name"] or c["address"]).lower(),
            ))
            return {"contacts": items[: max(1, int(limit))]}
        except Exception as e:
            logger.error(f"contacts list failed: {e}")
            return {"contacts": [], "error": _mail_error(e)}

    @router.get("/locate")
    def locate_email(ref: str = Query(..., max_length=220), owner: str = Depends(require_user)):
        from src.organise import harvest_email as organise_harvest_email
        hit = organise_harvest_email.locate(owner, ref)
        if not hit:
            raise HTTPException(404, "That email was not found in your accounts")
        return hit

    @router.get("/search")
    def search_emails(
        q: str = Query(""),
        folder: str = Query("INBOX"),
        limit: int = Query(50),
        account_id: str | None = Query(None),
        local_only: bool = Query(False),
        scope: str = Query("all"),
        owner: str = Depends(require_owner),
    ):
        """Server-side IMAP SEARCH (subject, from, body); INBOX -> All Mail on Gmail."""
        if not q or len(q) < 2:
            return {"emails": [], "total": 0, "query": q}
        # CRLF would end IMAP command early
        if "\r" in q or "\n" in q:
            raise HTTPException(400, "Invalid query")
        global_search = (scope or "all").lower() != "folder"
        fixture_result = _fixture_email_list(
            "all" if global_search else folder,
            limit,
            0,
            "all",
            None,
            owner,
            False,
            query=q,
        )
        if fixture_result is not None:
            return {
                "emails": fixture_result.get("emails") or [],
                "total": fixture_result.get("total") or 0,
                "query": q,
                "folder": folder,
                "source": "local",
                "sync": fixture_result.get("sync") or {"source": "local"},
            }
        indexed_response = None
        try:
            indexed_emails, indexed_total, indexed_at = _email_index_search(owner, account_id, folder, q, limit, global_search=global_search)
            indexed_response = {
                "emails": indexed_emails,
                "total": indexed_total,
                "query": q,
                "folder": folder,
                "source": "index",
                "sync": {
                    "source": "index",
                    "updated_at": indexed_at,
                },
            }
            if local_only:
                return indexed_response

            with _imap(account_id, owner=owner) as conn:
                effective_folder = folder
                if global_search and (folder or "").upper() == "INBOX":
                    try:
                        status, folder_lines = conn.list()
                        if status == "OK" and folder_lines:
                            for raw in folder_lines:
                                if isinstance(raw, bytes):
                                    raw = raw.decode("utf-8", errors="replace")
                                m = re.match(r"\((?P<flags>[^)]*)\)\s+\"[^\"]*\"\s+(?P<name>.+)", raw)
                                if not m:
                                    continue
                                flags = (m.group("flags") or "").lower()
                                name = m.group("name").strip().strip('"')
                                if "\\all" in flags or "all mail" in name.lower():
                                    effective_folder = name
                                    break
                    except Exception:
                        pass
                select_status, _ = conn.select(_q(effective_folder), readonly=True)
                if select_status != "OK":
                    resolved_folder = _resolve_mail_folder(conn, effective_folder, role=_mail_folder_role_hint(effective_folder))
                    if resolved_folder != effective_folder:
                        retry_status, _ = conn.select(_q(resolved_folder), readonly=True)
                        if retry_status == "OK":
                            effective_folder = resolved_folder
                            select_status = retry_status
                if select_status != "OK":
                    return {"emails": [], "total": 0, "query": q, "folder": effective_folder, "error": f"Folder not found: {effective_folder}"}

                search_cmd = _email_imap_search_criteria(q)

                status, data = _imap_uid_search(conn, search_cmd)
                if status != "OK" or not data[0]:
                    if indexed_response and indexed_response.get("emails"):
                        indexed_response["fallback"] = True
                        indexed_response["source"] = "index"
                        indexed_response["sync"] = {
                            **(indexed_response.get("sync") or {}),
                            "fallback_reason": "imap_empty" if status == "OK" else "imap_search_failed",
                        }
                        return indexed_response
                    return {
                        "emails": [],
                        "total": 0,
                        "query": q,
                        "folder": effective_folder,
                        "source": "imap",
                        "sync": {
                            "source": "imap",
                            "updated_at": datetime.utcnow().isoformat() + "Z",
                        },
                    }

                uid_list = data[0].split()
                total = len(uid_list)
                uid_list = list(reversed(uid_list))[:limit]

                uid_order = [uid.decode(errors="ignore") if isinstance(uid, bytes) else str(uid) for uid in uid_list]
                cached_rows = _email_index_rows(owner, account_id, effective_folder, uid_order)
                emails = []
                fetched_emails = []
                fetched_by_uid: dict[str, dict] = {}
                missing_uids = [u for u in uid_order if u and u not in cached_rows]
                if missing_uids:
                    try:
                        status, msg_data = _imap_uid_fetch(conn, ",".join(missing_uids), "(UID FLAGS RFC822.HEADER)")
                    except Exception as e:
                        logger.warning(f"Search header fetch failed: {e}")
                        status, msg_data = "NO", []
                    if status == "OK":
                        for meta_b, payload in _group_uid_fetch_records(msg_data):
                            try:
                                parsed = _parse_email_list_record(meta_b, payload)
                            except Exception as e:
                                logger.warning(f"Error parsing search result: {e}")
                                continue
                            if parsed:
                                fetched_by_uid[str(parsed["uid"])] = parsed
                for uid in uid_order:
                    cached = cached_rows.get(uid)
                    if cached:
                        item = dict(cached)
                        item["folder"] = effective_folder
                        emails.append(item)
                        continue
                    parsed = fetched_by_uid.get(uid)
                    if not parsed:
                        continue
                    parsed["folder"] = effective_folder
                    emails.append(parsed)
                    fetched_emails.append(parsed)
                _email_index_upsert(owner, account_id, effective_folder, fetched_emails)

                return {
                    "emails": emails,
                    "total": total,
                    "query": q,
                    "folder": effective_folder,
                    "source": "imap",
                    "sync": {
                        "source": "imap",
                        "updated_at": datetime.utcnow().isoformat() + "Z",
                    },
                }
        except Exception as e:
            logger.error(f"Search failed: {e}")
            if indexed_response and indexed_response.get("emails"):
                indexed_response["fallback"] = True
                return indexed_response
            return {"emails": [], "total": 0, "error": _mail_error(e, folder)}
