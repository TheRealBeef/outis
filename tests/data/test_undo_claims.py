"""Two concurrent undos of one run: exactly one applies (src/data/run_records.claim_undo)."""
import threading
import time
import uuid

import pytest

from tests.helpers.import_state import clear_fake_database_modules
from tests.helpers.settings_values import settings_values

clear_fake_database_modules()

from src.data import housekeeping_runs as hr  # noqa: E402


@pytest.fixture
def db(tmp_path, monkeypatch):
    from src import constants
    from tests.helpers.database import isolated_session_database
    monkeypatch.setattr(constants, "VAULT_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(constants, "VAULT_HISTORY_DIR", str(tmp_path / "history"))
    monkeypatch.setattr(constants, "NOTEBOOK_JOBS_DIR", str(tmp_path / "jobs"))
    settings_values(monkeypatch, tmp_path)
    with isolated_session_database(tmp_path) as (_manager, database):
        yield database


def _race(fn, errors):
    """Run ``fn`` twice at once -> exceptions raised."""
    gate = threading.Barrier(2)

    def go():
        gate.wait()
        try:
            fn()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)


def _slow_counter(applied):
    def apply(*_a, **_k):
        applied.append(1)
        time.sleep(0.2)
        return {"undone": 1, "conflicts": 0, "pages": []}
    return apply


def test_housekeeping_run_undo_applies_once(db, monkeypatch):
    from core.database import AutomationRun, SessionLocal
    automation_id, _ = hr.ensure_automation("alice", "tidy_documents")
    run_id = str(uuid.uuid4())
    with SessionLocal() as s:
        s.add(AutomationRun(id=run_id, automation_id=automation_id, status="success"))
        s.commit()
    hr.save(run_id, {"items": [], "undo": [{"op": "probe"}]})
    applied, errors = [], []
    monkeypatch.setattr(hr, "_undo_step", _slow_counter(applied))
    _race(lambda: hr.undo_run("alice", run_id), errors)
    assert len(applied) == 1
    assert len(errors) == 1 and isinstance(errors[0], hr.RunError)
    assert hr.get_run("alice", run_id)["record"]["undone"]["undone"] == 1
