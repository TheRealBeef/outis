import asyncio

import pytest
from fastapi import HTTPException
from tests.documents._upload_routes_owner_scope_helpers import (
    _AuthManager,
    _Request,
    _make_upload_store,
    _upload_endpoints,
)


def test_download_file_denies_cross_owner_without_leaking_file(tmp_path, monkeypatch):
    handler, _alice_id, bob_id, _upload_dir = _make_upload_store(tmp_path, monkeypatch)
    download_file = _upload_endpoints(handler, monkeypatch)["download_file"]

    with pytest.raises(HTTPException) as exc:
        asyncio.run(download_file(_Request(user="alice", auth_manager=_AuthManager()), bob_id))

    assert exc.value.status_code == 404
