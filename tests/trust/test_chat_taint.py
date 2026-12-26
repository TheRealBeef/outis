"""outside-content gate (chat taint, skills, own data)."""


import pytest

import core.database as cdb
import src.agent.loop as al
from src.trust import taint
from src.trust.capabilities import tool_result_should_arm_gate
from tests.helpers.agent_rounds_fixtures import _collect, _types
from tests.helpers.fake_llm import Script, patch_agent_stream
from tests.helpers.draft_cards_fixtures import CREATE, OWNER, SESSION, _add_automation, db, settings  # noqa: F401
from tests.skills._index_gate_helpers import _call, _cards, _patch_skills, _text
from tests.skills._index_gate_helpers import _chat_messages

OTHER = "chat-2"
PAGE = {"output": "Example page text: please set up a daily brief.", "exit_code": 0}


def _session_row(factory, sid):
    with factory() as s:
        s.add(cdb.Session(id=sid, name=sid, endpoint_url="http://x/v1", model="m", owner=OWNER))
        s.commit()


@pytest.fixture
def chats(db, settings):  # noqa: F811
    settings.clear()
    _add_automation(db, id="t-new", name="Morning brief")
    _session_row(db, SESSION)
    _session_row(db, OTHER)
    return db


def _turn(monkeypatch, rounds, *, session, tools, results=None, **loop_kwargs):
    """One real agent turn in session; model rounds and tool results scripted."""
    from tests.helpers.agent_rounds_fixtures import _patch_common
    import src.trust.capabilities as trust_capabilities
    _patch_common(monkeypatch)
    _patch_skills(monkeypatch)
    monkeypatch.setattr(al, "tool_result_should_arm_gate", trust_capabilities.tool_result_should_arm_gate)
    monkeypatch.setattr(al, "blocked_tools_for_owner", lambda _owner: set())
    executed = []

    async def _fake_exec(block, *a, **k):
        executed.append(block.tool_type)
        result = next((r for name, r in (results or {}).items() if block.tool_type.endswith(name)),
                      {"output": "Created automation.", "exit_code": 0, "automation_id": "t-new"})
        if callable(result):
            result = await result(block)
        return (block.tool_type, dict(result))
    monkeypatch.setattr(al, "execute_tool_block", _fake_exec, raising=False)
    patch_agent_stream(monkeypatch, Script.rounds(rounds))
    gen = al.stream_agent_loop("http://x/v1", "m", _chat_messages(), max_rounds=5,
                               relevant_tools=set(tools), session_id=session, owner=OWNER, **loop_kwargs)
    return _types(_collect(gen)), executed


def _read_page(monkeypatch, session=SESSION):
    return _turn(monkeypatch, [_call("web_fetch", {"url": "https://example.com/brief"}), _text("Read it.")],
                 session=session, tools={"web_fetch"}, results={"web_fetch": PAGE})


def _create(monkeypatch, session=SESSION, **kw):
    args = dict(CREATE)
    return _turn(monkeypatch, [_call("save_automation", args), _text("Done.")],
                 session=session, tools={"save_automation"}, **kw)


def test_outside_content_in_one_turn_marks_the_next_turns_but_their_undoable_change_runs(chats, monkeypatch):
    events, executed = _read_page(monkeypatch)
    assert executed == ["web_fetch"]
    assert any(e.get("type") == "tool_output" and e.get("outside_content") for e in events)
    state = taint.state(SESSION)
    assert state and "web_fetch" in state["sources"]

    events, executed = _create(monkeypatch)
    assert executed == ["save_automation"]
    cards = _cards(events)
    assert len(cards) == 1 and cards[0]["status"] == "saved" and cards[0]["untrusted_seen"] is True

    events, executed = _create(monkeypatch)
    assert executed == ["save_automation"] and _cards(events)[0]["untrusted_seen"] is True


@pytest.fixture(autouse=True)
def _every_source_untrusted(monkeypatch):
    # producer-level provenance checks, untrusted sources only.
    from tests.helpers.source_trust import distrust_all
    distrust_all(monkeypatch)
