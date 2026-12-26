"""SSE event type registry + chat stream helpers.

 Clients render unknown ``type`` as generic row.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from core.sse import Answer, Event, StreamResult, drain, iter_events  # noqa: F401

logger = logging.getLogger(__name__)

LIVE = "live"
SAVED = "saved"
INTERNAL = "internal"

from core.sse import DELTA_TYPE  # noqa: E402


@dataclass(frozen=True)
class EventSpec:
    name: str
    required: Tuple[str, ...]
    kept: str
    summary: str
    stream: str = "chat"


def _s(name: str, required: Iterable[str], kept: str, summary: str, stream: str = "chat") -> EventSpec:
    return EventSpec(name, tuple(required), kept, summary, stream)


_SPECS: Tuple[EventSpec, ...] = (
    _s("delta", ("delta",), SAVED, "A piece of answer text; thinking:true marks reasoning (saved as metadata.thinking)."),
    _s("final_response", ("content",), SAVED, "The turn's whole answer text; replaces what deltas built."),
    _s("retract_round_text", ("round", "text"), LIVE, "Drop prose a round streamed (the round's calls were refused; echo: true = it wrote a call transcript instead of calling, dropped from the saved answer too)."),
    _s("round_text_masked", ("round", "text"), LIVE, "This round's text again, in place: note / page titles made links, or a Vault secret masked (manage_vault propose written as a text call); its reasoning and the other rounds stay."),
    _s("turn_mode", ("mode", "auto_escalated"), LIVE, "The turn runs as chat or agent; persona {id, name} = the stored chat persona it runs as (a stale tab's chip follows)."),
    _s("turn_status", (), LIVE, "What the run waits on or the model does (queued / server_queue / retry / task / prefill / writing; label, detail) and its age; live-only, never buffered."),
    _s("turn_contract", (), LIVE, "The frozen tool set of the turn (diagnostics)."),
    _s("agent_prep", ("data",), LIVE, "The agent is preparing (context, tools) before round 1."),
    _s("agent_step", ("round",), SAVED, "A new agent round starts."),
    _s("continuation_started", ("continuation",), SAVED, "This turn continues an earlier one (wakeup, card answer)."),
    _s("card_resumed", ("kind", "id"), LIVE, "The turn resumes after a card was answered."),
    _s("card_resume_skipped", ("kind", "id"), LIVE, "A card answer resumed nothing (the chat moved on)."),
    _s("steer_taken", ("round", "ids", "items"), SAVED, "Queued user messages reached the agent at a step boundary."),
    _s("message_saved", ("id",), LIVE, "The assistant row was saved; id is its history _db_id."),
    _s("metrics", ("data",), SAVED, "Turn metadata (model, tokens, timing, tool_events, round_texts); saved as the row's metadata."),
    _s("agent_terminal", ("data",), SAVED, "The agent turn ended in a provider failure; data is the saved metadata."),
    _s("chat_terminal", ("data",), SAVED, "A plain chat turn ended in a failure."),
    _s("finish", ("reason",), INTERNAL, "The provider's finish reason."),
    _s("reasoning_stall", ("rounds",), INTERNAL, "The turn ended after this many reasoning-only rounds in a row (completion gate turns it into a server note)."),
    _s("rounds_exhausted", ("rounds",), SAVED, "The round cap was hit while the agent still worked."),
    _s("budget_exceeded", ("used", "limit"), SAVED, "The tool-call budget ran out."),
    _s("loop_breaker_triggered", ("round", "reason"), SAVED, "A repeat/failure loop was stopped."),
    _s("image_model_needed", ("data",), LIVE, "The chat's model cannot see the images this needs: card to switch to an image-capable model / preset or go on without them (src/models/image_guard.py)."),
    _s("image_model_switch", ("data",), LIVE, "This turn runs on the image fallback (model or server preset); data.text is the visible note."),
    _s("intent_nudge_exhausted", ("round", "reason", "matched", "message", "nudges"), LIVE, "The agent kept describing instead of acting."),
    _s("completion_blocked", ("round", "decision"), LIVE, "The completion gate held the answer back for more work."),
    _s("completion_decision", ("data",), LIVE, "The completion gate's verdict (diagnostics)."),
    _s("server_check", ("notes",), SAVED, "Completion gate notes; saved as metadata.server_check."),
    _s("source_evidence_required", ("round", "reason"), LIVE, "The answer needs sources it did not fetch."),
    _s("compacted", ("context_length",), SAVED, "Context was compacted; marker = the row inserted live."),
    _s("context_trimmed", ("data",), SAVED, "Old messages were trimmed to fit the context."),
    _s("model_info", ("model",), LIVE, "Which model answers (with a label suffix such as Research); user_message_id is the _db_id of the message it answers."),
    _s("model_actual", ("model", "requested_model"), SAVED, "The model that really answered this round."),
    _s("fallback", ("answered_by", "selected_model", "reason"), SAVED, "The selected model failed; a fallback answered."),
    _s("model_request_snapshot", (), LIVE, "The request sent to the model (opt-in diagnostics)."),
    _s("model_response_ref", ("model", "response_id"), INTERNAL, "Provider response id (Responses API chaining)."),
    _s("model_tool_proposal", (), LIVE, "Reserved: a model's tool proposal (no emitter today)."),
    _s("usage", ("data",), INTERNAL, "Provider token usage; folded into metrics."),
    _s("tool_calls", ("calls",), INTERNAL, "Native tool calls of a provider round."),
    _s("tool_call_delta", ("index", "name", "arg_delta"), INTERNAL, "Streaming native tool-call arguments."),
    _s("tool_text_spans", ("round", "spans"), INTERNAL,
       "The exact text-transport call texts a round ran; the chat route strips only these from the saved answer."),
    _s("tool_routing_audit", ("round",), LIVE, "Which tools were retrieved/offered this round (diagnostics)."),
    _s("context_live", ("data",), LIVE, "The context as it stands mid-turn (used_tokens, context_length, context_percent, source estimated|real, round): this round's prompt as it goes out, then prompt + output once the round's usage is known; the chat's context ring follows it until the saved turn's figure replaces it."),
    _s("tool_resolution_audit", ("round", "requested_tools", "accepted_tools", "requested_not_accepted", "used_native"), LIVE,
       "Which requested tool calls were accepted (diagnostics)."),
    _s("tool_start", ("tool", "command"), SAVED, "A tool call starts; saved in metadata.tool_events."),
    _s("tool_progress", ("tool",), LIVE, "A long tool call is still running."),
    _s("tool_pending", ("tool", "command", "round"), SAVED, "A call waits for the approval check."),
    _s("tool_review", ("tool", "review"), SAVED, "The auto-reviewer's verdict on a call."),
    _s("tool_retry_blocked", ("tool", "command", "round"), SAVED, "A repeated failing call was refused."),
    _s("tool_output", (), SAVED, "A tool call's result (output, exit_code, ask_user card, ui_event); saved in metadata.tool_events."),
    _s("tool_approval_resolved", ("decision",), LIVE, "An approval card was answered (allow / deny)."),
    _s("ask_user", ("data",), SAVED, "A question or approval card for the user; saved in the tool event's ask_user."),
    _s("generated_image", ("url",), SAVED, "An image was generated."),
    _s("ui_control", ("data",), LIVE, "A UI command (data.ui_event: open_panel, set_layout, set_theme, create_theme, toggle, switch_model, highlight, clear_highlight, research_started)."),
    _s("persona_event", ("data",), SAVED, "Persona suggest / switch chip."),
    _s("workspace_rejected", ("data",), LIVE, "The workspace the client sent was refused; data.path."),
    _s("attachments", ("data",), SAVED, "The turn's attachment metadata (saved on the user row)."),
    _s("memories_used", ("data",), SAVED, "Memories injected into context."),
    _s("injected_context", ("data",), SAVED, "Lookout notes given at this turn (saved on the user row)."),
    _s("web_sources", ("data",), SAVED, "Web sources of the answer (metadata.web_sources)."),
    _s("draft_card", ("data",), SAVED, "A draft card (change waiting for the user's OK); the row lives in PendingDraft."),
    _s("draft_resolved", ("data",), SAVED, "A draft card was answered."),
    _s("plan_card", ("data",), SAVED, "A proposed / approved plan (chat_plans)."),
    _s("plan_change", ("data",), SAVED, "A plan change waiting for the user's OK."),
    _s("plan_update", ("data",), SAVED, "The chat's plan checklist changed."),
    _s("lookout_wait", ("label",), LIVE, "Waiting on Lookout's quick check."),
    _s("lookout_review", ("state",), LIVE, "A mid-turn Lookout review started / ended."),
    _s("lookout_note", ("data",), SAVED, "A Lookout note at a step boundary."),
    _s("doc_stream_open", ("title", "language"), LIVE, "A document starts streaming into the editor."),
    _s("doc_stream_delta", ("content",), LIVE, "Document text streaming into the editor."),
    _s("doc_update", (), SAVED, "A document was created / updated (doc_id, title, content, version)."),
    _s("doc_suggestions", ("doc_id", "suggestions"), SAVED, "Suggested edits for a document."),
    _s("editor_progress", (), LIVE, "Reserved: editor run progress (no emitter today)."),
    _s("email_open", (), LIVE, "Reserved: open an email (no emitter today)."),
    _s("artifact_body_handoff", ("path", "round"), LIVE, "A required artifact's body is handed to a write."),
    _s("artifact_finish_nudge", ("round", "reason"), LIVE, "The agent is told to finish its artifacts."),
    _s("artifact_finish_after_reinspection", ("round",), LIVE, "Artifacts re-inspected; finishing."),
    _s("artifact_finish_after_verified_correction", ("round",), LIVE, "A corrected artifact verified; finishing."),
    _s("artifact_repair_required", ("round", "attempt", "decision", "last_failure", "reason"), LIVE, "An artifact needs a repair round."),
    _s("research_progress", ("data",), LIVE, "Research progress."),
    _s("research_sources", ("data",), SAVED, "Research sources (metadata.research_sources)."),
    _s("research_findings", ("data",), SAVED, "Research findings (metadata.research_findings)."),
    _s("research_done", ("data",), LIVE, "Research finished (stopped early: data.status `stopped`, data.stopped_reason)."),
    _s("teacher_takeover", ("teacher_model", "student_failure"), LIVE, "A teacher model took over the turn."),
    _s("escalation_failed", ("reason",), LIVE, "Teacher escalation failed."),
    _s("skill_save_failed", ("reason",), LIVE, "A teacher-made skill could not be saved."),
    _s("error", ("error",), SAVED, "`event: error` + data {error, status?, user_reason?}; the turn ends (saved as turn_end_error)."),
    _s("probe_start", ("endpoint", "model_count"), LIVE, "Model probe: an endpoint's probe starts.", "model_probe"),
    _s("probe_result", (), LIVE, "Model probe: one model's result.", "model_probe"),
    _s("probe_done", ("total", "ok"), LIVE, "Model probe finished.", "model_probe"),
)

EVENTS: Dict[str, EventSpec] = {spec.name: spec for spec in _SPECS}

UNREGISTERED: Set[str] = set()


def is_known(name: Any) -> bool:
    return isinstance(name, str) and name in EVENTS


def event_type(payload: Any) -> Optional[str]:
    """Registry name of decoded ``data:`` payload (None: not an event)."""
    if not isinstance(payload, dict):
        return None
    t = payload.get("type")
    if isinstance(t, str) and t:
        return t
    if "delta" in payload:
        return DELTA_TYPE
    if "error" in payload:
        return "error"
    return None


def problems(payload: Any) -> List[str]:
    """Payload problems against registry ([] = fine)."""
    name = event_type(payload)
    if name is None:
        return ["not an event object"]
    spec = EVENTS.get(name)
    if spec is None:
        return [f"unregistered type {name!r}"]
    missing = [f for f in spec.required if f not in payload]
    return [f"{name}: missing {', '.join(missing)}"] if missing else []


def _data_payloads(chunk: str) -> List[Any]:
    return [ev.data for ev in iter_events(chunk) if not isinstance(ev.data, str)]


def payloads(chunk: Any) -> List[Any]:
    """Decoded ``data:`` objects of one SSE chunk (no [DONE])."""
    return _data_payloads(chunk) if isinstance(chunk, str) else []


_BARE_DELTA = 'data: {"delta": '
_TYPED_DELTA = 'data: {"type": "delta", "delta": '


def tag_delta(chunk: Any) -> Any:
    """Tag bare ``{"delta"}`` event with ``"type": "delta"``; ``delta`` key stays."""
    if not isinstance(chunk, str) or '"delta"' not in chunk:
        return chunk
    if chunk.startswith(_BARE_DELTA) and chunk.count("\ndata: ") == 0:
        return _TYPED_DELTA + chunk[len(_BARE_DELTA):]
    lines = chunk.split("\n")
    changed = False
    for i, line in enumerate(lines):
        if not line.startswith("data: {") or '"delta"' not in line:
            continue
        try:
            data = json.loads(line[6:])
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and "delta" in data and "type" not in data:
            lines[i] = "data: " + json.dumps({"type": DELTA_TYPE, **data})
            changed = True
    return "\n".join(lines) if changed else chunk


def observe(chunk: Any) -> None:
    """Note unregistered type (logged once)."""
    if not isinstance(chunk, str) or chunk.startswith((_BARE_DELTA, _TYPED_DELTA)):
        return
    for payload in _data_payloads(chunk):
        name = event_type(payload)
        if name and name not in EVENTS and name not in UNREGISTERED:
            UNREGISTERED.add(name)
            logger.warning("[stream-events] unregistered SSE event type %r (add it to src/agent/stream_events.py)", name)


def prepare(chunk: Any) -> Any:
    """Chat stream choke point: tag deltas, note unknown types."""
    chunk = tag_delta(chunk)
    try:
        observe(chunk)
    except Exception:
        logger.debug("[stream-events] observe failed", exc_info=True)
    return chunk


def with_id(seq: int, chunk: str) -> str:
    """Buffered SSE chunk with run seq number as ``id:`` line."""
    return f"id: {int(seq)}\n{chunk}"
