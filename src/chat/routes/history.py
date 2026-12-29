"""Session history: truncation, fork, topics."""

from core.off_loop import off_loop
import json
import os
import uuid
import logging
import re
from typing import Dict, Any, Optional

from fastapi import APIRouter, Request, HTTPException, Depends
from core import private_chats
from core.error_shape import server_error

from core.models import ChatMessage
from core.database import SessionLocal, ChatMessage as DbChatMessage, Session as DbSession
from core.deps import effective_user, require_chat_api_token_scope
from src.chat.topic_analyzer import analyze_topics
from core.upload_refs import reserve_message_upload_references
from src.trust.approvals.scopes import sanitize_client_message_metadata
from src.constants import NINFER_WIRE_KEY
from src.chat import message_undo
from src.chat.routes.sessions import (
    _message_role, _message_text, get_owned_session_or_404, verify_session_owner,
)
from src.chat.request import strip_tui_local_context
from core.request_body import json_object
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

_HISTORY_INLINE_MEDIA_THRESHOLD = 200_000
_DATA_IMAGE_RE = re.compile(r"data:image/[^;,\"]+;base64,[A-Za-z0-9+/=\s]+")


def _sft_trace_file_for_owner(owner: str | None) -> str | None:
    if not str(owner or "").startswith("sft_"):
        return None
    flag = os.getenv("OUTIS_SFT_TRACE_CAPTURE", "1").strip().lower()
    if flag in {"0", "false", "no", "off"}:
        return None
    try:
        from src.constants import DATA_DIR
        trace_dir = os.getenv("OUTIS_SFT_TRACE_DIR") or os.path.join(DATA_DIR, "sft_traces")
        return os.path.join(trace_dir, f"{owner}.jsonl")
    except Exception:
        return None


def _remove_deleted_sft_trace_rows(
    *,
    owner: str | None,
    session_id: str,
    deleted_pairs: list[dict[str, str]],
) -> list[str]:
    """Drop deleted chat attempts from training JSONL; returns removed lines (Undo)."""
    path = _sft_trace_file_for_owner(owner)
    if not path or not deleted_pairs or not os.path.exists(path):
        return []
    originals: list[str] = []
    try:
        kept: list[str] = []
        removed: list[str] = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                raw = line.rstrip("\n")
                if not raw.strip():
                    continue
                try:
                    row = json.loads(raw)
                except json.JSONDecodeError:
                    kept.append(raw)
                    continue
                if row.get("session_id") != session_id:
                    kept.append(raw)
                    continue
                row_user = str(row.get("user") or "").strip()
                row_assistant = str(row.get("assistant") or "").strip()
                should_remove = any(
                    row_user == pair.get("user", "").strip()
                    and row_assistant == pair.get("assistant", "").strip()
                    for pair in deleted_pairs
                )
                if should_remove:
                    tombstone = dict(row)
                    tombstone["deleted_from_training"] = True
                    removed.append(json.dumps(tombstone, ensure_ascii=False))
                    originals.append(raw)
                else:
                    kept.append(raw)
        with open(path, "w", encoding="utf-8") as f:
            for raw in kept:
                f.write(raw + "\n")
        if removed:
            trash_path = path + ".trash"
            with open(trash_path, "a", encoding="utf-8") as f:
                for raw in removed:
                    f.write(raw + "\n")
            logger.info(
                "Removed %d SFT trace row(s) for deleted messages in session %s",
                len(removed),
                session_id,
            )
    except Exception as exc:
        logger.warning("Failed to prune SFT trace rows for %s: %s", session_id, exc)
        return []
    return originals


def _restore_sft_trace_rows(owner: str | None, lines: list[str]) -> None:
    """message-delete Undo restores SFT lines, drops ``.trash`` tombstones."""
    path = _sft_trace_file_for_owner(owner)
    if not path or not lines:
        return
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            for raw in lines:
                f.write(raw + "\n")
        trash_path = path + ".trash"
        if not os.path.exists(trash_path):
            return
        wanted = []
        for raw in lines:
            try:
                wanted.append(json.loads(raw))
            except json.JSONDecodeError:
                pass
        kept: list[str] = []
        with open(trash_path, "r", encoding="utf-8") as f:
            for line in f:
                raw = line.rstrip("\n")
                try:
                    row = json.loads(raw)
                except json.JSONDecodeError:
                    kept.append(raw)
                    continue
                plain = {k: v for k, v in row.items() if k != "deleted_from_training"} if isinstance(row, dict) else row
                if plain in wanted:
                    wanted.remove(plain)
                    continue
                kept.append(raw)
        with open(trash_path, "w", encoding="utf-8") as f:
            for raw in kept:
                if raw.strip():
                    f.write(raw + "\n")
    except Exception as exc:
        logger.warning("Failed to restore SFT trace rows: %s", exc)


def _deleted_sft_pairs_from_db_rows(rows: list[DbChatMessage]) -> list[dict[str, str]]:
    """User/assistant pairs hit by deleted messages."""
    pairs: list[dict[str, str]] = []
    last_user = ""
    pending_deleted_user = ""
    for row in rows:
        role = str(getattr(row, "role", "") or "")
        content = str(getattr(row, "content", "") or "").strip()
        will_delete = bool(getattr(row, "_will_delete_for_sft", False))
        if role == "user":
            last_user = content
            if will_delete:
                pending_deleted_user = content
            continue
        if role != "assistant":
            continue
        if will_delete and last_user:
            pairs.append({"user": last_user, "assistant": content})
        elif pending_deleted_user:
            pairs.append({"user": pending_deleted_user, "assistant": content})
            pending_deleted_user = ""
    return pairs


def _history_display_content(content: Any) -> Any:
    """Display copy of stored content; strips inline base64 images."""
    if isinstance(content, list):
        text_parts = []
        omitted_media = 0
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str) and text:
                    text_parts.append(text)
            elif block.get("type") in {"image_url", "input_image", "audio", "input_audio"}:
                omitted_media += 1
        text = "\n".join(text_parts).strip()
        if omitted_media and not text:
            return f"[{omitted_media} media attachment{'s' if omitted_media != 1 else ''} omitted from history view]"
        return text

    if not isinstance(content, str):
        return content
    if len(content) < _HISTORY_INLINE_MEDIA_THRESHOLD and "data:image/" not in content:
        return content

    stripped = content.lstrip()
    if stripped.startswith("["):
        try:
            blocks = json.loads(content)
        except (json.JSONDecodeError, TypeError, ValueError):
            blocks = None
        if isinstance(blocks, list):
            text_parts = []
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    text = block.get("text")
                    if isinstance(text, str) and text:
                        text_parts.append(text)
            if text_parts:
                return "\n".join(text_parts).strip()

    if "data:image/" in content:
        return _DATA_IMAGE_RE.sub("[inline image omitted from history view]", content)
    return content


def _merge_continue_rows_to_delete(db_messages, db1, db2):
    """DB rows to drop when merging last two assistant messages: db2 + intervening "continue" row."""
    to_delete = [db2]
    i1 = next((i for i, m in enumerate(db_messages) if m is db1), None)
    i2 = next((i for i, m in enumerate(db_messages) if m is db2), None)
    if i1 is not None and i2 is not None and i2 - 1 > i1:
        between = db_messages[i2 - 1]
        if getattr(between, "role", "") == "user" and            "previous response was interrupted" in (getattr(between, "content", "") or ""):
            to_delete.append(between)
    return to_delete


def _is_continue_interruption_message(message: Any) -> bool:
    if isinstance(message, ChatMessage):
        role = message.role
        content = message.content
    elif isinstance(message, dict):
        role = message.get("role", "")
        content = message.get("content", "")
    else:
        role = getattr(message, "role", "")
        content = getattr(message, "content", "")
    normalized = " ".join(str(content or "").strip().lower().split())
    return role == "user" and (
        "previous response was interrupted" in normalized
        or normalized in {
            "continue from where you left off.",
            "continue from where you left off",
        }
    )


def _has_immediate_continue_marker(messages: list[Any], idx1: int, idx2: int) -> bool:
    return idx2 - idx1 == 2 and _is_continue_interruption_message(messages[idx1 + 1])


def _mark_stopped_row_resumed(session, msg1, session_id: str) -> Dict[str, Any]:
    """Resume of stopped tool turn keeps both rows; stopped one marked ``resumed``."""
    meta = msg1.metadata if isinstance(msg1, ChatMessage) else msg1.get('metadata')
    if not isinstance(meta, dict):
        meta = {}
        if isinstance(msg1, ChatMessage):
            msg1.metadata = meta
        else:
            msg1['metadata'] = meta
    meta['resumed'] = True
    db_id = meta.get('_db_id')
    with SessionLocal() as db:
        row = None
        if db_id:
            row = db.query(DbChatMessage).filter(
                DbChatMessage.session_id == session_id, DbChatMessage.id == db_id).first()
        if row is None:
            rows = (db.query(DbChatMessage)
                    .filter(DbChatMessage.session_id == session_id, DbChatMessage.role == 'assistant')
                    .order_by(DbChatMessage.timestamp.desc()).limit(2).all())
            row = rows[1] if len(rows) == 2 else None
        if row is not None:
            try:
                stored = json.loads(row.meta_data or '{}')
            except (TypeError, ValueError):
                stored = {}
            if not isinstance(stored, dict):
                stored = {}
            stored['resumed'] = True
            row.meta_data = json.dumps(stored)
            db.commit()
    return {"status": "ok", "merged": False, "reason": "tool_turn"}


_TRUNCATE_SIGNALS = {"regenerate": "regenerate", "resend": "regenerate", "edit": "edit"}


def _truncate_signal_model(db_messages, keep_count: int) -> str | None:
    """Model of first answer truncate drops (None: none dropped)."""
    for pos, row in enumerate(db_messages):
        if pos >= keep_count and row.role == "assistant":
            try:
                meta = loads_or(row.meta_data, {})
            except (TypeError, ValueError):
                meta = {}
            return str((meta.get("model") if isinstance(meta, dict) else "") or "")
    return None


def _truncate_signal_turn(db_messages, keep_count: int) -> str | None:
    """``skill_turn`` of first answer truncate drops (None: none recorded)."""
    seen_answer = False
    for pos, row in enumerate(db_messages):
        if pos < keep_count:
            continue
        if row.role == "user" and seen_answer:
            break
        if row.role != "assistant":
            continue
        seen_answer = True
        try:
            meta = loads_or(row.meta_data, {})
        except (TypeError, ValueError):
            meta = {}
        turn = meta.get("skill_turn") if isinstance(meta, dict) else None
        if isinstance(turn, str) and turn:
            return turn
    return None


def _keep_count_before_message(db_messages, before_msg_id: str | None) -> int | None:
    """Durable-history keep count before DB message id."""
    wanted = str(before_msg_id or "").strip()
    if not wanted:
        return None
    for pos, row in enumerate(db_messages):
        if str(getattr(row, "id", "")) == wanted:
            return pos
    return None


def _truncate_target(body: dict) -> tuple[int, str]:
    """(keep_count, message id) of a truncate; one of them must be named, so a bad body never empties a chat."""
    for key in ("before_msg_id", "message_id"):
        value = body.get(key)
        if value in (None, ""):
            continue
        if not isinstance(value, str) or not value.strip():
            raise HTTPException(400, f"{key} must be a message id")
        return 0, value.strip()
    keep = body.get("keep_count")
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 0:
        raise HTTPException(400, "Name the message (before_msg_id) or keep_count (0 or more)")
    return keep, ""


def setup_history_routes(session_manager, upload_handler=None) -> APIRouter:
    router = APIRouter(
        tags=["history"],
        dependencies=[Depends(require_chat_api_token_scope)],
    )

    def _reserve_message_uploads(
        request: Request,
        content: Any,
        metadata: Any = None,
    ) -> None:
        try:
            missing_id = reserve_message_upload_references(
                upload_handler,
                effective_user(request),
                content,
                metadata,
            )
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "Invalid message attachment metadata") from exc
        if missing_id:
            raise HTTPException(
                409,
                f"Referenced upload is no longer available: {missing_id}",
            )

    def _display_metadata(meta: Any) -> Any:
        """NInfer turn wire stays server-side (model context, often 100s of KB)."""
        if isinstance(meta, dict) and NINFER_WIRE_KEY in meta:
            return {k: v for k, v in meta.items() if k != NINFER_WIRE_KEY}
        return meta

    def _db_history_entry(m: DbChatMessage) -> Dict[str, Any]:
        entry = {"role": m.role, "content": strip_tui_local_context(_history_display_content(m.content))}
        meta = {}
        if m.meta_data:
            try:
                meta = json.loads(m.meta_data) or {}
            except (json.JSONDecodeError, ValueError):
                meta = {}
        meta.pop(NINFER_WIRE_KEY, None)
        meta["_db_id"] = m.id
        if m.timestamp and "timestamp" not in meta:
            meta["timestamp"] = m.timestamp.isoformat() + "Z"
        if meta:
            entry["metadata"] = meta
        return entry

    def _incognito_history(session_id: str, shape) -> Dict[str, Any]:
        """Kept in memory only; a turn that ended while nobody watched is read here."""
        from src.chat.request import _incognito_messages
        try:
            session = session_manager.get_session(session_id)
        except KeyError:
            raise HTTPException(404, f"Session '{session_id}' not found")
        with SessionLocal() as db:  # only a chat that had messages before it was private
            saved = [_db_history_entry(m) for m in db.query(DbChatMessage).filter(
                DbChatMessage.session_id == session_id).order_by(DbChatMessage.timestamp).all()]
        saved_rows = [r for r in saved if not (r.get("metadata") or {}).get("hidden")]
        rows = list(saved_rows)
        rows += [{"role": m.get("role", ""),
                  "content": strip_tui_local_context(_history_display_content(m.get("content", ""))),
                  **({"metadata": _display_metadata(m["metadata"])} if m.get("metadata") else {})}
                 for m in _incognito_messages(session_id) if not (m.get("metadata") or {}).get("hidden")]
        if not private_chats.is_temp(session_id):  # one that stays in the list
            rows.insert(len(saved_rows), {"role": "assistant", "content": private_chats.KEPT_NOTE,
                                          "metadata": {"source": "slash"}})
        return {"history": shape(rows), "model": session.model, "endpoint_url": session.endpoint_url,
                "endpoint_id": getattr(session, "endpoint_id", None), "name": session.name, "offset": 0,
                "incognito": True, "limit": len(rows), "total": len(rows), "has_more_before": False, "has_more_after": False}

    @router.get("/api/history/{session_id}")
    @off_loop
    async def get_session_history(
        request: Request,
        session_id: str,
        limit: Optional[int] = None,
        offset: Optional[int] = None,
        thinking: Optional[str] = None,
        text_only: bool = False,
    ) -> Dict[str, Any]:
        verify_session_owner(request, session_id)
        _split = str(thinking or "").strip().lower() == "split"

        def _shape(rows: list) -> list:
            if not _split:
                return rows
            from src.models.thinking_normalize import split_entry
            return [split_entry(row) for row in rows]
        if private_chats.has(session_id):
            return _incognito_history(session_id, _shape)
        if limit is not None:
            page_limit = max(1, min(int(limit), 100))
            with SessionLocal() as db:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session is None:
                    raise HTTPException(404, f"Session '{session_id}' not found")

                total = (
                    db.query(DbChatMessage)
                    .filter(DbChatMessage.session_id == session_id)
                    .count()
                )
                page_offset = int(offset) if offset is not None else max(total - page_limit, 0)
                page_offset = max(0, min(page_offset, total))
                # page-scoped; never enter ``get_session`` hydration here
                rows = (
                    db.query(DbChatMessage)
                    .filter(DbChatMessage.session_id == session_id)
                    .order_by(DbChatMessage.timestamp)
                    .offset(page_offset)
                    .limit(page_limit)
                    .all()
                )
                history_dict = [
                    entry for entry in (_db_history_entry(m) for m in rows)
                    if not (entry.get("metadata") or {}).get("hidden")
                ]
                return {
                    "history": _shape(history_dict),
                    "model": db_session.model,
                    "endpoint_url": db_session.endpoint_url,
                    "endpoint_id": getattr(db_session, "endpoint_id", None),
                    "name": db_session.name,
                    "offset": page_offset,
                    "limit": page_limit,
                    "total": total,
                    "has_more_before": page_offset > 0,
                    "has_more_after": page_offset + len(rows) < total,
                }

        try:
            session = session_manager.get_session(session_id)
        except KeyError:
            raise HTTPException(404, f"Session '{session_id}' not found")

        history_dict = []
        for msg in session.history:
            if isinstance(msg, ChatMessage):
                if msg.metadata and msg.metadata.get("hidden"):
                    continue
                entry = {"role": msg.role, "content": strip_tui_local_context(_history_display_content(msg.content))}
                if msg.metadata:
                    entry["metadata"] = _display_metadata(msg.metadata)
                history_dict.append(entry)
            elif isinstance(msg, dict):
                if msg.get("metadata", {}).get("hidden"):
                    continue
                entry = {
                    "role": msg.get("role", ""),
                    "content": strip_tui_local_context(_history_display_content(msg.get("content", ""))),
                }
                if msg.get("metadata"):
                    entry["metadata"] = _display_metadata(msg["metadata"])
                history_dict.append(entry)

        # DB fallback, display only: never write into session.history
        if not history_dict:
            with SessionLocal() as db:
                try:
                    db_messages = (
                        db.query(DbChatMessage)
                        .filter(DbChatMessage.session_id == session_id)
                        .order_by(DbChatMessage.timestamp)
                        .all()
                    )
                    history_dict = [
                        entry for entry in (_db_history_entry(m) for m in db_messages)
                        if not (entry.get("metadata") or {}).get("hidden")
                    ]
                except Exception as e:
                    logger.error(f"DB fallback failed for {session_id}: {e}")

        if text_only:
            history_dict = [{"role": e.get("role", ""), "content": e.get("content", "")} for e in history_dict]
        return {
            "history": _shape(history_dict),
            "model": session.model,
            "endpoint_url": session.endpoint_url,
            "endpoint_id": getattr(session, "endpoint_id", None),
            "name": session.name,
        }

    @router.post("/api/session/{session_id}/truncate")
    async def truncate_session(request: Request, session_id: str):
        verify_session_owner(request, session_id)
        body = await json_object(request)
        try:
            keep_count, before_msg_id = _truncate_target(body)
            signal = _TRUNCATE_SIGNALS.get(str(body.get("reason") or ""))
            signal_model = None
            signal_turn = None
            undo_token = None
            rewind_rows: list = []
            rewind_kept_last = None
            deleted_sft_pairs: list[dict[str, str]] = []
            if keep_count >= 0:
                with SessionLocal() as db:
                    all_db_messages = db.query(DbChatMessage).filter(
                        DbChatMessage.session_id == session_id
                    ).order_by(DbChatMessage.timestamp).all()
                    if before_msg_id:
                        resolved_keep_count = _keep_count_before_message(all_db_messages, before_msg_id)
                        if resolved_keep_count is None:
                            raise HTTPException(404, "Message not found")
                        keep_count = resolved_keep_count
                    for pos, row in enumerate(all_db_messages):
                        row._will_delete_for_sft = pos >= keep_count
                    deleted_sft_pairs = _deleted_sft_pairs_from_db_rows(all_db_messages)
                    if body.get("undoable"):
                        from src.chat import rewind as chat_rewind
                        rewind_kept_last = (all_db_messages[keep_count - 1].id
                                            if 0 < keep_count <= len(all_db_messages) else None)
                        rewind_rows = chat_rewind.copies(all_db_messages[keep_count:])
                    if signal:
                        sess_row = db.query(DbSession.model).filter(DbSession.id == session_id).first()
                        if private_chats.has(session_id):
                            signal = None
                        else:
                            signal_model = _truncate_signal_model(all_db_messages, keep_count)
                            signal_turn = _truncate_signal_turn(all_db_messages, keep_count)
                            if signal_model == "":
                                signal_model = (sess_row[0] if sess_row else "") or "?"
            _redo_sess, _redo_history = None, None
            if signal and signal_model is not None and signal_turn:
                try:
                    _redo_sess = session_manager.get_session(session_id)
                    _redo_history = list(_redo_sess.get_context_messages())
                except Exception:
                    _redo_sess = None
            result = session_manager.truncate_messages(session_id, keep_count)
            if signal and signal_model is not None:
                from src.lookout import review as lookout_review
                lookout_review.record_signal(effective_user(request), signal, chat=session_id, model=signal_model)
                if _redo_sess is not None:
                    from src.chat.request import queue_skill_review_signal
                    queue_skill_review_signal(_redo_sess, session_id, effective_user(request), signal,
                                              turn_id=signal_turn, history=_redo_history)
            sft_lines = _remove_deleted_sft_trace_rows(
                owner=effective_user(request),
                session_id=session_id,
                deleted_pairs=deleted_sft_pairs,
            )
            if rewind_rows and result:
                from src.chat import rewind as chat_rewind
                undo_token = chat_rewind.snapshot(session_id, effective_user(request), rewind_kept_last,
                                                  rewind_rows, sft_lines)
            out = {"status": "ok", "kept": keep_count, "truncated": result}
            if undo_token and result:
                out["undo_token"] = undo_token
            return out
        except KeyError:
            raise HTTPException(404, "Session not found")
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Truncate error {session_id}: {e}")
            raise server_error("Truncating the chat failed", e) from e

    @router.post("/api/session/{session_id}/untruncate")
    async def untruncate_session(request: Request, session_id: str):
        """Undo truncate (src/chat/rewind.py); 409 if chat moved on."""
        verify_session_owner(request, session_id)
        from src.chat import rewind as chat_rewind
        body = await json_object(request)
        try:
            n = chat_rewind.restore(session_manager, session_id, effective_user(request), str(body.get("token") or ""),
                                    restore_sft=_restore_sft_trace_rows)
        except chat_rewind.RewindUndoError as exc:
            raise HTTPException(exc.status, str(exc))
        return {"status": "ok", "restored": n}

    @router.post("/api/session/{session_id}/message")
    async def add_message(request: Request, session_id: str):
        """Add message (slash command persistence)."""
        verify_session_owner(request, session_id)
        body = await json_object(request)
        try:
            role = body.get("role", "assistant")
            content = body.get("content", "")
            if role not in ("user", "assistant"):
                raise HTTPException(400, "role must be user or assistant")
            if not isinstance(content, str) or not content:
                raise HTTPException(400, "content is required")
            metadata = sanitize_client_message_metadata(body.get("metadata"))
            _reserve_message_uploads(request, content, metadata)
            msg = ChatMessage(role=role, content=content, metadata=metadata)
            session_manager.add_message(session_id, msg)
            return {"status": "ok"}
        except KeyError:
            raise HTTPException(404, "Session not found")

    @router.post("/api/session/{session_id}/delete-messages")
    async def delete_messages(request: Request, session_id: str):
        """Delete messages by DB id (or legacy index)."""
        verify_session_owner(request, session_id)
        body = await json_object(request)
        try:
            msg_ids = body.get("msg_ids", [])
            indices = body.get("indices")

            session = session_manager.get_session(session_id)
            with SessionLocal() as db:
                all_db_messages = db.query(DbChatMessage).filter(
                    DbChatMessage.session_id == session_id
                ).order_by(DbChatMessage.timestamp).all()
                delete_id_set = set(msg_ids or [])
                delete_index_set = set(indices or [])
                for pos, row in enumerate(all_db_messages):
                    row._will_delete_for_sft = (
                        (bool(delete_id_set) and row.id in delete_id_set)
                        or (not delete_id_set and bool(delete_index_set) and pos in delete_index_set)
                    )
                deleted_sft_pairs = _deleted_sft_pairs_from_db_rows(all_db_messages)

                undo_token = None
                held_rows = []
                if msg_ids:
                    deleted = 0
                    removed_rows = []
                    for mid in dict.fromkeys(msg_ids):
                        db_msg = db.query(DbChatMessage).filter(
                            DbChatMessage.id == mid,
                            DbChatMessage.session_id == session_id,
                        ).first()
                        if db_msg:
                            removed_rows.append(db_msg)
                            db.delete(db_msg)
                            deleted += 1
                    held_rows = message_undo.snapshot(removed_rows)
                    message_undo.removing(db, session_id, removed_rows)

                    def _get_db_id(m):
                        meta = m.metadata if isinstance(m, ChatMessage) else (m.get('metadata') if isinstance(m, dict) else None)
                        return meta.get('_db_id') if isinstance(meta, dict) else None
                    session.history = [m for m in session.history if _get_db_id(m) not in msg_ids]
                elif indices:
                    indices = sorted(indices, reverse=True)
                    db_messages = db.query(DbChatMessage).filter(
                        DbChatMessage.session_id == session_id
                    ).order_by(DbChatMessage.timestamp).all()

                    message_undo.removing(db, session_id, [db_messages[i] for i in indices
                                                           if 0 <= i < len(db_messages)])
                    deleted = 0
                    for idx in indices:
                        if 0 <= idx < len(db_messages):
                            db.delete(db_messages[idx])
                            deleted += 1
                        if 0 <= idx < len(session.history):
                            session.history.pop(idx)
                else:
                    return {"status": "ok", "deleted": 0}

                session.message_count = len(session.history)
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session:
                    db_session.message_count = len(session.history)
                    from datetime import datetime, timezone
                    db_session.updated_at = datetime.now(timezone.utc)

                db.commit()
                sft_lines = _remove_deleted_sft_trace_rows(
                    owner=effective_user(request),
                    session_id=session_id,
                    deleted_pairs=deleted_sft_pairs,
                )
                if held_rows:
                    undo_token = message_undo.hold(effective_user(request), session_id, held_rows, sft_lines)
                return {"status": "ok", "deleted": deleted, "undo": undo_token}
        except KeyError:
            raise HTTPException(404, "Session not found")
        except Exception as e:
            logger.error(f"Delete messages error {session_id}: {e}")
            raise server_error("Deleting messages failed", e) from e

    @router.post("/api/session/{session_id}/restore-messages")
    async def restore_messages(request: Request, session_id: str):
        """Restore messages from delete-messages. Body ``{"undo": "<token>"}``."""
        verify_session_owner(request, session_id)
        body = await json_object(request, required=False)
        undo_token = str((body or {}).get("undo") or "")
        held = message_undo.take(effective_user(request), session_id, undo_token)
        if held is None:
            raise HTTPException(410, "Too late to undo; the messages are gone.")
        rows = held["rows"]
        with SessionLocal() as db:
            try:
                existing = {r.id for r in db.query(DbChatMessage.id).filter(
                    DbChatMessage.id.in_([row["id"] for row in rows])).all()}
                back = [DbChatMessage(**row) for row in rows if row["id"] not in existing]
                db.add_all(back)
                message_undo.restoring(db, session_id, back)
                db.commit()
            except Exception:
                db.rollback()
                message_undo.give_back(undo_token, held)
                raise
            db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
            if db_session is not None:
                db_session.message_count = db.query(DbChatMessage).filter(
                    DbChatMessage.session_id == session_id).count()
                db.commit()
        _restore_sft_trace_rows(effective_user(request), held.get("sft_lines") or [])
        try:
            session_manager._load_session_from_db(session_id)
        except KeyError:
            raise HTTPException(404, "Session not found")
        return {"status": "ok", "restored": len(rows)}

    @router.post("/api/session/{session_id}/edit-message")
    async def edit_message(request: Request, session_id: str):
        """Edit message content by DB id."""
        verify_session_owner(request, session_id)
        body = await json_object(request)
        try:
            msg_id = body.get("msg_id")
            content = body.get("content")
            if not msg_id or content is None:
                raise HTTPException(400, "msg_id and content are required")

            _reserve_message_uploads(request, content)

            session = session_manager.get_session(session_id)
            with SessionLocal() as db:
                db_msg = db.query(DbChatMessage).filter(
                    DbChatMessage.id == msg_id,
                    DbChatMessage.session_id == session_id,
                ).first()
                if not db_msg:
                    raise HTTPException(404, "Message not found")

                db_msg.content = content
                meta = {}
                if db_msg.meta_data:
                    try: meta = json.loads(db_msg.meta_data)
                    except (json.JSONDecodeError, ValueError): pass
                meta['edited'] = True
                db_msg.meta_data = json.dumps(meta)

                for hmsg in session.history:
                    hmeta = hmsg.metadata if isinstance(hmsg, ChatMessage) else hmsg.get('metadata')
                    if isinstance(hmeta, dict) and hmeta.get('_db_id') == msg_id:
                        if isinstance(hmsg, ChatMessage):
                            hmsg.content = content
                            hmsg.metadata['edited'] = True
                        elif isinstance(hmsg, dict):
                            hmsg['content'] = content
                            hmsg['metadata']['edited'] = True
                        break

                db.commit()
                return {"status": "ok"}
        except KeyError:
            raise HTTPException(404, "Session not found")
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Edit message error {session_id}: {e}")
            raise server_error("Editing the message failed", e) from e

    @router.post("/api/session/{session_id}/mark-stopped")
    @off_loop
    async def mark_stopped(request: Request, session_id: str):
        """Mark last assistant message stopped by user."""
        verify_session_owner(request, session_id)
        try:
            session = session_manager.get_session(session_id)
            for msg in reversed(session.history):
                if (isinstance(msg, ChatMessage) and msg.role == 'assistant') or \
                   (isinstance(msg, dict) and msg.get('role') == 'assistant'):
                    if isinstance(msg, ChatMessage):
                        if not msg.metadata:
                            msg.metadata = {}
                        msg.metadata['stopped'] = True
                        if not msg.metadata.get('model'):
                            msg.metadata['model'] = session.model
                    else:
                        if 'metadata' not in msg:
                            msg['metadata'] = {}
                        msg['metadata']['stopped'] = True
                        if not msg['metadata'].get('model'):
                            msg['metadata']['model'] = session.model
                    break
            with SessionLocal() as db:
                import json as _json
                db_messages = (
                    db.query(DbChatMessage)
                    .filter(DbChatMessage.session_id == session_id, DbChatMessage.role == 'assistant')
                    .order_by(DbChatMessage.timestamp.desc())
                    .first()
                )
                if db_messages:
                    meta = {}
                    if db_messages.meta_data:
                        try:
                            meta = _json.loads(db_messages.meta_data)
                        except (json.JSONDecodeError, ValueError):
                            pass
                    meta['stopped'] = True
                    if not meta.get('model'):
                        meta['model'] = session.model
                    db_messages.meta_data = _json.dumps(meta)
                    db.commit()
            session_manager.save_sessions()
            return {"status": "ok"}
        except KeyError:
            raise HTTPException(404, "Session not found")
        except Exception as e:
            logger.error(f"Mark stopped error {session_id}: {e}")
            raise server_error("Marking the reply stopped failed", e) from e

    @router.post("/api/session/{session_id}/update-last-meta")
    async def update_last_meta(request: Request, session_id: str):
        """Merge metadata into last assistant message (e.g. variants)."""
        verify_session_owner(request, session_id)
        body = await json_object(request)
        try:
            # server-owned keys (tool cards, NInfer wire) never merged from caller.
            meta_update = sanitize_client_message_metadata(body.get("metadata", {}))
            if not isinstance(meta_update, dict):
                meta_update = {}
            session = session_manager.get_session(session_id)

            for msg in reversed(session.history):
                if (isinstance(msg, ChatMessage) and msg.role == 'assistant') or \
                   (isinstance(msg, dict) and msg.get('role') == 'assistant'):
                    if isinstance(msg, ChatMessage):
                        if not msg.metadata:
                            msg.metadata = {}
                        msg.metadata.update(meta_update)
                    else:
                        if 'metadata' not in msg:
                            msg['metadata'] = {}
                        msg['metadata'].update(meta_update)
                    break

            with SessionLocal() as db:
                import json as _json
                db_msg = (
                    db.query(DbChatMessage)
                    .filter(DbChatMessage.session_id == session_id, DbChatMessage.role == 'assistant')
                    .order_by(DbChatMessage.timestamp.desc())
                    .first()
                )
                if db_msg:
                    meta = {}
                    if db_msg.meta_data:
                        try: meta = _json.loads(db_msg.meta_data)
                        except (json.JSONDecodeError, ValueError): pass
                    meta.update(meta_update)
                    db_msg.meta_data = _json.dumps(meta)
                    db.commit()
            session_manager.save_sessions()
            return {"status": "ok"}
        except KeyError:
            raise HTTPException(404, "Session not found")
        except Exception as e:
            logger.error(f"Update last meta error {session_id}: {e}")
            raise server_error("Updating the last message failed", e) from e

    @router.post("/api/session/{session_id}/merge-last-assistant")
    async def merge_last_assistant(request: Request, session_id: str):
        """Merge last two assistant messages (continue)."""
        verify_session_owner(request, session_id)
        body = await json_object(request)
        try:
            separator = body.get("separator", "\n\n")
            session = session_manager.get_session(session_id)

            ai_indices = []
            for i, msg in enumerate(session.history):
                role = msg.role if isinstance(msg, ChatMessage) else msg.get('role', '')
                if role == 'assistant':
                    ai_indices.append(i)

            if len(ai_indices) < 2:
                return {"status": "ok", "merged": False}

            idx1, idx2 = ai_indices[-2], ai_indices[-1]
            if not _has_immediate_continue_marker(session.history, idx1, idx2):
                return {"status": "ok", "merged": False, "reason": "no_continue_marker"}

            msg1, msg2 = session.history[idx1], session.history[idx2]

            content1 = msg1.content if isinstance(msg1, ChatMessage) else msg1.get('content', '')
            content2 = msg2.content if isinstance(msg2, ChatMessage) else msg2.get('content', '')
            merged_content = content1 + separator + content2

            meta1 = (msg1.metadata if isinstance(msg1, ChatMessage) else msg1.get('metadata')) or {}
            meta2 = (msg2.metadata if isinstance(msg2, ChatMessage) else msg2.get('metadata')) or {}
            if meta1.get('tool_events') or meta2.get('tool_events'):
                return _mark_stopped_row_resumed(session, msg1, session_id)
            merged_meta = {**meta1, **meta2}
            thinking1 = str(meta1.get('thinking') or '').strip()
            thinking2 = str(meta2.get('thinking') or '').strip()
            if thinking1 and thinking2:
                merged_meta['thinking'] = thinking1 + "\n\n(continued)\n\n" + thinking2
            elif thinking1:
                merged_meta['thinking'] = thinking1
            merged_meta.pop('stopped', None)
            merged_meta.pop('thinking_interrupted', None)

            if isinstance(msg1, ChatMessage):
                msg1.content = merged_content
                msg1.metadata = merged_meta
            else:
                msg1['content'] = merged_content
                msg1['metadata'] = merged_meta

            remove_indices = [idx2, idx1 + 1]

            for ri in sorted(remove_indices, reverse=True):
                session.history.pop(ri)

            with SessionLocal() as db:
                import json as _json
                db_messages = (
                    db.query(DbChatMessage)
                    .filter(DbChatMessage.session_id == session_id)
                    .order_by(DbChatMessage.timestamp)
                    .all()
                )
                ai_db = [(i, m) for i, m in enumerate(db_messages) if m.role == 'assistant']
                if len(ai_db) >= 2:
                    (db_idx1, db1), (db_idx2, db2) = ai_db[-2], ai_db[-1]
                    if _has_immediate_continue_marker(db_messages, db_idx1, db_idx2):
                        db1.content = merged_content
                        db1.meta_data = _json.dumps(merged_meta)

                        for _row in _merge_continue_rows_to_delete(db_messages, db1, db2):
                            db.delete(_row)

                        db.commit()
            session_manager.save_sessions()
            return {"status": "ok", "merged": True}
        except KeyError:
            raise HTTPException(404, "Session not found")
        except Exception as e:
            logger.error(f"Merge assistant error {session_id}: {e}")
            raise server_error("Merging the last reply failed", e) from e

    @router.post("/api/session/{session_id}/fork")
    async def fork_session(request: Request, session_id: str):
        """New session with messages copied up to keep_count."""
        verify_session_owner(request, session_id)
        if private_chats.has(session_id):
            raise HTTPException(400, private_chats.NO_COPY)
        body = await json_object(request)
        try:
            keep_count = body.get("keep_count", 0)

            try:
                source = session_manager.get_session(session_id)
            except KeyError:
                raise HTTPException(404, "Session not found")
            if not source:
                raise HTTPException(404, "Session not found")

            new_id = str(uuid.uuid4())
            fork_name = f"\u2ADD {source.name}"
            new_session = session_manager.create_session(
                session_id=new_id,
                name=fork_name,
                endpoint_url=source.endpoint_url,
                model=source.model,
                owner=getattr(source, 'owner', None),
                endpoint_id=getattr(source, 'endpoint_id', None),
            )

            msgs_to_copy = source.history[:keep_count]
            from src.chat import branch as chat_branch
            summary_map = chat_branch.copy_summaries(
                session_id, new_id, msgs_to_copy, getattr(source, 'owner', None))
            for msg in msgs_to_copy:
                meta = dict(msg.metadata) if isinstance(msg.metadata, dict) else None
                if meta:
                    meta = chat_branch.remap_summary(meta, summary_map)
                new_session.add_message(ChatMessage(msg.role, msg.content, meta))
                if meta:
                    chat_branch.link_summary_message(new_session, meta)
            from src.trust import chat_grants
            chat_grants.inherit(session_id, new_id, msgs_to_copy)
            from src.mcp_host import chat_servers
            chat_servers.inherit(session_id, new_id)
            try:
                from src.automations.event_bus import fire_event
                fire_event("session_created", getattr(source, 'owner', None))
            except Exception:
                logger.debug("session_created event dispatch failed", exc_info=True)

            return {
                "status": "ok",
                "id": new_id,
                "name": fork_name,
                "kept": len(msgs_to_copy),
            }
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Fork error {session_id}: {e}")
            raise server_error("Forking the chat failed", e) from e

    @router.get("/api/conversations/topics")
    @off_loop  # Reads every chat (seconds on a big install); never on the request loop
    async def get_conversation_topics(request: Request) -> Dict[str, Any]:
        from core.deps import require_user
        user = require_user(request)
        try:
            return analyze_topics(session_manager, owner=user or None)
        except Exception as e:
            raise server_error("Topic analysis failed", e) from e

    @router.get("/api/session/{session_id}/prompt-part/{part_hash}")
    async def get_prompt_part(request: Request, session_id: str, part_hash: str) -> Dict[str, Any]:
        """Redacted text of one model-request part. Owner only; hash must be in saved message."""
        verify_session_owner(request, session_id)
        from src.agent.prompt import manifest as prompt_manifest
        if not prompt_manifest.HASH_RE.match(part_hash or ""):
            raise HTTPException(400, "Invalid part id")
        if not prompt_manifest.session_names_hash(session_id, part_hash):
            raise HTTPException(404, "Not part of this chat")
        row = prompt_manifest.load_text(part_hash)
        if row is None:
            raise HTTPException(404, "Full text no longer kept")
        return row

    @router.get("/api/session/{session_id}/context")
    @off_loop
    async def get_session_context_usage(request: Request, session_id: str) -> Dict[str, Any]:
        """Chat context usage from last turn's full prompt (estimate before first); ``breakdown`` lists parts."""
        session = get_owned_session_or_404(request, session_id, session_manager)

        try:
            from src.agent.context.compactor import compaction_start_percent
            from src.models.context import estimate_tokens, get_context_length_quick as get_context_length
            from src.models.profiles import supports_user_thinking_toggle

            from src.agent.prompt.usage import header_usage
            from src.agent.stopped_turn import fit_trail_usage as _fit_trail, trail_usage as _trail_usage

            messages = session.get_context_messages()
            ctx_len = int(get_context_length(session.endpoint_url, session.model) or 0)
            usage = header_usage(session_id, session, ctx_len)
            used = int(usage["used"])
            ctx_len = int(usage["context_length"] or 0)
            thinking_supported = supports_user_thinking_toggle(session.model)
            pct = round((used / ctx_len) * 100, 1) if ctx_len else 0.0
            pct = max(0.0, min(100.0, pct))
            auto_threshold = round(compaction_start_percent(ctx_len), 1)
            visible_messages = sum(
                1 for m in session.history
                if not (getattr(m, "metadata", None) or {}).get("hidden")
            )
            compacted_messages = sum(
                1 for m in session.history
                if (getattr(m, "metadata", None) or {}).get("compacted")
            )
            can_compact = int(estimate_tokens(messages)) > 0
            cost_usd = 0.0
            for m in session.history:
                try:
                    cost_usd += float((getattr(m, "metadata", None) or {}).get("cost_usd") or 0)
                except (TypeError, ValueError):
                    continue
            return {
                "session_id": session_id,
                "cost_usd": round(cost_usd, 6),
                "model": session.model,
                "endpoint_url": session.endpoint_url,
                "endpoint_id": getattr(session, "endpoint_id", None),
                "used_tokens": used,
                "context_length": ctx_len,
                "context_percent": pct,
                "breakdown": usage["breakdown"],
                "usage_basis": usage["basis"],
                "usage_source": usage["source"],
                "usage_at": usage["at"],
                "usage_tool_count": usage.get("tool_count", 0),
                "usage_injected": usage.get("injected"),  # Injected per knowledge kind
                "usage_cache": usage.get("cache"),
                # part of Chat; never above Chat row
                "usage_trail": _fit_trail(usage.get("trail") or _trail_usage(messages),
                                          int((usage.get("breakdown") or {}).get("messages") or 0)),
                "messages": visible_messages,
                "context_messages": len(messages),
                "compacted_messages": compacted_messages,
                "can_compact": can_compact,
                "should_compact": pct >= auto_threshold,
                "auto_compact_threshold": auto_threshold,
                "memory_extraction_enabled": getattr(session, "memory_extraction_enabled", True) is not False,
                "memory_injection_enabled": getattr(session, "memory_injection_enabled", True) is not False,
                "skill_injection_enabled": getattr(session, "skill_injection_enabled", True) is not False,
                "thinking_mode": getattr(session, "thinking_mode", "") or "",
                "thinking_supported": thinking_supported,
                "temperature_override": getattr(session, "temperature_override", None),
            }
        except Exception as e:
            logger.error(f"Context usage error {session_id}: {e}")
            raise server_error("Reading context usage failed", e) from e

    @router.post("/api/session/{session_id}/memory-extraction")
    async def set_session_memory_extraction(request: Request, session_id: str) -> Dict[str, Any]:
        """Toggle memory extraction for one chat."""
        session = get_owned_session_or_404(request, session_id, session_manager)

        body = await json_object(request, required=False)
        if "enabled" not in body:
            raise HTTPException(400, "Missing enabled")
        enabled = bool(body.get("enabled"))

        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if not db_session:
                    raise HTTPException(404, "Session not found")
                db_session.memory_extraction_enabled = enabled
                db.commit()
                session.memory_extraction_enabled = enabled
                return {"status": "success", "memory_extraction_enabled": enabled}
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.error(f"Memory extraction toggle error {session_id}: {e}")
                raise HTTPException(500, "Failed to update memory extraction")

    @router.post("/api/session/{session_id}/skill-injection")
    async def set_session_skill_injection(request: Request, session_id: str) -> Dict[str, Any]:
        """Toggle skill injection for one chat."""
        session = get_owned_session_or_404(request, session_id, session_manager)

        body = await json_object(request, required=False)
        if "enabled" not in body:
            raise HTTPException(400, "Missing enabled")
        enabled = bool(body.get("enabled"))

        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if not db_session:
                    session.skill_injection_enabled = enabled
                    session_manager.save_sessions()
                    return {"status": "success", "skill_injection_enabled": enabled}
                db_session.skill_injection_enabled = enabled
                db.commit()
                session.skill_injection_enabled = enabled
                return {"status": "success", "skill_injection_enabled": enabled}
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.error(f"Skill injection toggle error {session_id}: {e}")
                raise HTTPException(500, "Failed to update skill injection")

    @router.post("/api/session/{session_id}/memory-injection")
    async def set_session_memory_injection(request: Request, session_id: str) -> Dict[str, Any]:
        """Toggle memory injection for one chat."""
        session = get_owned_session_or_404(request, session_id, session_manager)

        body = await json_object(request, required=False)
        if "enabled" not in body:
            raise HTTPException(400, "Missing enabled")
        enabled = bool(body.get("enabled"))

        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if not db_session:
                    session.memory_injection_enabled = enabled
                    session_manager.save_sessions()
                    return {"status": "success", "memory_injection_enabled": enabled}
                db_session.memory_injection_enabled = enabled
                db.commit()
                session.memory_injection_enabled = enabled
                return {"status": "success", "memory_injection_enabled": enabled}
            except HTTPException:
                raise
            except Exception as e:
                db.rollback()
                logger.error(f"Memory injection toggle error {session_id}: {e}")
                raise HTTPException(500, "Failed to update memory injection")

    @router.post("/api/session/{session_id}/generation-settings")
    async def set_session_generation_settings(request: Request, session_id: str) -> Dict[str, Any]:
        verify_session_owner(request, session_id, session_manager)
        try:
            session = session_manager.get_session(session_id)
            body = await json_object(request)
        except KeyError:
            raise HTTPException(404, "Session not found")
        mode = getattr(session, "thinking_mode", "") or ""
        raw_effort = body.get("reasoning_effort")
        from src.models.reasoning_effort import STANDARD_REASONING_LEVELS
        if raw_effort is not None:
            clean_effort = str(raw_effort).strip().lower()
            if clean_effort in {"", "default"}:
                mode = ""
            elif clean_effort in STANDARD_REASONING_LEVELS:
                mode = f"effort:{clean_effort}"
            else:
                raise HTTPException(400, "Invalid reasoning effort")
        elif "thinking_mode" in body:
            raw_mode = str(body.get("thinking_mode") or "").strip().lower()
            if raw_mode.startswith("effort:") and raw_mode[7:].strip() in STANDARD_REASONING_LEVELS:
                mode = f"effort:{raw_mode[7:].strip()}"
            elif raw_mode in {"", "default", "on", "off"}:
                mode = "" if raw_mode == "default" else raw_mode
            else:
                raise HTTPException(400, "Invalid thinking mode")

        if "temperature_override" in body:
            temperature = body.get("temperature_override")
            temperature = None if temperature in (None, "") else max(0.0, min(2.0, float(temperature)))
        else:
            temperature = getattr(session, "temperature_override", None)

        with SessionLocal() as db:
            row = db.query(DbSession).filter(DbSession.id == session_id).first()
            if not row:
                raise HTTPException(404, "Session not found")
            row.thinking_mode, row.temperature_override = mode, temperature
            db.commit()
            session.thinking_mode, session.temperature_override = mode, temperature
            resp_effort = mode[7:] if mode.startswith("effort:") else ("default" if mode == "" else None)
            return {
                "status": "success",
                "thinking_mode": mode,
                "reasoning_effort": resp_effort,
                "temperature_override": temperature,
            }

    return router
