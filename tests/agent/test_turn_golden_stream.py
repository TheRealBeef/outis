"""Agent turn SSE stream is byte-stable: scripted turns replay to the recorded frames.

Guard for the turn-state refactor of ``src/agent/loop.py`` (``loop_turn_*`` phases): frame
text and order per scripted turn must match ``tests/fixtures/agent_turn_golden_stream.json``.
Volatile values (ids, timings, temp paths) are masked. Rerecord after a deliberate stream
change: ``OUTIS_UPDATE_GOLDEN=1 pytest tests/agent/test_turn_golden_stream.py``.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone

import pytest

import src.agent.loop as al
from src.tools.approvals import tool_approval_store
from tests.helpers.agent_rounds_fixtures import _collect, _patch_common
from tests.helpers.fake_llm import Error, Script, Tools, patch_agent_stream, tool_call
from tests.helpers.paths import REPO_ROOT

GOLDEN = REPO_ROOT / "tests" / "fixtures" / "agent_turn_golden_stream.json"

_ISO_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:[+-]\d\d:\d\d|Z)?")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_HEX_ID = re.compile(r"\b[0-9a-f]{16,64}\b")
_VOLATILE_KEYS = re.compile(
    r'"(approval_id|elapsed_ms|duration_ms|duration|elapsed|started_at|finished_at|ts|time|timestamp|'
    r'run_id|call_id|id|created_at|wall_ms|ms|seconds|request_setup|tool_selection|prompt_build|context_trim|'
    r'response_time|time_to_first_token|tokens_per_second)": ("[^"]*"|-?[0-9.e+-]+)')

_TIMED = re.compile(r'"([a-z_]*time[a-z_]*)": (-?[0-9.e+-]+)')
_DATETIME_SIZE = re.compile(r'("kind": "datetime"[^{}]*?"tokens": )\d+(, "chars": )\d+')
_FLOAT = re.compile(r"(?<=: )-?[0-9]+\.[0-9]+(?:e[+-]?[0-9]+)?")


def _mask(chunk: str, tmp: str) -> str:
    text = re.sub(re.escape(tmp) + "/?w*", "<tmp>", chunk)
    text = _VOLATILE_KEYS.sub(lambda m: f'"{m.group(1)}": "<v>"', text)
    text = _TIMED.sub(lambda m: f'"{m.group(1)}": "<v>"', text)
    text = _DATETIME_SIZE.sub(r"\1<n>\2<n>", text)
    text = _FLOAT.sub("<f>", text)
    text = _ISO_TIME.sub("<iso>", text)
    text = _UUID.sub("<uuid>", text)
    return _HEX_ID.sub("<hex>", text)


def _workspace(tmp_path) -> str:
    """Same-length path on every worker: the prompt names it, prompt sizes are in the stream."""
    path = tmp_path / ("w" * max(1, 120 - len(str(tmp_path))))
    path.mkdir()
    return str(path)


def _fence(name, body):
    return f"```{name}\n{body}\n```"


def _plain(monkeypatch, tmp_path):
    patch_agent_stream(monkeypatch, Script(default="All done, here is your answer."))
    return al.stream_agent_loop("http://x/v1", "m", [{"role": "user", "content": "say hi"}],
                                max_rounds=2, relevant_tools={"bash"})


def _thinking(monkeypatch, tmp_path):
    from tests.helpers.fake_llm import Text
    patch_agent_stream(monkeypatch, Script(Text("Answer: 4.", reasoning="Let me weigh it.", chunks=3)))
    return al.stream_agent_loop("http://x/v1", "m", [{"role": "user", "content": "2+2?"}],
                                max_rounds=2, relevant_tools={"bash"})


def _tool_then_answer(monkeypatch, tmp_path):
    async def _fake_exec(block, *a, **k):
        return (block.tool_type, {"output": "Berlin: 14C, light rain.", "exit_code": 0})
    monkeypatch.setattr(al, "execute_tool_block", _fake_exec, raising=False)
    patch_agent_stream(monkeypatch, Script(
        Tools([tool_call("web_search", {"query": "weather Berlin today"}, id="c1")]),
        "It is 14C with light rain in Berlin.", resolve_request=False))
    return al.stream_agent_loop("http://x/v1", "m",
                                [{"role": "user", "content": "What is the weather in Berlin?"}],
                                max_rounds=4, relevant_tools={"web_search"})


def _approval_pause(monkeypatch, tmp_path):
    """Outside content then a shell call: the call waits on an approval card (real gate)."""
    from tests.helpers.settings_override import override
    from tests.tools._external_context_tool_gate_helpers import _patch_agent_loop
    override(monkeypatch)
    _patch_agent_loop(monkeypatch, [_fence("web_search", "news") + "\n" + _fence("bash", "mkdir one"), "Done."], [])
    return al.stream_agent_loop(
        "http://local.test/v1", "small-local-model", [{"role": "user", "content": "search, then run it"}],
        max_rounds=2, relevant_tools={"web_search", "bash"}, owner="alice", session_id="golden-approval",
        workspace=_workspace(tmp_path))


def _empty_reply_recovery(monkeypatch, tmp_path):
    from tests.agent._empty_final_answer_helpers import _content_round, _thinking_round, _tool_round

    async def _fake_exec(block, *a, **k):
        return (block.tool_type, {"output": "Berlin: 14C, light rain.", "exit_code": 0})
    monkeypatch.setattr(al, "execute_tool_block", _fake_exec, raising=False)
    rounds = [_tool_round, lambda: _thinking_round("I should write the brief."),
              lambda: _content_round("Morning brief: 14C and light rain in Berlin.")]
    patch_agent_stream(monkeypatch, Script.rounds(rounds, resolve_request=False))
    return al.stream_agent_loop(
        "http://x/v1", "swift-1.5-qwen3.8-27b-gsq-rco",
        [{"role": "user", "content": "Gather today's weather and write me a morning brief."}],
        max_rounds=6, relevant_tools={"web_search"}, review_source="automation")


def _unreadable_flood(monkeypatch, tmp_path):
    flood = "<tool_call>\n" + "|\n||\n" * 30
    patch_agent_stream(monkeypatch, Script(flood, flood, default="You have no chats yet.", resolve_request=False))
    return al.stream_agent_loop("http://x/v1", "m", [{"role": "user", "content": "Which chats did I have?"}],
                                max_rounds=5, relevant_tools={"list_sessions"})


def _rounds_exhausted(monkeypatch, tmp_path):
    patch_agent_stream(monkeypatch, Script(default=_fence("update_steps", '{"steps":["keep going"]}')))
    return al.stream_agent_loop("http://x/v1", "m", [{"role": "user", "content": "do a long multi-step task"}],
                                max_rounds=2, relevant_tools={"bash"})


def _provider_error(monkeypatch, tmp_path):
    patch_agent_stream(monkeypatch, Script(Error("upstream exploded", 500), default="Recovered answer."))
    return al.stream_agent_loop("http://x/v1", "m", [{"role": "user", "content": "say hi"}],
                                max_rounds=2, relevant_tools={"bash"})


def _empty_answer_only(monkeypatch, tmp_path):
    patch_agent_stream(monkeypatch, Script("", "", default="Second try answer."))
    return al.stream_agent_loop("http://x/v1", "m", [{"role": "user", "content": "say hi"}],
                                max_rounds=3, relevant_tools={"bash"})


SCENARIOS = {
    "plain_answer": _plain,
    "thinking_answer": _thinking,
    "tool_call_then_answer": _tool_then_answer,
    "approval_pause": _approval_pause,
    "empty_reply_recovery": _empty_reply_recovery,
    "unreadable_tool_call_retry": _unreadable_flood,
    "rounds_exhausted": _rounds_exhausted,
    "provider_error": _provider_error,
    "empty_answer_retry": _empty_answer_only,
}


class _FixedNow(datetime):
    """Turn clock pinned: the date/time context block's text and size are in the stream."""

    @classmethod
    def now(cls, tz=None):
        fixed = cls(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
        return fixed.astimezone(tz) if tz else fixed.replace(tzinfo=None)


def _record(name, monkeypatch, tmp_path):
    import src.settings.user_time as user_time
    monkeypatch.setattr(user_time, "datetime", _FixedNow)
    if name != "approval_pause":
        _patch_common(monkeypatch)
    chunks = _collect(SCENARIOS[name](monkeypatch, tmp_path))
    for chunk in chunks:
        if '"tool_approval"' in chunk:
            approval = re.search(r'"approval_id": "([^"]+)"', chunk)
            if approval:
                tool_approval_store.discard([approval.group(1)], owner="alice")
    return [_mask(c, str(tmp_path)) for c in chunks]


@pytest.fixture
def fixed_timezone(monkeypatch):
    """The zone name is in the prompt, and prompt sizes are in the stream."""
    with monkeypatch.context() as patch:
        patch.setenv("TZ", "Europe/Berlin")
        time.tzset()
        yield
    time.tzset()


@pytest.mark.usefixtures("fixed_timezone")
@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_scripted_turn_streams_the_recorded_frames(name, monkeypatch, tmp_path):
    frames = _record(name, monkeypatch, tmp_path)
    assert frames, "turn emitted nothing"
    golden = json.loads(GOLDEN.read_text(encoding="utf-8")) if GOLDEN.exists() else {}
    if os.environ.get("OUTIS_UPDATE_GOLDEN") == "1":
        golden[name] = frames
        GOLDEN.write_text(json.dumps(golden, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    assert name in golden, f"no recorded stream for {name}; rerecord with OUTIS_UPDATE_GOLDEN=1"
    expected = golden[name]
    first = next((i for i, (a, b) in enumerate(zip(frames, expected)) if a != b), None)
    detail = (f"frame {first}:\n got  {frames[first]!r}\n want {expected[first]!r}" if first is not None
              else f"{len(frames)} frames, want {len(expected)}")
    assert frames == expected, detail
