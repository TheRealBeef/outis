"""Timeline tests: one fresh DB, vault and project folder per test."""
import pytest


@pytest.fixture
def db(tmp_path, monkeypatch):
    from src import constants
    from src.entities import extraction as ex, resolve as er
    from tests.helpers.database import isolated_session_database
    from tests.helpers.settings_values import settings_values
    (tmp_path / "settings").mkdir(exist_ok=True)
    settings_values(monkeypatch, tmp_path / "settings")
    monkeypatch.setattr(ex, "extraction_enabled", lambda: False)
    monkeypatch.setattr(constants, "PROJECTS_DIR", str(tmp_path / "data" / "projects"))
    (tmp_path / "ws").mkdir(exist_ok=True)
    monkeypatch.setenv("OUTIS_WORKSPACE_DEFAULT", str(tmp_path / "ws"))
    monkeypatch.setattr(constants, "PROJECTS_WORKSPACE_DIR", str(tmp_path / "ws" / "Projects"))
    monkeypatch.setattr(constants, "TRASH_LEDGER_FILE", str(tmp_path / "trash_ledger.json"))
    with isolated_session_database(tmp_path) as (manager, database):
        from src.projects import store as projects
        monkeypatch.setattr(projects, "_session_manager", lambda: manager)
        er._CACHE.clear()
        yield database
    er._CACHE.clear()
