"""Memory extraction survives runtime vector-store failure."""

import asyncio

import src.models.llm_core
import src.automations.event_bus
from src.memory.store import MemoryManager
from src.memory.extractor import audit_memories


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_audit_reply_without_known_ids_keeps_a_small_memory_list(monkeypatch, tmp_path):
    async def _fake_llm(url, model, messages, **kwargs):
        return '[{"id": "made-up", "text": "Something else"}]'

    monkeypatch.setattr(src.models.llm_core, "llm_call_async", _fake_llm)
    mgr = MemoryManager(str(tmp_path))
    mgr.save([{"id": "m1", "text": "Alice lives in Lisbon", "owner": "alice"},
              {"id": "m2", "text": "Alice prefers tea", "owner": "alice"}])

    out = _run(audit_memories(mgr, None, "http://x", "m", owner="alice"))

    assert out["error"] == "unsafe_removal"
    assert {e["id"] for e in mgr.load(owner="alice")} == {"m1", "m2"}
