"""MOC (map of contents) pages (1.12).

A MOC is a page with frontmatter ``moc: true`` (set explicitly, never inferred). Its file stays thin: headings
and ``- [[Page]] - context`` lines. Reads, the search index and the wiki viewers see each linked page's
outline line after its line (description + outline + updated date, ``src/vault/outline.py``; trusted pages
only), computed live from the page, never its values; the file is never rewritten with them. The index
re-embeds a MOC when a page it links changes its line.
"""
from __future__ import annotations

import logging
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
LINE_MARK = " | outline: "
_SEEN: Dict[Tuple[str, str], str] = {}
_PENDING = "moc_pending"
_CACHE = "moc_cache"


def is_moc(fm: Optional[Dict[str, Any]]) -> bool:
    value = (fm or {}).get(C.VAULT_MOC_KEY)
    return value is True or str(value).strip().lower() == "true"


def live(fm: Optional[Dict[str, Any]]) -> bool:
    return is_moc(fm)


def _rows(sess, owner):
    from core.database import VaultPage
    from src.vault import store as vs
    return vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).all()


def _page_line(root, row) -> str:
    from src.vault import outline, store as vs
    try:
        text = vs.confine(root, row.path).read_text(encoding="utf-8", errors="replace")
    except (OSError, vs.VaultError):
        return ""
    fm_text, body = vs.split_frontmatter(text)
    return outline.line(vs.parse_frontmatter(fm_text), body, row.mtime_ns)


def line_outlines(sess, owner, body: str, source: str = "") -> Dict[int, Tuple[str, str]]:
    """{line index: (link target as written, outline line)} for each list line's first page link (trusted
    targets)."""
    from src.vault import store as vs, trust as vault_trust
    plain = vs._without_code(body or "")
    wanted: Dict[int, str] = {}
    for i, line in enumerate(plain[:C.VAULT_MOC_EXPAND_LINES * 4]):
        if len(wanted) >= C.VAULT_MOC_EXPAND_LINES or not _ITEM.match(line):
            continue
        links = [ln for ln in vs.parse_links(line) if ln["kind"] == "link"]
        if links:
            wanted[i] = links[0]["target"]
    if not wanted:
        return {}
    cache = sess.info.get(_CACHE)
    c = cache.setdefault(str(owner or ""), {}) if cache is not None else {}
    if "rows" not in c:
        rows = _rows(sess, owner)
        c["index"] = vs.PageIndex([(r.id, r.path, loads_or(r.aliases, [])) for r in rows])
        c["by_id"], c["levels"], c["lines"] = {r.id: r for r in rows}, {}, {}
        c["rows"] = rows
    index, by_id, levels, lines = c["index"], c["by_id"], c["levels"], c["lines"]
    targets = {i: vs.resolve_target(t, index, source) for i, t in wanted.items()}
    picked = [by_id[pid] for pid in set(targets.values()) if pid in by_id and pid not in levels]
    if picked:
        try:
            levels.update(vault_trust.page_levels(sess, owner, picked, commit=False))
        except Exception as exc:
            logger.debug("moc: trust levels failed: %s", exc)
    root = vs.owner_root(owner)
    out: Dict[int, Tuple[str, str]] = {}
    for i, pid in targets.items():
        row = by_id.get(pid) if pid else None
        if row is None or not vault_trust.is_trusted(levels.get(row.id)):
            continue
        if row.id not in lines:
            lines[row.id] = _page_line(root, row)
        if lines[row.id]:
            out[i] = (wanted[i], lines[row.id])
    return out


def expand(sess, owner, body: str, source: str = "") -> str:
    """``body`` with ``LINE_MARK`` + outline line after each list line's first page link (trusted targets)."""
    from src.trust.prompt_security import neutralize_text
    found = line_outlines(sess, owner, body, source)
    if not found:
        return body
    lines = (body or "").split("\n")
    for i, (_target, text) in found.items():
        lines[i] = lines[i].rstrip() + LINE_MARK + neutralize_text(text)
    return "\n".join(lines)


def link_outlines(sess, owner, body: str, source: str = "") -> Dict[str, str]:
    """{lower-cased link target: outline line} for the wiki viewers' read-only line decoration."""
    return {t.strip().lower(): s for t, s in line_outlines(sess, owner, body, source).values()}


def line_changed(owner, page_id: str, fm: Dict[str, Any], body: str, mtime_ns: Optional[int],
                 content_changed: bool) -> bool:
    """True when the page's MOC line differs from the one last indexed (unknown: when its content changed)."""
    from src.vault import outline
    key = (str(owner or ""), page_id)
    new = outline.line(fm, body, mtime_ns)
    old = _SEEN.get(key)
    _SEEN[key] = new
    return content_changed if old is None else old != new


def expand_page(owner, rel: str, body: str) -> str:
    """Expanded view of one MOC page for ``find_wiki read``."""
    from src.vault import store as vs
    sess = vs._default_session()
    try:
        return expand(sess, owner, body, rel)
    finally:
        sess.close()


def _linking(sess, owner, page_id: str, stem: str = "") -> set:
    from sqlalchemy import func
    from core.database import VaultLink
    from src.vault import store as vs
    q = vs._owner_filter(sess.query(VaultLink.src_id), VaultLink.owner, owner)
    ids = {r[0] for r in q.filter(VaultLink.target_id == page_id).all()}
    if stem:
        ids |= {r[0] for r in q.filter(func.lower(VaultLink.target) == stem.lower()).all()}
    ids.discard(page_id)
    return ids


def _reindex(sess, owner, ids) -> int:
    """Re-index the MOC pages among ``ids`` (one shared row / outline cache)."""
    from core.database import VaultPage
    from src.vault import search as vault_search, store as vs
    root = vs.owner_root(owner)
    done = 0
    own = _CACHE not in sess.info
    if own:
        sess.info[_CACHE] = {}
    try:
        for pid in sorted(ids):
            row = sess.get(VaultPage, pid)
            if row is None:
                continue
            try:
                fm = loads_or(row.frontmatter, {})
            except ValueError:
                continue
            if not is_moc(fm):
                continue
            try:
                text = vs.confine(root, row.path).read_text(encoding="utf-8", errors="replace")
            except (OSError, vs.VaultError):
                continue
            vault_search.index_from_row(sess, owner, row, vs.split_frontmatter(text)[1])
            done += 1
    finally:
        if own:
            sess.info.pop(_CACHE, None)
    return done


def reindex_linking(sess, owner, page_id: str, stem: str = "") -> int:
    """Re-index the MOC pages that link ``page_id`` (its line changed). Returns MOCs re-indexed; inside
    a pass (``begin_pass``) it only notes the page (0)."""
    pending = sess.info.get(_PENDING)
    if pending is not None:
        pending[(str(owner or ""), page_id)] = (owner, stem)
        return 0
    return _reindex(sess, owner, _linking(sess, owner, page_id, stem))


def begin_pass(sess) -> bool:
    """Start a bulk pass on ``sess`` (scan, link rewrites): ``reindex_linking`` only notes pages until
    ``end_pass``. False: a pass is already open (the outer one flushes)."""
    if _PENDING in sess.info:
        return False
    sess.info[_PENDING] = {}
    return True


def end_pass(sess, flush: bool = True) -> int:
    """Close the pass: each MOC linking a noted page re-indexed once. Returns MOCs re-indexed."""
    pending = sess.info.pop(_PENDING, None) or {}
    if not flush:
        return 0
    by_owner: Dict[str, Tuple[Any, set]] = {}
    done = 0
    try:
        sess.flush()
        for (key, pid), (owner, stem) in pending.items():
            by_owner.setdefault(key, (owner, set()))[1].update(_linking(sess, owner, pid, stem))
        for owner, ids in by_owner.values():
            done += _reindex(sess, owner, ids)
    except Exception as exc:
        logger.debug("MOC reindex after bulk pass failed: %s", exc)
    return done


@contextmanager
def deferred(sess):
    """``begin_pass`` / ``end_pass`` around a block (an error drops the noted pages)."""
    if not begin_pass(sess):
        yield
        return
    try:
        yield
    except BaseException:
        end_pass(sess, flush=False)
        raise
    end_pass(sess)


def stem(path: str) -> str:
    return Path(str(path or "")).stem
