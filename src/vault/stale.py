"""Wiki page review fields and staleness (knowledge.md "Wiki review")."""
from __future__ import annotations

from functools import lru_cache
import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from src import constants as C
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

# page review frontmatter (knowledge.md "Wiki review"); due = reviewed + review_every, never stored
REVIEWED = "reviewed"
EVERY = "review_every"
STATE = "review"
NOTE = "review_note"
TODO = "todo"
HASH = "reviewed_hash"
SOURCE_HASH = "source_hash"
FIELDS = (REVIEWED, EVERY, STATE, NOTE, TODO, HASH, SOURCE_HASH)


def user_tz():
    """The user's zone (core/timefmt.py: request, else stored device zone, else server)."""
    from core.timefmt import user_zone
    return user_zone()


def _today(now: Optional[float] = None) -> str:
    """Review dates are the user's date, like daily notes (not UTC)."""
    return datetime.fromtimestamp(time.time() if now is None else now, tz=user_tz()).strftime("%Y-%m-%d")


def _day(value: Any) -> Optional[str]:
    """``YYYY-MM-DD`` of date / ISO value, or None."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value or "").strip()[:10]
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return None
    return text


def _skipped_folders() -> tuple:
    return tuple(C.VAULT_INTERNAL_FOLDERS) + (C.SYSTEM_REVIEW_FOLDER, C.VAULT_ATTACHMENTS_FOLDER,
                                             C.VAULT_TRASH_FOLDER)


def _profile_page(low: str) -> bool:
    """User page (Profile/, not the Rules page): re-looked like any page. Project pages live in ordinary folders."""
    folder = C.VAULT_PROFILE_FOLDER.casefold()
    if not low.startswith(folder + "/") or not low.endswith(".md"):
        return False
    rest = low[len(folder) + 1:]
    return "/" not in rest and rest != f"{C.VAULT_RULES_PAGE.casefold()}.md"


@lru_cache(maxsize=8)
def _skip_keys(folders: tuple) -> tuple:
    """casefolded (folder, prefix) pairs, once (review / tree call ``tracked`` per page)."""
    keys = tuple((f.casefold(), f.casefold().rstrip("/") + "/") for f in folders)
    return keys, frozenset(f.split("/", 1)[0] for f, _pre in keys)


def tracked(rel: str, fm: Optional[Dict[str, Any]] = None) -> bool:
    rel = str(rel or "").replace("\\", "/").lstrip("/")
    low = rel.casefold()
    keys, tops = _skip_keys(_skipped_folders())
    if (low.split("/", 1)[0] in tops and not _profile_page(low)
            and any(low == f or low.startswith(pre) for f, pre in keys)):
        return False
    return str((fm or {}).get("status") or "").strip().lower() != "archived"


def body_hash(body: Any) -> str:
    """Hash of a page body, trailing spaces and blank edges ignored."""
    import hashlib
    text = "\n".join(line.rstrip() for line in str(body or "").strip().splitlines())
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def every_of(fm: Optional[Dict[str, Any]]) -> str:
    """``review_every`` when valid, else ""."""
    value = str((fm or {}).get(EVERY) or "").strip().lower()
    return value if value in C.VAULT_REVIEW_EVERY else ""


def reviewed_on(fm: Optional[Dict[str, Any]]) -> str:
    return _day((fm or {}).get(REVIEWED)) or ""


def state_of(fm: Optional[Dict[str, Any]]) -> str:
    value = str((fm or {}).get(STATE) or "").strip().lower()
    return value if value in C.VAULT_REVIEW_STATES else ""


def todos(fm: Optional[Dict[str, Any]]) -> List[str]:
    raw = (fm or {}).get(TODO)
    if isinstance(raw, str):
        raw = [raw] if raw.strip() else []
    if not isinstance(raw, (list, tuple)):
        return []
    return [" ".join(str(t).split())[:C.VAULT_REVIEW_TODO_CHARS] for t in raw if str(t or "").strip()]


def review_date(fm: Optional[Dict[str, Any]], rel: str, page_date: str = "") -> str:
    """Next review (reviewed + review_every, YYYY-MM-DD) or "" (not reviewed, never, untracked)."""
    fm = fm or {}
    return due_of(fm) if tracked(rel, fm) else ""


def due_of(fm: Optional[Dict[str, Any]]) -> str:
    """reviewed + review_every, whatever the page's folder or status; "" = not reviewed or never."""
    done = reviewed_on(fm)
    if not done:
        return ""
    from src.organise.config import review_days
    own = every_of(fm)
    days = C.VAULT_REVIEW_EVERY[own] if own else review_days()
    if not days:
        return ""
    return (date.fromisoformat(done) + timedelta(days=days)).isoformat()


def stale_since(fm: Optional[Dict[str, Any]], rel: str, page_date: str = "",
                now: Optional[float] = None) -> str:
    """Date the page's review came due, or ""."""
    due = review_date(fm, rel, page_date)
    return due if due and due <= _today(now) else ""


def review_props(fm: Optional[Dict[str, Any]], body: Any, now: Optional[float] = None,
                 every: Any = None) -> Dict[str, Any]:
    """Frontmatter of a review done at ``now``: reviewed today, the body's hash, its own rhythm (given or
    kept; none = setting ``organise_review_days``)."""
    rhythm = str(every or "").strip().lower()
    if rhythm not in C.VAULT_REVIEW_EVERY:
        rhythm = every_of(fm)
    return {REVIEWED: _today(now), HASH: body_hash(body), **({EVERY: rhythm} if rhythm else {})}


def every_label(every: str) -> str:
    """Rhythm for people and the model: ``year``, or the default as ``90 days``."""
    from src.organise.config import review_days
    days = review_days()
    return every or (f"{days} days" if days else "never")


def label(since: str) -> str:
    return f"review due since {since}" if since else ""


def outside_sourced(level: Any) -> bool:
    """Outside text = untrusted history level; frontmatter ``source`` is display only."""
    from src.vault.trust import is_trusted
    return not is_trusted(level)


def row_date(page) -> str:
    """``vault_pages`` row file date (YYYY-MM-DD) or ""."""
    try:
        if page.mtime_ns:
            return datetime.fromtimestamp(page.mtime_ns / 1e9, tz=timezone.utc).date().isoformat()
    except Exception:
        pass
    return ""


def row_stale(page, fm: Optional[Dict[str, Any]] = None, now: Optional[float] = None) -> str:
    """``stale_since`` of ``vault_pages`` row (``fm`` = parsed frontmatter)."""
    if fm is None:
        try:
            fm = loads_or(page.frontmatter, {})
        except (TypeError, ValueError):
            fm = {}
    return stale_since(fm, page.path, row_date(page), now)


def changed_since_look(owner, page, fm: Dict[str, Any]) -> str:
    """Date a reviewed page without a rhythm of its own was changed after its review (body hash), or ""."""
    from src.vault import store as vs
    done, want = reviewed_on(fm), str(fm.get(HASH) or "").strip()
    if not done or not want or every_of(fm) or not tracked(page.path, fm):
        return ""
    day = _today((page.mtime_ns or 0) / 1e9)
    if day < done:
        return ""
    try:
        data = vs.confine(vs.owner_root(owner), page.path).read_bytes()
    except (OSError, vs.VaultError):
        return ""
    return day if body_hash(vs.split_frontmatter(data.decode("utf-8", errors="replace"))[1]) != want else ""


def stale_pages(owner, now: Optional[float] = None, *, changed: bool = False) -> List[Dict[str, Any]]:
    """Owner's review-due pages, oldest due first. ``changed``: also pages changed since their review (row
    ``changed`` True)."""
    from pathlib import Path

    from core.database import VaultPage
    from src.vault import store as vs
    from src.vault import trust as vault_trust
    if not vs.enabled():
        return []
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner or None).all()
        found = []
        for p in rows:
            try:
                fm = loads_or(p.frontmatter, {})
            except (TypeError, ValueError):
                fm = {}
            since = row_stale(p, fm, now)
            moved = "" if since or not changed else changed_since_look(owner or None, p, fm)
            if since or moved:
                found.append((p, fm, since or moved, bool(moved)))
        levels = vault_trust.page_levels(sess, owner or None, [p for p, *_rest in found]) if found else {}
    finally:
        sess.close()
    out = []
    for p, fm, since, moved in sorted(found, key=lambda t: (t[2], t[0].path.lower())):
        level = levels.get(p.id, vault_trust.UNKNOWN)
        out.append({"id": p.id, "path": p.path, "title": Path(p.path).stem,
                    "since": since, "trust": level,
                    "source": str(fm.get("source") or ""), "source_url": str(fm.get("source_url") or ""),
                    "outside": outside_sourced(level), "changed": moved})
    return out
