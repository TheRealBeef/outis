"""Pages of the removed Notes window (``Notes/``) move into the wiki, once.

Few open notes -> ``Inbox/`` (filed nightly); archived ones, and all when more than NOTES_RETIRED_INBOX_MAX ->
``Old notes/``. Every move is a ``bulk_move`` run (links follow, Undo in Activity). Done stamp per owner in
``NOTES_RETIRED_FILE``: a later folder named Notes is the user's own.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.jsonutil import loads_or
from core.json_store import read_json, write_json
from src import constants as C

logger = logging.getLogger(__name__)


def _notes_by_owner() -> Dict[Optional[str], List[Tuple[str, bool]]]:
    """{vault owner: [(path, archived)]} of indexed pages under Notes/."""
    from core.database import VaultPage
    from src.vault import store as vs
    out: Dict[Optional[str], List[Tuple[str, bool]]] = {}
    sess = vs._default_session()
    try:
        rows = sess.query(VaultPage.owner, VaultPage.path, VaultPage.frontmatter).filter(
            VaultPage.path.like(f"{C.LEGACY_NOTES_FOLDER}/%")).order_by(VaultPage.path).all()
    finally:
        sess.close()
    for owner, path, fm in rows:
        out.setdefault(owner, []).append((path, bool((loads_or(fm, {}) or {}).get("archived"))))
    return out


def _marks_to_wiki() -> None:
    """Trust marks kept under the old store name."""
    from core.database import SessionLocal, TrustMark
    with SessionLocal() as db:
        db.query(TrustMark).filter(TrustMark.store == "notes").update({"store": "wiki"}, synchronize_session=False)
        db.commit()


def _move(owner, paths: List[str], folder: str) -> Tuple[List[str], int]:
    """(run ids, pages that stayed)."""
    from src.data import bulk_tidy
    runs, left = [], 0
    for i in range(0, len(paths), C.BULK_TIDY_MAX_ITEMS):
        got = bulk_tidy.wiki_bulk_move(owner, {"paths": paths[i:i + C.BULK_TIDY_MAX_ITEMS], "to_folder": folder,
                                               "new_folder": True})
        report = got.get("bulk_report") or {}
        left += len(report.get("skipped") or [])
        if report.get("changed"):
            runs.append(report.get("run_id"))
    return runs, left


def apply() -> Dict[str, Any]:
    from src.vault import store as vs
    state = read_json(Path(C.NOTES_RETIRED_FILE)) or {}
    if state.get("done") or not vs.enabled():
        return state
    _marks_to_wiki()
    owners = state.setdefault("owners", {})
    for owner, pages in _notes_by_owner().items():
        live = [p for p, archived in pages if not archived]
        aside = [p for p, archived in pages if archived]
        if len(live) > C.NOTES_RETIRED_INBOX_MAX:
            live, aside = [], live + aside
        entry = owners.setdefault(owner or "", {"runs": [], "left": 0})
        entry["left"] = 0
        for paths, folder in ((live, C.VAULT_INBOX_FOLDER), (aside, C.NOTES_RETIRED_FOLDER)):
            runs, left = _move(owner, paths, folder) if paths else ([], 0)
            entry["runs"] += runs
            entry["left"] += left
        root = vs.owner_root(owner) / C.LEGACY_NOTES_FOLDER
        if root.is_dir() and not any(root.iterdir()):
            root.rmdir()
        logger.info("Old notes: %d moved into the wiki, %d stayed in %s/", len(pages) - entry["left"],
                    entry["left"], C.LEGACY_NOTES_FOLDER)
        write_json(Path(C.NOTES_RETIRED_FILE), state)
    state["done"] = True
    write_json(Path(C.NOTES_RETIRED_FILE), state)
    return state


async def startup_loop() -> None:
    """After startup (vault scan first); a failure is retried."""
    await asyncio.sleep(C.KNOWLEDGE_MIGRATION_START_DELAY_SECONDS)
    for _ in range(3):
        try:
            await asyncio.to_thread(apply)
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Old notes not moved yet (retry in %ss): %s", C.KNOWLEDGE_MIGRATION_RETRY_SECONDS, exc)
        await asyncio.sleep(C.KNOWLEDGE_MIGRATION_RETRY_SECONDS)
