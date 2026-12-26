"""Helpers of test_empty_final_answer.py shared with other tests."""

import json
import src.agent.loop as al
from tests.helpers.agent_rounds_fixtures import _collect, _patch_common, _types
from tests.helpers.fake_llm import Script, patch_agent_stream


def _tool_round():
    yield "data: " + json.dumps({
        "type": "tool_calls",
        "calls": [{"id": "c1", "name": "web_search",
                   "arguments": json.dumps({"query": "weather Berlin today"})}],
    }) + "\n\n"
    yield "data: [DONE]\n\n"


def _thinking_round(text):
    yield "data: " + json.dumps({"delta": text, "thinking": True}) + "\n\n"
    yield "data: [DONE]\n\n"


def _content_round(text):
    yield "data: " + json.dumps({"delta": text}) + "\n\n"
    yield "data: [DONE]\n\n"


def _run(monkeypatch, rounds, *, review_source="automation", max_rounds=6):
    _patch_common(monkeypatch)

    async def _fake_exec(block, *a, **k):
        return (block.tool_type, {"output": "Berlin: 14C, light rain.", "exit_code": 0})
    monkeypatch.setattr(al, "execute_tool_block", _fake_exec, raising=False)
    seen = patch_agent_stream(monkeypatch, Script.rounds(rounds, resolve_request=False)).record(lambda c: c.messages)
    gen = al.stream_agent_loop(
        "http://x/v1", "swift-1.5-qwen3.8-27b-gsq-rco",
        [{"role": "user", "content": "Gather today's weather and write me a morning brief."}],
        max_rounds=max_rounds, relevant_tools={"web_search"}, review_source=review_source,
    )
    events = _types(_collect(gen))
    text = "".join(e["delta"] for e in events if "delta" in e and not e.get("thinking"))
    finals = [e["content"] for e in events if e.get("type") == "final_response"]
    return events, (finals[-1] if finals else text), seen


def _retry_mode(monkeypatch, mode):
    """Retry switch is a setting."""
    import src.settings.store as settings_mod
    real = settings_mod.get_setting
    monkeypatch.setattr(settings_mod, "get_setting",
                        lambda key, default=None: mode if key == "agent_empty_final_retry" else real(key, default))
