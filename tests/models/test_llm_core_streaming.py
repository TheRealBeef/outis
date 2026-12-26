"""OpenAI-compat streaming tool-call accumulation."""
import json
import asyncio

from src.models import llm_core
from tests.helpers.provider_stream import provider_stream


def _drive(monkeypatch, lines, model="gemini-3.1-pro-preview-customtools"):
    """Run stream_llm against a canned SSE line list; return parsed events."""
    provider_stream(monkeypatch, lines)

    async def run():
        events = []
        async for chunk in llm_core.stream_llm(
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            model,
            [{"role": "user", "content": "hi"}],
            headers={"Authorization": "Bearer k"},
            tools=[{"type": "function", "function": {"name": "x", "parameters": {}}}],
        ):
            for ln in chunk.split("\n"):
                ln = ln.strip()
                if ln.startswith("data: ") and ln[6:] != "[DONE]":
                    try:
                        events.append(json.loads(ln[6:]))
                    except ValueError:
                        pass
        return events

    return asyncio.run(run())


def _sse(delta):
    return "data: " + json.dumps({"choices": [{"delta": delta}]})


def test_parallel_calls_with_null_index_do_not_collide(monkeypatch):
    lines = [
        _sse({"tool_calls": [{
            "index": None, "id": "call_a", "type": "function",
            "function": {"name": "get_memory", "arguments": "{}"},
            "extra_content": {"google": {"thought_signature": "SIG0"}},
        }]}),
        _sse({"tool_calls": [{
            "index": None, "id": "call_b", "type": "function",
            "function": {"name": "bash", "arguments": '{"command":"echo hi"}'},
        }]}),
        "data: [DONE]",
    ]
    events = _drive(monkeypatch, lines)
    calls = next(e["calls"] for e in events if e.get("type") == "tool_calls")
    assert len(calls) == 2, f"parallel calls collided: {calls}"
    by_name = {c["name"]: c for c in calls}
    assert set(by_name) == {"get_memory", "bash"}
    assert by_name["get_memory"]["arguments"] == "{}"
    assert by_name["bash"]["arguments"] == '{"command":"echo hi"}'
    assert by_name["get_memory"]["extra_content"] == {"google": {"thought_signature": "SIG0"}}
    assert "extra_content" not in by_name["bash"]


def test_null_arguments_delta_does_not_drop_sibling_calls(monkeypatch):
    # Null arguments must not drop later calls in delta.
    lines = [
        _sse({"tool_calls": [
            {"index": 0, "id": "a", "type": "function",
             "function": {"name": "first", "arguments": None}},
            {"index": 1, "id": "b", "type": "function",
             "function": {"name": "second", "arguments": "{}"}},
        ]}),
        "data: [DONE]",
    ]
    events = _drive(monkeypatch, lines, model="gpt-4o-test")
    calls = next(e["calls"] for e in events if e.get("type") == "tool_calls")
    assert sorted(c["name"] for c in calls) == ["first", "second"], calls


def test_think_tag_in_code_stays_answer_text():
    """Live split and saved text agree: only the model's own block is reasoning, however the chunks fall."""
    from src.models.text_helpers import strip_think
    from src.models.think_tags import ThinkTagSplitter

    answer = "Drop all up to `</think>` first:\n\n```\n<think>plan</think>\nHello\n```\n\nThen trim it."
    reply = "<think>my plan</think>" + answer
    for size in (1, 3, 7, len(reply)):
        splitter = ThinkTagSplitter()
        parts = [p for i in range(0, len(reply), size) for p in splitter.feed(reply[i:i + size])] + splitter.flush()
        assert "".join(t for t, thinking in parts if thinking) == "my plan"
        assert "".join(t for t, thinking in parts if not thinking) == answer
    assert strip_think(reply).strip() == answer
