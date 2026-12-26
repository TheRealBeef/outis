"""Journaled file actions and their Undo (src/workspace/file_journal.py, run_undo "file" units)."""
import asyncio
import json
from datetime import timedelta

import pytest

from core.database import utcnow_naive
from src.automations import run_changes, run_undo
from src.automations.scheduler.context import _RUN_INFO
from src.workspace import file_journal as fj, files as wf
from tests.workspace._files_helpers import env  # noqa: F401


@pytest.fixture
def ws(env):
    root = wf.Root(wf.default_root_path(), "default")
    (env["ws"] / "Inbox").mkdir()
    return {"root": root, "base": env["ws"], "db": env["db"], "who": env["who"]}


def _run_with(db, recs, rid="r1", action="file_inbox"):
    now = utcnow_naive()
    with db.SessionLocal() as s:
        if s.get(db.Automation, "t1") is None:
            s.add(db.Automation(id="t1", owner="alice", name="Filer", prompt="{}", automation_type="action",
                                action=action))
        s.add(db.AutomationRun(id=rid, automation_id="t1", status="success", result="Done",
                               started_at=now - timedelta(minutes=1), finished_at=now,
                               details=json.dumps({"changes": recs})))
        s.commit()


def _undo(rid="r1", keys=None):
    return asyncio.run(run_undo.undo_run("alice", rid, keys=keys))


def _journaled(call):
    """Run ``call`` inside a fake automation run; returns its change records."""
    info = {"run_id": "live", "automation_id": "t1", "changes": []}
    token = _RUN_INFO.set(info)
    try:
        call()
    finally:
        _RUN_INFO.reset(token)
    return info["changes"]


def test_a_file_changed_since_is_reported_not_overwritten(ws):
    (ws["base"] / "Inbox" / "a.txt").write_text("first")
    recs = _journaled(lambda: run_changes.journal_file(fj.move("alice", ws["root"], "Inbox/a.txt", "Filed/a.txt")))
    (ws["base"] / "Filed" / "a.txt").write_text("edited later")
    _run_with(ws["db"], recs)
    out = _undo()
    assert out["items"][0]["status"] == "skipped" and "Changed since" in out["items"][0]["message"]
    assert (ws["base"] / "Filed" / "a.txt").read_text() == "edited later"
    assert not (ws["base"] / "Inbox" / "a.txt").exists()
