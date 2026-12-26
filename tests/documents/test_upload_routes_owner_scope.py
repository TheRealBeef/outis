import asyncio
import json
import os

import pytest
from fastapi import HTTPException
from tests.documents._upload_routes_owner_scope_helpers import (
    _AuthManager,
    _Request,
    _make_upload_store,
    _upload_endpoints,
)


def _add_upload_row(upload_dir, row):
    db_path = upload_dir / "uploads.json"
    index = json.loads(db_path.read_text(encoding="utf-8"))
    index[f"{row.get('owner')}:{row['id']}"] = row
    db_path.write_text(json.dumps(index), encoding="utf-8")


def _add_upload_symlink(upload_dir, file_id, target_path, owner="alice"):
    dated = upload_dir / "2026" / "06" / "02"
    link_path = dated / file_id
    try:
        os.symlink(target_path, link_path)
    except (AttributeError, NotImplementedError, OSError) as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    _add_upload_row(
        upload_dir,
        {
            "id": file_id,
            "path": str(link_path),
            "mime": "image/png",
            "size": target_path.stat().st_size,
            "name": "escape.png",
            "original_name": "escape.png",
            "owner": owner,
        },
    )
    return link_path


def test_download_file_denies_cross_owner_without_leaking_file(tmp_path, monkeypatch):
    handler, _alice_id, bob_id, _upload_dir = _make_upload_store(tmp_path, monkeypatch)
    download_file = _upload_endpoints(handler, monkeypatch)["download_file"]

    with pytest.raises(HTTPException) as exc:
        asyncio.run(download_file(_Request(user="alice", auth_manager=_AuthManager()), bob_id))

    assert exc.value.status_code == 404


def test_download_file_rejects_upload_symlink_escape(tmp_path, monkeypatch):
    handler, _alice_id, _bob_id, upload_dir = _make_upload_store(tmp_path, monkeypatch)
    download_file = _upload_endpoints(handler, monkeypatch)["download_file"]
    escape_id = "c" * 32 + ".png"
    outside = tmp_path / "outside-upload-root.png"
    outside.write_bytes(b"outside upload root")
    _add_upload_symlink(upload_dir, escape_id, outside)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            download_file(
                _Request(user="alice", auth_manager=_AuthManager()),
                escape_id,
            )
        )

    assert exc.value.status_code == 403
