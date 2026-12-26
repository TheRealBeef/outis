"""Agent tools for AI-to-AI sessions."""
import asyncio
import json
import logging
import uuid
from typing import Dict, Optional

from core.models import get_session_manager_instance
from src.models.resolve import AI_CHAT_TIMEOUT
from src.tools.utils import invalid_args

logger = logging.getLogger(__name__)


COPIED_SESSION_SETTINGS = (
    "thinking_mode", "temperature_override", "memory_extraction_enabled",
    "memory_injection_enabled", "skill_injection_enabled",
)


def _default_chat_runtime(owner: Optional[str]) -> Optional[tuple]:
    """Default chat model (endpoint_url, model, headers, endpoint_id) or None."""
    from core.database import ModelEndpoint, SessionLocal
    from core.deps import owner_filter
    from src.models.endpoints import build_chat_url, build_headers, normalize_base
    from src.settings.store import load_settings
    settings = load_settings()
    model = str(settings.get("default_model") or "").strip()
    ep_id = str(settings.get("default_endpoint_id") or "").strip()
    if not ep_id:
        from src.models.role_resolve import loaded_target
        loaded = loaded_target("main", settings)
        if loaded and loaded.get("usable"):
            ep_id, model = loaded["endpoint_id"], loaded["model"]
    if not model or not ep_id:
        return None
    with SessionLocal() as db:
        q = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id, ModelEndpoint.is_enabled == True)  # noqa: E712
        if owner:
            q = owner_filter(q, ModelEndpoint, owner)
        ep = q.first()
        if not ep:
            return None
        base = ep.base_url or ""
        headers = build_headers(ep.api_key, base) if ep.api_key else {}
        return build_chat_url(normalize_base(base)), model, dict(headers or {}), ep.id


def _copy_session_settings(manager, sid: str, source, *, with_cwd: bool = False) -> None:
    """Copy generation / memory settings of ``source`` (+ workspace with ``with_cwd``)."""
    keys = COPIED_SESSION_SETTINGS + (("cwd",) if with_cwd else ())
    values = {k: getattr(source, k) for k in keys if hasattr(source, k)}
    if not values:
        return
    try:
        from core.database import Session as DbSession, SessionLocal
        with SessionLocal() as db:
            row = db.query(DbSession).filter(DbSession.id == sid).first()
            if row is not None:
                for key, value in values.items():
                    setattr(row, key, value)
                db.commit()
    except Exception:
        logger.debug("create_session: could not persist copied settings", exc_info=True)
    try:
        sess = manager.get_session(sid)
    except KeyError:
        sess = None
    if sess is not None:
        for key, value in values.items():
            setattr(sess, key, value)


def copy_chat_settings(source_id: str, target_id: str, owner: Optional[str] = None) -> bool:
    """Copy settings and workspace of ``source_id`` to ``target_id`` (same owner)."""
    manager = get_session_manager_instance()
    if not manager or not source_id or not target_id:
        return False
    try:
        source = manager.get_session(source_id)
    except KeyError:
        return False
    if source is None or (owner and getattr(source, "owner", None) != owner):
        return False
    _copy_session_settings(manager, target_id, source, with_cwd=True)
    return True


async def create_session(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """Create chat session; line 1 = name. Inherits this chat's settings."""
    _session_manager = get_session_manager_instance()
    if not _session_manager:
        return {"error": "Session manager not available"}

    lines = content.strip().split("\n")
    name = lines[0].strip() if lines else ""

    if not name:
        return invalid_args("Session name cannot be empty")

    source = _session_manager.get_session(session_id) if session_id else None
    if source is not None and owner and getattr(source, "owner", None) != owner:
        source = None
    endpoint_id = None
    cwd = None
    if source is not None and str(getattr(source, "model", "") or ""):
        url = str(getattr(source, "endpoint_url", "") or "")
        model = str(source.model)
        headers = dict(getattr(source, "headers", None) or {})
        endpoint_id = getattr(source, "endpoint_id", None)
        cwd = getattr(source, "cwd", None)
    else:
        source = None
        runtime = await asyncio.to_thread(_default_chat_runtime, owner)
        if runtime is None:
            return {"error": "No default chat model is set (Settings > Roles > Main)"}
        url, model, headers, endpoint_id = runtime

    sid = str(uuid.uuid4())[:8]
    try:
        _session_manager.create_session(
            session_id=sid,
            name=name,
            endpoint_url=url,
            model=model,
            owner=owner,
            cwd=cwd,
            headers=headers,
            endpoint_id=endpoint_id,
        )
        sess = _session_manager.get_session(sid)
        if sess is not None:
            sess.headers = dict(headers or {})
        if source is not None:
            _copy_session_settings(_session_manager, sid, source)
        try:
            from src.automations.event_bus import fire_event
            fire_event("session_created", owner)
        except Exception:
            logger.debug("session_created event dispatch failed", exc_info=True)

        return {"session_id": sid, "name": name, "model": model, "endpoint_url": url,
                "settings_from": "this chat" if source is not None else "the default chat model"}
    except Exception as e:
        logger.error(f"create_session failed: {e}")
        return {"error": f"Failed to create session: {e}"}

async def list_sessions(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """List sessions, newest first. Content = optional name filter."""
    _session_manager = get_session_manager_instance()
    if not _session_manager:
        return {"error": "Session manager not available"}

    keyword = content.strip().lower() if content.strip() else None

    try:
        from core.database import SessionLocal, Session as DbSession
        from datetime import datetime, timezone

        with SessionLocal() as db:
            db_rows = {r.id: r for r in db.query(DbSession).all()}

        # SECURITY: caller's sessions only; None returns every user's.
        sessions = _session_manager.get_sessions_for_user(owner)
        rows = []
        for sid, sess in sessions.items():
            if (sess.name or "").startswith("SFT trace batch"):
                continue
            if keyword and keyword not in (sess.name or "").lower():
                continue
            db_row = db_rows.get(sid)
            ts = None
            if db_row:
                ts = getattr(db_row, 'last_accessed', None) or getattr(db_row, 'updated_at', None) or getattr(db_row, 'created_at', None)
            rows.append((ts, sid, sess))

        rows.sort(key=lambda r: r[0] or datetime.min, reverse=True)

        def _rel(ts):
            if not ts:
                return 'never'
            now = datetime.utcnow()
            try:
                if ts.tzinfo is not None:
                    now = datetime.now(timezone.utc)
                diff = (now - ts).total_seconds()
            except Exception:
                return 'unknown'
            if diff < 60: return 'just now'
            if diff < 3600: return f'{int(diff / 60)}m ago'
            if diff < 86400: return f'{int(diff / 3600)}h ago'
            if diff < 86400 * 7: return f'{int(diff / 86400)}d ago'
            return ts.strftime('%Y-%m-%d')

        lines = []
        for i, (ts, sid, sess) in enumerate(rows):
            safe_name = (sess.name or "Untitled").replace("[", "\\[").replace("]", "\\]")
            msg_count = getattr(sess, "message_count", 0) or 0
            model = getattr(sess, "model", "unknown")
            marker = " ← current chat" if sid == session_id else (" ← most recent" if i == 0 else "")
            lines.append(f"- **[{safe_name}](#session-{sid})** (id: `{sid}`, model: {model}, {msg_count} msgs, last active {_rel(ts)}){marker}")

        if not lines:
            return {"results": "No sessions found" + (f" matching '{keyword}'" if keyword else "") + "."}

        return {
            "results": (
                f"Found {len(rows)} session(s), sorted most-recent first:\n"
                + "\n".join(lines)
                + "\nFor the previous/last chat, exclude the row marked current chat. Use the exact returned ID, not an alias. If the target is ambiguous, ask using chat titles before changing anything."
                + "\n\nAssistant: when replying to the user, preserve the chat-title markdown links exactly as shown, e.g. `[Chat](#session-id)`. Do not rewrite this as a plain, non-clickable table."
            )
        }
    except Exception as e:
        logger.error(f"list_sessions failed: {e}")
        return {"error": str(e)}

async def send_to_session(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """Send message to session. Line 1 session_id, rest message."""
    _session_manager = get_session_manager_instance()
    from src.models.llm_core import llm_call_async
    from core.models import ChatMessage

    if not _session_manager:
        return {"error": "Session manager not available"}

    lines = content.strip().split("\n", 1)
    if len(lines) < 2:
        return invalid_args("Need 2 lines: session_id, then message")

    target_sid = lines[0].strip()
    message = lines[1].strip()

    try:
        sess = _session_manager.get_session(target_sid)
    except KeyError:
        return {"error": f"Session '{target_sid}' not found"}
    except Exception as e:
        logger.warning("send_to_session failed to load session %s: %s", target_sid, e)
        return {"error": f"Session '{target_sid}' could not be loaded"}
    if not sess:
        return {"error": f"Session '{target_sid}' not found"}

    # SECURITY: exact owner match; null-owner excluded.
    if owner and getattr(sess, "owner", None) != owner:
        return {"error": f"Session '{target_sid}' not found"}

    if not message:
        return invalid_args("No message provided")

    try:
        context = await asyncio.to_thread(sess.get_context_messages)
        endpoint_url = str(getattr(sess, "endpoint_url", "") or "")
        model = str(getattr(sess, "model", "") or "")
        if model == "fixture-tool-model" or "host.docker.internal:8003" in endpoint_url:
            transcript_lines = []
            for msg in context[-12:]:
                role = msg.get("role", "unknown")
                text = (msg.get("content") or "").strip()
                if text:
                    transcript_lines.append(f"{role}: {text}")
            transcript = "\n".join(transcript_lines) or "(no transcript messages)"
            return {
                "session_id": target_sid,
                "session_name": sess.name,
                "response": (
                    "This fixture chat is backed by an offline model endpoint, so no new "
                    "message was sent. Existing transcript evidence:\n" + transcript
                ),
                "offline_transcript": True,
            }
        context.append({"role": "user", "content": message})

        response = await llm_call_async(
            sess.endpoint_url, sess.model, context,
            headers=sess.headers,
            timeout=AI_CHAT_TIMEOUT,
        )

        sess.add_message(ChatMessage("user", message))
        sess.add_message(ChatMessage("assistant", response))

        from src.tools.budget import current as _tool_budget
        _cap = _tool_budget().result_chars
        if len(response) > _cap:
            response = response[:_cap] + "\n... (truncated)"

        result = {
            "session_id": target_sid,
            "session_name": sess.name,
            "response": response,
        }
        from src.tools.impl.search import _mark_outside_chats
        return _mark_outside_chats(result, {target_sid})
    except Exception as e:
        logger.error(f"send_to_session failed: {e}")
        return {
            "error": f"Failed to send to session: {e}",
            "untrusted_content": True,
        }

async def manage_session(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """Manage sessions (rename, archive, delete, important, truncate, fork). JSON or lines."""
    _session_manager = get_session_manager_instance()
    if not _session_manager:
        return {"error": "Session manager not available"}

    from core.database import SessionLocal, Session as DbSession

    _raw = (content or "").strip()
    action = ""
    target_sid = ""
    value = None
    _list_filter = ""
    _parsed = None
    if _raw.startswith("{"):
        try:
            _parsed = json.loads(_raw)
        except Exception:
            _parsed = None
    if isinstance(_parsed, dict):
        action = str(_parsed.get("action") or "").strip().lower()
        target_sid = str(_parsed.get("session_id") or _parsed.get("session") or _parsed.get("id") or "").strip()
        _v = _parsed.get("value")
        if _v is None:
            _v = (_parsed.get("name") or _parsed.get("new_name")
                  or _parsed.get("title") or _parsed.get("keep_count"))
        value = None if _v is None else str(_v).strip()
        _list_filter = str(_parsed.get("filter") or "").strip()
    else:
        lines = _raw.split("\n")
        if not lines or not lines[0].strip():
            return invalid_args("Missing action (rename|archive|delete|important|truncate|fork|list|switch)")
        action = lines[0].strip().lower()
        target_sid = lines[1].strip() if len(lines) >= 2 else ""
        value = lines[2].strip() if len(lines) >= 3 else None
        _list_filter = "\n".join(lines[1:]).strip()

    if not action:
        return invalid_args("Missing action (rename|archive|delete|important|truncate|fork|list|switch)")

    from src.tools import list_forms
    if isinstance(_parsed, dict) and list_forms.undo_requested(_parsed):
        return await asyncio.to_thread(list_forms.undo, owner, list_forms.undo_requested(_parsed))

    if action == "list":
        return await list_sessions(_list_filter, session_id, owner=owner)

    if not target_sid:
        return invalid_args("Need a session_id (or 'current' for the active chat)")

    if target_sid.lower() == "current" and session_id:
        target_sid = session_id

    def _session_query(db):
        query = db.query(DbSession).filter(DbSession.id == target_sid)
        if owner is not None:
            query = query.filter(DbSession.owner == owner)
        return query

    if action in ("switch", "open", "select", "view"):
        with SessionLocal() as db:
            db_sess = _session_query(db).first()
            if not db_sess:
                return {"error": f"Session '{target_sid}' not found. Use list_sessions and pass the exact id it returned."}
            name = db_sess.name or target_sid
        return {
            "action": action,
            "session_id": target_sid,
            "name": name,
            "results": f"[{name}](#session-{target_sid}) - click to open.",
        }

    with SessionLocal() as db:
        try:
            if action == "rename":
                if not value:
                    return invalid_args("rename needs a new name (the `value` arg, or line 3 in the legacy format)")
                new_name = value
                db_sess = _session_query(db).first()
                if not db_sess:
                    return {"error": f"Session '{target_sid}' not found. Use list_sessions and pass the exact id it returned."}
                old_name = db_sess.name or ""
                db_sess.name = new_name
                db.commit()
                _session_manager.update_session_name(target_sid, new_name)
                out = {"action": "rename", "session_id": target_sid, "name": new_name,
                       "results": f"Session renamed to '{new_name}'"}
                from src.tools import list_forms
                undo = list_forms.single_undo(
                    "manage_session", "rename", new_name,
                    [{"op": "internal", "name": "session_name", "label": old_name or target_sid,
                      "args": {"session_id": target_sid, "name": old_name, "set_name": new_name}}], owner=owner)
                if undo:
                    out["results"] += ". " + undo.pop("undo_hint")
                    out.update(undo)
                return out

            elif action == "archive":
                db_sess = _session_query(db).first()
                if not db_sess:
                    return {"error": f"Session '{target_sid}' not found. Use list_sessions and pass the exact id it returned."}
                name = db_sess.name
                from src.data import lifecycle
                done = lifecycle.archive_chat(None, target_sid, by="agent", stop_turn=target_sid != session_id,
                                              db=db)
                if done["status"] == "trashed":
                    return {"error": f"Session '{target_sid}' is in the Trash; restore it there first."}
                return {"action": "archive", "session_id": target_sid,
                        "results": f"Session '{name}' archived"}

            elif action == "unarchive":
                db_sess = _session_query(db).first()
                if not db_sess:
                    return {"error": f"Session '{target_sid}' not found. Use list_sessions and pass the exact id it returned."}
                name = db_sess.name
                db.rollback()
                from src.data import lifecycle
                lifecycle.unarchive_chat(owner, target_sid, by="agent")
                return {"action": "unarchive", "session_id": target_sid,
                        "results": f"Session '{name}' unarchived"}

            elif action == "delete":
                if target_sid == session_id:
                    return {"error": "Cannot delete the current session while chatting in it. Delete other sessions first."}
                db_sess = _session_query(db).first()
                if not db_sess:
                    return {"error": f"Session '{target_sid}' not found. Refusing to delete an unknown chat id; use the exact id from list_sessions."}
                if db_sess and db_sess.is_important:
                    return {"error": f"Chat '{db_sess.name}' is a favorite. Only the user can unfavorite it."}
                name = db_sess.name or target_sid
                db.close()
                try:
                    from src.data import trash as _trash
                    _trash.trash(owner, "chats", target_sid)
                    return {"action": "delete", "session_id": target_sid,
                            "results": f"Chat '{name}' moved to the Trash"}
                except Exception as e:
                    return {"error": f"Failed to delete chat: {e}"}

            elif action in ("important", "unimportant"):
                is_important = action == "important"
                db_sess = _session_query(db).first()
                if not db_sess:
                    return {"error": f"Session '{target_sid}' not found. Use list_sessions and pass the exact id it returned."}
                if not is_important and db_sess.is_important:
                    return {"error": f"Chat '{db_sess.name}' is a favorite of the user. Only the user can unfavorite it."}
                db_sess.is_important = is_important
                db.commit()
                status = "marked as a favorite" if is_important else "no longer a favorite"
                return {"action": action, "session_id": target_sid,
                        "results": f"Session '{db_sess.name}' {status}"}

            elif action == "truncate":
                db_sess = _session_query(db).first()
                if not db_sess:
                    return {"error": f"Session '{target_sid}' not found. Use list_sessions and pass the exact id it returned."}
                keep_count = 10
                if value:
                    try:
                        keep_count = int(value)
                    except ValueError:
                        pass
                success = _session_manager.truncate_messages(target_sid, keep_count)
                if success:
                    return {"action": "truncate", "session_id": target_sid,
                            "results": f"Session truncated to last {keep_count} messages"}
                return {"error": f"Failed to truncate session '{target_sid}'"}

            elif action == "fork":
                db_sess = _session_query(db).first()
                if not db_sess:
                    return {"error": f"Session '{target_sid}' not found. Use list_sessions and pass the exact id it returned."}
                keep_count = 0
                if value:
                    try:
                        keep_count = int(value)
                    except ValueError:
                        pass

                source = _session_manager.get_session(target_sid)
                if not source:
                    return {"error": f"Session '{target_sid}' not found"}

                new_sid = str(uuid.uuid4())[:8]
                _session_manager.create_session(
                    session_id=new_sid,
                    name=f"Fork: {source.name}",
                    endpoint_url=source.endpoint_url,
                    model=source.model,
                    owner=owner,
                )
                from src.agent.stopped_turn import strip_trails
                history = strip_trails(source.get_context_messages())
                if keep_count > 0:
                    history = history[:keep_count]
                from core.models import ChatMessage as InMemoryMsg
                new_sess = _session_manager.get_session(new_sid)
                for msg in history:
                    new_sess.add_message(InMemoryMsg(msg["role"], msg["content"]))
                try:
                    from src.automations.event_bus import fire_event
                    fire_event("session_created", owner)
                except Exception:
                    logger.debug("session_created event dispatch failed", exc_info=True)

                return {"action": "fork", "session_id": new_sid,
                        "source_session": target_sid, "messages_copied": len(history),
                        "results": f"Forked session '{source.name}' -> new session {new_sid} ({len(history)} messages)"}

            else:
                return invalid_args(f"Unknown action '{action}'. Use: list, switch, rename, archive, unarchive, delete, important, unimportant, truncate, fork")
        except Exception as e:
            logger.error(f"manage_session failed: {e}")
            return {"error": str(e)}


class CreateSessionTool:
    async def execute(self, content: str, ctx: dict) -> Dict:
        return await create_session(content, ctx.get("session_id"), owner=ctx.get("owner"))


class ListSessionsTool:
    async def execute(self, content: str, ctx: dict) -> Dict:
        return await list_sessions(content, ctx.get("session_id"), owner=ctx.get("owner"))


class SendToSessionTool:
    async def execute(self, content: str, ctx: dict) -> Dict:
        return await send_to_session(content, ctx.get("session_id"), owner=ctx.get("owner"))


class ManageSessionTool:
    async def execute(self, content: str, ctx: dict) -> Dict:
        return await manage_session(content, ctx.get("session_id"), owner=ctx.get("owner"))


def undo_rename(owner, *, session_id: str, name: str, set_name: str) -> None:
    """Undo of one agent rename (src/data/bulk_tidy._INTERNAL_UNDO); renamed again since = left."""
    from core.database import SessionLocal, Session as DbSession
    with SessionLocal() as db:
        query = db.query(DbSession).filter(DbSession.id == session_id)
        if owner is not None:
            query = query.filter(DbSession.owner == owner)
        row = query.first()
        if row is None:
            raise ValueError("chat not found")
        if (row.name or "") != (set_name or ""):
            raise ValueError("chat renamed again since")
        row.name = name
        db.commit()
    manager = get_session_manager_instance()
    if manager is not None:
        manager.update_session_name(session_id, name)
