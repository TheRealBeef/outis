"""Helpers of test_run_authority.py shared with other tests."""

import asyncio
import json
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from tests.helpers.fake_llm import Script, Text, Tools, patch_agent_stream, tool_call
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool
from tests.helpers.import_state import clear_fake_database_modules

clear_fake_database_modules()
import core.database as cdb  # noqa: E402
from core.database import Automation, AutomationRun  # noqa: E402
from src.automations import tool_families as fam  # noqa: E402
from tests.helpers.settings_values import settings_values  # noqa: E402
from src.tools.runtime.authority import (  # noqa: E402
    active_request_authority, bind_request_authority, create_request_authority,
)
from tests.helpers.database import file_db  # noqa: E402

OWNER = "admin"

WIZARD_SESSION = "wizard-chat"

FAMILIES = ["tasks_read", "weather"]

ONLY = ["get_weather", "find_tasks"]

PROMPT = ("Morning brief: today's agenda, overdue tasks and the weather in Berlin. "
          "Done when all three are listed.")

CALLS = [
    ("find_tasks", {"action": "agenda", "start": "today", "end": "today"}),
    ("find_tasks", {"action": "overdue"}),
    ("get_weather", {"location": "Berlin"}),
]


@pytest.fixture
def settings(monkeypatch, tmp_path):
    return settings_values(monkeypatch, tmp_path, **{"automation_retries_enabled": False})


@pytest.fixture
def env(monkeypatch, tmp_path, settings):
    monkeypatch.setitem(sys.modules, "core.database", cdb)
    factory = file_db(tmp_path / 'automations.db')
    monkeypatch.setattr(cdb, "SessionLocal", factory)
    from src.automations.routes import automations as automations_routes
    monkeypatch.setattr(automations_routes, "SessionLocal", factory)
    import src.constants as constants
    monkeypatch.setattr(constants, "AUTOMATION_HELD_CALLS_FILE", str(tmp_path / "held.json"))
    monkeypatch.setattr("src.models.interactive_gate.GATE_ENABLED", False)
    monkeypatch.setattr("src.models.interactive_gate.wait_for_interactive_quiet", AsyncMock())
    monkeypatch.setattr("src.models.task_endpoint.resolve_task_candidates", lambda **kwargs: [])
    monkeypatch.setattr("src.tools.index.get_tool_index", lambda: None)
    import src.agent.context.compactor as context_compactor
    monkeypatch.setattr(context_compactor, "get_context_length", lambda *a, **k: 128_000)
    import src.models.context as model_context
    monkeypatch.setattr(model_context, "_query_context_length", lambda *a, **k: (128_000, True))
    import src.tools.utils as tool_utils
    monkeypatch.setattr(tool_utils, "get_mcp_manager", lambda: None)
    import src.trust.security as trust_security
    monkeypatch.setattr(trust_security, "blocked_tools_for_owner", lambda owner: set())
    import src.agent.loop as al
    monkeypatch.setattr(al, "blocked_tools_for_owner", lambda owner: set(), raising=False)
    from src.notify import notifications
    sent, fail = [], []

    def spawn(source, title, body="", **kw):
        if fail:
            raise RuntimeError(fail[0])
        sent.append((kw.get("channels"), title, body))
    monkeypatch.setattr(notifications, "spawn", spawn)
    fam.clear_cache()
    from src.automations.info import clear_permission_cache
    clear_permission_cache()
    yield SimpleNamespace(db=factory, sent=sent, fail=fail, settings=settings)
    fam.clear_cache()
    factory.kw["bind"].dispose()


def _wizard_turn_contract():
    from src.trust.policy import ToolPolicy
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    from src.tools.turn_contract import model_selection_contract
    return model_selection_contract(schemas=FUNCTION_TOOL_SCHEMAS, policy=ToolPolicy(),
                                    always=("ask_user", "save_automation", "manage_memory"))


def _wizard_turn_authority():
    """Wizard chat turn authority as chat_routes builds it (model mode)."""
    return create_request_authority(tools=_wizard_turn_contract().executable, owner=OWNER,
                                    session_id=WIZARD_SESSION)


async def _create_from_wizard():
    from src.tools.impl.system import run_automation_action
    args = {"action": "create", "name": "Morning brief", "schedule": "daily 07:00", "prompt": PROMPT,
            "tools": FAMILIES, "tool_names": ONLY, "outside_tools": "review", "use_memory": False,
            "deliver": "app"}
    out = await run_automation_action(json.dumps(args), owner=OWNER, session_id=WIZARD_SESSION)
    assert out["exit_code"] == 0, out


def _round(calls):
    return Tools([tool_call(name, args, id=f"c{i}") for i, (name, args) in enumerate(calls)])


def _text(text):
    return Text(text)


def _scripted(monkeypatch, rounds):
    """Rounds in order, the last repeats; ``seen`` = messages / tools as the loop passes them."""
    script = patch_agent_stream(monkeypatch, Script(*rounds, default=rounds[-1], resolve_request=False))
    return script.record(lambda c: {"messages": c.messages, "tools": c.kwargs.get("tools")})


def _fake_model_and_backends(monkeypatch, rounds):
    """Fake model and backends; scheduler, loop, gates real."""
    import src.tools.execution as execution
    seen, executed = _scripted(monkeypatch, rounds), []

    async def backend(block, *a, **k):
        executed.append((block.tool_type, json.loads(block.content or "{}")))
        return f"{block.tool_type}: ok", {"output": f"{block.tool_type} data", "exit_code": 0}
    monkeypatch.setattr(execution, "_execute_tool_block_impl", backend)
    return seen, executed


async def _run_now(env, monkeypatch, *, from_chat, route=("https://api.openai.com/v1", "gpt-4o-mini")):
    """Run now from chat turn (from_chat) or window button."""
    import src.automations.event_bus as event_bus
    from src.automations.scheduler import AutomationScheduler
    scheduler = AutomationScheduler(session_manager=None)
    monkeypatch.setattr(event_bus, "_automation_scheduler", scheduler)
    monkeypatch.setattr(scheduler, "_resolve_automation_model", lambda db, automation: (*route, {}))
    alerts = []
    monkeypatch.setattr(scheduler, "_push_alert", lambda source, title, body, **k: alerts.append((source, title)))
    with env.db() as db:
        (automation,) = db.query(Automation).all()
        automation_id = automation.id
    if from_chat:
        from src.tools.turn_contract import bind_turn_contract
        with bind_request_authority(_wizard_turn_authority()), bind_turn_contract(_wizard_turn_contract()):
            assert await scheduler.run_automation_now(automation_id, source="manual")
    else:
        assert active_request_authority() is None
        assert await scheduler.run_automation_now(automation_id, source="manual")
    for _ in range(50):
        pending = [t for t in scheduler._attr("_bg_tasks", set) if not t.done()]
        if not pending:
            break
        await asyncio.gather(*pending, return_exceptions=True)
    with env.db() as db:
        (run,) = db.query(AutomationRun).filter_by(automation_id=automation_id).all()
        db.expunge(run)
    return run, alerts
