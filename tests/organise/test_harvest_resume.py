"""Harvest marks each item as its last batch ends, so a stopped run keeps what it finished."""
import asyncio
import json

import pytest

from tests.organise._harvest_helpers import FakeLens, _chat, _row, _run, db, settings  # noqa: F401

from src import constants as C


def test_a_stopped_harvest_keeps_the_items_it_finished(db, monkeypatch):
    monkeypatch.setattr(C, "ORGANISE_HARVEST_BATCH_CHARS", 10)
    _chat(db, "a", "Chat A", "Raised beds drain well.")
    _chat(db, "b", "Chat B", "Kale wants cool weather.")
    calls = []

    async def lens(messages, max_tokens):
        calls.append(1)
        if len(calls) > 1:
            raise asyncio.CancelledError()
        return json.dumps({"findings": [], "ops": [{"op": "keep", "targets": [1], "reason": "nothing new"}]})

    with pytest.raises(asyncio.CancelledError):
        _run(lens)
    done = [sid for sid in ("a", "b") if _row(db, sid).harvested_at is not None]
    assert len(done) == 1

    out, _rec = _run(FakeLens({}))
    assert out["chats"] == 1
