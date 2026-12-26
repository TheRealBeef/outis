"""Draft card fixtures: temp DB, settings, propose/resolve helpers."""

import asyncio
import json
import sys

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from tests.helpers.import_state import clear_fake_database_modules
clear_fake_database_modules()

import core.database as cdb  # noqa: E402
from core.database import PendingDraft, Automation  # noqa: E402
from src.agent.draft_cards import cards as dc  # noqa: E402
from src.tools.runtime.authority import bind_request_authority, create_request_authority  # noqa: E402

OWNER = "alice"
SESSION = "chat-1"
CREATE = {"action": "create", "name": "Morning brief", "prompt": "Give me a short morning brief.",
          "when": "daily 07:30"}


@pytest.fixture
def settings(monkeypatch):
    from tests.helpers.settings_override import override as override_settings
    return override_settings(monkeypatch, {"draft_cards_mode": {"automations": "always"}})


@pytest.fixture
def db(monkeypatch, tmp_path, settings):
    monkeypatch.setitem(sys.modules, "core.database", cdb)
    engine = create_engine(f"sqlite:///{tmp_path / 'drafts.db'}",
                           connect_args={"check_same_thread": False}, poolclass=NullPool)
    cdb.Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(cdb, "SessionLocal", factory)
    import src.constants as constants
    monkeypatch.setattr(constants, "AUTOMATION_HELD_CALLS_FILE", str(tmp_path / "held.json"))
    import src.automations.event_bus as event_bus
    monkeypatch.setattr(event_bus, "_automation_scheduler", None)
    import src.tools.execution as tool_execution
    monkeypatch.setattr(tool_execution, "owner_is_admin_or_single_user", lambda owner: owner == OWNER)
    yield factory
    engine.dispose()


def _authority():
    return create_request_authority(owner=OWNER, session_id=SESSION)


def _propose(args=None, *, authority=None, untrusted=False, session=SESSION, user_turn=1, run_id="run-1"):
    async def run():
        with bind_request_authority(authority or _authority()):
            return await dc.propose("save_automation", json.dumps(args or CREATE), owner=OWNER,
                                    session_id=session, origin_run_id=run_id, untrusted_seen=untrusted,
                                    user_turn=user_turn)
    return asyncio.run(run())


def _seen(draft_id, owner=OWNER):
    """Card version shown (what a current Save sends)."""
    row = dc.get_draft(draft_id, owner)
    return row.args_digest if row is not None else None


def _resolve(draft_id, decision="save", **kw):
    kw.setdefault("session_id", SESSION)
    owner = kw.pop("owner", OWNER)
    if decision == "save":
        kw.setdefault("expected_digest", _seen(draft_id, owner))
    return asyncio.run(dc.resolve(draft_id, owner=owner, decision=decision, **kw))


def _typed(text, *, user_turn=2, owner=OWNER, session=SESSION, allow_save=True):
    return asyncio.run(dc.handle_user_message(text, owner=owner, session_id=session, user_turn=user_turn,
                                              allow_save=allow_save))


def _automations(factory):
    with factory() as s:
        return s.query(Automation).all()


def _draft(factory, draft_id):
    with factory() as s:
        return s.query(PendingDraft).filter(PendingDraft.draft_id == draft_id).first()


def _add_automation(factory, **fields):
    values = dict(id="t1", owner=OWNER, name="Morning brief", prompt="brief me", automation_type="llm",
                  trigger_type="schedule", schedule="daily", scheduled_time="07:00", status="active",
                  output_target="session")
    values.update(fields)
    with factory() as s:
        s.add(Automation(**values))
        s.commit()
    return values["id"]


def _wants(args=None, **kw):
    kw.setdefault("owner", OWNER)
    kw.setdefault("session_id", SESSION)
    return dc.wants_card("save_automation", json.dumps(args or CREATE), **kw)


@pytest.fixture
def client(db, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import src.agent.routes.drafts as routes
    user = {"name": OWNER, "token": False}
    monkeypatch.setattr(routes, "require_user", lambda request: user["name"])
    monkeypatch.setattr(routes, "is_delegated_credential", lambda request: user["token"])
    app = FastAPI()
    from core.exceptions import install_stale_handler
    install_stale_handler(app)
    app.include_router(routes.setup_draft_routes())
    return TestClient(app), user
