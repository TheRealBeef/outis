"""Notebook page trust, from history.

Levels: ``user``, ``agent``, ``app``, ``untrusted:<why>``.
Frontmatter ``trust`` display only, never read.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

USER = "user"
AGENT = "agent"
APP = "app"
UNTRUSTED = "untrusted"
SYNCED = "untrusted:synced"
BASELINE = "untrusted:baseline"
AGENT_TAINTED = "untrusted:agent after outside content"
RESTORED = "untrusted:restored"
GENERATED = "untrusted:generated"
UNKNOWN = "untrusted:unknown"
OUTSIDE_AGENT = "untrusted:outside agent"
TRUSTED_LEVELS = frozenset({USER, AGENT, APP})
LEVELS = frozenset({USER, AGENT, APP, SYNCED, BASELINE, AGENT_TAINTED, RESTORED, GENERATED, UNKNOWN,
                    OUTSIDE_AGENT})

_CONTENT_OPS = ("create", "write", "external", "restore", "undo", "baseline", "move", "checked", "unchecked")


def author_source(author: Optional[str], op: Optional[str] = None) -> str:
    """History author for trust: ``user`` (incl. outside edits), ``agent``, ``restored`` or ``system``."""
    if op in ("restore", "undo") or author == "restored":
        return "restored"
    if author in ("user", "external"):
        return "user"
    if author == "agent":
        return "agent"
    return "system"


def _legacy(level: Optional[str], op: Optional[str] = None) -> Optional[str]:
    """Stored ``synced`` level under current rule."""
    if level == SYNCED:
        return BASELINE if op == "baseline" else USER
    return level


def is_trusted(level: Optional[str]) -> bool:
    return level in TRUSTED_LEVELS


def label(level: Optional[str]) -> str:
    """Model label: ``[user]``, ``[agent]``, ``[untrusted: synced]``."""
    level = level if level in LEVELS else UNKNOWN
    if level in TRUSTED_LEVELS:
        return f"[{level}]"
    return f"[untrusted: {level.split(':', 1)[1]}]"


def run_taint() -> Optional[bool]:
    """Has current run read outside content first-hand?  no run bound = app write = False."""
    try:
        from src.tools.impl.delegate import DELEGATE_RUN
        run = DELEGATE_RUN.get()
    except Exception:
        return None
    if not run:
        return False
    security = run.get("run_security")
    if security is not None:
        try:
            return bool(security.firsthand_outside_seen)
        except Exception:
            return None
    return bool(run.get("firsthand_outside"))


_OUTSIDE_SYSTEM_REASONS = frozenset({"import", "share"})


def level_for_write(who: Dict[str, Any], op: str, *, last: Any = None, digest: Optional[str] = None) -> str:
    """Recorded level for one history row (``who`` = actor)."""
    if op in ("restore", "undo") or who.get("op") in ("restore", "undo"):
        kept = who.get("restore_trust")
        return kept if kept in TRUSTED_LEVELS else RESTORED
    pinned = _legacy(who.get("trust"), op)
    if pinned in LEVELS:
        return pinned
    if op == "move" and last is not None:
        try:
            prev = last["trust"]
        except (KeyError, IndexError, TypeError):
            prev = None
        try:
            same_text = last["hash"] == digest
        except (KeyError, IndexError, TypeError):
            same_text = False
        if prev in LEVELS and same_text:
            return _legacy(prev)
    if op == "baseline":
        return BASELINE
    source = author_source(who.get("author") or "system", op)
    if source == "user":
        return USER
    if source == "agent":
        return AGENT if run_taint() is False else AGENT_TAINTED
    reason = str(who.get("reason") or "")
    job = str(who.get("job") or "")
    if reason in _OUTSIDE_SYSTEM_REASONS or job.startswith("research"):
        return GENERATED
    if reason.startswith("entity:"):
        try:
            from src.entities.context import trusted_source
            if not trusted_source(reason[len("entity:"):]):
                return GENERATED
        except Exception:
            return GENERATED
    return AGENT if run_taint() is False else AGENT_TAINTED


def _row_level(row) -> str:
    """History row level; pre-trust rows count by author."""
    try:
        stored = row["trust"]
    except (KeyError, IndexError):
        stored = None
    if stored in LEVELS:
        return _legacy(stored, row["op"])
    if row["op"] in ("restore", "undo"):
        return RESTORED
    if row["op"] == "baseline":
        return BASELINE
    source = author_source(row["author"], row["op"])
    if source == "user":
        return USER
    if source == "agent":
        return AGENT_TAINTED
    return GENERATED


def levels_from_history(owner, wanted: Dict[str, Optional[str]]) -> Dict[str, Optional[str]]:
    """``{page_id: level}`` from file hashes; None = no history row."""
    from src.vault import history as vault_history
    from src.vault import store as vs
    out: Dict[str, Optional[str]] = {pid: None for pid in wanted}
    hashes = {h for h in wanted.values() if h}
    if not hashes:
        return out
    owner_dir = vs.owner_dir_name(owner)
    try:
        with vault_history._db() as conn:
            hash_list = sorted(hashes)
            from core.database import in_chunks
            for part in in_chunks(hash_list):
                marks = ",".join("?" * len(part))
                rows = conn.execute(
                    f"SELECT id, page_id, hash, author, op, trust FROM vault_versions WHERE owner_dir=? "
                    f"AND hash IN ({marks}) AND op IN ({','.join('?' * len(_CONTENT_OPS))}) ORDER BY id DESC",
                    (owner_dir, *part, *_CONTENT_OPS)).fetchall()
                for row in rows:
                    pid = row["page_id"]
                    if pid in out and out[pid] is None and wanted.get(pid) == row["hash"]:
                        out[pid] = _row_level(row)
    except Exception as exc:
        logger.warning("Vault trust lookup failed: %s", exc)
    return out


def page_levels(sess, owner, pages: Iterable[Any], *, commit: bool = True) -> Dict[str, str]:  # noqa: ARG001
    """``{page_id: level}`` for rows: cache if text unchanged, else history."""
    pages = list(pages)
    out: Dict[str, str] = {}
    stale: Dict[str, Optional[str]] = {}
    for p in pages:
        cached = getattr(p, "trust", None)
        if cached in LEVELS and cached != SYNCED and getattr(p, "trust_hash", None) and p.trust_hash == p.hash:
            out[p.id] = cached
        else:
            stale[p.id] = p.hash
    if stale:
        found = levels_from_history(owner, stale)
        by_id = {p.id: p for p in pages}
        updates = []
        for pid, level in found.items():
            if level is None:
                out[pid] = UNKNOWN
                continue
            out[pid] = level
            row = by_id.get(pid)
            if row is not None and getattr(row, "hash", None):
                updates.append((pid, level, row.hash))
        if updates and commit:
            _save_cache(updates)
    return out


def _save_cache(updates: List[tuple]) -> None:
    """Write cached levels in own session."""
    from sqlalchemy import bindparam
    from core.database import VaultPage
    from src.vault import store as vs
    if not updates:
        return
    t = VaultPage.__table__
    stmt = (t.update().where(t.c.id == bindparam("p_id"), t.c.hash == bindparam("p_hash"))
            .values(trust=bindparam("p_level"), trust_hash=bindparam("p_hash")))
    sess = vs._default_session()
    try:
        sess.execute(stmt, [{"p_id": pid, "p_level": level, "p_hash": digest} for pid, level, digest in updates])
        sess.commit()
    except Exception as exc:
        logger.debug("Vault trust cache not saved: %s", exc)
        try:
            sess.rollback()
        except Exception:
            pass
    finally:
        sess.close()


def page_level(owner, page_id: str, file_hash: Optional[str]) -> str:
    """One page's level by current text (no cache)."""
    if not page_id or not file_hash:
        return UNKNOWN
    return levels_from_history(owner, {page_id: file_hash}).get(page_id) or UNKNOWN


def level_of_path(owner, rel: str) -> str:
    """Level of page at ``rel`` from current bytes."""
    from src.vault import store as vs
    try:
        data = vs.confine(vs.owner_root(owner), rel).read_bytes()
    except Exception:
        return UNKNOWN
    fm_text, _body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
    pid = str(vs.parse_frontmatter(fm_text).get("id") or "")
    return page_level(owner, pid, vs._hash(data))


def all_trusted(levels: Iterable[Optional[str]]) -> bool:
    """True only for non-empty, all-trusted levels."""
    levels = list(levels)
    return bool(levels) and all(is_trusted(level) for level in levels)


def least(levels: Iterable[Optional[str]]) -> str:
    """Least trusted level (any untrusted wins)."""
    levels: List[Optional[str]] = list(levels)
    for level in levels:
        if not is_trusted(level):
            return level if level in LEVELS else UNKNOWN
    if AGENT in levels:
        return AGENT
    return USER if levels else UNKNOWN
