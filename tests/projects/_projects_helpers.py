"""Helpers of test_projects.py shared with other tests."""

import pytest
from tests.helpers.import_state import clear_fake_database_modules

clear_fake_database_modules()
from src.projects import store as projects  # noqa: E402
from src.data import trash  # noqa: E402
from tests.helpers.settings_values import settings_values


@pytest.fixture
def settings(monkeypatch, tmp_path):
    return settings_values(monkeypatch, tmp_path)


@pytest.fixture
def db(tmp_path, monkeypatch, settings):
    from src import constants
    from tests.helpers.database import isolated_session_database
    monkeypatch.setattr(constants, "PROJECTS_DIR", str(tmp_path / "data" / "projects"))
    (tmp_path / "ws").mkdir(exist_ok=True)
    monkeypatch.setenv("OUTIS_WORKSPACE_DEFAULT", str(tmp_path / "ws"))
    monkeypatch.setattr(constants, "PROJECTS_WORKSPACE_DIR", str(tmp_path / "ws" / "Projects"))
    monkeypatch.setattr(constants, "VAULT_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(constants, "VAULT_HISTORY_DIR", str(tmp_path / "vault_history"))
    monkeypatch.setattr(constants, "TRASH_LEDGER_FILE", str(tmp_path / "trash_ledger.json"))
    monkeypatch.setenv("OUTIS_VAULT", "1")
    with isolated_session_database(tmp_path) as (manager, database):
        monkeypatch.setattr(trash, "_SESSION_MANAGER", manager)
        monkeypatch.setattr(projects, "_session_manager", lambda: manager)
        database.manager = manager
        yield database


def _chat(db, sid, owner="alice", **fields):
    with db.SessionLocal() as s:
        s.add(db.Session(id=sid, name=f"Chat {sid}", endpoint_url="http://x", model="m", owner=owner, **fields))
        s.commit()
