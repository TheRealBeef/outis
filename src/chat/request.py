"""Chat route helpers: context building, post-response tasks, auth."""

import asyncio
import json
import logging
import math
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from core import private_chats
from core.models import ChatMessage
from core.database import SessionLocal
from core.database import Session as DBSession, ModelEndpoint
from src.models.allowed import allowed_models_from_privileges
from src.models.llm_core import normalize_model_id
from src.models.endpoints import normalize_base
from src.models.think_tags import mask_code_tags, unmask
from src.agent.context.compactor import maybe_compact, trim_for_context
from src.models.context import estimate_tokens, get_context_length
from core.deps import effective_user
from src.trust.prompt_security import untrusted_context_message
from core.attachment_refs import attachment_ref
from src.settings.routes.prefs import _load_for_user as load_prefs_for_user

from fastapi import HTTPException

logger = logging.getLogger(__name__)

CHAT_TITLE_SYSTEM_PROMPT = (
    "Generate a short title (3-6 words, no quotes) for a conversation that starts with this message. "
    "Reply with ONLY the title, nothing else. Do NOT include any thinking, reasoning, or explanation — just the title.")

_INVISIBLE_RESPONSE_CHARS = "\u2063\u200b\u200c\u200d\ufeff"


def youtube_prefetch_sources(message: str, transcripts: list) -> list[dict[str, str]]:
    """Auto YouTube acquisition as answer provenance."""
    evidence = "\n".join(str(item or "") for item in transcripts)
    has_transcript = "[YOUTUBE VIDEO TRANSCRIPT]" in evidence
    has_comments = "[YOUTUBE VIDEO COMMENTS" in evidence
    if not (has_transcript or has_comments):
        return []
    title_match = re.search(r"(?m)^Title:\s*(.+?)\s*$", evidence)
    sources = []
    for raw in re.findall(r"https?://[^\s<>\"']+", str(message or ""), re.I):
        url = raw.rstrip(".,;:!?)]}")
        if not re.match(r"https?://(?:www\.)?(?:youtube\.com|youtu\.be)(?:/|$)", url, re.I):
            continue
        if any(source["url"] == url for source in sources):
            continue
        sources.append({
            "url": url,
            "title": title_match.group(1).strip() if title_match else "YouTube video",
            "acquisition": "automatic_youtube_context",
            "evidence": "transcript+comments" if has_transcript and has_comments
                        else "transcript" if has_transcript else "comments",
        })
    return sources


def _skill_run_is_complex(agent_rounds: int, agent_tool_calls: int) -> bool:
    """Keep one-off TUI edit loops out of skill extraction."""
    return agent_tool_calls >= 4 or (agent_rounds >= 5 and agent_tool_calls >= 3)


def clean_repeated_assistant_content(text: object) -> str:
    """Collapse repeated assistant prose before history/SFT storage."""
    value = mask_code_tags(str(text or ""))
    for char in _INVISIBLE_RESPONSE_CHARS:
        value = value.replace(char, "")
    value = value.strip()
    if not value:
        return ""

    for copies in range(4, 1, -1):
        if len(value) % copies == 0:
            width = len(value) // copies
            unit = value[:width]
            if unit and unit * copies == value:
                value = unit.strip()
                break

    edge_close_re = re.compile(r"(?is)^\s*(?!<\s*think\b)[^<\n]{0,120}\s*</\s*think\s*>\s*")
    while True:
        cleaned = edge_close_re.sub("", value, count=1).strip()
        if cleaned == value:
            break
        value = cleaned

    first_line = next((line.strip() for line in value.splitlines() if line.strip()), "")
    if 8 <= len(first_line) <= 180:
        matches = list(re.finditer(r"(?m)^" + re.escape(first_line) + r"\s*$", value))
        if len(matches) >= 2:
            head, tail = value[matches[0].start():matches[1].start()].strip(), value[matches[1].start():].strip()
            if head.startswith(tail):
                value = head
            elif tail.startswith(head):
                value = tail

    value = re.sub(
        r"(?is)(?<=[.!?])(?:[a-z]{1,12}\.)\s*</\s*think\s*>\s*$",
        "",
        value,
    ).strip()
    value = re.sub(r"(?is)</\s*think\s*>\s*$", "", value).strip()
    return unmask(value)

def _truthy_request_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


_BG_TASKS: set[asyncio.Task] = set()
_INCOGNITO_CONTEXTS: dict[str, dict[str, Any]] = {}
_INCOGNITO_CONTEXT_TTL_SECONDS = 6 * 60 * 60
_INCOGNITO_CONTEXT_MAX_MESSAGES = 80
_SFT_TRACE_CAPTURE_ENV = "OUTIS_SFT_TRACE_CAPTURE"
_SFT_TRACE_DIR_ENV = "OUTIS_SFT_TRACE_DIR"
_RUNTIME_REVISION_ENV = "OUTIS_RUNTIME_REVISION"


def _sft_trace_capture_enabled(owner: str | None) -> bool:
    flag = os.getenv(_SFT_TRACE_CAPTURE_ENV, "1").strip().lower()
    return flag not in {"0", "false", "no", "off"} and str(owner or "").startswith("sft_")


def _json_safe(value: Any) -> Any:
    try:
        json.dumps(value)
        return value
    except TypeError:
        return str(value)


def _last_user_message_for_trace(sess) -> str:
    for msg in reversed(getattr(sess, "history", []) or []):
        if getattr(msg, "role", None) == "user":
            return str(getattr(msg, "content", "") or "").strip()
    return ""


def _append_sft_trace_record(
    *,
    owner: str | None,
    session_id: str,
    sess,
    assistant_content: str,
    metadata: dict,
    message_id: Any = None,
) -> None:
    """Append one training trace record for synthetic SFT users."""
    if not _sft_trace_capture_enabled(owner) or private_chats.private_work(session_id):
        return
    try:
        from src.constants import DATA_DIR

        trace_dir = os.getenv(_SFT_TRACE_DIR_ENV) or os.path.join(DATA_DIR, "sft_traces")
        os.makedirs(trace_dir, exist_ok=True)
        path = os.path.join(trace_dir, f"{owner}.jsonl")
        runtime_revision = os.getenv(_RUNTIME_REVISION_ENV, "").strip()
        record = {
            "format": "odysseus_sft_trace_turn_v1",
            "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "owner": owner,
            "session_id": session_id,
            "session_name": getattr(sess, "name", "") or "",
            "message_id": message_id,
            "user": _last_user_message_for_trace(sess),
            "assistant": str(assistant_content or "").strip(),
            "thinking": str((metadata or {}).get("thinking") or "").strip(),
            "tool_events": _json_safe((metadata or {}).get("tool_events") or []),
            "round_texts": _json_safe((metadata or {}).get("round_texts") or []),
            "runtime_revision": runtime_revision,
            "metadata": {
                "model": (metadata or {}).get("model"),
                "requested_model": (metadata or {}).get("requested_model"),
                "endpoint_label": (metadata or {}).get("endpoint_label"),
                "endpoint_id": (metadata or {}).get("endpoint_id"),
                "response_time": (metadata or {}).get("response_time"),
                "input_tokens": (metadata or {}).get("input_tokens"),
                "output_tokens": (metadata or {}).get("output_tokens"),
                "usage_buckets": _json_safe((metadata or {}).get("usage_buckets") or []),
                "runtime_revision": runtime_revision,
            },
        }
        _prune_sft_retry_rows_before_append(path, record)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as exc:
        logger.warning("Failed to append SFT trace record for %s/%s: %s", owner, session_id, exc)


def remove_session_sft_trace_rows(owner: str | None, session_id: str) -> int:
    """Drop all training rows of deleted synthetic session."""
    if not _sft_trace_capture_enabled(owner) or not str(session_id or "").strip():
        return 0
    try:
        from src.constants import DATA_DIR

        trace_dir = os.getenv(_SFT_TRACE_DIR_ENV) or os.path.join(DATA_DIR, "sft_traces")
        path = os.path.join(trace_dir, f"{owner}.jsonl")
        if not os.path.exists(path):
            return 0
        kept: list[str] = []
        removed: list[str] = []
        with open(path, "r", encoding="utf-8") as source:
            for line in source:
                raw = line.rstrip("\n")
                if not raw.strip():
                    continue
                try:
                    row = json.loads(raw)
                except json.JSONDecodeError:
                    kept.append(raw)
                    continue
                if str(row.get("session_id") or "") != session_id:
                    kept.append(raw)
                    continue
                row["deleted_from_training"] = True
                removed.append(json.dumps(row, ensure_ascii=False))
        if not removed:
            return 0
        tmp_path = f"{path}.{os.getpid()}.{time.time_ns()}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as target:
            for raw in kept:
                target.write(raw + "\n")
        os.replace(tmp_path, path)
        with open(path + ".trash", "a", encoding="utf-8") as trash:
            for raw in removed:
                trash.write(raw + "\n")
        logger.info("Removed %d SFT trace row(s) for deleted session %s", len(removed), session_id)
        return len(removed)
    except Exception as exc:
        logger.warning("Failed to remove SFT trace rows for session %s: %s", session_id, exc)
        return 0


def _prune_sft_retry_rows_before_append(path: str, record: dict[str, Any]) -> None:
    """SFT traces: keep only latest retry of repeated user send."""
    current_session = str(record.get("session_id") or "")
    current_user = str(record.get("user") or "").strip()
    if not current_session or not current_user or not os.path.exists(path):
        return
    kept: list[str] = []
    parsed: list[tuple[str, dict | None]] = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                raw = line.rstrip("\n")
                if not raw.strip():
                    continue
                try:
                    parsed.append((raw, json.loads(raw)))
                except json.JSONDecodeError:
                    parsed.append((raw, None))

        last_different_same_session = -1
        for idx, (_raw, row) in enumerate(parsed):
            if not isinstance(row, dict) or row.get("session_id") != current_session:
                continue
            if str(row.get("user") or "").strip() != current_user:
                last_different_same_session = idx

        removed: list[str] = []
        for idx, (raw, row) in enumerate(parsed):
            should_remove = (
                idx > last_different_same_session
                and isinstance(row, dict)
                and row.get("session_id") == current_session
                and str(row.get("user") or "").strip() == current_user
            )
            if should_remove:
                tombstone = dict(row)
                tombstone["deleted_from_training"] = True
                tombstone["delete_reason"] = "sft_retry_replaced"
                removed.append(json.dumps(tombstone, ensure_ascii=False))
            else:
                kept.append(raw)

        if not removed:
            return
        with open(path, "w", encoding="utf-8") as f:
            for raw in kept:
                f.write(raw + "\n")
        with open(path + ".trash", "a", encoding="utf-8") as f:
            for raw in removed:
                f.write(raw + "\n")
        logger.info(
            "Removed %d prior SFT retry row(s) before appending replacement for session %s",
            len(removed),
            current_session,
        )
    except Exception as exc:
        logger.warning("Failed to prune prior SFT retry rows for %s: %s", current_session, exc)


def strip_tui_local_context(content: Any) -> Any:
    """Strip client-only workspace metadata before persist/display."""
    if not isinstance(content, str):
        return content
    return re.sub(r"\s*<local_context\b[^>]*>.*?</local_context>\s*", "", content, flags=re.IGNORECASE | re.DOTALL).strip()


def _spawn_bg(coro) -> asyncio.Task:
    """Schedule task; hold strong ref until done."""
    from core.off_loop import spawn
    return spawn(coro, keep=_BG_TASKS)


async def _after_task(first, coro):
    """``coro`` once ``first`` (the answer's cite record; None = none) ended."""
    if first is not None:
        try:
            await first
        except Exception:
            logger.debug("knowledge cite check failed", exc_info=True)
    return await coro


def _prune_incognito_contexts(now: float | None = None):
    now = now or time.time()
    stale = [
        sid for sid, bundle in _INCOGNITO_CONTEXTS.items()
        if now - float(bundle.get("updated_at") or 0) > _INCOGNITO_CONTEXT_TTL_SECONDS
    ]
    for sid in stale:
        _INCOGNITO_CONTEXTS.pop(sid, None)


def _incognito_messages(session_id: str) -> list[dict[str, Any]]:
    _prune_incognito_contexts()
    bundle = _INCOGNITO_CONTEXTS.get(str(session_id or ""))
    if not bundle:
        return []
    return [dict(m) for m in bundle.get("messages", []) if isinstance(m, dict)]


def incognito_has(session_id: str, key: str, value: str) -> bool:
    bundle = _INCOGNITO_CONTEXTS.get(str(session_id or "")) or {}
    return any((m.get("metadata") or {}).get(key) == value for m in list(bundle.get("messages", [])) if isinstance(m, dict))


def forget_incognito_messages(session_id: str) -> None:
    _INCOGNITO_CONTEXTS.pop(str(session_id or ""), None)


def incognito_touched_at(session_id: str) -> float:
    return float((_INCOGNITO_CONTEXTS.get(str(session_id or "")) or {}).get("updated_at") or 0)


def _incognito_context(session_id: str) -> list[dict[str, Any]]:
    """What the model gets: commands and their replies stay out, as in a saved chat."""
    return [m for m in _incognito_messages(session_id) if (m.get("metadata") or {}).get("source") != "slash"]


def _append_incognito_message(session_id: str, role: str, content: Any, metadata: dict | None = None):
    sid = str(session_id or "").strip()
    if not sid:
        return
    _prune_incognito_contexts()
    bundle = _INCOGNITO_CONTEXTS.setdefault(sid, {"messages": [], "updated_at": time.time()})
    msg: dict[str, Any] = {"role": role, "content": content}
    if metadata:
        msg["metadata"] = dict(metadata)
    messages = bundle.setdefault("messages", [])
    messages.append(msg)
    if len(messages) > _INCOGNITO_CONTEXT_MAX_MESSAGES:
        del messages[:-_INCOGNITO_CONTEXT_MAX_MESSAGES]
    bundle["updated_at"] = time.time()


@dataclass
class PresetInfo:
    """Preset parameters."""
    temperature: Optional[float]
    max_tokens: Optional[int]
    system_prompt: Optional[str]


@dataclass
class PreprocessedMessage:
    """chat_handler.preprocess_message result."""
    enhanced_message: str
    user_content: Any
    text_for_context: str
    youtube_transcripts: list
    attachment_meta: list


@dataclass
class ChatContext:
    """Everything to call LLM after context-building."""
    preface: list
    web_sources: list
    used_memories: list
    messages: list
    context_length: int
    was_compacted: bool
    user: Optional[str]
    uprefs: dict
    preset: PresetInfo
    preprocessed: PreprocessedMessage
    context_trimmed: bool = False
    context_messages_before_trim: int = 0
    context_messages_after_trim: int = 0
    context_tokens_before_trim: int = 0
    context_tokens_after_trim: int = 0
    auto_opened_docs: list = field(default_factory=list)
    # turn's context records (``injected_context``)
    injected_context: list = field(default_factory=list)
    # owner-checked; never sent to browser
    uploaded_files: list = field(default_factory=list)
    route_messages: list = field(default_factory=list)
    compaction_state: dict = field(default_factory=dict)
    recall_query: str = ""
    recall_latest: str = ""
    recall_previous: str = ""
    recall_tools: list = field(default_factory=list)
    knowledge_shown: list = field(default_factory=list)
    always_on: dict = field(default_factory=dict)


def _allowed_models_for_request(request) -> Optional[frozenset[str]]:
    """Caller's model allowlist; ``None`` = unrestricted."""

    try:
        user = effective_user(request)
    except Exception:
        user = None
    if not user:
        return None
    auth_manager = getattr(getattr(request.app, "state", None), "auth_manager", None)
    if not auth_manager:
        return None
    privs = auth_manager.get_privileges(user) or {}
    return allowed_models_from_privileges(privs)

def _enforce_chat_privileges(request, sess) -> None:
    """Per-user privilege gates; call before any LLM work.

    Raises 403 (model not allowed) or 429 (daily cap). No-op for admins/no auth.
    """
    try:
        user = effective_user(request)
    except Exception:
        user = None
    if not user:
        return
    auth_manager = getattr(getattr(request.app, "state", None), "auth_manager", None)
    if not auth_manager:
        return

    privs = auth_manager.get_privileges(user) or {}

    if privs.get("block_all_models"):
        raise HTTPException(403, f"Your account is not allowed to use model '{sess.model}'.")

    allowed_models = allowed_models_from_privileges(privs)
    if allowed_models is not None and sess.model and sess.model not in allowed_models:
        raise HTTPException(403, f"Your account is not allowed to use model '{sess.model}'.")

    cap = int(privs.get("max_messages_per_day") or 0)
    if cap <= 0:
        return

    from datetime import datetime as _dt, timedelta as _td
    from core.database import Session as _DbSess, ChatMessage as _Cm
    with SessionLocal() as db:
        count = (
            db.query(_Cm)
            .join(_DbSess, _Cm.session_id == _DbSess.id)
            .filter(_DbSess.owner == user,
                    _Cm.role == "user",
                    _Cm.timestamp >= _dt.utcnow() - _td(days=1))
            .count()
        )
    if count >= cap:
        raise HTTPException(429, f"Daily message limit reached ({cap}). Try again in 24 hours.")


def needs_auto_name(name: str) -> bool:
    """Session still has default/placeholder name."""
    if not name:
        return True
    if name.startswith("Chat:") or name == "Chat":
        return True
    if re.match(r"^.+ \d{1,2}:\d{2}:\d{2}$", name):
        return True
    return False


def fallback_session_title(text: str, *, max_words: int = 6) -> str:
    words = re.findall(r"[A-Za-z0-9@._'-]+", text)
    if not words:
        return "New chat"
    title = " ".join(words[:max_words]).strip()
    return title[:60] or "New chat"


async def auto_name_session(session_manager, sess):
    """Short session title from first user message."""
    try:
        from src.models.llm_core import llm_call_async
        from src.models.task_endpoint import resolve_task_endpoint

        first_msg = ""
        for msg in sess.history:
            if msg.role == "user":
                content = msg.content
                if isinstance(content, list):
                    content = next(
                        (i.get("text", "") for i in content if isinstance(i, dict) and i.get("type") == "text"),
                        "",
                    )
                first_msg = str(content)[:500]
                break

        if not first_msg:
            return

        endpoint_url = str(getattr(sess, "endpoint_url", "") or "")
        model_name = str(getattr(sess, "model", "") or "")
        if (
            "ttft" in model_name.lower()
            or re.search(r":18\d{3}\b", endpoint_url)
        ):
            title = fallback_session_title(first_msg)
            session_manager.update_session_name(sess.id, title)
            logger.info(f"Auto-named session {sess.id} deterministically: {title}")
            return

        owner = getattr(sess, "owner", None)
        t_url, t_model, t_headers = resolve_task_endpoint(
            sess.endpoint_url, sess.model, sess.headers, owner=owner
        )
        if not t_model:
            logger.debug("[auto-name] No model provided, skipping")
            return

        title = await llm_call_async(
            t_url,
            t_model,
            [
                {"role": "system", "content": CHAT_TITLE_SYSTEM_PROMPT},
                {"role": "user", "content": first_msg},
            ],
            temperature=0.3,
            max_tokens=64,
            headers=t_headers,
            timeout=15,
            thinking_mode="off",
            reasoning_fallback=False,
        )

        from src.models.text_helpers import strip_think
        title = strip_think(str(title or ""), prose=False, prompt_echo=False).strip().strip('"\'').strip()
        if not title or len(title) >= 80 or "\n" in title:
            fallback = fallback_session_title(first_msg)
            session_manager.update_session_name(sess.id, fallback)
            logger.info(
                "Auto-named session %s with fallback title after unusable model title: %s",
                sess.id,
                fallback,
            )
            return

        session_manager.update_session_name(sess.id, title)
        logger.info(f"Auto-named session {sess.id}: {title}")

    except Exception as e:
        import traceback
        logger.error(f"Auto-name failed for {sess.id}: {e}\n{traceback.format_exc()}")


async def auto_name_session_after_stream(session_id: str, session_manager, sess):
    """Delay title generation until first stream settles."""
    try:
        waited = 0.0
        while _is_session_stream_active(session_id) and waited < 30.0:
            await asyncio.sleep(0.25)
            waited += 0.25
        await asyncio.sleep(0.5)
        try:
            sess = session_manager.get_session(session_id)
        except Exception as e:
            logger.warning("[auto-name] Could not reload session %s before naming: %s", session_id, e)
        await auto_name_session(session_manager, sess)
    except Exception as e:
        import traceback
        logger.error(f"Deferred auto-name failed for {session_id}: {e}\n{traceback.format_exc()}")


def extract_preset(chat_handler, preset_id, owner=None) -> PresetInfo:
    """Preset parameters via chat_handler (``owner``: their hidden personas stay out of the switch list)."""
    temperature, max_tokens, system_prompt = chat_handler.validate_and_extract_preset(preset_id, owner=owner)
    return PresetInfo(temperature=temperature, max_tokens=max_tokens, system_prompt=system_prompt)


async def preprocess(
    chat_handler, message, att_ids, sess,
    auto_opened_docs: Optional[list] = None,
    allow_tool_preprocessing: bool = True,
) -> PreprocessedMessage:
    """Run chat_handler.preprocess_message, wrap result."""
    enhanced, user_content, text_ctx, yt_transcripts, att_meta = (
        await chat_handler.preprocess_message(
            message,
            att_ids,
            sess,
            auto_opened_docs=auto_opened_docs,
            allow_tool_preprocessing=allow_tool_preprocessing,
        )
    )
    return PreprocessedMessage(
        enhanced_message=enhanced,
        user_content=user_content,
        text_for_context=text_ctx,
        youtube_transcripts=yt_transcripts,
        attachment_meta=att_meta,
    )


def place_chat_attachments(att_ids: list, upload_handler, owner: Optional[str],
                           session_id: Optional[str]) -> int:
    """Move chat attachments into chat workspace Uploads. Returns count moved."""
    if not att_ids or not session_id or upload_handler is None or not hasattr(upload_handler, "place_upload"):
        return 0
    from src.workspace import files as workspace_files
    moved = 0
    for att_id in att_ids:
        try:
            info = upload_handler.get_upload_info(str(att_id))
        except Exception:
            info = None
        if not isinstance(info, dict) or info.get("workspace"):
            continue
        if owner is not None and (info.get("owner") or "") != (owner or ""):
            continue
        if workspace_files.place_chat_upload(owner, session_id, str(att_id), upload_handler):
            moved += 1
    return moved


def build_uploaded_file_manifest(att_ids: list, upload_handler, owner: Optional[str],
                                 session_id: Optional[str] = None) -> list[dict]:
    """Current-turn upload IDs -> tool-facing manifest.

    Owner-authorized uploads only; paths confined to upload dir / chat workspace. ``path`` = agent's
    ``/workspace/...`` view.
    """
    if not att_ids or not upload_handler or not hasattr(upload_handler, "resolve_upload"):
        return []

    def _read_file_can_open(path: str) -> bool:
        try:
            from src.tools.execution import _resolve_tool_path

            return _resolve_tool_path(path) == os.path.realpath(path)
        except Exception:
            return False

    manifest: list[dict] = []
    for att_id in att_ids:
        try:
            info = upload_handler.resolve_upload(str(att_id), owner=owner)
        except Exception:
            logger.debug("Failed to resolve upload %r for agent manifest", att_id, exc_info=True)
            continue
        if not isinstance(info, dict):
            continue

        path = info.get("path")
        placed = bool(info.get("workspace"))
        if path:
            try:
                allowed = getattr(upload_handler, "_path_allowed", None) or getattr(
                    upload_handler, "_inside_upload_dir", None)
                inside = bool(allowed(path)) if callable(allowed) else bool(upload_handler.inside_base_dir(path))
                if not inside or not os.path.exists(path) or (not placed and not _read_file_can_open(path)):
                    path = None
            except Exception:
                path = None
        if path and placed and session_id:
            try:
                from src.workspace import files as workspace_files
                where = info.get("workspace") or {}
                if str(where.get("session_id") or "") != str(session_id):
                    path = workspace_files.copy_into_chat(
                        owner, session_id, path, str(info.get("name") or "")) or path
                path = workspace_files.agent_path(path)
            except Exception:
                logger.debug("upload %r: workspace path not resolved", att_id, exc_info=True)

        from src.constants import ATTACHMENT_URI_PREFIX
        ref = attachment_ref({**info, "id": info.get("id") or str(att_id)})
        ref.update({
            "id": ref["attachment_id"],
            "uri": f"{ATTACHMENT_URI_PREFIX}{ref['attachment_id']}",
            "read_policy": "owner_checked_upload",
            "path": path,
        })
        manifest.append(ref)
    return manifest


def add_user_message(
    sess,
    chat_handler,
    preprocessed: PreprocessedMessage,
    incognito: bool = False,
    interaction_mode: str | None = None,
    auto_escalated: bool = False,
    refs: list | None = None,
    injected_context: list | None = None,
    user_meta_extra: dict | None = None,
):
    """Add user message to history; update session name. Incognito never touches session."""
    if incognito:
        return
    user_meta = {}
    if preprocessed.attachment_meta:
        user_meta["attachments"] = preprocessed.attachment_meta
    if interaction_mode in {"chat", "agent", "research"}:
        user_meta["interaction_mode"] = interaction_mode
    if auto_escalated:
        user_meta["auto_escalated"] = True
    if refs:
        user_meta["refs"] = refs
    if injected_context:
        user_meta["injected_context"] = injected_context
    if user_meta_extra:
        user_meta.update(user_meta_extra)
    clean_content = strip_tui_local_context(preprocessed.user_content)
    sess.add_message(ChatMessage("user", clean_content, metadata=user_meta or None))
    chat_handler.update_session_name_if_needed(sess, preprocessed.text_for_context)


def fire_message_event(request, webhook_manager, session_id: str, sess, message: str):
    """Webhook + event_bus events for new user message."""
    if webhook_manager:
        webhook_manager.fire_and_forget("chat.message", {
            "session_id": session_id, "model": sess.model, "message": message[:2000],
        })
    from src.automations.event_bus import fire_event
    user = effective_user(request)
    fire_event("message_sent", user)


def _session_url_matches_endpoint(session_url: str, endpoint_base: str) -> bool:
    if not session_url or not endpoint_base:
        return False
    try:
        from src.models.endpoints import build_chat_url, normalize_base

        sess_url = session_url.rstrip("/")
        base = normalize_base(endpoint_base).rstrip("/")
        return sess_url in {
            base,
            base + "/chat/completions",
            build_chat_url(base).rstrip("/"),
        }
    except Exception:
        return False


def _endpoint_created_sort_key(ep) -> tuple:
    created = getattr(ep, "created_at", None)
    try:
        ts = float(created.timestamp()) if created else 0.0
    except Exception:
        ts = 0.0
    return (ts, str(getattr(ep, "id", "") or ""))


def _select_session_endpoint(sess, target_url: str, endpoints) -> tuple:
    """Endpoint for session credential resolution.

    Returns ``(endpoint, bound_by_fallback)``; True = URL match, persistable.
    """
    matching = [ep for ep in endpoints if _session_url_matches_endpoint(target_url, getattr(ep, "base_url", "") or "")]
    if not matching:
        return None, False
    bound_id = getattr(sess, "endpoint_id", None) or None
    if bound_id:
        for ep in matching:
            if str(ep.id) == str(bound_id):
                sess.endpoint_id = ep.id
                return ep, False
        # bound endpoint gone: never borrow another's credentials
        return None, False
    matching.sort(key=_endpoint_created_sort_key)
    chosen = matching[0]
    if len(matching) > 1:
        logger.warning(
            "Session %s has no endpoint binding and %d endpoints share its URL; using oldest endpoint %s",
            getattr(sess, "id", "?"), len(matching), chosen.id,
        )
    try:
        sess.endpoint_id = chosen.id
    except Exception:
        pass
    return chosen, True


def _has_auth_keys(headers) -> bool:
    """Headers dict has Authorization/x-api-key."""
    return isinstance(headers, dict) and any(
        k.lower() in ('authorization', 'x-api-key') for k in headers
    )


def endpoint_auth_headers(sess, owner: Optional[str] = None) -> Dict[str, str]:
    """Auth headers of the session's bound endpoint (else the one endpoint matching its URL), resolved now; {} when
    none. Never stored on the session row (``core.models.Session.headers``)."""
    owner = owner or getattr(sess, "owner", None)
    target_url = getattr(sess, "endpoint_url", "") or ""
    if not target_url:
        return {}
    try:
        from src.models.endpoints import build_headers, resolve_endpoint_runtime
        with SessionLocal() as db:
            q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
            if owner:
                # owner-scoped: else another user's key leaks
                from core.deps import owner_filter
                q = owner_filter(q, ModelEndpoint, owner)
            ep, bound_here = _select_session_endpoint(sess, target_url, q.all())
            if ep is None:
                return {}
            session_id = getattr(sess, "id", None)
            if bound_here and session_id:
                stored_q = db.query(DBSession).filter(DBSession.id == session_id, DBSession.endpoint_id == None)
                if owner:
                    stored_q = stored_q.filter(DBSession.owner == owner)
                stored_q.update({"endpoint_id": ep.id})
                db.commit()
            try:
                base, api_key = resolve_endpoint_runtime(ep, owner=owner)
            except Exception as e:
                logger.warning("Failed to resolve provider auth for session %s: %s", session_id, type(e).__name__)
                return {}
            return build_headers(api_key, base) if api_key else {}
    except Exception as e:
        logger.warning("Failed to resolve session headers: %s", type(e).__name__)
        return {}


def resolve_session_auth(sess, session_id: str, owner: Optional[str] = None):
    """Ensure in-memory session auth headers from the endpoint ."""
    if _has_auth_keys(sess.headers):
        return
    found = endpoint_auth_headers(sess, owner)
    if found:
        sess.headers = {**sess.headers, **found}


def _match_cached_model_id(requested: str, models) -> Optional[str]:
    if not requested or not models:
        return None
    model_ids = [str(m) for m in models if m]
    if requested in model_ids:
        return requested

    req_base = os.path.basename(requested.rstrip("/"))
    for model_id in model_ids:
        if os.path.basename(model_id.rstrip("/")) == req_base:
            return model_id
    return None


def _normalize_model_id_from_cache(sess) -> Optional[str]:
    """Stored endpoint model IDs before live /models probe."""
    endpoint_url = getattr(sess, "endpoint_url", "") or ""
    requested = getattr(sess, "model", "") or ""
    if not endpoint_url or not requested:
        return None

    try:
        session_base = normalize_base(endpoint_url)
    except Exception:
        session_base = endpoint_url.rstrip("/")
    if not session_base:
        return None

    with SessionLocal() as db:
        try:
            q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
            owner = getattr(sess, "owner", None)
            if owner:
                from core.deps import owner_filter
                q = owner_filter(q, ModelEndpoint, owner)
            endpoints = q.all()
            for ep in endpoints:
                try:
                    if normalize_base(getattr(ep, "base_url", "") or "") != session_base:
                        continue
                except Exception:
                    continue

                raw_models = getattr(ep, "cached_models", None)
                if not raw_models:
                    continue
                try:
                    models = json.loads(raw_models) if isinstance(raw_models, str) else raw_models
                except Exception:
                    continue

                matched = _match_cached_model_id(requested, models)
                if matched:
                    return matched
        except Exception as e:
            logger.debug("Cached model normalization skipped: %s", e)

    return None


def _session_is_research_spinoff(sess) -> bool:
    """Session is a research "Discuss" spin-off (suppresses memory)."""
    for m in getattr(sess, "history", []) or []:
        role = getattr(m, "role", None)
        if role is None and isinstance(m, dict):
            role = m.get("role")
        if role != "system":
            continue
        md = getattr(m, "metadata", None)
        if md is None and isinstance(m, dict):
            md = m.get("metadata")
        if (md or {}).get("research_spinoff_from"):
            return True
    return False


async def _entity_context(sess, message: str, owner, session_id: str):
    """("entities mentioned" message or None, entities) for @-picked entities."""
    from src.entities import context as entity_context
    return await entity_context.build(owner, message)


def _wiki_recall(user, session_id, latest: str, previous: str) -> dict:
    """Wiki recall for the turn (own project page's Goals / Progress left out)."""
    from src.vault import recall as vault_recall
    own_page = vault_recall.own_project_page(user, session_id)
    return vault_recall.recall(user, latest, previous, *((own_page,) if own_page else ()))


async def _place_recall(preface: list, *, user, session_id, sess, memory_plan, entities, entity_msg,
                        wiki_found, related_on: bool, entity_found=None) -> list:
    """Recall blocks into ``preface`` (late, where the memory block was): related, memories, possible entity
    matches, @-picked entities, wiki; each best last. Turn-scoped: sent this turn only, never replayed. Over
    the turn's recall budget (``turn_recall.recall_limit``) the lowest-ranked items drop and the full text
    spills to a file. Returns tools the blocks need."""
    from src.chat import turn_recall
    from src.entities import context as entity_context
    from src.memory import context as memory_context
    from src.entities import related as vault_related
    from src.vault import recall as vault_recall
    at = next((i for i, m in enumerate(preface)
               if (m.get("metadata") or {}).get("source") == memory_context.RETRIEVED_LABEL), len(preface))
    if at < len(preface):
        preface.pop(at)
    memories = [i["memory"] for i in ((memory_plan or {}).get("retrieved") or [])]
    entities = list(entities or []) if entity_msg else []
    hits = list((wiki_found or {}).get("hits") or [])
    picked = {e.get("id") for e in entities}
    matches = [i for i in ((entity_found or {}).get("items") or []) if i["entity"]["id"] not in picked]
    match_untrusted = int((entity_found or {}).get("untrusted") or 0)
    related: list = []
    if related_on and (memories or entities or hits or matches):
        try:
            related = await asyncio.to_thread(
                vault_related.neighbours, user, page_ids=[h.get("id") for h in hits],
                entity_ids=[e.get("id") for e in entities] + [i["entity"]["id"] for i in matches],
                memory_ids=[m.get("id") for m in memories])
        except Exception as exc:  # never fail turn over related lines
            logger.warning("Related lines failed: %s", exc)
            related = []
    untrusted = int((wiki_found or {}).get("untrusted") or 0)
    e_owner = None
    if entities:
        from src.entities import store as entity_store
        e_owner = entity_store.norm_owner(user)
    from src.vault import uses as ku
    blocks = [  # priority order: lowest-priority block loses items first when over size
        {"key": "entities", "items": entities, "build": lambda its: ku.tag(
            entity_context.message_for(e_owner, its), ku.entity_rows([e.get("id") for e in its], "pick"))},
        {"key": "memories", "items": memories, "build": lambda its: ku.tag(
            memory_context.retrieved_message(its), ku.atom_rows(its, "recall"))},
        {"key": "wiki", "items": hits, "build": lambda its: ku.tag(
            vault_recall.message_for({"hits": its, "untrusted": untrusted}), ku.section_rows(its))},
        {"key": "matches", "items": matches, "build": lambda its: ku.tag(
            entity_context.recall_message_for(its, match_untrusted),
            ku.entity_rows([i["entity"]["id"] for i in its], "recall"))},
        {"key": "related", "items": related, "build": lambda its: ku.tag(
            vault_related.message_for(its), ku.related_rows(its))},
    ]
    msgs = await asyncio.to_thread(
        turn_recall.fit, blocks, limit=turn_recall.recall_limit(sess), owner=user, session_id=session_id)
    labels = {"related": vault_related.LABEL, "memories": memory_context.RETRIEVED_LABEL,
              "entities": entity_context.LABEL, "matches": entity_context.RECALL_LABEL,
              "wiki": vault_recall.LABEL, "pointer": turn_recall.POINTER_LABEL}
    rank = {labels[k]: i for i, k in enumerate(("related", "memories", "matches", "entities", "wiki", "pointer"))}
    msgs.sort(key=lambda m: rank.get((m.get("metadata") or {}).get("source"), len(rank)))
    preface[at:at] = msgs
    tools = vault_related.tools_for(related)
    if any((m.get("metadata") or {}).get("source") == entity_context.RECALL_LABEL for m in msgs) \
            and "find_entities" not in tools:
        tools.append("find_entities")
    return tools


def insert_late(messages: list, late: list) -> list:
    """per-turn parts right before the latest user message; what comes before stays byte-stable."""
    if late:
        if messages and messages[-1].get("role") == "user":
            messages[len(messages) - 1:len(messages) - 1] = late
        else:
            messages.extend(late)
    return messages


async def build_chat_context(
    sess,
    request,
    chat_handler,
    chat_processor,
    message: str,
    session_id: str,
    preset_id=None,
    att_ids: list = None,
    use_web=None,
    use_research=None,
    time_filter=None,
    incognito: bool = False,
    no_memory: bool = False,
    search_context: str = None,
    webhook_manager=None,
    use_enhanced_message: bool = False,
    agent_mode: bool = False,
    allow_tool_preprocessing: bool = True,
    defer_context_shaping: bool = False,
    continuation_context_message: str | None = None,
    persist_user_message: bool = True,
    interaction_mode: str | None = None,
    auto_escalated: bool = False,
    refs: list | None = None,
    ref_workspace: str = "",
    user_meta_extra: dict | None = None,
) -> ChatContext:
    """Full LLM context (preface + messages), shared by /chat and /chat_stream."""
    preset = extract_preset(chat_handler, preset_id, owner=getattr(sess, "owner", None))

    auto_opened_docs: list = []
    if att_ids and session_id and not incognito:
        try:
            await asyncio.to_thread(
                place_chat_attachments, list(att_ids), getattr(chat_handler, "upload_handler", None),
                getattr(sess, "owner", None), session_id)
        except Exception:
            logger.warning("chat attachments not stored in the workspace", exc_info=True)
    preprocessed = await preprocess(
        chat_handler, message, att_ids or [], sess,
        auto_opened_docs=auto_opened_docs,
        allow_tool_preprocessing=allow_tool_preprocessing,
    )

    lookout_msgs: list = []
    injected_context: list = []
    if not continuation_context_message and session_id:
        try:
            from src.lookout import core as _lookout
            from src.constants import INJECTED_CONTEXT_MAX_ITEMS
            try:
                from src.lookout import holds as _lk_holds
                await _lk_holds.check_pending(session_id, sess=sess, owner=getattr(sess, "owner", None),
                                              user_text=str(message or ""))
            except Exception:
                logger.debug("Lookout still-holds check skipped", exc_info=True)
            lookout_msgs, injected_context = _lookout.take_notes_with_records(
                session_id, answer=_lookout.last_answer(sess), owner=getattr(sess, "owner", None), sess=sess)
            injected_context = injected_context[:INJECTED_CONTEXT_MAX_ITEMS]
        except Exception as _exc:  # never fail turn over note
            logger.warning("Lookout notes not added: %s", _exc)
            lookout_msgs, injected_context = [], []

    if persist_user_message and incognito:
        user_meta = {}
        if preprocessed.attachment_meta:
            user_meta["attachments"] = preprocessed.attachment_meta
        if interaction_mode in {"chat", "agent", "research"}:
            user_meta["interaction_mode"] = interaction_mode
        if auto_escalated:
            user_meta["auto_escalated"] = True
        if injected_context:
            user_meta["injected_context"] = injected_context
        from src.chat.received import META_KEY as _message_id_key
        if (user_meta_extra or {}).get(_message_id_key):
            user_meta[_message_id_key] = user_meta_extra[_message_id_key]
        _append_incognito_message(session_id, "user", preprocessed.user_content, user_meta)
    elif persist_user_message:
        add_user_message(
            sess,
            chat_handler,
            preprocessed,
            incognito=False,
            interaction_mode=interaction_mode,
            auto_escalated=auto_escalated,
            refs=refs,
            injected_context=injected_context or None,
            user_meta_extra=user_meta_extra,
        )
        if session_id and not continuation_context_message:
            try:
                from src.lookout import core as _lookout
                _lookout.on_user_message(
                    sess, effective_user(request) or getattr(sess, "owner", None) or "",
                    api=bool(getattr(getattr(request, "state", None), "api_token", False)))
            except Exception as _exc:  # never fail turn over Lookout
                logger.warning("Lookout review not started: %s", _exc)

    if persist_user_message and not incognito:
        fire_message_event(request, webhook_manager, session_id, sess, message)

    user = effective_user(request)
    uprefs = load_prefs_for_user(user)
    uploaded_files = build_uploaded_file_manifest(
        att_ids or [],
        getattr(chat_handler, "upload_handler", None),
        getattr(sess, "owner", None),
        session_id=None if incognito else session_id,
    )
    context_message = (
        str(continuation_context_message).strip()
        if continuation_context_message
        else message
    )

    mem_enabled = (
        not incognito
        and not no_memory
        and uprefs.get("memory_enabled", True)
        and getattr(sess, "memory_injection_enabled", True) is not False
    )
    if not allow_tool_preprocessing:
        mem_enabled = False
    # Structural skips only (never message words); profile kept
    memory_skip_reason = None
    if continuation_context_message or not persist_user_message:
        memory_skip_reason = "approval_continuation"
    logger.debug(
        "Memory enabled=%s for user=%s (incognito=%s, no_memory=%s, pref=%s)",
        mem_enabled, user, incognito, no_memory, uprefs.get("memory_enabled", "NOT_SET"),
    )

    is_research_spinoff = _session_is_research_spinoff(sess)
    if is_research_spinoff:
        mem_enabled = False

    use_web_val = _truthy_request_flag(use_web)
    skip_web = bool(search_context) or not allow_tool_preprocessing

    _ctx_msg = (
        context_message
        if continuation_context_message
        else (
            preprocessed.enhanced_message
            if use_enhanced_message
            else preprocessed.text_for_context
        )
    )
    _preface_kwargs = dict(
        message=_ctx_msg,
        session=sess,
        use_web=use_web_val and not skip_web,
        use_memory=mem_enabled,
        time_filter=time_filter,
        preset_system_prompt=preset.system_prompt,
        owner=user,
        agent_mode=agent_mode,
        incognito=incognito,
    )
    if mem_enabled and memory_skip_reason:
        _preface_kwargs["memory_skip_reason"] = memory_skip_reason
    from src.memory.context import conversation_parts
    recall_latest, recall_previous = conversation_parts(
        _ctx_msg, None if incognito else getattr(sess, "history", None),
        latest_in_history=bool(persist_user_message and not incognito))
    recall_query = "\n".join(p for p in (recall_latest, recall_previous) if p)
    _preface_kwargs.update(recall_query=recall_latest, recall_previous=recall_previous)
    _entity_task = None
    if mem_enabled and not memory_skip_reason and not continuation_context_message:
        _entity_task = asyncio.create_task(_entity_context(sess, recall_query, user, session_id))
    _recall_on = (not incognito and not memory_skip_reason and not continuation_context_message
                  and allow_tool_preprocessing and not is_research_spinoff)
    _wiki_task = _entity_recall_task = None
    if _recall_on:
        _wiki_task = asyncio.create_task(asyncio.to_thread(
            _wiki_recall, user, session_id, recall_latest, recall_previous))
        if mem_enabled:
            from src.entities import context as entity_context
            _entity_recall_task = asyncio.create_task(asyncio.to_thread(
                entity_context.recall, user, recall_latest, recall_previous))
    _refs_task = None
    _format_msgs: list = []
    if not continuation_context_message:
        from src.agent.context import refs as context_refs
        _all_refs = context_refs.carried_refs(sess, refs or [], owner=user, session_id=session_id)
        from src.vault import formats as _formats
        _format_refs, _all_refs = _formats.split_refs(_all_refs)
        if _format_refs:
            try:
                _format_msgs = await asyncio.to_thread(_formats.turn_messages, user, session_id, _format_refs)
            except Exception as _exc:  # never fail turn over a guide
                logger.warning("Format guide not added: %s", _exc)
        if _all_refs:
            try:
                from src.models.context import cached_context_length
                _refs_window = cached_context_length(sess.endpoint_url or "", sess.model or "")
            except Exception:
                _refs_window = 0
            _refs_task = asyncio.create_task(context_refs.build_message(
                user, _all_refs, workspace=context_refs.workspace_for(user, ref_workspace, sess),
                window=_refs_window))
    # Worker thread; MCP on this loop would deadlock. Used-memory list thread-local: read in same thread.
    def _preface_and_memories():
        result = chat_processor.build_context_preface(**_preface_kwargs)
        _got = getattr(chat_processor, '_last_always', None)
        return (result, list(getattr(chat_processor, '_last_used_memories', []) or []),
                getattr(chat_processor, '_last_memory_plan', None), _got if isinstance(_got, dict) else {})

    try:
        (preface, web_sources), used_memories, memory_plan, always_on = await asyncio.to_thread(
            _preface_and_memories)
    except BaseException:
        for _task in (_entity_task, _refs_task, _wiki_task, _entity_recall_task):
            if _task is not None:
                _task.cancel()
                try:
                    await _task
                except BaseException:
                    pass
        raise
    _entity_msg, _entities = None, []
    if _entity_task is not None:
        try:
            _entity_msg, _entities = await _entity_task
        except Exception as _exc:  # never fail turn over entities
            logger.warning("Entity context failed: %s", _exc)
            _entity_msg, _entities = None, []
        except BaseException:
            for _task in (_refs_task, _wiki_task, _entity_recall_task):
                if _task is not None:
                    _task.cancel()
                    try:
                        await _task
                    except BaseException:
                        pass
            raise
    _wiki_found: dict = {}
    if _wiki_task is not None:
        try:
            _wiki_found = await _wiki_task
        except Exception as _exc:  # never fail turn over wiki recall
            logger.warning("Wiki recall failed: %s", _exc)
            _wiki_found = {}
    _entity_found: dict = {}
    if _entity_recall_task is not None:
        try:
            _entity_found = await _entity_recall_task
            _shown = {str(e.get("id")) for e in _entities}
            if _shown and _entity_found.get("items"):
                _entity_found = {**_entity_found, "items": [
                    i for i in _entity_found["items"] if str(i["entity"]["id"]) not in _shown]}
        except Exception as _exc:  # never fail turn over entity recall
            logger.warning("Entity recall failed: %s", _exc)
            _entity_found = {}
    recall_tools = await _place_recall(
        preface, user=user, session_id=session_id, sess=sess, memory_plan=memory_plan,
        entities=_entities, entity_msg=_entity_msg, wiki_found=_wiki_found, related_on=_recall_on,
        entity_found=_entity_found)

    if not continuation_context_message:
        if _refs_task is not None:
            try:
                _refs_msg = await _refs_task
            except Exception as _exc:  # never fail turn over reference
                logger.warning("Reference context failed: %s", _exc)
                _refs_msg = None
            if _refs_msg:
                preface.append(_refs_msg)
        preface.extend(_format_msgs)
        preface.extend(lookout_msgs)

    from src.settings import wizards as _wizards
    _wizard_msg = _wizards.context_message(user, session_id)
    if _wizard_msg:
        preface.append(_wizard_msg)
    if not incognito:
        try:
            from src.vault import page_review as _page_review
            preface.extend(await asyncio.to_thread(_page_review.context_messages, user, session_id))
        except Exception as _exc:  # never fail turn over the page block
            logger.warning("Page review context failed: %s", _exc)

    if search_context and allow_tool_preprocessing:
        _late_msg = untrusted_context_message("prefetched search context", search_context)
        _late_msg["_placement"] = "late"
        preface.append(_late_msg)

    for transcript in preprocessed.youtube_transcripts:
        _late_msg = untrusted_context_message("youtube transcript", transcript)
        _late_msg["_placement"] = "late"
        preface.append(_late_msg)
    for source in youtube_prefetch_sources(
        preprocessed.text_for_context, preprocessed.youtube_transcripts
    ):
        if not any(existing.get("url") == source["url"] for existing in web_sources):
            web_sources.append(source)

    norm = _normalize_model_id_from_cache(sess) or normalize_model_id(
        sess.endpoint_url,
        sess.model,
        owner=getattr(sess, "owner", None),
    )
    if norm:
        sess.model = norm

    _early_preface = [m for m in preface if m.get("_placement") != "late"]
    _late_preface = [m for m in preface if m.get("_placement") == "late"]
    from src.agent.context.compactor import wait_compaction_ahead
    await wait_compaction_ahead(session_id)  # before the history is read: a summary made meanwhile is in it
    messages = _early_preface + (_incognito_context(session_id) if incognito
                                 else await asyncio.to_thread(sess.get_context_messages))
    from src.agent.personas.registry import mark_foreign_answers
    messages = mark_foreign_answers(messages)
    messages = insert_late(messages, _late_preface)

    if not agent_mode:
        try:
            from src.settings.user_time import CHAT_DATETIME_END_LABEL, current_datetime_context_message
            _dt_msg = current_datetime_context_message()
            if messages and messages[-1].get("role") == "user":
                _dt_msg = {**_dt_msg, "content": _dt_msg["content"] + CHAT_DATETIME_END_LABEL}
                messages.insert(len(messages) - 1, _dt_msg)
            else:
                messages.append(_dt_msg)
        except Exception:
            logger.debug("Failed to add current date/time context", exc_info=True)

    route_messages = list(messages)
    _compaction_state: dict = {}
    if defer_context_shaping:
        context_length = get_context_length(sess.endpoint_url, sess.model)
        was_compacted = False
    else:
        _extra_prompt_tokens = 0
        if agent_mode and not incognito:
            from src.agent.prompt.usage import compaction_extra_tokens
            _extra_prompt_tokens = compaction_extra_tokens(
                messages, owner=user, session_id=session_id)
        messages, context_length, was_compacted = await maybe_compact(
            sess, sess.endpoint_url, sess.model, messages, sess.headers, owner=user,
            compaction_state=_compaction_state,
            **({"extra_tokens": _extra_prompt_tokens} if _extra_prompt_tokens else {}),
        )
    _before_trim_messages = len(messages)
    _before_trim_tokens = estimate_tokens(messages)
    if not defer_context_shaping:
        messages = trim_for_context(messages, context_length)
    _after_trim_messages = len(messages)
    _after_trim_tokens = estimate_tokens(messages)
    _context_trimmed = _after_trim_messages < _before_trim_messages or _after_trim_tokens < _before_trim_tokens
    from src.vault import uses as _knowledge_uses
    _knowledge_shown = [] if incognito else _knowledge_uses.shown_in(messages)

    return ChatContext(
        preface=preface,
        web_sources=web_sources,
        used_memories=used_memories,
        messages=messages,
        context_length=context_length,
        was_compacted=was_compacted,
        compaction_state=_compaction_state,
        user=user,
        uprefs=uprefs,
        preset=preset,
        preprocessed=preprocessed,
        context_trimmed=_context_trimmed,
        context_messages_before_trim=_before_trim_messages,
        context_messages_after_trim=_after_trim_messages,
        context_tokens_before_trim=_before_trim_tokens,
        context_tokens_after_trim=_after_trim_tokens,
        auto_opened_docs=auto_opened_docs,
        injected_context=injected_context,
        uploaded_files=uploaded_files,
        route_messages=route_messages,
        recall_query=recall_query,
        recall_latest=recall_latest,
        recall_previous=recall_previous,
        recall_tools=recall_tools,
        knowledge_shown=_knowledge_shown,
        always_on=always_on,
    )


_OFF_LOOP: set = set()


def off_loop(fn, *args) -> None:
    """Run ``fn`` in a worker thread when called on the event loop (context copied), else inline."""
    from core.off_loop import fire
    fire(fn, *args, keep=_OFF_LOOP)


def accumulate_token_usage(session_id: str, metrics: dict):
    """Add token counts and USD cost to session totals (one atomic UPDATE, off the event loop)."""
    in_t = metrics.get("input_tokens", 0)
    out_t = metrics.get("output_tokens", 0)
    cost = metrics.get("cost_usd")
    try:
        cost = float(cost) if cost is not None else 0.0
        if not math.isfinite(cost) or cost < 0:
            cost = 0.0
    except (TypeError, ValueError):
        cost = 0.0
    if not (in_t or out_t or cost):
        return
    off_loop(_add_token_usage, session_id, int(in_t or 0), int(out_t or 0), cost)


def _add_token_usage(session_id: str, in_t: int, out_t: int, cost: float) -> None:
    from sqlalchemy import func
    with SessionLocal() as db:
        try:
            values = {DBSession.total_input_tokens: func.coalesce(DBSession.total_input_tokens, 0) + in_t,
                      DBSession.total_output_tokens: func.coalesce(DBSession.total_output_tokens, 0) + out_t}
            if cost:
                values[DBSession.total_cost_usd] = func.coalesce(DBSession.total_cost_usd, 0.0) + cost
            db.query(DBSession).filter(DBSession.id == session_id).update(values, synchronize_session=False)
            db.commit()
        except Exception:
            db.rollback()


def _extract_thinking_meta(text: str) -> dict | None:
    """Thinking -> metadata: {thinking, reply, time} or None. Tags only, never the wording: an answer that opens
    with "I can" / "The user" was shown as the answer and stays it."""
    import re
    if not text:
        return None
    from src.models.text_helpers import normalize_thinking_markup
    original_text = text
    text = mask_code_tags(normalize_thinking_markup(text))
    normalized_changed = unmask(text) != original_text

    time_match = re.search(r'<think(?:ing)?\s+time="([\d.]+)"', text)
    think_time = time_match.group(1) if time_match else None
    clean = re.sub(r'<think(?:ing)?\s+time="[\d.]+"', '<think', text)

    think_match = re.match(r'^[\s]*<think(?:ing)?>([\s\S]*?)</think(?:ing)?>\s*([\s\S]*)', clean, re.IGNORECASE)
    if think_match:
        thinking = think_match.group(1).strip()
        reply = think_match.group(2).strip()
        if thinking and reply:
            return {"thinking": unmask(thinking), "reply": unmask(reply), "time": think_time}

    text = unmask(text).strip()
    if normalized_changed and text and text != original_text.strip():
        return {"thinking": "", "reply": text, "time": think_time}

    return None


def clean_thinking_for_save(content: str, metadata: dict | None = None) -> tuple[str, dict]:
    """Thinking -> metadata, for saves bypassing save_assistant_response."""
    md = dict(metadata) if metadata else {}
    info = _extract_thinking_meta(content)
    if info:
        if info.get("thinking"):
            md["thinking"] = info["thinking"]
        if info.get("time"):
            md["thinking_time"] = info["time"]
        return info["reply"], md
    if md.get("stopped"):
        raw = str(content or "")
        partial = re.match(
            r'^\s*<think(?:ing)?(?:\s+time="([\d.]+)")?>([\s\S]*?)(?:</think(?:ing)?>\s*)?$',
            raw,
            re.IGNORECASE,
        )
        if partial and partial.group(2).strip():
            md["thinking"] = partial.group(2).strip()
            md["thinking_interrupted"] = True
            if partial.group(1):
                md["thinking_time"] = partial.group(1)
            return "", md
    return content, md


def take_steer_messages(session_id) -> list:
    """Queued messages agent took into saved turn, off queue."""
    if not session_id:
        return []
    try:
        from src.chat import steer as chat_steer
        return chat_steer.take_delivered(str(session_id))
    except Exception:
        logger.debug("steer messages not taken for %s", session_id, exc_info=True)
        return []


def take_step_context(session_id) -> list:
    """Helper results the turn took, off the buffer."""
    if not session_id:
        return []
    try:
        from src.agent import autonomy
        return autonomy.take_step_context(str(session_id))
    except Exception:
        logger.debug("step context not taken for %s", session_id, exc_info=True)
        return []


def _helpers_taken(md: dict, *, incognito: bool = False) -> None:
    """The helper results this turn took are delivered with the row that carries them."""
    from src.agent import subagents
    taken = subagents.taken_here()
    if taken and incognito:
        subagents.settle_now(taken)
    elif taken:
        md["helpers_taken"] = taken


def _continuation_meta(md: dict) -> None:
    """Wakeup turn row names trigger + agent note."""
    try:
        from src.agent.autonomy import CONTINUATION
        cont = CONTINUATION.get()
    except Exception:
        cont = None
    if cont and "continuation" not in md:
        md["continuation"] = dict(cont)


def save_stopped_response(sess, session_manager, session_id: str, content: str,
                          metadata: dict, *, incognito: bool = False,
                          executed_spans=None):
    """Save what user Stop kept.

    Always saves a row (empty = ``cancelled`` placeholder); incognito not saved.
    """
    _steer = take_steer_messages(session_id)
    _step_ctx = take_step_context(session_id)
    if incognito:
        return None
    from src.agent.stopped_turn import mark_cancelled_if_empty
    text, md = clean_thinking_for_save(str(content or ""), metadata)
    try:
        from src.tools.parsing import strip_tool_blocks
        text = strip_tool_blocks(text, executed_spans=list(executed_spans or ())).strip()
    except Exception:
        text = str(text or "").strip()
    text = clean_repeated_assistant_content(text)
    mark_cancelled_if_empty(text, md)
    if _steer:
        md["steer_messages"] = _steer
    if _step_ctx:
        md["step_context"] = _step_ctx
    _helpers_taken(md)
    _continuation_meta(md)
    if session_id:
        try:
            from src.lookout import core as _lookout
            _live_notes = _lookout.take_delivered(str(session_id), answer=text,
                                                  owner=getattr(sess, "owner", None), sess=sess)
            if _live_notes:
                md["lookout_notes"] = _live_notes
        except Exception:
            logger.debug("stopped turn: lookout notes skipped", exc_info=True)
    if "persona" not in md:
        try:
            from src.agent.personas.registry import current as _current_persona
            _pl = _current_persona()
            if _pl:
                md["persona"] = dict(_pl)
        except Exception:
            pass
    sess.add_message(ChatMessage("assistant", text, metadata=md))
    session_manager.save_sessions()
    return md


def save_assistant_response(
    sess,
    session_manager,
    session_id: str,
    full_response: str,
    last_metrics: dict | None,
    *,
    web_sources: list = None,
    research_sources: list = None,
    used_memories: list = None,
    tool_events: list = None,
    incognito: bool = False,
    executed_spans=None,
):
    """Add assistant response to history; incognito never added.

    Only ``executed_spans`` + tool markup stripped from saved text.
    """
    md = dict(last_metrics) if last_metrics else {}
    def _model_value(value) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            value = str(value)
        return value.strip()

    requested_model = _model_value(md.get("requested_model") or md.get("selected_model") or getattr(sess, "model", ""))
    actual_model = _model_value(md.get("model") or md.get("actual_model") or requested_model)
    if requested_model:
        md["requested_model"] = requested_model
    if actual_model:
        md["model"] = actual_model
    if web_sources:
        md["web_sources"] = web_sources
    if research_sources:
        md["research_sources"] = research_sources
    if used_memories:
        md["memories_used"] = used_memories
    if tool_events:
        md["tool_events"] = tool_events
    _steer = take_steer_messages(session_id)
    if _steer and not incognito:
        md["steer_messages"] = _steer
    _step_ctx = take_step_context(session_id)
    if _step_ctx and not incognito:
        md["step_context"] = _step_ctx
    _helpers_taken(md, incognito=incognito)
    _continuation_meta(md)
    if not incognito and session_id:
        try:
            from src.lookout import core as _lookout
            _live_notes = _lookout.take_delivered(str(session_id), answer=str(full_response or ""),
                                                  owner=getattr(sess, "owner", None), sess=sess)
            if _live_notes:
                md["lookout_notes"] = _live_notes
        except Exception:
            pass
    if "persona" not in md:
        from src.agent.personas.registry import current as _current_persona
        _pl = _current_persona()
        if _pl:
            md["persona"] = dict(_pl)

    try:
        from src.tools.parsing import strip_tool_blocks
        full_response = strip_tool_blocks(
            str(full_response or ""), executed_spans=list(executed_spans or ())).strip()
    except Exception:
        full_response = str(full_response or "")
    full_response = clean_repeated_assistant_content(full_response)

    _think_info = _extract_thinking_meta(full_response)
    if _think_info:
        if _think_info.get("thinking"):
            md["thinking"] = _think_info["thinking"]
        if _think_info.get("time"):
            md["thinking_time"] = _think_info.get("time")
        _content = _think_info["reply"]
    else:
        _content = full_response
    if md.get("prompt_manifest"):
        from src.agent.prompt.manifest import finalize as _finalize_manifest
        _finalize_manifest(md, sess, incognito=incognito)
    if incognito:
        _append_incognito_message(session_id, "assistant", _content, md)
        return None
    sess.add_message(ChatMessage("assistant", _content, metadata=md))

    from core.database import update_session_last_accessed
    update_session_last_accessed(session_id)
    session_manager.save_sessions()
    if md.get("request_context_tokens"):
        from src.agent.prompt.usage import save_last_prompt
        off_loop(save_last_prompt, session_id, sess, md)

    try:
        _last = sess.history[-1]
        _meta = getattr(_last, "metadata", None)
        _message_id = _meta.get("_db_id") if isinstance(_meta, dict) else None
        _append_sft_trace_record(
            owner=getattr(sess, "owner", None),
            session_id=session_id,
            sess=sess,
            assistant_content=_content,
            metadata=md,
            message_id=_message_id,
        )
        if isinstance(_meta, dict):
            return _message_id
    except (IndexError, AttributeError):
        _append_sft_trace_record(
            owner=getattr(sess, "owner", None),
            session_id=session_id,
            sess=sess,
            assistant_content=_content,
            metadata=md,
        )
    return None


def _is_session_stream_active(session_id: str) -> bool:
    """Best-effort: session streaming now? Lazy import (circular)."""
    try:
        from src.chat.routes import chat as _cr
        return session_id in getattr(_cr, "_active_streams", {})
    except Exception:
        return False


async def _run_extraction_jobs_sequentially(session_id: str, jobs: list, max_wait_s: float = 120.0):
    """Run queued extraction one at a time once session idle.

    Side calls beside chat would evict its KV-cache.
    """
    waited = 0.0
    poll = 0.25
    while _is_session_stream_active(session_id) and waited < max_wait_s:
        await asyncio.sleep(poll)
        waited += poll

    for name, job in jobs:
        waited = 0.0
        while _is_session_stream_active(session_id) and waited < max_wait_s:
            await asyncio.sleep(poll)
            waited += poll
        try:
            from src.models.llm_core import side_call_affinity
            from src.models.sharing import model_consumer
            with side_call_affinity("post", session_id), model_consumer("background"):
                await job
        except Exception:
            logger.warning("[bg-extract] %s extraction job failed for session %s", name, session_id, exc_info=True)


def _tool_failure_count(metrics) -> int:
    """This turn's failed tool results."""
    events = (metrics or {}).get("tool_events") if isinstance(metrics, dict) else None
    n = 0
    for ev in events or []:
        if not isinstance(ev, dict) or ev.get("held") or ev.get("card_turn_end"):
            continue
        code = ev.get("exit_code")
        if isinstance(code, int) and not isinstance(code, bool) and code != 0:
            n += 1
    return n


def queue_skill_review_signal(sess, session_id: str, owner, kind: str, *, turn_id=None, skills_manager=None,
                              history=None, uprefs=None) -> bool:
    """Record user signal on turn ``turn_id``; maybe queue skill review.

    Never raises; True when review queued.
    """
    try:
        from src.skills.extractor import maybe_review_skills, note_turn_signal
        turn, used = note_turn_signal(owner, session_id, kind, turn_id)
        prefs = uprefs if isinstance(uprefs, dict) else load_prefs_for_user(owner)
        if not bool(prefs.get("auto_skills", True)) or sess is None:
            return False
        if not turn:
            return False
        if skills_manager is None:
            from src.skills.store import SkillsManager
            from src.constants import DATA_DIR
            skills_manager = SkillsManager(DATA_DIR)
        from src.models.task_endpoint import resolve_task_endpoint
        s_url, s_model, s_headers = resolve_task_endpoint(
            sess.endpoint_url, sess.model, sess.headers, owner=owner,
        )
        if history is not None:
            from src.agent.stopped_turn import extraction_messages
            history = extraction_messages(list(history))
        job = maybe_review_skills(
            sess, skills_manager, s_url, s_model, s_headers,
            owner=owner, session_id=session_id, turn_id=turn, signals=[kind], trigger=kind,
            history=history,
        )
        _spawn_bg(_run_extraction_jobs_sequentially(session_id, [("skill-review", job)]))
        return True
    except Exception:
        logger.debug("[skill-review] signal %s not handled for %s", kind, session_id, exc_info=True)
        return False


_EXTRACT_UNKNOWN = object()


def _extracted_count(session_id):
    """History length at last extraction.

    None = never; _EXTRACT_UNKNOWN = no id/row or read failed.
    """
    if not session_id:
        return _EXTRACT_UNKNOWN
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            row = db.query(DBSession.extracted_count).filter(DBSession.id == str(session_id)).first()
            if row is None:
                return _EXTRACT_UNKNOWN
            return None if row[0] is None else int(row[0])
    except Exception:
        logger.warning("extracted_count read failed for %s", session_id, exc_info=True)
        return _EXTRACT_UNKNOWN


def _mark_extracted(session_id, count: int) -> None:
    """Record history length extraction queued at."""
    if not session_id:
        return
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            updated = db.query(DBSession).filter(DBSession.id == str(session_id)).update(
                {DBSession.extracted_count: int(count)}, synchronize_session=False)
            db.commit()
        if not updated:
            logger.warning("extracted_count not recorded: no session row %s", session_id)
    except Exception:
        logger.warning("extracted_count write failed for %s", session_id, exc_info=True)


def _extraction_due(session_id, count: int) -> bool:
    """>= MEMORY_EXTRACT_EVERY_MESSAGES since last pass. Shrunk history re-bases."""
    from src.constants import MEMORY_EXTRACT_EVERY_MESSAGES
    last = _extracted_count(session_id)
    if last is _EXTRACT_UNKNOWN:
        return count > 0 and count % MEMORY_EXTRACT_EVERY_MESSAGES == 0
    if last is not None and count < last:
        _mark_extracted(session_id, count)
        return False
    return count - (last or 0) >= MEMORY_EXTRACT_EVERY_MESSAGES


def _skip_extracted(session_id, count: int) -> None:
    """Memory off; mark messages up to ``count`` seen."""
    last = _extracted_count(session_id)
    if last is _EXTRACT_UNKNOWN or last == count:
        return
    _mark_extracted(session_id, count)


async def _settle_extraction(job, session_id, prev, count: int, owner=None):
    """Run queued pass; on failure restore count for retry. Steps kept as a "Memory: Extraction" run when it saved
    something or failed (src/data/housekeeping_runs.holder_run)."""
    from core import run_steps
    from src.constants import MEMORY_EXTRACT_ACTION
    from src.data import housekeeping_runs
    async with housekeeping_runs.holder_run(owner, MEMORY_EXTRACT_ACTION) as run:
        with run_steps.stage("Memory extraction", detail=f"chat {str(session_id)[:8]}") as counts:
            result = await job
            got = result if isinstance(result, dict) else {"memories": result if isinstance(result, int) else 0}
            counts.update({"memories": got.get("memories") or 0, "entities new": got.get("entities_created") or 0,
                           "entities updated": got.get("entities_merged") or 0})
        failed = result is False or (isinstance(result, dict) and result.get("ok") is False)
        n = sum(int(v or 0) for v in counts.values())
        run["wrote"] = n > 0
        run["status"] = "error" if failed else "success"
        run["result"] = ("Extraction failed; this chat window is tried again next turn." if failed else
                         f"Saved {counts['memories']} memor{'y' if counts['memories'] == 1 else 'ies'}, "
                         f"{counts['entities new']} new / {counts['entities updated']} updated entities "
                         f"from chat {str(session_id)[:8]}.")
        if failed:
            run_steps.error("Extraction failed", "model call failed or answered without JSON")
    if failed and prev is not _EXTRACT_UNKNOWN and _extracted_count(session_id) == count:
        _mark_extracted(session_id, prev or 0)
        logger.info("Extraction pass failed for %s; window re-queued", session_id)
    return result


def run_post_response_tasks(
    sess,
    session_manager,
    session_id: str,
    message: str,
    full_response: str,
    last_metrics: dict | None,
    uprefs: dict,
    memory_manager,
    memory_vector,
    webhook_manager,
    *,
    incognito: bool = False,
    agent_rounds: int = 0,
    agent_tool_calls: int = 0,
    skills_manager=None,
    owner: str = None,
    extract_skills: bool = True,
    allow_background_extraction: bool = True,
    turn_id: str = None,
):
    """Post-response tasks: memory, webhooks, auto-name, skill extraction."""
    _extraction_jobs: list = []
    if not incognito and session_id:
        try:
            from src.lookout import core as _lookout
            _lookout.start_post_turn(sess, owner or getattr(sess, "owner", None))
        except Exception:
            logger.debug("Lookout post-turn review not started", exc_info=True)
    _cite_task = None
    if turn_id and not incognito and full_response:
        try:
            from src.vault import uses as _knowledge_uses
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                _knowledge_uses.on_answer(owner, session_id, turn_id, full_response)
            else:
                _cite_task = _spawn_bg(asyncio.to_thread(_knowledge_uses.on_answer, owner, session_id, turn_id,
                                                         full_response))
        except Exception:
            logger.debug("knowledge cite check skipped", exc_info=True)

    _msg_count = len(sess.history) if hasattr(sess, 'history') else 0
    _chat_memory_extract = getattr(sess, "memory_extraction_enabled", True) is not False
    _memory_off = not _chat_memory_extract or not uprefs.get("auto_memory", True)
    if allow_background_extraction and not incognito and _memory_off:
        _skip_extracted(session_id, _msg_count)
    elif allow_background_extraction and not incognito and _extraction_due(session_id, _msg_count):
        from src.models.task_endpoint import resolve_task_endpoint
        t_url, t_model, t_headers = resolve_task_endpoint(
            sess.endpoint_url, sess.model, sess.headers, owner=owner,
        )
        _prev_count = _extracted_count(session_id)
        _mark_extracted(session_id, _msg_count)
        from src.entities.extraction import extraction_enabled
        if extraction_enabled():
            from src.memory.extractor import extract_memories_and_entities
            _extraction_jobs.append(("memory_entities", _settle_extraction(extract_memories_and_entities(
                sess, memory_manager, memory_vector,
                t_url, t_model, t_headers, owner=owner,
            ), session_id, _prev_count, _msg_count, owner=owner)))
        else:
            from src.memory.extractor import extract_and_store
            _extraction_jobs.append(("memory", _settle_extraction(extract_and_store(
                sess, memory_manager, memory_vector,
                t_url, t_model, t_headers,
            ), session_id, _prev_count, _msg_count, owner=owner)))

    auto_skills_enabled = bool(uprefs.get("auto_skills", True))
    logger.debug(
        "[skill-extract] gate: extract_skills=%s auto_skills=%s incognito=%s "
        "rounds=%d tools=%d skills_manager=%s",
        extract_skills, auto_skills_enabled, incognito,
        agent_rounds, agent_tool_calls, "set" if skills_manager else "MISSING",
    )
    if (
        extract_skills
        and allow_background_extraction
        and auto_skills_enabled
        and not incognito
    ):
        from src.skills.extractor import maybe_review_skills, review_wanted, turn_signals, used_skill_names
        _complex = _skill_run_is_complex(agent_rounds, agent_tool_calls)
        _turn_id = (last_metrics or {}).get("skill_turn") if isinstance(last_metrics, dict) else None
        _failures = _tool_failure_count(last_metrics)
        _used = used_skill_names(owner, session_id, _turn_id) if _turn_id else []
        _signals = turn_signals(owner, session_id, _turn_id) if _used else []
        if not review_wanted(_complex, _used, _failures, _signals):
            pass
        elif skills_manager is None:
            logger.warning(
                "[skill-extract] gate PASSED but skills_manager is None — "
                "extraction skipped. (Bug: caller didn't pass skills_manager.)"
            )
        else:
            from src.models.task_endpoint import resolve_task_endpoint
            s_url, s_model, s_headers = resolve_task_endpoint(
                sess.endpoint_url, sess.model, sess.headers, owner=owner,
            )
            logger.debug("[skill-extract] dispatching post-use review (model=%s)", s_model)
            _extraction_jobs.append(("skill", _after_task(_cite_task, maybe_review_skills(
                sess, skills_manager,
                s_url, s_model, s_headers,
                owner=owner, session_id=session_id, turn_id=_turn_id,
                round_count=agent_rounds, tool_count=agent_tool_calls,
                tool_failures=_failures, signals=_signals, complex_run=_complex,
            ))))

    if needs_auto_name(sess.name) and not incognito:
        _extraction_jobs.insert(0, ("auto_name", auto_name_session_after_stream(session_id, session_manager, sess)))
    if _extraction_jobs:
        _spawn_bg(_run_extraction_jobs_sequentially(session_id, _extraction_jobs))

    if last_metrics:
        accumulate_token_usage(session_id, last_metrics)
    if not incognito:
        try:
            from src.agent.context.compactor import start_compaction_ahead
            start_compaction_ahead(sess, session_id, owner, agent_mode=bool(agent_rounds or agent_tool_calls))
        except Exception:
            logger.debug("compaction ahead not started", exc_info=True)

    if webhook_manager and not incognito:
        webhook_manager.fire_and_forget("chat.completed", {
            "session_id": session_id, "model": sess.model,
            "user_message": message, "response": full_response[:2000],
        })

