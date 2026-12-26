#!/usr/bin/env python3
"""Scripted model server for the eval harness (wraps tests.helpers.fake_llm_server).

Reply: {"text"} | {"tool", "args"} | {"tools": [...]}; empty queue -> "Done.".
Non-streamed requests use separate ``utility`` queue.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from tests.helpers.fake_llm import Script, Text
from tests.helpers.fake_llm_server import FakeLLMServer, steps_from_json

FAKE_MODEL_ID = "outis-eval-fake"
DEFAULT_REPLY = "Done."
DEFAULT_UTILITY_REPLY = "OK."


class FakeModel:
    """Reply queues and seen requests."""

    def __init__(self) -> None:
        self._server = FakeLLMServer(Script(default=DEFAULT_REPLY), models=[FAKE_MODEL_ID],
                                     internal=False, utility=Script(default=DEFAULT_UTILITY_REPLY))

    @property
    def requests(self) -> List[Dict[str, Any]]:
        return self._server.requests

    @property
    def lock(self):
        return self._server.lock

    def load(self, replies: List[Dict[str, Any]], utility: Optional[List[str]] = None) -> None:
        self._server.script.queue[:] = steps_from_json(replies or [])
        self._server.utility.queue[:] = [Text(str(u)) for u in utility or []]

    def remaining(self) -> int:
        return self._server.script.remaining

    @property
    def url(self) -> str:
        return self._server.url

    def start(self) -> "FakeModel":
        self._server.start()
        return self

    def stop(self) -> None:
        self._server.stop()
