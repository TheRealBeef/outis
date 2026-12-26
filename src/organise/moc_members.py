"""Nightly MOC membership. Structural, no model call.

A page in an MOC's folder (or a subfolder whose nearest MOC it is) that no MOC links gets a ``- [[Page]]`` line
under the MOC's ``## Other pages`` heading. Lines are only ever added; one undoable vault job per MOC. Ordinary
trusted pages only; the MOC itself must be trusted and not being edited (quiet window). Inbox/ has no MOC: its
pages wait for the nightly filing (``inbox_filing``) and are never listed from there.
"""
from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from src import constants as C
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)


def _folder(rel: str) -> str:
    return rel.rsplit("/", 1)[0] if "/" in rel else ""


def _home(rel: str, moc_folders: Dict[str, str]) -> Optional[str]:
    """Path of the MOC nearest ``rel`` by folder (same folder, else the closest parent; a vault-root MOC
    takes root pages only)."""
    folder = _folder(rel)
    if not folder:
        return moc_folders.get("")
    while folder:
        if folder in moc_folders:
            return moc_folders[folder]
        folder = _folder(folder)
    return None


def _in_inbox(rel: str) -> bool:
    top = rel.split("/", 1)[0] if "/" in rel else ""
    return top.casefold() == C.VAULT_INBOX_FOLDER.casefold()


def plan(owner) -> Dict[str, List[str]]:
    """{MOC path: [page titles to add]} (no writes)."""
    from core.database import VaultLink, VaultPage
    from src.organise import cards
    from src.vault import moc as vault_moc, store as vs, trust as vault_trust
    vo = cards._vault_owner(owner)
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, vo).all()
        fms: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            try:
                fms[r.id] = loads_or(r.frontmatter, {})
            except ValueError:
                fms[r.id] = {}
        mocs = sorted((r for r in rows if vault_moc.is_moc(fms[r.id]) and not cards._vault_skip(r.path, fms[r.id])
                       and not _in_inbox(r.path)),
                      key=lambda r: r.path.lower())
        if not mocs:
            return {}
        moc_folders: Dict[str, str] = {}
        for m in mocs:
            moc_folders.setdefault(_folder(m.path), m.path)
        moc_ids = {m.id for m in mocs}
        listed: set = set()
        names: set = set()
        for src_id, target_id, target in vs._owner_filter(
                sess.query(VaultLink.src_id, VaultLink.target_id, VaultLink.target), VaultLink.owner, vo).all():
            if src_id in moc_ids:
                if target_id:
                    listed.add(target_id)
                names.add(Path(str(target or "")).name.strip().lower())
        want: Dict[str, List[Any]] = {}
        for r in sorted(rows, key=lambda r: r.path.lower()):
            fm = fms[r.id]
            if r.id in moc_ids or r.id in listed or Path(r.path).stem.lower() in names or _in_inbox(r.path) \
                    or cards._vault_skip(r.path, fm) or str(fm.get("type") or "").strip().lower() in (
                        "entity", "plan", "manual", "prompt", "folder"):
                continue
            home = _home(r.path, moc_folders)
            if home:
                want.setdefault(home, []).append(r)
        try:
            levels = vault_trust.page_levels(sess, vo, [r for rs in want.values() for r in rs], commit=False)
        except Exception as exc:
            logger.debug("moc members: trust levels failed: %s", exc)
            return {}
        return {home: [Path(r.path).stem for r in rs if vault_trust.is_trusted(levels.get(r.id))]
                for home, rs in want.items()}
    finally:
        sess.close()


def run(owner, record: Optional[Dict[str, Any]] = None, *, now: Optional[float] = None) -> Dict[str, int]:
    """Add the missing lines; Undo steps and items go into ``record``. Returns {mocs, lines}."""
    from src.data import housekeeping_runs as hr
    from src.organise import cards, fold
    from src.vault import editor as vault_editor, history as vault_history, library
    out = {"mocs": 0, "lines": 0}
    vo = cards._vault_owner(owner)
    now = time.time() if now is None else now
    for path, titles in sorted(plan(owner).items()):
        titles = list(dict.fromkeys(titles))[:C.VAULT_MOC_ADD_MAX]
        if not titles:
            continue
        page = fold._writable(vo, path, now)
        if page is None:
            continue
        body = page["body"]
        for t in titles:
            body = library._with_rule(body, f"- [[{t}]]", C.VAULT_MOC_OTHER_HEADING)
        if body == page["body"]:
            continue
        job = "organise-moc-" + uuid.uuid4().hex[:12]
        try:
            with vault_history.actor("system", job=job, reason="organise: MOC lines", trust=page.get("trust")):
                vault_editor.save_page(vo, path, body=body, base_hash=page["hash"])
        except Exception as exc:
            logger.info("moc members: %s not written: %s", path, exc)
            continue
        out["mocs"] += 1
        out["lines"] += len(titles)
        if record is not None:
            record.setdefault("undo", []).append({"op": "vault_job", "owner": vo or "", "job": job})
            it = hr.item("listed", ", ".join(titles), after=path, kind="page")
            it["step"] = len(record["undo"]) - 1
            if len(record.setdefault("items", [])) < C.HOUSEKEEPING_RECORD_ITEMS:
                record["items"].append(it)
    return out
