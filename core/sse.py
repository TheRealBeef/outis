"""One Server-Sent Events frame writer."""
from __future__ import annotations

import inspect
import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Callable, Dict, List, Optional

SSE_DONE = "data: [DONE]\n\n"
DELTA_TYPE = "delta"


def format_sse(data: Any, *, event: Optional[str] = None, event_id: Optional[int] = None,
               compact: bool = False, ensure_ascii: bool = True,
               default: Optional[Callable[[Any], Any]] = None) -> str:
    """``[id: n\\n][event: name\\n]data: <json>\\n\\n``. Defaults match plain ``json.dumps``."""
    head = f"id: {int(event_id)}\n" if event_id is not None else ""
    if event:
        head += f"event: {event}\n"
    body = json.dumps(data, ensure_ascii=ensure_ascii, separators=(",", ":") if compact else None,
                      default=default)
    return f"{head}data: {body}\n\n"


@dataclass
class Event:
    """One ``data:`` line of an SSE chunk. ``name``: the frame's ``event:`` (default "message");
    ``data``: decoded JSON, or the raw text when it is not JSON."""
    name: str
    data: Any
    id: Optional[str] = None

    @property
    def payload(self) -> Optional[Dict[str, Any]]:
        """``data`` when a JSON object, else None."""
        return self.data if isinstance(self.data, dict) else None

    @property
    def is_error(self) -> bool:
        return self.name == "error"

    @property
    def error_text(self) -> str:
        """Readable text of an ``event: error`` frame ("" for other events)."""
        if not self.is_error:
            return ""
        d = self.data
        if isinstance(d, dict):
            for key in ("user_reason", "error", "text", "message"):
                v = d.get(key)
                if isinstance(v, str) and v.strip():
                    return v.strip()
            return json.dumps(d)[:300]
        return str(d or "").strip() or "stream error"


def iter_events(chunk: Any) -> List[Event]:
    """Events of one SSE chunk: several frames or ``data:`` lines per chunk, ``id:`` / ``event:``
    lines, ``[DONE]`` dropped, non-JSON data kept as text. Non-str chunk -> []."""
    if isinstance(chunk, (bytes, bytearray)):
        chunk = chunk.decode("utf-8", "replace")
    if not isinstance(chunk, str):
        return []
    out: List[Event] = []
    name, eid = "message", None
    for line in chunk.splitlines():
        if not line:
            name, eid = "message", None
            continue
        if line.startswith("event:"):
            name = line[6:].strip() or "message"
        elif line.startswith("id:"):
            eid = line[3:].strip()
        elif line.startswith("data:"):
            body = line[5:]
            body = body[1:] if body.startswith(" ") else body
            if body.strip() == "[DONE]":
                continue
            try:
                data = json.loads(body)
            except (TypeError, ValueError):
                data = body
            out.append(Event(name, data, eid))
    return out


@dataclass
class Answer:
    """Answer text of an agent stream: non-thinking deltas; a ``final_response`` replaces them
    (the completion gate's version), and a later delta starts a new answer."""
    parts: List[str] = field(default_factory=list)
    thinking: List[str] = field(default_factory=list)
    replaced: bool = False
    failed: bool = False
    cut_off: bool = False

    def feed(self, data: Any) -> bool:
        """Take a delta / final_response payload; False for other events."""
        if not isinstance(data, dict):
            return False
        if data.get("type") == "final_response":
            self.parts = [str(data.get("content") or "")]
            self.replaced = True
            self.failed = data.get("failed") is True
            self.cut_off = data.get("cut_off") is True
            return True
        if "delta" not in data or data.get("type") not in (None, DELTA_TYPE):
            return False
        delta = data.get("delta")
        if not isinstance(delta, str):
            return True
        if data.get("thinking"):
            self.thinking.append(delta)
            return True
        if self.replaced:
            self.parts, self.replaced, self.failed, self.cut_off = [], False, False, False
        self.parts.append(delta)
        return True

    @property
    def text(self) -> str:
        return "".join(self.parts)


@dataclass
class StreamResult:
    text: str
    thinking: str
    error: str
    failed: bool
    cut_off: bool
    events: List[Dict[str, Any]]


async def drain(stream: AsyncIterator[Any], *, on_event: Optional[Callable[[Event], Any]] = None,
                keep_events: bool = False) -> StreamResult:
    """Consume an SSE stream: answer text, thinking, first ``event: error`` text.

    on_event(ev) runs for every event (may be async); returning True stops the drain.
    keep_events: also return the decoded object payloads.
    """
    answer = Answer()
    error = ""
    events: List[Dict[str, Any]] = []
    async for chunk in stream:
        for ev in iter_events(chunk):
            if ev.is_error:
                error = error or ev.error_text
            else:
                answer.feed(ev.data)
                if keep_events and ev.payload is not None:
                    events.append(ev.payload)
            if on_event is not None:
                stop = on_event(ev)
                if inspect.isawaitable(stop):
                    stop = await stop
                if stop is True:
                    return StreamResult(answer.text, "".join(answer.thinking), error,
                                        answer.failed, answer.cut_off, events)
    return StreamResult(answer.text, "".join(answer.thinking), error, answer.failed, answer.cut_off, events)
