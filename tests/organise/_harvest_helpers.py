"""Helpers of test_harvest.py shared with other tests."""

import asyncio
import json
import re
from datetime import timedelta
import pytest
from tests.helpers.import_state import clear_fake_database_modules

clear_fake_database_modules()
from src import constants as C  # noqa: E402
from src.data import housekeeping_runs as hr  # noqa: E402
from src.organise import harvest as oh  # noqa: E402
from src.organise import perspectives as op  # noqa: E402
from src.agent.personas import registry as personas  # noqa: E402
from src.data import trash  # noqa: E402
from tests.helpers.settings_values import settings_values


@pytest.fixture
def settings(monkeypatch, tmp_path_factory):
    return settings_values(monkeypatch, tmp_path_factory.mktemp("settings"))


@pytest.fixture
def db(tmp_path, monkeypatch, settings):
    from src.models import reindex_job
    from src.memory.store import MemoryManager
    from tests.helpers.database import isolated_session_database
    monkeypatch.setattr(C, "DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(C, "VAULT_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(C, "VAULT_HISTORY_DIR", str(tmp_path / "history"))
    monkeypatch.setattr(C, "BACKUPS_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(C, "TRASH_LEDGER_FILE", str(tmp_path / "trash_ledger.json"))
    monkeypatch.setenv("OUTIS_VAULT", "1")

    from src.entities import extraction as entity_extraction
    monkeypatch.setattr(entity_extraction, "_NOTIFY_STATE", {})

    async def width(owner, n):
        return n
    monkeypatch.setattr(op, "perspective_width", width)
    with isolated_session_database(tmp_path) as (manager, database):
        monkeypatch.setattr(trash, "_SESSION_MANAGER", manager)
        monkeypatch.setattr(reindex_job, "_memory_manager", MemoryManager(str(tmp_path / "data")))
        monkeypatch.setattr(reindex_job, "_memory_vector", None)
        yield database


_ITEM = re.compile(r"^(\d+)(?: \[untrusted\])?\|(.+?) \[(\d+)/(\d+)\]", re.M)


class FakeLens:
    """Fake lens scripted by chat name; records calls."""

    def __init__(self, script):
        self.script = script
        self.calls = []
        self.max_tokens = []

    async def __call__(self, messages, max_tokens):
        user = messages[1]["content"]
        self.calls.append(messages)
        self.max_tokens.append(max_tokens)
        ops = []
        for no, name, k, _n in _ITEM.findall(user):
            for o, args in self.script.get(name, []):
                ops.append({"op": o, "targets": [int(no)], "args": args, "reason": f"from {name} {k}"})
        return json.dumps({"findings": [], "ops": ops})


def _lens():
    return [personas.resolve("researcher")]


def _chat(db, sid, name, text, *, owner="alice", days=3, tool=False, pinned=False, archived=False, turns=1):
    from core.database import utcnow_naive
    old = utcnow_naive() - timedelta(days=days)
    with db.SessionLocal() as s:
        s.add(db.Session(id=sid, name=name, endpoint_url="http://x", model="m", owner=owner, archived=archived,
                         is_important=pinned, created_at=old, updated_at=old, last_accessed=old,
                         last_message_at=old, message_count=2 * turns))
        for t in range(turns):
            s.add(db.ChatMessage(id=f"{sid}-u{t}", session_id=sid, role="user", content=text,
                                 timestamp=old + timedelta(minutes=2 * t)))
            meta = json.dumps({"tool_events": [{"name": "web_search"}]}) if tool else None
            s.add(db.ChatMessage(id=f"{sid}-a{t}", session_id=sid, role="assistant", content="Noted: " + text,
                                 meta_data=meta, timestamp=old + timedelta(minutes=2 * t + 1)))
        s.commit()


def _row(db, sid):
    with db.SessionLocal() as s:
        return s.query(db.Session).filter(db.Session.id == sid).first()


def _run(model, **kw):
    rec = hr.new_record("organise")
    out = asyncio.run(oh.run("alice", record=rec, personas=_lens(), model_call=model, seed=1, **kw))
    return out, rec
