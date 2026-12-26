"""Throwaway data dir and SQLite DB for Data page tests."""
from __future__ import annotations

import hashlib
import os
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def data_env(tmp_path, monkeypatch):
    from src import constants
    from src.data import registry as data_registry
    from src.settings import store as settings
    from tests.helpers.database import isolated_session_database
    import src.settings.routes.prefs as prefs
    base = tmp_path / "data"
    base.mkdir()
    old = os.path.realpath(constants.DATA_DIR)
    for name, value in data_registry.data_dir_constants().items():
        rel = os.path.relpath(os.path.realpath(value), old)
        monkeypatch.setattr(constants, name, str(base / rel))
    monkeypatch.setattr(constants, "DATA_DIR", str(base))
    monkeypatch.setattr(constants, "VAULT_DIR", str(base / "vault"))
    monkeypatch.setattr(constants, "VAULT_HISTORY_DIR", str(base / "vault_history"))
    monkeypatch.setattr(settings, "SETTINGS_FILE", constants.SETTINGS_FILE)
    monkeypatch.setattr(prefs, "PREFS_FILE", constants.USER_PREFS_FILE)
    monkeypatch.setenv("OUTIS_MANUAL", "0")
    settings._invalidate_caches()
    from src.vault.manual import installer as manual_installer
    manual_installer.reset_cache()
    from src.data import backups as data_backups
    monkeypatch.setattr(data_backups, "_job", None)
    from src.research import pipeline as research_pipeline
    monkeypatch.setattr(research_pipeline, "_runs", {})
    monkeypatch.setattr(research_pipeline, "_handler", None)
    with isolated_session_database(tmp_path) as (manager, database):
        yield base, manager, database
    settings._invalidate_caches()


def tree_hashes(root: Path, *, skip=()) -> dict:
    """{posix rel: sha256} of the regular files under ``root``."""
    out = {}
    root = Path(root)
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            rel = path.relative_to(root).as_posix()
            if any(rel == s or rel.startswith(s + "/") for s in skip):
                continue
            out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out
