"""One Trash over every area (src/data/trash.py)."""
from datetime import datetime, timedelta, timezone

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


def _ids(client, source=None):
    return [(i["source"], i["id"]) for i in _items(client, source)]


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

def _chat(db, sid, owner="alice", **fields):
    with db.SessionLocal() as s:
        s.add(db.Session(id=sid, name=f"Chat {sid}", endpoint_url="http://x", model="m", owner=owner, **fields))
        s.commit()


def _chat_row(db, sid):
    with db.SessionLocal() as s:
        row = s.get(db.Session, sid)
        return None if row is None else (bool(row.archived), row.trashed_at is not None)


# ── gallery ───────────────────────────────────────────────────────────────


# ── wiki pages and folders ────────────────────────────────────────────────

def _page(client, folder, title, body="text"):
    return client.post("/api/vault/page", json={"folder": folder, "title": title, "body": body}).json()


def _tree_paths(client):
    return {i["path"] for i in client.get("/api/vault/tree").json()["items"] if i.get("type") != "folder"}


def test_folder_delete_moves_it_whole_and_restore_brings_it_back(client):
    a = _page(client, "Projects/Home", "Roof")
    b = _page(client, "Projects/Home/Sub", "Gutter")
    keep = _page(client, "Projects", "Other")
    out = client.post("/api/vault/folder/delete", json={"path": "Projects/Home"}).json()
    assert out["source"] == "folders" and out["detail"] == "Folder, 2 pages"
    root = vs.owner_root("alice")
    assert not (root / "Projects/Home").exists() and (root / ".trash/Home/Sub/Gutter.md").exists()
    assert _tree_paths(client) == {keep["path"]}
    assert _ids(client) == [("folders", out["id"])]

    client.who["user"] = "bob"
    assert client.post(f"/api/trash/folders/{out['id']}/restore").status_code == 404
    client.who["user"] = "alice"

    assert client.post(f"/api/trash/folders/{out['id']}/restore").json()["path"] == "Projects/Home"
    assert _tree_paths(client) == {keep["path"], a["path"], b["path"]}
    ids = {i["path"]: i.get("id") for i in client.get("/api/vault/tree").json()["items"]}
    assert ids[a["path"]] == a["id"] and ids[b["path"]] == b["id"]

    again = client.post("/api/vault/folder/delete", json={"path": "Projects/Home"}).json()
    assert client.delete(f"/api/trash/folders/{again['id']}").status_code == 200
    assert not (root / ".trash/Home").exists() and _items(client) == []


# ── empty and auto-purge ──────────────────────────────────────────────────

def test_empty_trash_purges_only_the_owners_items(client, db):
    d1, d2 = _doc(db), _doc(db, owner="bob")
    _chat(db, "e1")
    client.post(f"/api/trash/documents/{d1}")
    client.post("/api/trash/chats/e1")
    with db.SessionLocal() as s:
        s.get(db.Document, d2).is_active = False
        s.commit()
    out = client.post("/api/trash/empty").json()
    assert out["purged"] == 2 and out["by_source"] == {"documents": 1, "chats": 1}
    assert _doc_active(db, d1) is None and _chat_row(db, "e1") is None
    assert _doc_active(db, d2) is False


def _backdate(source, item_id, days, owner="alice"):
    trash.stamp(owner, source, item_id, when=datetime.now(timezone.utc) - timedelta(days=days))


def test_auto_purge_deletes_only_old_items(client, db, settings):
    old, new = _doc(db, title="Old"), _doc(db, title="New")
    client.post(f"/api/trash/documents/{old}")
    client.post(f"/api/trash/documents/{new}")
    _backdate("documents", old, 40)
    assert trash.auto_purge("alice", days=0) == {}
    assert trash.auto_purge("alice") == {"documents": 1}
    assert _doc_active(db, old) is None and _doc_active(db, new) is False
    settings["trash_keep_days"] = 0
    assert trash.keep_days() == 0 and trash.auto_purge("alice") == {}
