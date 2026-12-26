"""``provider_stream``: fake ``httpx`` transport under ``src.models.llm_core`` (wire-level provider tests).

    client = provider_stream(monkeypatch, [openai_line({"content": "hi"}), "data: [DONE]"])
    ...drive llm_core.stream_llm(...)...
    assert client.requests[0]["json"]["model"] == "m"

Each response is a list of lines (status 200) or a ``FakeResponse``; requests
take them in order and the last one repeats. Host-health bookkeeping
(``_is_host_dead`` & co, model-activity notes) is stubbed so no state leaks
between tests. For HTTP-level behaviour (real sockets, flavour routes) use
``tests.helpers.fake_llm_server.FakeLLMServer``; for the agent loop use
``tests.helpers.fake_llm.Script``.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any


def openai_line(delta: dict | None = None, *, finish: str | None = None, usage: dict | None = None,
                **chunk) -> str:
    """One OpenAI stream line: ``data: {"choices": [{"delta": ..., "finish_reason": ...}]}``."""
    body: dict[str, Any] = {"choices": [{"index": 0, "delta": delta or {}, "finish_reason": finish}], **chunk}
    if usage is not None:
        body["usage"] = usage
    return "data: " + json.dumps(body)


DONE_LINE = "data: [DONE]"


class FakeResponse:
    """Streamed response: ``aiter_lines`` yields ``lines`` (``delay`` s first, ``stall`` s after)."""

    def __init__(self, lines=(), status_code: int = 200, body: bytes | str = b"", headers: dict | None = None,
                 delay: float = 0.0, stall: float = 0.0, raises: BaseException | None = None):
        self.lines, self.status_code = list(lines), status_code
        self.body = body.encode() if isinstance(body, str) else body
        self.headers = dict(headers or {})
        self.delay, self.stall, self.raises = delay, stall, raises

    async def aiter_lines(self):
        if self.delay:
            await asyncio.sleep(self.delay)
        for line in self.lines:
            yield line
        if self.raises is not None:
            raise self.raises
        if self.stall:
            await asyncio.sleep(self.stall)

    async def aiter_bytes(self):
        async for line in self.aiter_lines():
            yield (line + "\n").encode()

    async def aread(self):
        return self.body

    @property
    def text(self):
        return self.body.decode(errors="replace")

    def json(self):
        return json.loads(self.body or b"{}")


class _Ctx:
    def __init__(self, response):
        self.response = response

    async def __aenter__(self):
        return self.response

    async def __aexit__(self, *exc):
        return False


class FakeStreamClient:
    """``_get_http_client()`` stand-in: ``stream()`` / ``post()`` / ``get()``; records ``requests``."""

    def __init__(self, responses):
        self.responses = [r if isinstance(r, FakeResponse) else FakeResponse(r) for r in responses] or [FakeResponse()]
        self.requests: list[dict] = []

    def _next(self, method, url, kw):
        self.requests.append({"method": method, "url": url, **kw})
        index = min(len(self.requests) - 1, len(self.responses) - 1)
        return self.responses[index]

    def stream(self, method, url, **kw):
        return _Ctx(self._next(method, url, kw))

    async def post(self, url, **kw):
        return self._next("POST", url, kw)

    async def get(self, url, **kw):
        return self._next("GET", url, kw)


def provider_stream(monkeypatch, *responses, module=None) -> FakeStreamClient:
    """Install a ``FakeStreamClient`` as ``llm_core._get_http_client``; stub host-health state."""
    if module is None:
        from src.models import llm_core as module
    client = FakeStreamClient(list(responses))
    monkeypatch.setattr(module, "_get_http_client", lambda: client)
    monkeypatch.setattr(module, "_is_host_dead", lambda *a, **k: False)
    monkeypatch.setattr(module, "note_model_activity", lambda *a, **k: None)
    monkeypatch.setattr(module, "_clear_host_dead", lambda *a, **k: None)
    monkeypatch.setattr(module, "_mark_host_dead", lambda *a, **k: False, raising=False)
    return client
