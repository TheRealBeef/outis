"""Compaction when the summary fails and the next request cannot fit: the history goes to a file in the chat's
folder and is summarised from there in parts (src/agent/context/compactor.py)."""
import asyncio
import json

import pytest

import src.agent.context.compactor as cc
from src.models import kv_admission
from src.tools.execution import _active_workspace
from tests.workspace._files_helpers import C, _chat, env  # noqa: F401

GOAL = "### User Goal\nPlan the Lisbon trip.\n### Open Ask\nNone yet; "


def _history():
    out = [{"role": "system", "content": "PRESET"}]
    for i in range(6):
        out.append({"role": "user", "content": f"Question {i}: flights on day {i}? " + "detail " * 120})
        out.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": f"c{i}", "type": "function",
             "function": {"name": "web_search", "arguments": json.dumps({"query": f"LIS flights day {i}"})}}]})
        out.append({"role": "tool", "tool_call_id": f"c{i}", "name": "web_search",
                    "content": f"RESULT-{i}: TAP 07:40 " + "fare " * 120})
        out.append({"role": "assistant", "content": f"ANSWER-{i}: TAP at 07:40."})
    out.append({"role": "user", "content": "Now book the cheapest one."})
    return out


class _Brain:
    """Fake summarizer: the summary of the chat itself fails; parts of the saved file follow ``mode``."""

    def __init__(self):
        self.calls, self.owners, self.mode, self.fail_part = [], [], "file_ok", None

    async def __call__(self, url, model, messages, **kwargs):
        system, body = messages[0]["content"], messages[-1]["content"]
        self.calls.append((system, body))
        self.owners.append(kv_admission._BOUND_OWNER.get())
        from_file = "#### " in body or "PART 1 OF" in body
        if self.mode == "all_fail" or (self.mode == "file_ok" and not from_file):
            raise RuntimeError("summary model down")
        if self.fail_part and f"part {self.fail_part} of" in system:
            raise RuntimeError("part failed")
        n = len(self.calls)
        return GOAL + f"summary call {n} covered this part."


@pytest.fixture
def chat(env, monkeypatch):
    from src.chat import folders as chat_folders
    from src.agent import turn_status
    from src.tools.runtime.authority import RequestAuthority, bind_request_authority
    monkeypatch.delenv("OUTIS_SHELL_SSH_TARGET", raising=False)
    chat_folders.forget_cache()
    _chat(env, "c1")
    brain = _Brain()
    details = []
    monkeypatch.setattr(cc, "llm_call_async", brain)
    monkeypatch.setattr(cc, "resolve_endpoint", lambda *a, **k: (None, None, None))
    monkeypatch.setattr(cc, "get_context_length", lambda url, model: 4000)
    monkeypatch.setattr(cc, "compaction_start_percent", lambda window: 50.0)
    monkeypatch.setattr(cc, "request_limit", lambda window: 2500)
    monkeypatch.setattr(cc, "summarizer_input", lambda window, budget, system="": (300, 700))
    monkeypatch.setattr("src.constants.COMPACTION_SUMMARY_BACKOFF_SECONDS", (0,))
    monkeypatch.setattr(turn_status, "task_detail", details.append)
    cc.reset_summary_cooldown()
    ws = env["ws"]
    token = _active_workspace.set(str(ws))
    with bind_request_authority(RequestAuthority("req-c1", "alice", "c1", str(ws))):
        yield {"brain": brain, "ws": ws, "details": details,
               "folder": ws / "Chats" / "Chat c1 (c1)" / C.CHAT_HISTORY_FOLDER}
    _active_workspace.reset(token)


class _Session:
    id = "c1"
    owner = "alice"


def _compact(messages, state=None):
    return asyncio.run(cc.maybe_compact(_Session(), "http://chat/v1", "m", list(messages), {}, owner="alice",
                                        persist=False, compaction_state=state if state is not None else {}))


def _summary(messages):
    (summary,) = [m for m in messages if cc.is_compaction_summary(m)]
    return summary


def test_overflow_with_a_failing_summary_saves_the_history_and_compacts_from_it(chat):
    history = _history()
    state = {}
    out, _ctx, compacted = _compact(history, state)
    assert compacted is True
    (saved,) = chat["folder"].glob("history-*.md")
    text = saved.read_text()
    for i in range(3):
        assert f"Question {i}: flights on day {i}?" in text and f"RESULT-{i}: TAP 07:40" in text
        assert f'CALLED web_search({{"query": "LIS flights day {i}"}})' in text
    assert text.index("RESULT-0") < text.index("ANSWER-0") < text.index("Question 1")
    summary = _summary(out)
    shown = f"/workspace/Chats/Chat c1 (c1)/{C.CHAT_HISTORY_FOLDER}/{saved.name}"
    assert "summary call" in summary["content"] and cc.SAVED_HISTORY_HEADER in summary["content"]
    assert shown in summary["content"] and "not summarised yet" not in summary["content"]
    assert out[-1] == {"role": "user", "content": "Now book the cheapest one."}
    assert cc.estimate_tokens(out) < cc.estimate_tokens(history)
    assert state["stats"]["history_file"] == shown
    file_calls = [c for c in chat["brain"].calls if "#### " in c[1]]
    assert len(file_calls) >= 2 and all(o == "c1" for o in chat["brain"].owners)
    assert any(cc.MERGE_NOTE in system for system, _b in chat["brain"].calls)
    assert any(d.startswith("Compacting from the saved history: part 2 of") for d in chat["details"])
