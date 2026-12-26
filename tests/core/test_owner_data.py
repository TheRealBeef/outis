"""per-owner store keys and lifecycle."""
import json
import uuid

import pytest

import src.settings.routes.prefs as prefs
from src.data import owner_data as od
from src.integrations.ticktick import sync
from src.tasks import prefs as task_prefs


@pytest.fixture
def db(tmp_path):
    from tests.helpers.database import isolated_session_database
    with isolated_session_database(tmp_path) as (_manager, database):
        yield database


@pytest.fixture
def stores(tmp_path, monkeypatch):
    """Point every file-backed store at tmp_path."""
    import src.constants as c
    import src.documents.extras as dx
    monkeypatch.setattr(prefs, "PREFS_FILE", str(tmp_path / "user_prefs.json"))
    monkeypatch.setattr(c, "USER_PROFILES_FILE", str(tmp_path / "user_profiles.json"))
    monkeypatch.setattr(dx, "DOC_TEMPLATES_DIR", str(tmp_path / "templates"))
    monkeypatch.setattr(c, "TTS_OUTPUT_DIR", str(tmp_path / "tts"))
    monkeypatch.setattr(c, "TOOL_OUTPUT_SPILL_DIR", str(tmp_path / "spill"))

    class _PM:
        def __init__(self):
            self.presets = {"persona_state": {}}

        def save(self, data):
            self.presets = data
            return True

    pm = _PM()
    monkeypatch.setattr(od, "_PRESET_MANAGER", pm)
    return tmp_path, pm


def _raw_prefs(tmp):
    return json.loads((tmp / "user_prefs.json").read_text())


def _add_task(db, owner, title="Pay rent"):
    from core.database import TaskItem, TaskList
    with db.SessionLocal() as s:
        lst = TaskList(id=uuid.uuid4().hex, owner=owner, name="Inbox", is_inbox=True)
        s.add(lst)
        s.add(TaskItem(id=uuid.uuid4().hex, owner=owner, list_id=lst.id, title=title))
        s.commit()


def _task_owners(db):
    from core.database import TaskItem
    with db.SessionLocal() as s:
        return sorted(r.owner for r in s.query(TaskItem).all())


# ── F1 ────────────────────────────────────────────────────────────────────


# ── F2 ────────────────────────────────────────────────────────────────────


# ── F3 ────────────────────────────────────────────────────────────────────

def test_deleted_user_is_purged_and_a_namesake_starts_clean(db, stores, monkeypatch):
    tmp, pm = stores
    monkeypatch.setenv("AUTH_ENABLED", "true")
    _add_task(db, "alice")
    _add_task(db, "bob")
    prefs._save_for_user("alice", {"ticktick_token": "cipher", "theme": "x"})
    prefs._save_for_user("bob", {"ticktick_token": "other"})
    _legacy_profiles({"alice": "Alice likes tea"})
    pm.presets["persona_state"]["alice"] = {"hidden": [], "sessions": {"s1": "Pirate"}}
    tts_dir = od._owner_folders("alice")[0]
    import os
    os.makedirs(tts_dir)

    od.purge_owner_data("alice")

    assert _task_owners(db) == ["bob"]
    assert "alice" not in _raw_prefs(tmp)["_users"]
    assert _legacy_profiles().get("alice") is None
    assert "alice" not in pm.presets["persona_state"]
    assert not os.path.exists(tts_dir)
    # Name missing from auth.json never syncs.
    prefs._save_for_user("alice", {"ticktick_token": "cipher"})
    monkeypatch.setattr(task_prefs, "known_users", lambda: {"bob"})
    assert sync.sync_owners() == ["bob"]


# ── F4 ────────────────────────────────────────────────────────────────────

def _legacy_profiles(data=None):
    import json
    import os
    from src import constants as c
    if data is not None:
        with open(c.USER_PROFILES_FILE, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    if not os.path.exists(c.USER_PROFILES_FILE):
        return {}
    with open(c.USER_PROFILES_FILE, encoding="utf-8") as fh:
        return json.load(fh)


# ── F6 ────────────────────────────────────────────────────────────────────
