"""core.atomic_io durability and crash safety."""
import importlib.util
import json
import threading
from pathlib import Path

import pytest
from tests.helpers.paths import REPO_ROOT as ROOT

ATOMIC_IO_PATH = ROOT / "core" / "atomic_io.py"
_spec = importlib.util.spec_from_file_location("_atomic_io_under_test", ATOMIC_IO_PATH)
atomic_io = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(atomic_io)

atomic_write_json = atomic_io.atomic_write_json


def _tmp_siblings(directory: Path, name: str) -> list:
    """Return any ``<name>.tmp.*`` files the helpers may have left behind."""
    return list(directory.glob(f"{name}.tmp.*"))


def test_atomic_write_json_concurrent_writers_do_not_collide(tmp_path):
    # same process: PID tmp suffix would collide
    target = tmp_path / "settings.json"
    orig_dump = json.dump
    barrier = threading.Barrier(2)
    errors = []

    def slow_dump(obj, fp, **kwargs):
        orig_dump(obj, fp, **kwargs)
        fp.flush()
        barrier.wait()

    def write(payload):
        try:
            atomic_write_json(str(target), payload)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    json.dump = slow_dump
    try:
        t1 = threading.Thread(target=write, args=({"writer": "A"},))
        t2 = threading.Thread(target=write, args=({"writer": "B"},))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
    finally:
        json.dump = orig_dump

    assert errors == []
    assert json.loads(target.read_text(encoding="utf-8"))["writer"] in ("A", "B")


def test_atomic_write_json_preserves_target_when_replace_fails(tmp_path, monkeypatch):
    target = tmp_path / "data.json"
    atomic_write_json(str(target), {"existing": "value"})
    before = target.read_text(encoding="utf-8")

    def boom(src, dst):
        raise PermissionError("replace failed")

    monkeypatch.setattr(atomic_io.os, "replace", boom)

    with pytest.raises(PermissionError, match="replace failed"):
        atomic_write_json(str(target), {"new": "content"})

    assert target.read_text(encoding="utf-8") == before
    assert _tmp_siblings(tmp_path, "data.json") == []
