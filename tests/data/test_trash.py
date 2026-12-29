"""One Trash over every area (src/data/trash.py)."""
from datetime import datetime

import pytest

from tests.helpers.import_state import clear_fake_database_modules
from tests.helpers.settings_values import settings_values  # noqa: E402
from tests.helpers.route_app import route_client

clear_fake_database_modules()

from src.data import trash  # noqa: E402
from src.vault import store as vs  # noqa: E402


@pytest.fixture
def settings(monkeypatch, tmp_path):
    return settings_values(monkeypatch, tmp_path)


@pytest.fixture
def db(tmp_path, monkeypatch, settings):
    from src import constants
    from tests.helpers.database import isolated_session_database
    monkeypatch.setattr(constants, "VAULT_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(constants, "TRASH_LEDGER_FILE", str(tmp_path / "trash_ledger.json"))
    from src.memory import trash as memory_trash
    monkeypatch.setattr(constants, "MEMORY_TRASH_FILE", str(tmp_path / "memory_trash.json"))
    monkeypatch.setattr(memory_trash, "_MANAGER", None)
    monkeypatch.setattr(memory_trash, "_VECTOR", None)
    monkeypatch.setenv("OUTIS_VAULT", "1")
    with isolated_session_database(tmp_path) as (manager, database):
        monkeypatch.setattr(trash, "_SESSION_MANAGER", manager)
        yield database


@pytest.fixture
def client(db, monkeypatch):
    import src.vault.routes.vault as vr
    import src.data.routes.trash as tr
    return route_client(vr.setup_notes_vault_routes(), tr.setup_trash_routes(), user="alice")


def _items(client, source=None):
    params = {"source": source} if source else {}
    return client.get("/api/trash", params=params).json()["items"]


# ── documents ─────────────────────────────────────────────────────────────

def _doc(db, owner="alice", title="Doc"):
    import uuid
    doc_id = str(uuid.uuid4())
    with db.SessionLocal() as s:
        s.add(db.Document(id=doc_id, title=title, current_content="text", owner=owner,
                          language="markdown", version_count=1, is_active=True))
        s.commit()
    return doc_id


def _doc_active(db, doc_id):
    with db.SessionLocal() as s:
        row = s.get(db.Document, doc_id)
        return None if row is None else bool(row.is_active)


def test_document_trash_restore_purge_and_owner_isolation(client, db):
    mine, theirs = _doc(db, title="Plan"), _doc(db, owner="bob", title="Bob plan")
    assert client.post(f"/api/trash/documents/{mine}").status_code == 200
    assert client.post(f"/api/trash/documents/{theirs}").status_code == 404
    assert _doc_active(db, mine) is False and _doc_active(db, theirs) is True
    items = _items(client, "documents")
    assert [(i["id"], i["title"]) for i in items] == [(mine, "Plan")]
    assert items[0]["deleted_at"] and items[0]["source_label"] == "Documents"

    client.who["user"] = "bob"
    assert _items(client) == []
    assert client.post(f"/api/trash/documents/{mine}/restore").status_code == 404
    assert client.delete(f"/api/trash/documents/{mine}").status_code == 404
    client.who["user"] = "alice"

    assert client.post(f"/api/trash/documents/{mine}/restore").json()["restored"] is True
    assert _doc_active(db, mine) is True and _items(client) == []
    # A live document can't be purged from the Trash.
    assert client.delete(f"/api/trash/documents/{mine}").status_code == 404
    client.post(f"/api/trash/documents/{mine}")
    assert client.delete(f"/api/trash/documents/{mine}").status_code == 200
    assert _doc_active(db, mine) is None


# ── chats ─────────────────────────────────────────────────────────────────


# ── gallery ───────────────────────────────────────────────────────────────


# ── wiki pages and folders ────────────────────────────────────────────────


# ── empty and auto-purge ──────────────────────────────────────────────────
