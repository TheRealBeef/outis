"""Scheduled backups and restore drill."""
import asyncio
import zipfile

import pytest

from src.automations import builtin_actions
from src.data import archive as da, backup_schedule as sched
from src.data import registry as reg
from tests.helpers.data_env import data_env


@pytest.fixture
def env(tmp_path, monkeypatch):
    with data_env(tmp_path, monkeypatch) as ctx:
        yield ctx


def _backup(owner="admin"):
    return asyncio.run(builtin_actions.BUILTIN_ACTIONS["data_backup"](owner=owner))


def _chat(database, sid="s1", text="hello"):
    from core.database import ChatMessage, Session
    with database.SessionLocal() as s:
        s.add(Session(id=sid, name=f"Chat {sid}", endpoint_url="http://x", model="m"))
        s.commit()
        s.add(ChatMessage(id=f"{sid}-m", session_id=sid, role="user", content=text))
        s.commit()


def _messages(database):
    from core.database import ChatMessage
    with database.SessionLocal() as s:
        return sorted(m.content for m in s.query(ChatMessage).all())


def _settings(**values):
    from src.settings.store import _invalidate_caches, load_settings, save_settings
    st = load_settings()
    st.update(values)
    save_settings(st)
    _invalidate_caches()


def _setting(key):
    from src.settings.store import _invalidate_caches, load_settings
    _invalidate_caches()
    return load_settings().get(key)


def _zips(folder):
    """Oldest first (two in one second differ only by a -2 suffix)."""
    return sorted(folder.glob("outis-backup-*.zip"), key=lambda p: p.stat().st_mtime_ns)


def test_restore_drill_on_a_scratch_data_dir(env):
    base, _m, database = env
    from src import constants
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    _chat(database, text="keep me")
    _settings(default_model="drill-model", brave_api_key="brave-SECRET")
    with vault_history.actor("user"):
        page = vault_editor.create_page(None, "Projects", "Drill", "Drill body", {})
    gallery = vs.owner_root(None, create=True) / constants.VAULT_ATTACHMENTS_FOLDER
    gallery.mkdir(parents=True, exist_ok=True)
    (gallery / "photo.jpg").write_bytes(b"\xff\xd8jpeg")

    text, ok = _backup()
    assert ok and "checked" in text and "no keys" in text
    [zpath] = _zips(base / "backups")
    assert (zpath.stat().st_mode & 0o777) == 0o600
    with zipfile.ZipFile(zpath) as zf:
        raw = b"".join(zf.read(n) for n in zf.namelist())
    assert b"brave-SECRET" not in raw

    # Lose everything the drill covers.
    from core.database import ChatMessage, Session
    with database.SessionLocal() as s:
        s.query(ChatMessage).delete()
        s.query(Session).delete()
        s.commit()
    _settings(default_model="other")
    page_file = vs.owner_root(None) / page["path"]
    page_file.unlink()
    (gallery / "photo.jpg").unlink()

    with da.Archive(str(zpath)) as arc:
        assert arc.trusted
        da.restore(arc, area_ids=reg.AREA_IDS)
    assert _messages(database) == ["keep me"]
    assert _setting("default_model") == "drill-model"
    assert _setting("brave_api_key") == "brave-SECRET"
    assert page_file.read_text(encoding="utf-8").rstrip().endswith("Drill body")
    assert vault_trust.page_level(None, page["id"], vs._hash(page_file.read_bytes())) is not None
    assert (gallery / "photo.jpg").read_bytes() == b"\xff\xd8jpeg"


def test_a_backup_that_does_not_verify_pushes_no_good_one_out(env, tmp_path, monkeypatch):
    base, _m, database = env
    _chat(database)
    nas = tmp_path / "nas2"
    nas.mkdir()
    sched.save_config(folder=str(nas), keep=2)
    for _ in range(2):
        assert _backup()[1]
    good = [p.name for p in _zips(nas)]

    def broken(self):
        raise da.ArchiveError("damaged")

    monkeypatch.setattr(da.Archive, "verify_all", broken)
    for _ in range(2):
        with pytest.raises(Exception):
            _backup()
    names = [p.name for p in _zips(nas)]
    assert set(good) <= set(names) and len(names) == 4


