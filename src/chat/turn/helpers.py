"""Chat turn helpers: active-stream registry, privileges, render state, rounds/token budgets, approvals, candidate requests."""
import json
import logging
import re
from core.database import ChatMessage as DBChatMessage, SessionLocal
from core.sse import format_sse
from fastapi import Request
from src.agent.context.compactor import maybe_compact, trim_for_context
from src.chat.request import clean_repeated_assistant_content
from src.constants import LENGTH_CONTINUE_STAGE
from src.models.context import estimate_tokens
from src.models.llm_core import _normalize_http_status
from src.trust.approvals.scopes import stamp_chat_session_grant
from src.trust.prompt_security import untrusted_context_message
from typing import Any, AsyncGenerator, Dict, List, Optional


logger = logging.getLogger("src.chat.routes.chat")


def _review_chat(session_id: Any, owner: Any) -> tuple:
    """Tools a review project's chat keeps offered: manage_review, plus manage_timeline for lists whose items have
    Timelines (REVIEW_TIMELINE_LISTS) and manage_project for projects. = not a review chat."""
    try:
        from src.constants import REVIEW_TIMELINE_LISTS
        from src.projects import guided, review_lists, review_slice
        sl = review_slice.slice_for_chat(owner, str(session_id))
        if sl is None:
            return ("manage_review",) if guided.of_chat(str(session_id)) else ()
        lst = review_lists.list_of(sl)
        return ("manage_review", *(("manage_timeline",) if lst in REVIEW_TIMELINE_LISTS else ()),
                *(("manage_project", "change_task") if lst == "projects" else ()))
    except Exception:
        return ()


def _append_internal_chat_context(ctx, message):
    tagged = untrusted_context_message("internal tool request", message)
    ctx.messages.append(tagged)
    routed = getattr(ctx, "route_messages", None)
    if routed is not None and routed is not ctx.messages:
        routed.append(tagged)


_active_streams: Dict[str, dict] = {}


from src.constants import (  # noqa: E402
    ATTACHMENT_URI_PREFIX,
    EXECUTION_TOKEN_HEADER,
    LEGACY_EXECUTION_TOKEN_HEADER,
    SURFACE_ANDROID,
    SURFACE_NATIVE,
    SURFACE_TUI,
)


_TUI_AGENT_ROUND_CAP = 20


# Backend exec tools TUI host-workspace turn never offers
_TUI_HOST_BACKEND_EXEC_TOOLS = frozenset({"bash", "python"})


_INVISIBLE_RESPONSE_CHARS = "\u2063\u200b\u200c\u200d\ufeff"


def _request_privileges(request, user) -> Dict[str, Any]:
    """Per-user privileges from auth manager; empty when unmanaged."""
    try:
        app = getattr(request, "app", None)
    except (AttributeError, KeyError):
        app = None
    state = getattr(app, "state", None) if app is not None else None
    auth_manager = getattr(state, "auth_manager", None) if state is not None else None
    if not user or not auth_manager:
        return {}
    return auth_manager.get_privileges(user) or {}


class _AgentRenderState:
    """Track replacement snapshots vs resumed synthesis at SSE boundary."""

    def __init__(self):
        self.owner = "streamed"
        self.content = ""
        self.replaced_turn = False
        self.round_start = 0
        self.new_round = False
        self.round = 1
        self.part_round = 1
        self.thoughts: dict[int, str] = {}
        self._thought_gap = False

    def _think(self, text: str) -> None:
        held = self.thoughts.get(self.round, "")
        if self._thought_gap and held.strip():
            held = held.rstrip() + "\n\n"
        self._thought_gap = False
        self.thoughts[self.round] = held + text

    def thinking(self) -> str:
        """The turn's reasoning, a blank line between rounds."""
        return "\n\n".join(t.strip() for _, t in sorted(self.thoughts.items()) if t.strip())

    def thinking_metadata(self, metadata: dict) -> dict:
        """Saved row: reasoning, and which round it belongs to when that is not the first alone."""
        if self.thinking() and not metadata.get("thinking"):
            metadata["thinking"] = self.thinking()
        thoughts = {number: text.strip() for number, text in self.thoughts.items() if text.strip()}
        texts = metadata.get("round_texts") or []
        used = {int(e.get("round") or 1) for e in metadata.get("tool_events") or [] if isinstance(e, dict)}
        used |= {i + 1 for i, text in enumerate(texts) if str(text or "").strip()}
        for number in sorted(thoughts):
            later = [n for n in (*used, *thoughts) if n > number]
            if number not in used and later:
                thoughts[min(later)] = "\n\n".join(p for p in (thoughts.pop(number), thoughts.get(min(later))) if p)
        if set(thoughts) - {1}:
            metadata["round_thinking"] = [thoughts.get(i, "") for i in range(1, max(thoughts) + 1)]
        return metadata

    def round_text(self) -> str:
        """Text of the last round that wrote any."""
        return self.content[self.round_start:] if self.owner == "streamed" else self.content

    def open_round_text(self) -> str:
        """Text of the round under way; "" when it wrote none."""
        return self.round_text() if self.part_round == self.round else ""

    def consume(self, event):
        event = dict(event)
        if event.get("type") == "agent_step":
            if event.get("stage") != LENGTH_CONTINUE_STAGE:
                self.new_round = True
                self.round = max(self.round, int(event.get("round") or 0))
        if event.get("type") == "final_response":
            from src.chat.request import clean_thinking_for_save as _clean_thinking
            content = str(event.get("content") or event.get("delta") or "")
            visible, _ = _clean_thinking(content)
            shown = self.round_text().strip()
            if shown and shown not in content:
                # A chat answer never changes once shown; this line names the turn if a step still does it
                import logging
                logging.getLogger("src.chat.routes.chat").warning(
                    "[chat] shown text replaced at the end of a turn: %d chars -> %d chars (%s)",
                    len(shown), len(content), event.get("fallback") or "final_response")
            self.content = visible or content
            if self.content != content:
                event["content"] = self.content
                event.pop("delta", None)
            self.owner = "streamed" if event.get("render_owner") == "streamed" else "structured"
            self.replaced_turn = True
            event["replacement_scope"] = "turn"
        elif (event.get("type") == "retract_round_text" and event.get("echo") and event.get("current")
              and self.owner == "streamed" and not self.new_round):
            self.content = self.content[:self.round_start]
        elif (event.get("type") == "round_text_masked" and self.owner == "streamed"
              and isinstance(event.get("text"), str)):
            self.content = self.content[:self.round_start] + event["text"]
        elif event.get("delta") and event.get("thinking"):
            self._think(str(event["delta"]))
        elif event.get("delta"):
            self._thought_gap = self._thought_gap or bool(str(event["delta"]).strip())
            if self.owner == "structured":
                self.content = ""
                self.round_start = 0
                self.owner = "streamed"
                event["replacement_scope"] = "turn"
            if self.new_round and str(event["delta"]).strip():
                self.new_round = False
                if self.content.strip() and not self.content.endswith("\n\n"):
                    self.content += "\n\n"
                self.round_start = len(self.content)
                self.part_round = self.round
            self.content += event["delta"]
        if "delta" in event or event.get("type") == "final_response":
            event["render_owner"] = self.owner
        return event

    def metadata(self, metadata=None):
        result = dict(metadata or {})
        result["render_owner"] = self.owner
        if self.replaced_turn:
            result["replacement_scope"] = "turn"
        return result

    def message_saved(self, message_id, extra=None):
        return self.metadata({"type": "message_saved", "id": message_id, **(extra or {})})


def _visible_response_text_for_save(text: object) -> str:
    from src.trust.prompt_security import strip_lookout_marks
    value = strip_lookout_marks(clean_repeated_assistant_content(text))
    from src.tools.parsing import strip_stray_tool_tags  # Unpaired call tags never shown
    value = strip_stray_tool_tags(value).strip()
    value = re.sub(r"\bDone\.\s*Done\.\s*$", "Done.", value)
    value = re.sub(
        r"^((?:Updated|Deleted|Created|Saved|Marked|Archived|Blocked|Unblocked|Opened|Closed)\b.+?\.)\s*Done\.\s*$",
        r"\1",
        value,
        flags=re.DOTALL,
    )
    return value


def _resume_after_param(request: Request) -> Optional[int]:
    """``?after=<seq>`` or ``Last-Event-ID``; None unless int >= 0."""
    raw = request.query_params.get("after")
    if raw is None:
        raw = request.headers.get("Last-Event-ID")
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def _should_detach_chat_stream(
    *,
    client_runtime_context: Optional[Dict[str, Any]],
) -> bool:
    """Stream survives client disconnect? Unattended native: no."""

    context = (
        client_runtime_context
        if isinstance(client_runtime_context, dict)
        else {}
    )
    return not (
        context.get("surface") == SURFACE_NATIVE
        and context.get("unattended_mode") is True
    )


def _post_response_extraction_allowed(
    *,
    tools_blocked: bool,
    tool_approval_continuation: bool,
    client_runtime_context: Optional[Dict[str, Any]],
) -> bool:
    """Completed stream may launch background LLM work? Unattended: no."""

    context = (
        client_runtime_context
        if isinstance(client_runtime_context, dict)
        else {}
    )
    return bool(
        not tools_blocked
        and not tool_approval_continuation
        and context.get("unattended_mode") is not True
    )


def _effective_agent_rounds(
    raw_value: Any,
    client_runtime_context: Optional[dict],
    default: int,
    *,
    message: str = "",
    workspace_agent_intent: bool = False,
) -> Optional[int]:
    """Per-turn agent cap; ``None`` = adaptive (stops on completion/guards)."""
    try:
        rounds = int(raw_value or default)
    except (TypeError, ValueError):
        rounds = default
    rounds = max(1, min(rounds, 500))
    if (
        isinstance(client_runtime_context, dict)
        and str(client_runtime_context.get("surface") or "") == SURFACE_NATIVE
        and client_runtime_context.get("terminal_agent") is True
        and client_runtime_context.get("unattended_mode") is True
    ):
        try:
            native_rounds = int(client_runtime_context.get("max_agent_rounds"))
        except (TypeError, ValueError):
            native_rounds = rounds
        return max(1, min(native_rounds, 200))
    if workspace_agent_intent:
        # WebUI + TUI workspace coding: progress-driven stop
        return None
    if (
        isinstance(client_runtime_context, dict)
        and str(client_runtime_context.get("surface") or "") == SURFACE_TUI
    ):
        # Budget from TUI runtime, never message verbs.
        del message
        from src.agent.loop import _tui_runtime_prefers_host_workspace
        if _tui_runtime_prefers_host_workspace(client_runtime_context):
            return rounds
        rounds = min(rounds, _TUI_AGENT_ROUND_CAP)
    return rounds


def _effective_native_output_tokens(
    default: int,
    client_runtime_context: Optional[dict],
) -> int:
    """Bounded per-request generation budget for native runtimes."""
    if not (
        isinstance(client_runtime_context, dict)
        and str(client_runtime_context.get("surface") or "") == SURFACE_NATIVE
        and client_runtime_context.get("terminal_agent") is True
        and client_runtime_context.get("unattended_mode") is True
    ):
        return default
    try:
        requested = int(client_runtime_context.get("max_output_tokens"))
    except (TypeError, ValueError):
        return default
    bounded = max(256, min(requested, 32768))
    if bounded != default:
        logger.info(
            "[native-output-budget] preset=%s requested=%s enforced=%s",
            default,
            requested,
            bounded,
        )
    return bounded


def _annotate_chat_cost(metrics: Optional[dict], sess) -> None:
    """Attach USD cost to direct-chat metrics, in place. Unknown models untouched."""
    if not isinstance(metrics, dict):
        return
    if metrics.get("cost_usd"):
        metrics.setdefault("cost_source", "reported")
        return
    try:
        from src.models.pricing import estimate_cost_usd

        est = estimate_cost_usd(
            metrics.get("model") or getattr(sess, "model", None),
            metrics.get("input_tokens"),
            metrics.get("output_tokens"),
            getattr(sess, "endpoint_url", None),
        )
    except Exception:
        est = None
    if est is not None:
        metrics["cost_usd"] = round(est, 6)
        metrics["cost_source"] = "estimated"


def _stream_failure_status(chunk: str) -> Optional[int]:
    """Provider status, without provider-supplied detail."""

    try:
        for line in str(chunk or "").splitlines():
            if not line.startswith("data: "):
                continue
            status = json.loads(line[6:]).get("status")
            return _normalize_http_status(status)
    except json.JSONDecodeError:
        return None
    return None


def _reject_delegated_tool_approval(request: Request) -> None:
    """Refuse approval answered by bearer API token or agent loopback: approval must be human."""
    from core.deps import require_human
    require_human(request, message="Tool approvals require an interactive session. "
                                   "API tokens cannot authorize a gated action.")


def _mark_tool_approval_resolved(sess, approval_id: Any, decision: Any) -> bool:
    """Persist consumed approval decision on its tool event."""

    approval_key = str(approval_id or "")
    normalized_decision = str(decision or "").strip().lower()
    if not approval_key or normalized_decision not in {"approve", "approve_task", "deny"}:
        return False

    message_id = None
    resolved_metadata = None
    for item in reversed(getattr(sess, "history", []) or []):
        metadata = getattr(item, "metadata", None)
        if not isinstance(metadata, dict):
            continue
        tool_events = metadata.get("tool_events")
        if not isinstance(tool_events, list):
            continue
        for event in reversed(tool_events):
            ask_user = event.get("ask_user") if isinstance(event, dict) else None
            if not isinstance(ask_user, dict):
                continue
            if str(ask_user.get("approval_id") or "") != approval_key:
                continue
            ask_user["resolved"] = normalized_decision
            stamp_chat_session_grant(
                ask_user,
                getattr(sess, "id", ""),
                normalized_decision,
            )
            message_id = metadata.get("_db_id")
            resolved_metadata = {
                key: value for key, value in metadata.items() if key != "_db_id"
            }
            break
        if resolved_metadata is not None:
            break

    if resolved_metadata is None or not message_id:
        return False

    with SessionLocal() as db:
        try:
            db_message = db.query(DBChatMessage).filter(
                DBChatMessage.id == message_id,
                DBChatMessage.session_id == str(getattr(sess, "id", "")),
            ).first()
            if db_message is None:
                return False
            db_message.meta_data = json.dumps(resolved_metadata)
            db.commit()
            return True
        except Exception:
            db.rollback()
            logger.exception("Failed to persist tool approval resolution")
            return False


async def _tool_approval_resolution_stream(decision: str, helper: Optional[dict] = None) -> AsyncGenerator[str, None]:
    event = {'type': 'tool_approval_resolved', 'decision': decision}
    if helper:
        event['helper'] = helper
    yield format_sse(event)
    yield "data: [DONE]\n\n"


async def _card_resume_skipped_stream(kind: str, ref_id: str) -> AsyncGenerator[str, None]:
    """no-op when card's turn not waiting on it."""
    yield format_sse({'type': 'card_resume_skipped', 'kind': kind, 'id': ref_id})
    yield "data: [DONE]\n\n"


def _chat_candidate_request_factory(
    messages,
    fallback_context_length: int = 0,
    *,
    session=None,
    owner: Optional[str] = None,
):
    """Route-neutral prompt per candidate window."""

    state = {
        "requests": {},
        "context_lengths": {},
        "trim_stats": {},
        "compactions": {},
        "was_compacted": {},
    }

    async def factory(index, candidate_url, candidate_model, candidate_headers):
        compaction_state = {}
        candidate_messages, context_length, was_compacted = await maybe_compact(
            session,
            candidate_url,
            candidate_model,
            list(messages),
            candidate_headers,
            owner=owner,
            persist=False,
            compaction_state=compaction_state,
        )
        if not context_length:
            context_length = fallback_context_length
        request_messages = trim_for_context(candidate_messages, context_length)
        state["requests"][index] = request_messages
        state["context_lengths"][index] = context_length
        state["compactions"][index] = compaction_state
        state["was_compacted"][index] = was_compacted
        state["trim_stats"][index] = {
            "messages_before": len(messages),
            "messages_after": len(request_messages),
            "tokens_before": estimate_tokens(messages),
            "tokens_after": estimate_tokens(request_messages),
        }
        return {"messages": request_messages}

    return factory, state


def _candidate_index(candidates, actual_candidate) -> int:
    for index, candidate in enumerate(candidates):
        if candidate == actual_candidate:
            return index
    return 0


def _stream_set(session_id: str, **fields) -> None:
    """Update active-stream entry fields, no-op if popped (.get() avoids race)."""
    rec = _active_streams.get(session_id)
    if rec is None:
        return
    rec.update(fields)


def _message_plain_text(content: Any) -> str:
    if isinstance(content, list):
        parts: List[str] = []
        for block in content:
            if isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
            elif isinstance(block, str):
                parts.append(block)
        return " ".join(parts)
    return str(content or "")


def _last_user_plain_text(messages: List[Dict[str, Any]]) -> str:
    for msg in reversed(messages or []):
        if msg.get("role") == "user":
            return _message_plain_text(msg.get("content"))
    return ""


def _ensure_current_request_is_latest_user(messages: List[Dict[str, Any]], current_message: str) -> List[Dict[str, Any]]:
    """Keep detached streams grounded on originating request."""
    current = str(current_message or "").strip()
    if not current:
        return messages
    latest = _last_user_plain_text(messages).strip()
    if latest == current or current in latest or latest in current:
        return messages
    logger.warning(
        "[chat_stream] latest user context mismatch; appending current request for model call. latest=%r current=%r",
        latest[:120],
        current[:120],
    )
    repaired = list(messages or [])
    repaired.append({"role": "user", "content": current})
    return repaired
