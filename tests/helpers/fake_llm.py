"""Scripted model for agent-loop / chat-route tests.

``Script`` replaces ``stream_llm_with_fallback`` (and ``stream_llm``) with a
fake that answers each model call from a list of steps, records every call and
encodes its output through one ``sse()`` function, in the same frames the real
provider layer yields:

    script = Script().tool("read_file", {"path": "a.txt"}).text("Done.")
    patch_agent_stream(monkeypatch, script)
    ...run the loop...
    assert script.calls[1].tool_results    # second round saw the tool result

Steps are used in order, one per model call; when they run out, ``default``
answers (``text("Done.")`` unless given). ``when(...)`` rules answer matching
calls before the queue (every time unless ``once=True``):

    script.when(system=REVIEW_SYSTEM_PROMPT[:40]).text('<result>{...}</result>')
    script.when(tool_offered="change_task").tool("change_task", {...})

Limits: the fake is the provider layer only. It does not emulate HTTP, route
fallback between candidates or provider error mapping (use FakeLLMServer from
``tests.helpers.fake_llm_server`` for that); a step that must see request state
(say, the messages of round 2) can be a ``fn(call)`` step; ``call.index`` is its position in
``script.calls``. An ``async def`` fn is awaited, so a step can act (run a review, stop the turn)
before it answers. ``pause(event, before=..., then=...)`` yields ``before`` frames, waits for
``event`` (``asyncio.Event`` or ``threading.Event``) and then answers ``then``: a stream that
stops mid-answer until the test lets it go. Awaiting steps work in-process only (``Script.stream``);
FakeLLMServer answers whole calls.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

DONE = "[DONE]"


# ── frames ────────────────────────────────────────────────────────────────

def sse(payload: Any = None, *, event: str | None = None, done: bool = False) -> str:
    """One SSE frame: ``data: <json>`` (``event:`` line first when given); ``done`` = ``[DONE]``."""
    if done:
        return f"data: {DONE}\n\n"
    data = payload if isinstance(payload, str) else json.dumps(payload)
    return (f"event: {event}\n" if event else "") + f"data: {data}\n\n"


def delta(text: str, *, thinking: bool = False) -> str:
    """Content delta frame; ``thinking`` marks reasoning text."""
    return sse({"delta": text, "thinking": True} if thinking else {"delta": text})


def tool_call(name: str, args: Any = None, *, id: str | None = None, index: int = 0) -> dict:
    """One ``tool_calls`` entry; ``args`` dict is JSON-encoded, a string passes as-is."""
    arguments = args if isinstance(args, str) else json.dumps(args or {})
    return {"id": id or f"call_{index}_{name}", "name": name, "arguments": arguments}


def tool_calls(calls: Iterable[Any]) -> str:
    """``{"type": "tool_calls"}`` frame; each call a ``tool_call()`` dict or ``(name, args)``."""
    out = []
    for i, call in enumerate(calls):
        if isinstance(call, dict):
            out.append(call)
        else:
            name, *rest = call
            out.append(tool_call(name, rest[0] if rest else None, index=i))
    return sse({"type": "tool_calls", "calls": out})


def error_frame(message: str = "model error", status: int = 500, **extra) -> str:
    """Provider error frame (``event: error``), as llm_core yields it."""
    return sse({"error": message, "status": status, **extra}, event="error")


def usage(prompt_tokens: int = 10, completion_tokens: int = 5, **extra) -> str:
    return sse({"type": "usage", "data": {"prompt_tokens": prompt_tokens,
                                          "completion_tokens": completion_tokens,
                                          "total_tokens": prompt_tokens + completion_tokens, **extra}})


def parse_frames(chunks: Iterable[str]) -> list[dict]:
    """JSON payloads of ``data:`` frames (``[DONE]`` and non-JSON dropped)."""
    out = []
    for chunk in chunks:
        for line in str(chunk).splitlines():
            if not line.startswith("data: ") or line[6:].strip() in (DONE, ""):
                continue
            try:
                out.append(json.loads(line[6:]))
            except ValueError:
                pass
    return out


# ── calls ─────────────────────────────────────────────────────────────────

def _text(content: Any) -> str:
    if isinstance(content, list):
        return "\n".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
    return str(content or "")


def _tool_name(schema: Any) -> str:
    if isinstance(schema, dict):
        return str((schema.get("function") or {}).get("name") or schema.get("name") or "")
    return str(schema or "")


@dataclass
class Call:
    """One model call the fake answered."""

    messages: list
    kwargs: dict
    candidates: list = field(default_factory=list)
    url: str = ""
    model: str = ""
    index: int = -1

    @property
    def system(self) -> str:
        return "\n".join(_text(m.get("content")) for m in self.messages if m.get("role") == "system")

    @property
    def user(self) -> str:
        """Last user message text."""
        for m in reversed(self.messages):
            if m.get("role") == "user":
                return _text(m.get("content"))
        return ""

    @property
    def tools(self) -> list[str]:
        """Names of the native tool schemas offered (text-tool models get none)."""
        return [n for n in (_tool_name(s) for s in (self.kwargs.get("tools") or [])) if n]

    @property
    def tool_results(self) -> list[dict]:
        return [m for m in self.messages if m.get("role") == "tool"]


def _copied(messages) -> list:
    """Messages as sent (the loop edits its dicts later)."""
    return [dict(m) if isinstance(m, dict) else m for m in (messages or [])]


# ── steps ─────────────────────────────────────────────────────────────────

class Step:
    """Frames for one model call."""

    def frames(self, call: Call) -> list[str]:  # pragma: no cover
        raise NotImplementedError

    async def aframes(self, call: Call):
        for frame in self.frames(call):
            yield frame


class Text(Step):
    def __init__(self, content: str, *, reasoning: str | None = None, chunks: int = 1,
                 usage_tokens: tuple | None = None):
        self.content, self.reasoning, self.chunks, self.usage_tokens = content, reasoning, max(1, chunks), usage_tokens

    def frames(self, call):
        out = [delta(self.reasoning, thinking=True)] if self.reasoning else []
        size = -(-len(self.content) // self.chunks) or 1
        out += [delta(self.content[i:i + size]) for i in range(0, len(self.content), size)]
        if self.usage_tokens:
            out.append(usage(*self.usage_tokens))
        return out + [sse(done=True)]


class Tools(Step):
    def __init__(self, calls, *, text: str = ""):
        self.calls, self.text = list(calls), text

    def frames(self, call):
        return ([delta(self.text)] if self.text else []) + [tool_calls(self.calls), sse(done=True)]


class Error(Step):
    def __init__(self, message="model error", status=500, **extra):
        self.message, self.status, self.extra = message, status, extra

    def frames(self, call):
        return [error_frame(self.message, self.status, **self.extra)]


class Raw(Step):
    """Frames as given; an exception item raises at its place (stream failing part-way,
    in-process only)."""

    def __init__(self, *frames: Any):
        self.raw = list(frames)

    def frames(self, call):
        for item in self.raw:
            if isinstance(item, BaseException):
                raise item
        return list(self.raw)

    async def aframes(self, call):
        for item in self.raw:
            if isinstance(item, BaseException):
                raise item
            yield item


class Fn(Step):
    """``fn(call)`` returns a Step, a frame list, or a str (text answer)."""

    def __init__(self, fn: Callable[[Call], Any]):
        self.fn = fn

    def frames(self, call):
        value = self.fn(call)
        if inspect.isawaitable(value):
            close = getattr(value, "close", None)
            if close:
                close()
            raise TypeError("async fn step needs the in-process fake (Script.stream)")
        return as_step(value).frames(call)

    async def aframes(self, call):
        value = self.fn(call)
        if inspect.isawaitable(value):
            value = await value
        async for frame in as_step(value).aframes(call):
            yield frame


class Pause(Step):
    """``before`` frames, wait for ``event``, then ``then``'s frames."""

    def __init__(self, event, *, before: Any = (), then: Any = None, timeout: float = 30.0):
        self.event, self.timeout = event, timeout
        self.before = [delta(before)] if isinstance(before, str) else list(before)
        self.then = as_step(then) if then is not None else Raw(sse(done=True))

    def frames(self, call):
        if isinstance(self.event, asyncio.Event):
            raise TypeError("asyncio.Event pause needs the in-process fake (Script.stream)")
        if not self.event.wait(self.timeout):
            raise TimeoutError("pause step was never released")
        return self.before + self.then.frames(call)

    async def aframes(self, call):
        for frame in self.before:
            yield frame
        if isinstance(self.event, asyncio.Event):
            await asyncio.wait_for(self.event.wait(), self.timeout)
        elif not await asyncio.to_thread(self.event.wait, self.timeout):
            raise TimeoutError("pause step was never released")
        async for frame in self.then.aframes(call):
            yield frame


class Raise(Step):
    """The fake raises ``exc`` instead of yielding (transport failure)."""

    def __init__(self, exc: BaseException):
        self.exc = exc

    def frames(self, call):
        raise self.exc


def events(items: Iterable[Any], *, done: bool = True) -> Raw:
    """Step from payload dicts (each one ``sse()`` frame) and ready frames (str), then DONE."""
    frames = [i if isinstance(i, (str, BaseException)) else sse(i) for i in items]
    return Raw(*frames, *([sse(done=True)] if done else []))


def as_step(value: Any) -> Step:
    if isinstance(value, Step):
        return value
    if isinstance(value, str):
        return Text(value)
    if isinstance(value, (list, tuple)):
        return Raw(*value)
    if callable(value):
        return Fn(value)
    raise TypeError(f"not a step: {value!r}")


# ── matchers ──────────────────────────────────────────────────────────────

def _matches(pattern: Any, text: str) -> bool:
    if pattern is None:
        return True
    if callable(pattern):
        return bool(pattern(text))
    if isinstance(pattern, re.Pattern):
        return bool(pattern.search(text))
    return str(pattern) in text


class _Steps:
    """Shared builder methods: each appends a step and returns the Script."""

    def _add(self, step: Step):  # pragma: no cover
        raise NotImplementedError

    def text(self, content: str, **kw):
        return self._add(Text(content, **kw))

    def tool(self, name: str, args: Any = None, *, id: str | None = None, text: str = ""):
        return self._add(Tools([tool_call(name, args, id=id)], text=text))

    def tools(self, *calls, text: str = ""):
        return self._add(Tools(calls, text=text))

    def error(self, message: str = "model error", status: int = 500, **extra):
        return self._add(Error(message, status, **extra))

    def raw(self, *frames: str):
        return self._add(Raw(*frames))

    def events(self, items: Iterable[Any], *, done: bool = True):
        """Payload dicts / frames, then DONE (``done=False`` to leave it out)."""
        return self._add(events(items, done=done))

    def fn(self, fn: Callable[[Call], Any]):
        return self._add(Fn(fn))

    def raises(self, exc: BaseException):
        return self._add(Raise(exc))

    def pause(self, event, *, before: Any = (), then: Any = None, timeout: float = 30.0):
        """Yield ``before`` (text or frames), wait for ``event``, answer ``then`` (default: just DONE)."""
        return self._add(Pause(event, before=before, then=then, timeout=timeout))


@dataclass
class _Rule(_Steps):
    script: "Script"
    system: Any = None
    user: Any = None
    tool_offered: str | None = None
    once: bool = False
    step: Step | None = None
    used: int = 0

    def _add(self, step):
        self.step = step
        return self.script

    def matches(self, call: Call) -> bool:
        if self.step is None or (self.once and self.used):
            return False
        return (_matches(self.system, call.system) and _matches(self.user, call.user)
                and (self.tool_offered is None or self.tool_offered in call.tools))


class Script(_Steps):
    """Ordered steps + ``when`` rules; records ``calls``."""

    def __init__(self, *steps: Any, default: Any = "Done.", resolve_request: bool = True):
        self.queue: list[Step] = [as_step(s) for s in steps]
        self.rules: list[_Rule] = []
        self.calls: list[Call] = []
        self.default = as_step(default)
        self.resolve_request = resolve_request
        self._lock = threading.Lock()

    def _add(self, step):
        self.queue.append(step)
        return self

    @classmethod
    def rounds(cls, rounds, **kw) -> "Script":
        """One step per round, the last repeating. A round is a step value or a zero-argument
        callable returning frames (a generator function or ``lambda: gen(...)``)."""
        steps = [Fn(lambda call, r=r: list(r())) if callable(r) and not isinstance(r, Step) else as_step(r)
                 for r in rounds]
        return cls(*steps, default=steps[-1], **kw)

    def when(self, *, system: Any = None, user: Any = None, tool_offered: str | None = None,
             once: bool = False) -> _Rule:
        """Rule for matching calls; finish with a step method (``.text(...)`` etc.)."""
        rule = _Rule(self, system=system, user=user, tool_offered=tool_offered, once=once)
        self.rules.append(rule)
        return rule

    @property
    def remaining(self) -> int:
        return len(self.queue)

    def record(self, fn: Callable[[Call], Any]) -> "Recorded":
        """Live list of ``fn(call)`` per answered call (``sent = script.record(lambda c: c.kwargs["tools"])``)."""
        return Recorded(self, fn)

    def next_step(self, call: Call) -> Step:
        for rule in self.rules:
            if rule.matches(call):
                rule.used += 1
                return rule.step
        return self.queue.pop(0) if self.queue else self.default

    def take(self, call: Call) -> Step:
        """Record ``call`` and pick its step."""
        with self._lock:
            call.index = len(self.calls)
            self.calls.append(call)
            return self.next_step(call)

    def answer(self, call: Call) -> list[str]:
        return self.take(call).frames(call)

    async def _resolved(self, candidates, messages, kwargs):
        factory = kwargs.get("candidate_request_factory")
        cands = list(candidates or [])
        if not (self.resolve_request and factory and cands):
            return messages, kwargs
        request = factory(0, *cands[0])
        if inspect.isawaitable(request):
            request = await request
        request = request or {}
        return request.get("messages", messages), {**kwargs, **(request.get("kwargs") or {})}

    async def stream(self, candidates, messages, **kwargs):
        """Fake ``stream_llm_with_fallback(candidates, messages, **kwargs)``."""
        messages, kwargs = await self._resolved(candidates, messages, kwargs)
        first = list(candidates or [[None, None]])[0]
        call = Call(_copied(messages), dict(kwargs), list(candidates or []),
                    url=str(first[0] or ""), model=str(first[1] or "") if len(first) > 1 else "")
        async for frame in self.take(call).aframes(call):
            yield frame

    async def stream_llm(self, url, model, messages, **kwargs):
        """Fake ``stream_llm(url, model, messages, **kwargs)``."""
        call = Call(_copied(messages), dict(kwargs), [(url, model, None)], url=str(url or ""), model=str(model or ""))
        async for frame in self.take(call).aframes(call):
            yield frame


class Recorded:
    """Read-only list view over ``script.calls`` (len, index, iterate, compare with lists)."""

    def __init__(self, script: Script, fn: Callable[[Call], Any]):
        self.script, self.fn = script, fn

    def _items(self) -> list:
        return [self.fn(c) for c in self.script.calls]

    def __len__(self):
        return len(self.script.calls)

    def __getitem__(self, index):
        return self._items()[index]

    def __iter__(self):
        return iter(self._items())

    def __contains__(self, item):
        return item in self._items()

    def __eq__(self, other):
        return self._items() == list(other) if isinstance(other, (list, tuple, Recorded)) else NotImplemented

    def __bool__(self):
        return bool(self.script.calls)

    def __repr__(self):
        return repr(self._items())


LAYERS = {
    "loop": ("src.agent.loop",),
    "chat": ("src.chat.routes.chat",),
    "core": ("src.models.llm_core",),
}
LAYERS["all"] = LAYERS["loop"] + LAYERS["chat"] + LAYERS["core"]


def patch_agent_stream(monkeypatch, script: Script | None = None, layer: str = "loop",
                       *, stream_llm: bool = False) -> Script:
    """Point ``layer``'s ``stream_llm_with_fallback`` at ``script.stream``; returns the script.

    ``stream_llm=True`` also replaces the layer's direct ``stream_llm``.
    """
    import importlib

    script = script if script is not None else Script()
    for name in LAYERS[layer]:
        module = importlib.import_module(name)
        monkeypatch.setattr(module, "stream_llm_with_fallback", script.stream, raising=False)
        if stream_llm:
            monkeypatch.setattr(module, "stream_llm", script.stream_llm, raising=False)
    return script
