"""Wiki and Notes "New" = seen lists ``wiki`` and ``notes`` (core/seen.py).

Both read vault history (``vault_versions``): a page is listed when a counted version (not internal-only, not the
pre-change baseline) landed after ``since``; ``at`` = that version's time. Your own writes (author ``user`` /
``external``, or a write you started: import, share) are marked seen as written. Someone else's write to a page
that existed when you looked is "Changed": the version you last saw (before the cutoff, or your own last write)
is stored as the mark, so the diff shows what they changed. ``history_items`` is shared with Skills.
"""
from __future__ import annotations

import hashlib
import logging
import re
from pathlib import PurePosixPath
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional

from core import seen
from core.lru import LRU, MISSING
from src import constants as C

logger = logging.getLogger(__name__)

WIKI_LIST = "wiki"
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_SNAPS = LRU(2000)


def _own(row) -> bool:
    return row["author"] in C.SEEN_OWN_AUTHORS or (row["reason"] or "") in C.SEEN_OWN_REASONS


def _counted(row) -> bool:
    """Content versions only: internal-only and bookkeeping writes (vault_history.bookkeeping) and the app's own
    trust checks are not news."""
    from src.vault import history as vault_history
    if row["op"] in vault_history.CHECK_OPS and not _own(row):
        return False
    return not row["internal"] and not row["kind"] and row["op"] not in ("baseline", "delete")


def body_snap(body: str) -> Dict[str, str]:
    """{body: first SEEN_BODY_CHARS (whole lines, comments dropped), digest: "N lines · hash"}."""
    clean = "\n".join(line.rstrip() for line in _COMMENT.sub("", body or "").strip().splitlines())
    kept, size = [], 0
    for line in clean.splitlines():
        if size + len(line) + 1 > C.SEEN_BODY_CHARS:
            break
        kept.append(line)
        size += len(line) + 1
    lines = len(clean.splitlines()) if clean else 0
    digest = hashlib.sha1(clean.encode("utf-8")).hexdigest()[:8]
    return {"body": "\n".join(kept), "digest": f"{lines} lines · {digest}"}


def page_snap(text: str, path: str) -> Dict[str, Any]:
    """Wiki page / note: title, tags, body digest + first lines."""
    from src.vault import store as vs
    fm_text, body = vs.split_frontmatter(text or "")
    fm = vs.parse_frontmatter(fm_text) if fm_text else {}
    title = str(fm.get("title") or "").strip() or PurePosixPath(path or "").stem
    raw = fm.get("tags") or []
    tags = [raw] if isinstance(raw, str) else [str(t) for t in raw if t not in (None, "")]
    tags = sorted({t.strip().lstrip("#") for t in tags + list(vs.inline_tags(body)) if str(t).strip()})
    return {"title": title, "tags": tags, **body_snap(body)}


def _read_current(owner: str, path: str) -> Optional[str]:
    from src.vault import store as vs
    try:
        file = vs.confine(vs.owner_root(owner or None), path)
        return file.read_text(encoding="utf-8", errors="replace") if file.is_file() else None
    except Exception:
        return None


def _read_version(owner_dir: str, page_id: str, row) -> Optional[str]:
    from src.vault import history as vault_history
    if not row["blob"]:
        return None
    data = vault_history._read_blob(owner_dir, page_id, row["blob"])
    return data.decode("utf-8", errors="replace") if data is not None else None


def _snap(key: str, owner_dir: str, page_id: str, row, text: Optional[str], path: str,
          snap_of: Callable[[str, str], Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    cache_key = (key, owner_dir, page_id, row["id"], row["hash"])
    hit = _SNAPS.get(cache_key, MISSING)
    if hit is not MISSING:
        return hit
    if text is None:
        return None
    try:
        snap = snap_of(text, path)
    except Exception:
        logger.debug("seen snap of %s failed", path, exc_info=True)
        return None
    return _SNAPS.put(cache_key, snap)


def _history_rows(owner_dir: str, since: float) -> Dict[str, List[Any]]:
    """{page_id: every version row, oldest first} of pages with a counted version after ``since``."""
    from src.vault import history as vault_history
    with vault_history._db() as conn:
        rows = conn.execute(
            "SELECT id, page_id, path, ts, author, op, reason, hash, blob, COALESCE(internal, 0) AS internal, kind "
            "FROM vault_versions WHERE owner_dir=? AND page_id IN (SELECT DISTINCT page_id FROM vault_versions "
            "WHERE owner_dir=? AND ts>? AND COALESCE(internal, 0)=0 AND kind IS NULL "
            "AND op NOT IN ('baseline', 'delete')) "
            "ORDER BY id", (owner_dir, owner_dir, float(since))).fetchall()
    out: Dict[str, List[Any]] = {}
    for r in rows:
        out.setdefault(r["page_id"], []).append(r)
    return out


def _pages(owner: str, ids: List[str]) -> Dict[str, Any]:
    from core.database import VaultPage
    from src.vault import store as vs
    out: Dict[str, Any] = {}
    sess = vs._default_session()
    try:
        for start in range(0, len(ids), 500):
            q = sess.query(VaultPage.id, VaultPage.path, VaultPage.frontmatter).filter(
                VaultPage.id.in_(ids[start:start + 500]))
            q = q.filter(VaultPage.owner == owner) if owner else q.filter(VaultPage.owner.is_(None))
            out.update({r.id: r for r in q.all()})
    finally:
        sess.close()
    return out


def _last_text(owner: str, owner_dir: str, page_id: str, path: str, rows: List[Any], at: int) -> Optional[str]:
    """Text of ``rows[at]`` (the page's newest counted version). Lists and views both compare this one: upkeep
    written after it never makes a read page differ."""
    text = None if at == len(rows) - 1 else _read_version(owner_dir, page_id, rows[at])
    return text if text is not None else _read_current(owner, path)


def _carried(page, rows: List[Any], item_id: str, marks: Dict[str, dict],
             select: Callable[[Any], Optional[str]]) -> Optional[tuple]:
    """(item id the page had before a move, when it got its id now), when the user's mark still sits there; None =
    nothing to carry."""
    stays: List[tuple] = []  # (item id, since), oldest first
    for r in rows:
        if not r["path"]:
            continue
        was = select(SimpleNamespace(id=page.id, path=r["path"], frontmatter=page.frontmatter))
        if was and (not stays or stays[-1][0] != was):
            stays.append((was, float(r["ts"]) if stays else 0.0))
    if not stays:
        return None
    if stays[-1][0] != item_id:
        stays.append((item_id, float(rows[-1]["ts"])))
    until = float("inf")
    for was, start in reversed(stays):
        mark = marks.get(was)
        if mark is not None and start <= mark["seen_at"] <= until:
            return (was, stays[-1][1]) if was != item_id else None
        until = start
    return None


def history_items(key: str, owner: Any, since: float, *, select: Callable[[Any], Optional[str]],
                  snap_of: Callable[[str, str], Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Seen items of vault pages ``select(page row) -> item id | None`` keeps; marks own writes / baselines."""
    from src.vault import store as vs
    owner = str(owner or "")
    owner_dir = vs.owner_dir_name(owner or None)
    history = _history_rows(owner_dir, since)
    if not history:
        return []
    pages = _pages(owner, list(history))
    marks = seen.marks_of(owner, key)
    moved: Dict[str, tuple] = {}
    items: List[Dict[str, Any]] = []
    quiet: List[Dict[str, Any]] = []
    for page_id, rows in history.items():
        page = pages.get(page_id)
        if page is None or rows[-1]["op"] == "delete":
            continue
        item_id = select(page)
        if not item_id:
            continue
        counted = [i for i, r in enumerate(rows) if _counted(r)]
        if not counted or rows[counted[-1]]["ts"] <= since:
            continue
        last = rows[counted[-1]]
        text = _last_text(owner, owner_dir, page_id, page.path, rows, counted[-1])
        snap = _snap(key, owner_dir, page_id, last, text, page.path, snap_of)
        if snap is None:
            continue
        item = {"id": item_id, "at": float(last["ts"]), "snap": snap}
        items.append(item)
        was = _carried(page, rows, item_id, marks, select)
        if was:
            moved[was[0]] = (item_id, was[1])
        if _own(last):
            quiet.append(item)
            continue
        base = next((r for r in reversed(rows[:counted[-1]])
                     if r["op"] != "delete" and r["blob"] and (r["ts"] <= since or _own(r) or r["op"] == "baseline")),
                    None)
        if base is None:
            continue
        mark = marks.get(was[0] if was else item_id)
        if mark is not None and mark["seen_at"] >= float(base["ts"]):
            continue
        old = _snap(key, owner_dir, page_id, base, _read_version(owner_dir, page_id, base), base["path"] or page.path,
                    snap_of)
        if old is not None:
            quiet.append({"id": item_id, "snap": old})
    if moved:
        seen.move_marks(owner, key, moved)
    if quiet:
        seen.put_marks(owner, key, quiet, since=since)
    return items


def _top(path: str) -> str:
    return str(path or "").replace("\\", "/").lstrip("/").split("/", 1)[0].casefold()


def _wiki_id(page) -> Optional[str]:
    """Library wiki pages (internal folders are other windows); id = page path (the kit's row id)."""
    internal = {str(f).casefold() for f in C.VAULT_INTERNAL_FOLDERS}
    path = str(page.path or "")
    if not path.lower().endswith(".md") or ("/" in path and _top(path) in internal):
        return None
    return path


def _wiki_provider(owner: str, since: float) -> List[Dict[str, Any]]:
    return history_items(WIKI_LIST, owner, since, select=_wiki_id, snap_of=page_snap)


def _last_counted(owner: str, owner_dir: str, pages: List[Any]) -> Dict[str, tuple]:
    """{page id: (time, text) of its newest counted version} (same rule as the providers)."""
    from src.vault import history as vault_history
    rows: Dict[str, List[Any]] = {}
    with vault_history._db() as conn:
        for start in range(0, len(pages), 500):
            part = [p.id for p in pages[start:start + 500]]
            for r in conn.execute(
                    "SELECT id, page_id, path, ts, author, op, reason, hash, blob, COALESCE(internal, 0) AS internal, "
                    f"kind FROM vault_versions WHERE owner_dir=? AND page_id IN ({','.join('?' * len(part))}) "
                    "ORDER BY id", (owner_dir, *part)).fetchall():
                rows.setdefault(r["page_id"], []).append(r)
    out: Dict[str, tuple] = {}
    for page in pages:
        mine = rows.get(page.id) or []
        at = next((i for i in range(len(mine) - 1, -1, -1) if _counted(mine[i])), None)
        if at is not None:
            out[page.id] = (float(mine[at]["ts"]), _last_text(owner, owner_dir, page.id, page.path, mine, at))
    return out


def _lookup(owner: Any, ids: List[str], *, by_path: bool,
            select: Callable[[Any], Optional[str]]) -> List[Dict[str, Any]]:
    """Views: pages as they are now (ids = paths)."""
    from core.database import VaultPage
    from src.vault import store as vs
    owner = str(owner or "")
    wanted = [str(i) for i in ids if i]
    sess = vs._default_session()
    try:
        col = VaultPage.path if by_path else VaultPage.id
        q = sess.query(VaultPage.id, VaultPage.path, VaultPage.frontmatter).filter(col.in_(wanted))
        q = q.filter(VaultPage.owner == owner) if owner else q.filter(VaultPage.owner.is_(None))
        pages = q.all()
    finally:
        sess.close()
    pages = [p for p in pages if select(p)]
    last = _last_counted(owner, vs.owner_dir_name(owner or None), pages)
    out = []
    for page in pages:
        at, text = last.get(page.id) or (None, None)
        current = _read_current(owner, page.path)
        if current is None:
            continue
        snap = page_snap(current if text is None else text, page.path)
        out.append({"id": select(page), "at": at, "snap": snap, "title": snap.get("title") or page.path})
    return out


def _wiki_lookup(owner: Any, ids: List[str]) -> List[Dict[str, Any]]:
    return _lookup(owner, ids, by_path=True, select=_wiki_id)


def register() -> None:
    seen.register_list(WIKI_LIST, _wiki_provider, area="wiki", lookup=_wiki_lookup)


register()
