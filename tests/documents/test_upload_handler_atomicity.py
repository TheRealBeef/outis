"""UploadHandler uploads.json RMW atomicity."""
import concurrent.futures
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace


try:
    from fastapi import HTTPException  # type: ignore
except Exception:  # pragma: no cover
    class HTTPException(Exception):
        def __init__(self, status_code: int, detail: str = ""):
            self.status_code = status_code
            self.detail = detail
            super().__init__(detail)


from src.documents.uploads import UploadHandler  # noqa: E402


N_WRITERS = 10


def _make_handler(tmp_path: Path) -> UploadHandler:
    base = tmp_path / "base"
    upload = tmp_path / "uploads"
    base.mkdir()
    upload.mkdir()
    return UploadHandler(base_dir=str(base), upload_dir=str(upload))


def _db_path(handler: UploadHandler) -> str:
    return os.path.join(handler.upload_dir, "uploads.json")


def _truncate_without_newer_mtime(path: str) -> None:
    """Model a filesystem where a torn write shares the cached timestamp."""
    before = os.stat(path)
    with open(path, "rb") as f:
        full = f.read()
    with open(path, "wb") as f:
        f.write(full[: max(1, len(full) // 2)])
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


def _seed_entry(owner: str, file_hash: str, file_id: str) -> dict:
    return {
        "id": file_id,
        "path": f"/tmp/{file_id}",
        "mime": "text/plain",
        "size": 0,
        "name": file_id,
        "hash": file_hash,
        "original_name": file_id,
        "uploaded_at": "2026-06-01T00:00:00",
        "last_accessed": "2026-06-01T00:00:00",
        "client_ip": "127.0.0.1",
        "owner": owner,
    }


def test_save_upload_concurrent_retains_all_entries(tmp_path):
    """N=10 concurrent save_upload calls lose no entries."""
    handler = _make_handler(tmp_path)
    handler.upload_rate_limit = 100

    def upload_one(idx: int) -> None:
        content = f"unique-content-{idx}-{os.urandom(8).hex()}".encode()
        fake_upload = SimpleNamespace(
            filename=f"file_{idx}.txt",
            file=io.BytesIO(content),
        )
        handler.save_upload(fake_upload, "127.0.0.1", f"owner_{idx % 3}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=N_WRITERS) as pool:
        list(pool.map(upload_one, range(N_WRITERS)))

    db_path = _db_path(handler)
    with open(db_path, "r", encoding="utf-8") as f:
        final = json.load(f)
    assert len(final) == N_WRITERS, (
        f"save_upload lost {N_WRITERS - len(final)}/{N_WRITERS} entries under "
        f"concurrent writes. Expected {N_WRITERS} entries, got {len(final)}. "
        f"Keys: {sorted(final.keys())}"
    )


# ── partial-write recovery from .bak ──────────────────────────────────────
def test_partial_write_recovery_via_bak(tmp_path):
    """Torn uploads.json recovers from .bak."""
    handler = _make_handler(tmp_path)
    db_path = _db_path(handler)

    original = {
        f"owner:hash_{i}": _seed_entry("owner", f"hash_{i}", f"id_{i}")
        for i in range(3)
    }
    handler._atomic_write_json(db_path, original)
    handler._atomic_write_json(db_path, {"latest": True})
    assert os.path.exists(db_path + ".bak"), (
        "Production _atomic_write_json must create a .bak sibling on subsequent writes."
    )

    _truncate_without_newer_mtime(db_path)

    recovered = handler._load_upload_index()
    missing = [k for k in original if k not in recovered]
    assert not missing, (
        f"Partial-write recovery FAILED: {len(missing)} entries were lost. "
        f"Recovered keys: {sorted(recovered)}."
    )
