"""What user Stop keeps of a turn, plus finished-turn trails."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from src.constants import LENGTH_CONTINUE_STAGE
from src.models.ninfer_wire import WIRE_ACTIVE
from core.tool_outcome import succeeded

_OUTPUT_KEYS = (
    "output", "exit_code", "describe", "diff", "ask_user", "plan_card", "doc_id",
    "blocked", "image_url", "image_prompt", "image_model", "image_size", "image_quality",
    "events", "draft",
    "not_run", "armed", "own_data", "unrunnable",
    "firsthand",  # first-hand untrusted read
    "desc", "held_after", "card_turn_end",
)
_START_KEYS = ("tool", "command", "desc", "call_id")
_UNSETTLED = {"attempted", "interrupted", "cancelled", "running"}


def _round_of(event: Dict[str, Any], default: int) -> int:
    try:
        value = int(event.get("round") or default)
    except (TypeError, ValueError):
        return default
    return value if value >= 0 else default


class PartialTurn:
    """What turn streamed so far, rebuilt from SSE events."""

    def __init__(self) -> None:
        self.round = 1
        self.cut_rounds: Dict[int, int] = {}
        self.round_texts: Dict[int, str] = {}
        self.tool_events: List[Dict[str, Any]] = []
        self.journal = None
        self.executed_spans: Dict[int, List[str]] = {}

    def consume(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        try:
            from src.tools.runtime.journal import current_journal
            self.journal = current_journal() or self.journal
        except Exception:
            pass
        kind = data.get("type")
        if kind == "agent_step":
            before, self.round = self.round, max(self.round, _round_of(data, self.round))
            if data.get("stage") == LENGTH_CONTINUE_STAGE and self.round > before:
                self.cut_rounds[self.round] = self.cut_rounds.get(before, before)
        elif kind == "final_response":
            content = str(data.get("content") or data.get("delta") or "")
            self.round_texts = {self.round: content}
        elif "delta" in data and not data.get("thinking"):
            key = _round_of(data, self.round)
            key = self.cut_rounds.get(key, key)
            self.round_texts[key] = self.round_texts.get(key, "") + str(data.get("delta") or "")
        elif kind == "tool_text_spans":
            spans = [str(x) for x in (data.get("spans") or []) if isinstance(x, str) and x]
            if spans:
                self.executed_spans.setdefault(_round_of(data, self.round), []).extend(spans)
        elif kind == "retract_round_text":
            self.round_texts.pop(_round_of(data, self.round), None)
        elif kind == "tool_pending" and not data.get("context_only"):
            event = {k: data[k] for k in _START_KEYS if data.get(k) not in (None, "")}
            event["tool"] = str(data.get("tool") or "tool")
            event["round"] = _round_of(data, self.round)
            event["output"] = ""
            event["stopped"] = True
            event["not_run"] = True
            if data.get("review_state"):
                event["review_state"] = data["review_state"]
            self.tool_events.append(event)
        elif kind == "tool_review" and not data.get("context_only"):
            target = self._pending_event(data)
            if target is not None and isinstance(data.get("review"), dict):
                target["review"] = data["review"]
        elif kind == "tool_start" and not data.get("context_only"):
            pending = self._pending_event(data)
            if pending is not None:
                pending.pop("not_run", None)
                pending.pop("review_state", None)
                for key in _START_KEYS:
                    if data.get(key) not in (None, ""):
                        pending[key] = data[key]
                pending["round"] = _round_of(data, pending.get("round", self.round))
                return
            event = {k: data[k] for k in _START_KEYS if data.get(k) not in (None, "")}
            event["tool"] = str(data.get("tool") or "tool")
            event["round"] = _round_of(data, self.round)
            event["output"] = ""
            event["stopped"] = True
            self.tool_events.append(event)
        elif kind == "tool_output" and not data.get("context_only"):
            target = self._open_event(data)
            if target is None:
                target = {"tool": str(data.get("tool") or "tool"), "round": _round_of(data, self.round)}
                if data.get("command"):
                    target["command"] = data["command"]
                self.tool_events.append(target)
            target.pop("stopped", None)
            target.pop("not_run", None)
            target.pop("review_state", None)
            for key in _OUTPUT_KEYS:
                if key in data and data[key] is not None:
                    target[key] = data[key]
            if data.get("call_id") and not target.get("call_id"):
                target["call_id"] = data["call_id"]
            target.setdefault("output", "")

    def _pending_event(self, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Entry tool_pending opened for this call (call id, else tool), or None."""
        pending = [e for e in self.tool_events if e.get("not_run") and e.get("stopped")]
        call_id = data.get("call_id")
        if call_id:
            return next((e for e in pending if e.get("call_id") == call_id), None)
        tool = data.get("tool")
        return next((e for e in pending if e.get("tool") == tool and not e.get("call_id")), None)

    def _open_event(self, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        call_id = data.get("call_id")
        open_events = [e for e in self.tool_events if e.get("stopped")]
        if call_id:
            for event in open_events:
                if event.get("call_id") == call_id:
                    return event
        tool = data.get("tool")
        for event in open_events:
            if event.get("tool") == tool:
                return event
        running = [e for e in open_events if not e.get("not_run")]
        return running[0] if running else None

    def spans_for(self, text: Any) -> List[str]:
        """Executed call spans to strip from ``text`` (one round's, else all)."""
        target = str(text or "").strip()
        if target:
            for key, raw in self.round_texts.items():
                if str(raw or "").strip() == target:
                    return list(self.executed_spans.get(key, []))
        return [span for key in sorted(self.executed_spans) for span in self.executed_spans[key]]

    def ordered_round_texts(self) -> List[str]:
        if not self.round_texts:
            return []
        last = max(max(self.round_texts), max((e.get("round", 1) for e in self.tool_events), default=1))
        return [self.round_texts.get(i, "") for i in range(1, last + 1)]

    def in_parts(self) -> bool:
        return sum(1 for text in self.round_texts.values() if str(text or "").strip()) > 1

    def unsettled_effects(self) -> List[Dict[str, str]]:
        """Run's effect-journal claims without settled result (INTERRUPTED / POSSIBLE)."""
        log = getattr(self.journal, "effects", None)
        if log is None:
            return []
        try:
            history = log.history()
        except Exception:
            return []
        out: List[Dict[str, str]] = []
        for claim in sorted(history.claims, key=lambda c: c.sequence):
            outcome = history.latest_outcome(claim.effect_id)
            execution = "attempted" if outcome is None else str(getattr(outcome.execution, "value", outcome.execution))
            impact = "possible" if outcome is None else str(getattr(outcome.impact, "value", outcome.impact))
            if execution not in _UNSETTLED or impact == "none":
                continue
            out.append({
                "tool": claim.operation.tool,
                "action": claim.operation.action or "",
                "state": "running" if execution == "running" else "possible",
            })
        return out


def stopped_metadata(partial: PartialTurn, base: Dict[str, Any], *, thinking: str = "") -> Dict[str, Any]:
    """Saved metadata of stopped turn (``base`` = model/route ids)."""
    md = dict(base)
    md["stopped"] = True
    from src.agent import runs as agent_runs
    md["stopped_by"] = "restart" if agent_runs.going_down() else "user"
    if partial.tool_events or partial.in_parts():
        if partial.tool_events:
            md["tool_events"] = [dict(e) for e in partial.tool_events]
        texts = partial.ordered_round_texts()
        if texts:
            # Round text loses only its own calls (and markup).
            from src.tools.parsing import strip_tool_blocks
            md["round_texts"] = [
                strip_tool_blocks(text, executed_spans=partial.executed_spans.get(idx + 1, []))
                for idx, text in enumerate(texts)
            ]
    thinking = str(thinking or "").strip()
    if thinking and not md.get("thinking"):
        md["thinking"] = thinking
        md["thinking_interrupted"] = True
    effects = partial.unsettled_effects()
    if effects:
        md["interrupted_effects"] = effects
    return md


def stopped_content(partial: PartialTurn, full_response: str) -> str:
    """Row text: last part's prose for a turn in parts (earlier in ``round_texts``), else all."""
    if partial.tool_events or partial.in_parts():
        for text in reversed(partial.ordered_round_texts()):
            if str(text or "").strip():
                return str(text)
        return ""
    return str(full_response or "")


def mark_cancelled_if_empty(content: str, md: Dict[str, Any]) -> None:
    """Nothing arrived: "Cancelled by user" placeholder."""
    if md.get("stopped_by") != "restart" and not str(content or "").strip() and not md.get("tool_events") and not md.get("thinking"):
        md["cancelled"] = True


# ── model-facing context ──────────────────────────────────────────────────

TRAIL_MARK = "turn_trail"
TRAIL_ORIGINAL = "_trail_original"
TRAIL_SHORT = "trail_short"
TRAIL_HAS_RESULTS = "trail_results"
_TRAIL_LABEL = "earlier turn tool results"
_STOP_LABEL = "stopped turn tool results"
RESULT_BLOCK_PREFIX = "--- "
TRAIL_NOTE_HEAD = "[Outis note] Tool calls made before the next answer (already run; a record, not reply text):"
LEGACY_TRAIL_HEAD = "[Work before this answer:"
STOP_LINE_HEAD = "[Stopped by user mid-turn."
CUT_LINE_HEAD = "[Outis restarted; this answer was cut."
TRAIL_RECORD = "_trail_record"
TRAIL_RECORD_SHORT = "_trail_record_short"
_FILE_WRITE_TOOLS = frozenset({"write_file", "edit_file", "apply_patch"})
_TRIVIAL_RESULTS = frozenset({"ok", "okay", "done", "success", "succeeded"})
_LITERAL_RESULTS = {"true": "true", "false": "false", "null": "null", "none": "none",
                    "[]": "[]", "{}": "{}", '""': '""'}
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
_PROGRESS = re.compile(r"\d{1,3}(?:\.\d+)?\s?%|[#=█▓▒░■]{4,}|[⠁-⣿]")
_PATCH_FILE = re.compile(r"^\*\*\* (Add|Update|Delete) File: (.+)$", re.MULTILINE)


_APPROVAL_PLACEHOLDER = "Waiting for an exact user approval."
_HELD_BACK_NOTE = "batch stopped at the approval call; call it again after the user answers if still needed"


def _held_for_approval(event: Dict[str, Any]) -> bool:
    """Call waited on approval card this turn (didn't run)."""
    if event.get("approved") or event.get("not_run"):
        return False
    return (str(event.get("desc") or "").endswith("APPROVAL REQUIRED")
            or (event.get("exit_code") is None
                and clean_output(event.get("output")) == _APPROVAL_PLACEHOLDER))


def _held_back(event: Dict[str, Any]) -> bool:
    """Later batch call stopped by approval card (fixed result)."""
    if not event.get("not_run") or event.get("stopped"):
        return False
    from src.tools.approvals import HELD_BEHIND_APPROVAL
    return clean_output(event.get("output")) == HELD_BEHIND_APPROVAL


def _ran_ok(event: Dict[str, Any]) -> bool:
    """Call ran and succeeded (one rule: ``src.tools.outcome.succeeded``)."""
    if event.get("not_run") or event.get("stopped") or _held_for_approval(event):
        return False
    return succeeded(event)


def _status(event: Dict[str, Any]) -> str:
    if event.get("stopped"):
        return "cut off"
    if event.get("not_run"):
        return "not run"
    if _held_for_approval(event):
        return "held for approval"
    if event.get("blocked"):
        return "blocked"
    code = event.get("exit_code")
    if code in (None, 0) and not succeeded(event):
        return "failed"
    return "ok" if code is None else f"exit {code}"


def _armed_sources(events: List[Dict[str, Any]]) -> List[str]:
    """Origin labels of arming results; [] when any lacks one (wrapper label stays)."""
    out: List[str] = []
    for event in events:
        label = str(event.get("armed_source") or "").strip()
        if not label:
            return []
        if label not in out:
            out.append(label)
    return out


def _arms_gate(event: Dict[str, Any]) -> bool:
    # Live run's saved decision wins.
    if isinstance(event.get("armed"), bool):
        return event["armed"]
    try:
        from src.trust.capabilities import tool_result_should_arm_gate
        return bool(tool_result_should_arm_gate(
            event.get("tool"),
            {"output": event.get("output") or "", "exit_code": event.get("exit_code"),
             "blocked": bool(event.get("blocked")),
             "own_data_result": event.get("own_data") is True},
            event.get("command") or "",
        ))
    except Exception:
        return True


def _trail_events(md: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [e for e in (md.get("tool_events") or [])
            if isinstance(e, dict) and e.get("tool") != "request_tools"]


def _round_no(event: Dict[str, Any]) -> int:
    try:
        return max(1, int(event.get("round") or 1))
    except (TypeError, ValueError):
        return 1


def _labels(events: List[Dict[str, Any]]) -> Dict[int, str]:
    """``id(event)`` -> "R3" (round's only call) or "R3.2"."""
    per_round: Dict[int, List[Dict[str, Any]]] = {}
    for event in events:
        per_round.setdefault(_round_no(event), []).append(event)
    out: Dict[int, str] = {}
    for r, group in per_round.items():
        for k, event in enumerate(group, 1):
            out[id(event)] = f"R{r}" if len(group) == 1 else f"R{r}.{k}"
    return out


def _args(event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    command = event.get("command")
    if isinstance(command, dict):
        return command
    text = str(command or "")
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        parsed = None
    if isinstance(parsed, dict):
        return parsed
    tool = event.get("tool")
    if not text.strip() or text.lstrip().startswith("{"):
        return None
    if tool == "read_file":
        return {"path": text.split("\n", 1)[0].strip()}
    if tool == "write_file":
        path, _sep, body = text.partition("\n")
        return {"path": path.strip(), "content": body}
    if tool == "apply_patch":
        return {"patch_text": text}
    return None


def _file_change(event: Dict[str, Any]) -> str:
    """File-writing call's change (path + size), not content; "" when args unreadable."""
    args = _args(event)
    if args is None:
        return ""
    done = _ran_ok(event)
    unwritten = "" if done or event.get("stopped") else " (not written)"
    tool = event.get("tool")
    if tool == "apply_patch":
        found = _PATCH_FILE.findall(str(args.get("patch_text") or ""))
        change = ", ".join(f"{kind.lower()} {path.strip()}" for kind, path in found)
        return change + unwritten if change else ""
    path = str(args.get("path") or "").strip()
    if not path:
        return ""
    if tool == "write_file":
        lines = str(args.get("content") or "").count("\n") + 1 if args.get("content") else 0
        return f"{path}: {'wrote' if done else 'write'} {lines} lines{unwritten}"
    old = str(args.get("old_string") or "")
    new = str(args.get("new_string") or "")
    every = " (every occurrence)" if args.get("replace_all") else ""
    return (f"{path}: {'replaced' if done else 'replace'} {old.count(chr(10)) + 1 if old else 0} lines with "
            f"{new.count(chr(10)) + 1 if new else 0}{every}{unwritten}")


def _call(event: Dict[str, Any], label: str, *, args: bool = True) -> str:
    tool = str(event.get("tool") or "tool")
    head = f"{label} {tool}"
    if tool in _FILE_WRITE_TOOLS:
        change = _file_change(event)
        if change:
            return f"{head} {_escape(change)}"
    if not args:
        return head
    command = event.get("command")
    if isinstance(command, (dict, list)):
        command = json.dumps(command, ensure_ascii=False)
    command = str(command or "").strip()
    return f'{head} "{_escape(command)}"' if command else head


def _escape(text: str) -> str:
    from src.trust.prompt_security import _escape_guard_markers
    return _escape_guard_markers(text)


def clean_output(text: Any) -> str:
    """Tool result minus noise (escapes, progress redraws, blank runs), never facts."""
    from src.trust.prompt_security import GUARD_CLOSE, GUARD_OPEN, HEADERS
    value = _ANSI.sub("", str(text or ""))
    for header in HEADERS:
        value = value.replace(header + "\n", "").replace(header, "")
    lines: List[str] = []
    for raw in value.replace("\r\n", "\n").split("\n"):
        if "\r" in raw:
            raw = next((seg for seg in reversed(raw.split("\r")) if seg.strip()), "")
        line = raw.rstrip()
        if line.strip() in (GUARD_OPEN, GUARD_CLOSE):
            continue
        if not line and lines and not lines[-1]:
            continue
        if (lines and _PROGRESS.search(line) and _PROGRESS.search(lines[-1])
                and re.sub(r"[\d.]+", "", line) == re.sub(r"[\d.]+", "", lines[-1])):
            lines[-1] = line
            continue
        lines.append(line)
    return "\n".join(lines).strip("\n")


def _trivial(text: str) -> bool:
    """Result only saying "it worked"."""
    value = text.strip().strip(".!").casefold()
    if value in _TRIVIAL_RESULTS:
        return True
    if value.startswith("{") and len(value) <= 80:
        try:
            parsed = json.loads(text)
        except ValueError:
            return False
        return isinstance(parsed, dict) and bool(parsed) and all(
            k in ("ok", "success", "status") and v in (True, "ok", "success", "done")
            for k, v in parsed.items())
    return False


def _turn_parts(events: List[Dict[str, Any]], *, args: bool = True, labels: Optional[Dict[int, str]] = None,
                ) -> Tuple[List[str], List[str], List[Dict[str, Any]]]:
    """(call lines, result blocks, events behind blocks) of turn ``events``."""
    labels = labels or _labels(events)
    seen: Dict[Tuple[str, str, str], str] = {}
    calls: List[str] = []
    blocks: List[str] = []
    shown: List[Dict[str, Any]] = []
    for event in events:
        label = labels[id(event)]
        note = ""
        output = clean_output(event.get("output"))
        key = (str(event.get("tool") or ""), str(event.get("command") or ""), output)
        if _held_back(event):
            note = _HELD_BACK_NOTE
        elif _held_for_approval(event):
            pass
        elif output.strip().casefold() in _LITERAL_RESULTS:
            note = f"result {_LITERAL_RESULTS[output.strip().casefold()]}"
        elif output.strip() and not _trivial(output):
            if key in seen:
                note = f"result same as {seen[key]}"
            else:
                seen[key] = label
                blocks.append(f"{RESULT_BLOCK_PREFIX}{label} {event.get('tool') or 'tool'} ({_status(event)})\n{output}")
                shown.append(event)
        calls.append(f"{_call(event, label, args=args)} -> {_status(event)}" + (f", {note}" if note else ""))
    return calls, blocks, shown


def _data_message(label: str, blocks: List[str], gate_events: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Untrusted data part of turn (None if empty); arms gate when result outside."""
    if not blocks:
        return None
    from src.trust.prompt_security import HEADER_TRAIL, untrusted_context_message
    body = "\n\n".join(blocks)
    armed = [e for e in gate_events if _arms_gate(e)]
    message = untrusted_context_message(label, body, header=HEADER_TRAIL, arm_tool_gate=bool(armed))
    origins = _armed_sources(armed)
    if origins:
        message["metadata"] = {**message["metadata"], "sources": origins}
    return message


def _earlier_prose(md: Dict[str, Any]) -> List[Tuple[int, str]]:
    """(round, text) of rounds before answer's (row content holds answer)."""
    texts = [str(t or "").strip() if isinstance(t, str) else "" for t in (md.get("round_texts") or [])]
    last = max((i for i, t in enumerate(texts) if t), default=-1)
    return [(i + 1, t) for i, t in enumerate(texts[:max(0, last)]) if t]


def _prose_line(r: int, text: str) -> str:
    return f'R{r} "{_escape(text)}"'


def stopped_context(metadata: Dict[str, Any], *, args: bool = True) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Stop line + untrusted results message; deterministic from saved metadata."""
    md = metadata or {}
    events = _trail_events(md)
    effects = [e for e in (md.get("interrupted_effects") or []) if isinstance(e, dict)]
    if md.get("cancelled") and not events and not effects:
        return "[Stopped by user before any output.]", None
    labels = _labels(events)
    parts = [_prose_line(r, t) for r, t in _earlier_prose(md)]
    done = [e for e in events if not e.get("stopped")]
    cut = [e for e in events if e.get("stopped") and not e.get("not_run")]
    not_run = [e for e in events if e.get("stopped") and e.get("not_run")]
    calls, blocks, shown = _turn_parts(done, args=args, labels=labels)
    if done:
        parts.append("Done before stop: " + "; ".join(calls))
    if cut:
        parts.append("Cut off while running (result unknown): " + "; ".join(
            _call(e, labels[id(e)], args=args) for e in cut))
    if not_run:
        parts.append("Stopped before it ran (not executed): " + "; ".join(
            _call(e, labels[id(e)], args=args) for e in not_run))
    if effects:
        parts.append("May have run, check before repeating: " + "; ".join(
            " ".join(x for x in (e.get("tool"), e.get("action")) if x)
            + (" (still running)" if e.get("state") == "running" else "") for e in effects))
    results = _data_message(_STOP_LABEL, blocks, shown)
    if results:
        parts.append("Results follow as data.")
    head = CUT_LINE_HEAD if md.get("stopped_by") == "restart" else STOP_LINE_HEAD
    line = head + "".join("\n" + p for p in parts) + "]"
    return line, results


def _join_line(content: Any, line: str) -> Any:
    if isinstance(content, list):
        return [*content, {"type": "text", "text": line}]
    text = str(content or "").rstrip()
    return f"{text}\n\n{line}" if text else line


def expand_stopped(message: Dict[str, Any]) -> List[Dict[str, Any]]:
    """``get_context_messages`` part: stopped row with stop line, then its results."""
    md = message.get("metadata") or {}
    if message.get("role") != "assistant" or not md.get("stopped"):
        return [message]
    line, results = stopped_context(md)
    short, _ = stopped_context(md, args=False)
    content = message.get("content")
    out_md = {**md, TRAIL_ORIGINAL: content}
    out = {**message, "metadata": out_md}
    if isinstance(content, (str, list)) or content is None:
        out["content"] = _join_line(content, line)
        if short != line:
            out_md[TRAIL_SHORT] = _join_line(content, short)
    if not results:
        return [out]
    results = dict(results)
    results["metadata"] = {**results["metadata"], TRAIL_MARK: "after"}
    return [out, results]


# ── earlier finished turns: trail of their work ───────────────────────────


def turn_trail(metadata: Dict[str, Any], *, args: bool = True) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Trail line + untrusted results; ("", None) without tools."""
    md = metadata or {}
    events = _trail_events(md)
    if not events:
        return "", None
    calls, blocks, shown = _turn_parts(events, args=args)
    by_round: Dict[int, List[str]] = {}
    for event, call in zip(events, calls):
        by_round.setdefault(_round_no(event), []).append(call)
    prose = dict(_earlier_prose(md))
    steps: List[str] = []
    for r in sorted(set(prose) | set(by_round)):
        if prose.get(r):
            steps.append(_prose_line(r, prose[r]))
        steps.extend(by_round.get(r, ()))
    results = _data_message(_TRAIL_LABEL, blocks, shown)
    follows = "Results follow as data." if results else ""
    line = TRAIL_NOTE_HEAD + "\n" + "\n".join(steps) + ("\n" + follows if follows else "")
    return line, results


def _trail_message(line: str, short: str, results: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Finished turn's trail as one user-side message before answer."""
    if results is not None:
        data = str(results.get("content") or "")
        md: Dict[str, Any] = dict(results.get("metadata") or {})
        content = f"{line}\n\n{data}"
        short_content = f"{short}\n\n{data}"
    else:
        md = {"trusted": False, "source": _TRAIL_LABEL, "tool_gate_untrusted": False}
        content, short_content = line, short
    md.setdefault(TRAIL_HAS_RESULTS, results is not None and line.endswith("Results follow as data."))
    md[TRAIL_MARK] = "before"
    md[TRAIL_RECORD] = line
    if short != line:
        md[TRAIL_RECORD_SHORT] = short
        md[TRAIL_SHORT] = short_content
    return {"role": "user", "content": content, "metadata": md}


def fold_trail_data(message: Dict[str, Any], digest: str) -> Dict[str, Any]:
    """Trail message with data block replaced by ``digest``; record lines stay."""
    md = dict(message.get("metadata") or {})
    record = md.get(TRAIL_RECORD)
    if not isinstance(record, str):
        return {**message, "content": digest, "metadata": md}
    md[TRAIL_HAS_RESULTS] = False
    short = md.get(TRAIL_RECORD_SHORT)
    if isinstance(short, str):
        md[TRAIL_SHORT] = f"{short}\n\n{digest}"
    return {**message, "content": f"{record}\n\n{digest}", "metadata": md}


def trail_data_text(message: Dict[str, Any]) -> str:
    """Data part of trail message text (no record lines)."""
    text = _text_of(message.get("content"))
    record = (message.get("metadata") or {}).get(TRAIL_RECORD)
    if isinstance(record, str) and text.startswith(record):
        return text[len(record):].lstrip("\n")
    return text


def expand_finished(message: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Finished row with trail: trail message, then saved answer."""
    md = message.get("metadata") or {}
    if message.get("role") != "assistant" or md.get("stopped"):
        return [message]
    line, results = turn_trail(md)
    if not line:
        return [message]
    short, _ = turn_trail(md, args=False)
    trail = _trail_message(line, short, results)
    if isinstance(md.get("persona"), dict):
        trail["metadata"]["persona"] = md["persona"]
    return [trail, message]


def card_round_trail(metadata: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Trail message of a card-ended turn's last round (NInfer card wire: the rounds before it replay exactly);
    None without tool events."""
    md = metadata or {}
    events = _trail_events(md)
    if not events:
        return None
    last = max(_round_no(e) for e in events)
    one = {**md, "tool_events": [e for e in events if _round_no(e) == last], "round_texts": []}
    line, results = turn_trail(one)
    if not line:
        return None
    short, _ = turn_trail(one, args=False)
    return _trail_message(line, short, results)


def _has_trail(message: Dict[str, Any]) -> bool:
    md = message.get("metadata") or {}
    return (message.get("role") == "assistant" and not md.get("stopped") and not md.get(WIRE_ACTIVE)
            and bool(_trail_events(md)))


def expand_trails(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """``get_context_messages`` part: earlier finished tool turns saved without a replayable wire (older or
    unsaveable turns) with their whole trail; deterministic from saved metadata, never thinking, so a turn's
    trail has the same bytes in every later request (append-only)."""
    if not messages:
        return messages
    expanded: Dict[int, List[Dict[str, Any]]] = {}
    from src.trust.source_trust import overrides_snapshot
    with overrides_snapshot():
        for index, message in enumerate(messages):
            if _has_trail(message):
                expanded[index] = expand_finished(message)
    if not expanded:
        return messages
    return [part for i, m in enumerate(messages) for part in expanded.get(i, [m])]


def trail_usage(messages: List[Dict[str, Any]]) -> Dict[str, int]:
    """Est. tokens of earlier-turn work + thinking share, for pill."""
    from src.models.context import estimate_text_tokens, estimate_tokens
    tokens = thinking = 0
    for message in messages or ():
        if not isinstance(message, dict):
            continue
        md = message.get("metadata") if isinstance(message.get("metadata"), dict) else {}
        if md.get(TRAIL_MARK):
            tokens += estimate_tokens([message])
            continue
        if TRAIL_ORIGINAL in md:
            tokens += max(0, estimate_text_tokens(_text_of(message.get("content")))
                          - estimate_text_tokens(_text_of(md[TRAIL_ORIGINAL])))
        replayed = message.get("reasoning_content")
        if replayed:
            n = estimate_text_tokens(replayed)
            tokens += n
            thinking += n
    return {"tokens": int(tokens), "thinking": int(thinking)}


def fit_trail_usage(usage: Dict[str, Any], chat_tokens: int) -> Dict[str, int]:
    """``trail_usage`` clamped to Chat row (``chat_tokens``), thinking to figure."""
    tokens = max(0, min(int((usage or {}).get("tokens") or 0), max(0, int(chat_tokens or 0))))
    return {"tokens": tokens, "thinking": max(0, min(int((usage or {}).get("thinking") or 0), tokens))}


def _text_of(content: Any) -> str:
    if isinstance(content, list):
        return "\n".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
    return str(content or "")


def original_content(message: Any) -> Any:
    """Saved content of context message that got trail line."""
    md = message.get("metadata") if isinstance(message, dict) else getattr(message, "metadata", None)
    if isinstance(md, dict) and TRAIL_ORIGINAL in md:
        return md[TRAIL_ORIGINAL]
    return message.get("content") if isinstance(message, dict) else getattr(message, "content", None)


def turn_part_kind(message: Any) -> str:
    """"before" / "after" for trail / stop derived message, else ""."""
    md = message.get("metadata") if isinstance(message, dict) else getattr(message, "metadata", None)
    return str((md or {}).get(TRAIL_MARK) or "") if isinstance(md, dict) else ""


def without_args(message: Dict[str, Any]) -> Dict[str, Any]:
    """Trail line / stopped answer without call args, or message itself."""
    md = message.get("metadata") if isinstance(message, dict) else None
    if not isinstance(md, dict) or TRAIL_SHORT not in md:
        return message
    return {**message, "content": md[TRAIL_SHORT],
            "metadata": {k: v for k, v in md.items() if k != TRAIL_SHORT}}


def strip_trails(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """``get_context_messages`` without finished trails, for readers."""
    out: List[Dict[str, Any]] = []
    for message in messages or []:
        if not isinstance(message, dict):
            out.append(message)
            continue
        if turn_part_kind(message) == "before":
            continue
        md = message.get("metadata") or {}
        if md.get("stopped"):
            out.append(message)
            continue
        if TRAIL_ORIGINAL in md or "reasoning_content" in message:
            message = {k: v for k, v in message.items() if k != "reasoning_content"}
            if TRAIL_ORIGINAL in md:
                message["content"] = md[TRAIL_ORIGINAL]
                message["metadata"] = {k: v for k, v in md.items() if k not in (TRAIL_ORIGINAL, TRAIL_SHORT)}
        out.append(message)
    return out


def extraction_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """``strip_trails`` for extraction; drops ``transcript_echo`` answers."""
    from src.agent.transcript_echo import ECHO_FLAG
    return [m for m in strip_trails(messages)
            if not (isinstance(m, dict) and m.get("role") == "assistant"
                    and ((m.get("metadata") or {}).get(ECHO_FLAG)))]
