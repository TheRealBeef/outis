"""Wiki files (any non-page file) deleted from the wiki tree: POST /api/vault/file/delete -> vault .trash/
(Trash source wiki_images, restore puts the file back where it was), the pages using them
(POST /api/vault/file/usage), media Gallery rows inactive like a Gallery delete, rename / move keeping the
extension (src/vault/trash.py delete_files, editor.move_file)."""
import io

import pytest
from PIL import Image

from src.vault import editor as vault_editor
from src.vault import store as vs
from tests.helpers.route_app import route_client
from tests.helpers.settings_values import settings_values

OWNER = "alice"


@pytest.fixture
def client(tmp_path, monkeypatch):
    from src import constants
    from src.data import trash
    from tests.helpers.database import isolated_session_database
    import src.data.routes.trash as tr
    import src.vault.routes.vault as vr
    settings_values(monkeypatch, tmp_path)
    monkeypatch.setattr(constants, "VAULT_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(constants, "VAULT_HISTORY_DIR", str(tmp_path / "history"))
    monkeypatch.setattr(constants, "VAULT_THUMB_DIR", str(tmp_path / "thumbs"))
    monkeypatch.setattr(constants, "BACKUPS_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(constants, "TRASH_LEDGER_FILE", str(tmp_path / "trash_ledger.json"))
    monkeypatch.setenv("OUTIS_VAULT", "1")
    with isolated_session_database(tmp_path) as (manager, _database):
        monkeypatch.setattr(trash, "_SESSION_MANAGER", manager)
        yield route_client(vr.setup_notes_vault_routes(), tr.setup_trash_routes(), user=OWNER)


def _root():
    return vs.owner_root(OWNER, create=True)


def _file(rel, data=b'{"a": 1}\n'):
    p = _root() / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return rel


def _png():
    buf = io.BytesIO()
    Image.new("RGB", (6, 4), "red").save(buf, format="PNG")
    return buf.getvalue()


def _trash_items(client):
    return client.get("/api/trash", params={"source": "wiki_images"}).json()["items"]


def _delete(client, *paths):
    return client.post("/api/vault/file/delete", json={"paths": list(paths)})


@pytest.mark.parametrize("rel", ["Trips/Attachments/Ridge/data.json", "Trips/log.csv", "Trips/notes.txt",
                                 "Trips/script.py", "Trips/blob.unknownext", "Trips/song.mp3", "Trips/paper.pdf"],
                         ids=["json", "csv", "txt", "py", "unknown", "mp3", "pdf"])
def test_any_file_goes_to_trash_and_restores_where_it_was(client, rel):
    _file(rel, b"bytes of " + rel.encode())
    r = _delete(client, rel)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["source"] == "wiki_images" and out["failed"] == []
    assert [m["path"] for m in out["moved"]] == [rel]
    assert not (_root() / rel).exists()
    items = _trash_items(client)
    assert [i["title"] for i in items] == [rel.split("/")[-1]]
    assert items[0]["detail"].endswith(" in " + rel.rsplit("/", 1)[0])
    token = out["moved"][0]["token"]
    assert items[0]["id"] == token
    back = client.post(f"/api/trash/wiki_images/{token}/restore")
    assert back.status_code == 200 and back.json()["path"] == rel
    assert (_root() / rel).read_bytes() == b"bytes of " + rel.encode()
    assert _trash_items(client) == []


def test_move_to_folder_rewrites_links_and_carries_spec(client):
    rel = _file("Trips/data.json")
    _file("Trips/chart.png", _png())
    _file("Trips/chart.png.visual.json", b"{}")
    page = vault_editor.create_page(OWNER, "Trips", "Ridge", f"[[{rel}]]\n", {})["path"]
    r = client.post("/api/vault/move", json={"path": rel, "folder": "Data"})
    assert r.status_code == 200 and r.json()["path"] == "Data/data.json"
    assert "[[Data/data.json]]" in (_root() / page).read_text(encoding="utf-8")
    assert client.post("/api/vault/move", json={"path": "Trips/chart.png", "folder": "Data"}).status_code == 200
    assert (_root() / "Data/chart.png.visual.json").is_file()
