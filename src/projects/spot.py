"""A project's wiki spot (chat.md "Projects").

Project knowledge lives in the wiki: folder ``<Category>/<Project>/``, whose folder note
``<Category>/<Project>/<Project>.md`` carries ``project: <pj-id>`` (the project's page: Goals, Rules,
Preferences, Notes, Related, live ``- Status:`` / ``- Next step:`` lines). ``Log.md`` beside it holds the dated
history (recaps, plan events, outside agents, the owner). Categories are ordinary wiki area folders; changing one
moves the whole folder (links follow, one Undo). The project row only remembers the last spot
(``projects.wiki_folder``). Deleting a project asks what happens to the folder (keep / archive / delete).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from src import constants as C
from src.projects import one_off

logger = logging.getLogger(__name__)

_LOG_LOCK = threading.RLock()


class SpotError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _vs():
    from src.vault import store as vs
    return vs


def _on() -> bool:
    try:
        return _vs().enabled()
    except Exception:
        return False


def _name(owner, pid: str) -> str:
    from src.projects import store as projects
    return projects.get(owner, pid, detail=False)["name"]


# ── paths ─────────────────────────────────────────────────────────────────

def page_path(owner, pid: str, *, create: bool = False) -> str:
    """The project's page (made when missing and ``create``); '' when none or the wiki is off."""
    from src.vault import library
    if not _on() or not pid:
        return ""
    rel = library.project_pages(owner).get(pid)
    if rel or not create:
        return rel or ""
    page = library.ensure_project_page(owner, pid, _name(owner, pid))
    return (page or {}).get("path") or ""


def spot_path(owner, pid: str, *, create: bool = False) -> str:
    """``<Category>/<Project>`` (no slashes at the ends); '' when none (``create``: made when missing). The one
    read path for a project's wiki folder."""
    rel = page_path(owner, pid, create=create)
    return rel.rsplit("/", 1)[0] if "/" in rel else ""


def log_rel(spot: str) -> str:
    """Where a new Log page is made."""
    return f"{spot}/{C.PROJECT_LOG_PAGE}.md" if spot else ""


def log_files(owner, spots: Iterable[str]) -> Dict[str, str]:
    """{spot: its Log page} for many spots: ``Log.md`` (any case), else the page there with ``type: log`` /
    ``format: Log``, else where one is made. One index query for all the spots without a ``Log.md``."""
    spots = [s for s in dict.fromkeys(spots) if s]
    out: Dict[str, str] = {}
    vs = _vs()
    try:
        root = vs.owner_root(owner or None)
    except Exception:
        return {s: log_rel(s) for s in spots}
    missing = []
    for spot in spots:
        try:
            hit = vs.case_variants(root, log_rel(spot))
        except Exception:
            hit = []
        if hit:
            out[spot] = hit[0]
        else:
            missing.append(spot)
    if missing:
        from core.database import VaultPage
        from core.jsonutil import loads_or
        sess = vs._default_session()
        try:
            rows = vs._owner_filter(sess.query(VaultPage.path, VaultPage.frontmatter), VaultPage.owner,
                                    owner or None).filter(VaultPage.frontmatter.like(f'%"{C.PROJECT_LOG_TYPE}"%')).all()
        except Exception:
            rows = []
        finally:
            sess.close()
        by_folder: Dict[str, str] = {}
        for path, fm in sorted(rows, key=lambda r: r[0] or ""):
            fm = loads_or(fm, {}) or {}
            if "/" in (path or "") and str(fm.get("type") or "") == C.PROJECT_LOG_TYPE \
                    and str(fm.get("format") or "") == C.PROJECT_LOG_FORMAT:
                by_folder.setdefault(path.rsplit("/", 1)[0].casefold(), path)
        for spot in missing:
            out[spot] = by_folder.get(spot.casefold()) or log_rel(spot)
    return out


def log_file(owner, spot: str) -> str:
    """The spot's Log page (``log_files``); '' without a spot."""
    return log_files(owner, [spot]).get(spot, "") if spot else ""


def log_path(owner, pid: str) -> str:
    return log_file(owner, spot_path(owner, pid))


def category(owner, pid: str) -> str:
    """Parent folder of the spot ('' = wiki root)."""
    return spot_path(owner, pid).rpartition("/")[0]


def _excluded_tops() -> set:
    from src.vault import structure
    out = {f.lower() for f in structure.internal_folders()}
    out |= {C.VAULT_INBOX_FOLDER.lower(), C.PROJECT_ARCHIVE_FOLDER.split("/", 1)[0].lower()}
    try:
        out.add(_vs().media_folder().split("/", 1)[0].lower())
    except Exception:
        pass
    return out


def _clean_category(value: Any) -> str:
    from src.vault import structure
    try:
        cat = structure.clean_folder(value)
    except structure.StructureError as exc:
        raise SpotError(str(exc))
    if cat.split("/", 1)[0].lower() in _excluded_tops():
        raise SpotError(f"{cat.split('/', 1)[0]}/ is filed by the app; pick an area folder for the project.")
    return cat


def categories(owner) -> List[Dict[str, Any]]:
    """Folders a project can sit in, with counts: ordinary area folders and their subfolders down to
    ``PROJECT_CATEGORY_DEPTH`` (nested categories such as ``Games/Skyrim``), project folders and what is inside
    them left out, plus categories in use. ``depth`` 1 = top level; ``pages`` = pages anywhere below."""
    from core.database import VaultPage
    from src.vault import library
    if not _on():
        return []
    vs = _vs()
    excluded = _excluded_tops()
    pages = library.project_pages(owner)
    spots = {rel.rsplit("/", 1)[0].lower() for rel in pages.values() if "/" in rel}

    def _in_spot(rel: str) -> bool:
        low = rel.lower()
        return any(low == s or low.startswith(s + "/") for s in spots)

    names: Dict[str, Dict[str, Any]] = {}

    def _add(rel: str) -> Dict[str, Any]:
        return names.setdefault(rel, {"name": rel, "depth": rel.count("/") + 1, "projects": 0, "pages": 0})
    try:
        root = vs.owner_root(owner or None)
        todo = [(d, d.name) for d in (sorted(root.iterdir()) if root.is_dir() else [])
                if d.name.lower() not in excluded]
        while todo:
            d, rel = todo.pop(0)
            if not d.is_dir() or d.is_symlink() or d.name.startswith(".") or _in_spot(rel):
                continue
            _add(rel)
            if rel.count("/") + 1 < C.PROJECT_CATEGORY_DEPTH:
                todo += [(c, f"{rel}/{c.name}") for c in sorted(d.iterdir())]
    except OSError:
        pass
    _add(C.PROJECT_DEFAULT_CATEGORY)
    for rel in pages.values():
        cat = rel.rsplit("/", 2)[0] if rel.count("/") >= 2 else ""
        if cat and cat.split("/", 1)[0].lower() not in excluded:
            _add(cat)["projects"] += 1
    sess = vs._default_session()
    try:
        for (path,) in vs._owner_filter(sess.query(VaultPage.path), VaultPage.owner, owner or None).all():
            parts = str(path or "").split("/")[:-1]
            for i in range(1, len(parts) + 1):
                hit = names.get("/".join(parts[:i]))
                if hit is not None:
                    hit["pages"] += 1
    finally:
        sess.close()
    return sorted(names.values(), key=lambda c: c["name"].lower())


def folder_line(owner) -> str:
    """The wiki's area folders with page counts, as one line for the agent; the deepest level left out while there
    are more than ``PROJECT_FOLDERS_SHOWN``; '' for a wiki with no pages in folders."""
    rows = categories(owner)
    if not any(r["pages"] for r in rows):
        return ""
    depth = max((r["depth"] for r in rows), default=0)
    shown = rows
    while len(shown) > C.PROJECT_FOLDERS_SHOWN and depth > 1:
        depth -= 1
        shown = [r for r in rows if r["depth"] <= depth]
    more = f" ({len(rows) - len(shown)} deeper folders not shown)" if len(shown) < len(rows) else ""
    return "; ".join(f"{r['name']} ({r['pages']} pages)" for r in shown) + more


def existing_folder(owner, rel: str) -> str:
    """``rel`` as it is spelled in the wiki, '' when there is no such folder."""
    vs = _vs()
    try:
        root = vs.owner_root(owner or None)
        real = vs.fold_folder(root, rel)
        return real if real and vs.confine(root, real).is_dir() else ""
    except Exception:
        return ""


def folders_named(owner, name: str) -> List[str]:
    """Ordinary wiki folders called ``name`` (case and punctuation aside), at any depth; app folders and
    projects' folders left out."""
    from src.vault import library, structure
    want = _norm(name)
    if not want or not _on():
        return []
    excluded = _excluded_tops()
    spots = [p.rsplit("/", 1)[0].casefold() for p in library.project_pages(owner).values()]
    out = []
    for rel in sorted(structure._walk_folders(_vs().owner_root(owner or None))):
        low = rel.casefold()
        if _norm(rel.rsplit("/", 1)[-1]) == want and low.split("/", 1)[0] not in excluded \
                and not any(low == s or low.startswith(s + "/") for s in spots):
            out.append(rel)
    return out


def add_category(owner, name: Any) -> Dict[str, Any]:
    from src.vault import structure
    cat = _clean_category(name)
    if not _on():
        raise SpotError("The wiki is off.", 409)
    try:
        structure.make_folder(owner or None, cat)
    except structure.StructureError as exc:
        if "exists" not in str(exc).lower():
            raise SpotError(str(exc))
    return {"name": cat}


# ── moving the spot ───────────────────────────────────────────────────────

def _job(kind: str) -> str:
    return f"project-{kind}-{uuid.uuid4().hex[:10]}"


def _actor(job: str, reason: str):
    """Caller's author kept (user route / agent turn), one job = one Undo."""
    from src.vault import history as vault_history
    cur = vault_history.current()
    return vault_history.actor(cur.get("author") or "system", session=cur.get("session"), job=job,
                               reason=reason, trust=cur.get("trust"))


def nested_with(owner, pid: str, folder: str, *, inside: bool = True, holding: bool = True) -> str:
    """Another live project's spot that ``folder`` is (``inside``) or holds (``holding``); '' when none."""
    from src.vault import library
    low = str(folder or "").strip("/").casefold()
    if not low:
        return ""
    for other, page in library.project_pages(owner).items():
        if other == pid or "/" not in page:
            continue
        s = page.rsplit("/", 1)[0].casefold()
        hit = (inside and (low == s or low.startswith(s + "/"))) or (holding and s.startswith(low + "/"))
        if hit and library._row_exists(owner, other):
            return page.rsplit("/", 1)[0]
    return ""


def _refuse_nested(owner, pid: str, folder: str, *, inside: bool = True, holding: bool = True) -> None:
    other = nested_with(owner, pid, folder, inside=inside, holding=holding)
    if other:
        raise SpotError(f"{folder}/ is inside or holds another project's folder ({other}/); a project's folder "
                        "never sits in another's.", 409)


def _move_spot(owner, pid: str, spot: str, dest: str, *, job: str, reason: str) -> Dict[str, Any]:
    from src.projects import store as projects
    from src.vault import structure
    try:
        with _actor(job, reason):
            got = structure.move_folder(owner or None, spot, dest)
    except structure.StructureError as exc:
        raise SpotError(str(exc), 409)
    projects.remember_spot(owner, pid, dest)
    return {"spot": dest, "moved": int(got.get("pages") or 0), "job": job,
            "relink_text": got.get("relink_text") or ""}


def _fold_page(owner, rel: str, into: str, job: str) -> None:
    """Page ``rel`` folded into page ``into`` (its missing lines added under the same headings), links to it
    repointed, then binned."""
    from src.projects import spot_move
    from src.vault import library
    vs = _vs()
    page = library._page_at(owner, rel)
    if page:
        sess = vs._default_session()
        try:
            with vs._LOCK:
                vs._rename_links(sess, owner or None, vs.owner_root(owner or None), page["id"],
                                 rel.rsplit("/", 1)[-1][:-3], into.rsplit("/", 1)[-1][:-3], old_rel=rel, new_rel=into)
                sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    spot_move._merge_into(owner, rel, into, job)


def _join(owner, pid: str, spot: str, dest: str, *, job: str, reason: str) -> Dict[str, Any]:
    """The project's folder folded into the existing folder ``dest``: pages and files move over (a taken name gets
    a number), its page and Log merge into the ones there, the empty folder goes. What ``dest`` holds stays. One
    ``job`` = one Undo; a failure puts everything back."""
    from src.projects import store as projects
    from src.vault import editor as vault_editor, history as vault_history, library, structure
    if dest.casefold().startswith(spot.casefold() + "/"):
        raise SpotError(f"{dest}/ is inside the project's own folder.", 409)
    vs = _vs()
    root = vs.owner_root(owner or None)
    own, note = library.project_pages(owner)[pid], structure.note_rel(dest)
    moved = 0
    try:
        with vs._LOCK, _actor(job, reason):
            with vault_history.actor("external", reason="changed outside Outis"):
                vs.scan_owner(owner or None)
            log, dest_log = log_file(owner, spot), log_file(owner, dest)
            fold = {}
            if library._page_pid(owner, note) is not None:
                fold[own] = note
            if (root / log).is_file() and (root / dest_log).is_file():
                fold[log] = dest_log
            files = [p for p in sorted((root / spot).rglob("*")) if p.is_file() and not p.is_symlink()
                     and not any(x.startswith(".") for x in p.relative_to(root).parts)]
            for path in sorted(files, key=lambda p: p.suffix.lower() != ".md"):
                rel = vs.rel_path(root, path)
                if rel in fold or not path.is_file():
                    continue
                folder = "/".join(x for x in (dest, rel[len(spot) + 1:].rpartition("/")[0]) if x)
                title = dest.rsplit("/", 1)[-1] if rel == own else None
                vault_editor.move_page(owner or None, rel, folder=folder, title=title, special=True)
                moved += 1
            if own in fold:
                props = {"project": pid}
                summary = (library._page_fm(owner, own) or {}).get("summary")
                if summary and not (library._page_fm(owner, note) or {}).get("summary"):
                    props["summary"] = summary
                library.set_props(owner, note, props, remove=[C.PROJECT_FORMER_KEY])
            for rel, into in fold.items():
                _fold_page(owner, rel, into, job)
                moved += 1
    except Exception as exc:
        logger.warning("Project %s: %s/ not joined into %s/", pid, spot, dest, exc_info=True)
        try:
            vault_history.undo(owner or None, job=job)
        except vault_history.HistoryError:
            pass
        raise SpotError(f"{spot}/ could not be joined into {dest}/, nothing changed: {exc}", 409)
    for d in sorted((p for p in (root / spot).rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)) + [root / spot]:
        try:
            d.rmdir()
        except OSError:
            pass
    projects.remember_spot(owner, pid, dest)
    return {"spot": dest, "moved": moved, "job": job, "joined": True, "relink_text": ""}


def set_category(owner, pid: str, value: Any) -> Dict[str, Any]:
    """Move the project's folder under category ``value`` (links follow; ``job`` = Undo). An ordinary folder of
    that name there already: the project joins it (``joined``)."""
    from src.vault import library
    if not _on():
        raise SpotError("The wiki is off.", 409)
    cat = _clean_category(value)
    name = _name(owner, pid)
    spot = spot_path(owner, pid, create=False)
    if not spot:
        folder = library.free_spot(owner, pid, name, cat)
        _refuse_nested(owner, pid, folder)
        page = library.ensure_project_page(owner, pid, name, folder=folder)
        return {"spot": (page or {}).get("path", "").rsplit("/", 1)[0], "moved": 0, "job": ""}
    if spot.rpartition("/")[0].lower() == cat.lower():
        return {"spot": spot, "moved": 0, "job": ""}
    dest = library.free_spot(owner, pid, spot.rsplit("/", 1)[-1], cat)
    _refuse_nested(owner, pid, dest)
    _refuse_nested(owner, pid, spot, inside=False)  # nested ones would be dragged along
    there = existing_folder(owner, dest)
    if there:
        return _join(owner, pid, spot, there, job=_job("category"), reason="project category")
    return _move_spot(owner, pid, spot, dest, job=_job("category"), reason="project category")


def ensure_spot(owner, pid: str, name: Optional[str] = None, category: Optional[str] = None) -> str:
    """The spot, made when missing (under ``category`` when given)."""
    from src.vault import library
    if not _on():
        return ""
    have = spot_path(owner, pid, create=False)
    if have:
        return have
    name = name or _name(owner, pid)
    folder = library.free_spot(owner, pid, name, _clean_category(category)) if category else None
    if folder:
        _refuse_nested(owner, pid, folder)
    page = library.ensure_project_page(owner, pid, name, folder=folder)
    return (page or {}).get("path", "").rsplit("/", 1)[0]


def check_folder(owner, pid: str, folder: Any) -> str:
    """Clean path of an existing wiki folder project ``pid`` ("" = a new one) may take over."""
    from src.vault import library, structure
    if not _on():
        raise SpotError("The wiki is off.", 409)
    try:
        spot = structure.clean_folder(folder)
    except structure.StructureError as exc:
        raise SpotError(str(exc))
    _clean_category(spot)
    there = existing_folder(owner, spot)
    if not there:
        raise SpotError(f"No folder {spot}/ in the wiki.", 404)
    spot = there
    other = library._page_pid(owner, structure.note_rel(spot))
    if other and other != pid and library._row_exists(owner, other):
        raise SpotError(f"{spot}/ is another project's folder.", 409)
    if not pid or spot_path(owner, pid, create=False).lower() != spot.lower():
        _refuse_nested(owner, pid, spot)
    return spot


def attach(owner, pid: str, folder: Any) -> Dict[str, Any]:
    """An existing wiki folder becomes the project's spot: its folder note gets ``project: <pid>`` (one is made
    when missing), and what the project's folder held so far moves in (``_join``). Refused while the folder is
    another live project's."""
    from src.vault import library, structure
    spot = check_folder(owner, pid, folder)
    have = spot_path(owner, pid, create=False)
    if have.lower() == spot.lower():
        return {"spot": have, "job": ""}
    job = _job("attach")
    if have:
        _refuse_nested(owner, pid, have, inside=False)
        return _join(owner, pid, have, spot, job=job, reason="project folder")
    note = structure.note_rel(spot)
    other = library._page_pid(owner, note)
    with _actor(job, "project folder"):
        if other is None:
            from src.vault import editor as vault_editor
            vault_editor.create_page(owner or None, spot, spot.rsplit("/", 1)[-1], library.project_body(),
                                     {"project": pid})
        else:
            library.set_props(owner, note, {"project": pid}, remove=[C.PROJECT_FORMER_KEY])
    from src.projects import store as projects
    projects.remember_spot(owner, pid, spot)
    return {"spot": spot, "job": job}


def apply_on_delete(owner, pid: str, how: str) -> Dict[str, Any]:
    """Project delete: its folder stays (``keep``), moves under ``PROJECT_ARCHIVE_FOLDER`` (``archive``) or goes
    to the wiki Trash (``delete``, restorable there)."""
    from src.vault import library
    if how not in C.PROJECT_WIKI_ON_DELETE:
        raise SpotError("wiki: keep, archive or delete.")
    spot = spot_path(owner, pid, create=False) if _on() else ""
    if how == "keep" or not spot:
        return {"wiki": "keep", "spot": spot}
    inner = nested_with(owner, pid, spot, inside=False)
    if inner:  # another live project's folder would go with it
        raise SpotError(f"{spot}/ holds another project's folder ({inner}/); move that project to another "
                        "category first, or keep the folder.", 409)
    if how == "archive":
        if spot.lower().startswith(C.PROJECT_ARCHIVE_FOLDER.lower() + "/"):
            return {"wiki": "archive", "spot": spot}
        dest = library.free_spot(owner, pid, spot.rsplit("/", 1)[-1], C.PROJECT_ARCHIVE_FOLDER)
        out = _move_spot(owner, pid, spot, dest, job=_job("archive"), reason="project deleted: folder archived")
        return {"wiki": "archive", **out}
    from src.vault import trash as vault_trash
    try:
        item = vault_trash.delete_folder(owner or None, spot, project_ok=pid)
    except vault_trash.VaultTrashError as exc:
        raise SpotError(str(exc), 409)
    return {"wiki": "delete", "spot": spot, "trash": item}


# ── log ───────────────────────────────────────────────────────────────────

_BULLET_RE = re.compile(r"^\s*[-*+]\s+")
_ENTRY_RE = re.compile(r"^\s*[-*+]\s+(\*{1,2})?(\d{4}-\d{2}-\d{2})(?(1)(?::\1|\1:?|:?)|:?)(?:\s+[–—-](?=\s))?\s*(.*)$")


@contextmanager
def wiki_refusals():
    """The wiki's refusals as SpotError: changed on disk = 409."""
    vs = _vs()
    try:
        yield
    except vs.VaultConflict as exc:
        raise SpotError("The page changed in the meantime; reload and try again.", 409) from exc
    except vs.VaultError as exc:
        raise SpotError(str(exc)) from exc


def _read(owner, rel: str) -> Optional[bytes]:
    try:
        path = _vs().confine(_vs().owner_root(owner or None), rel)
        return path.read_bytes() if path.is_file() else None
    except Exception:
        return None


def _indent(row: str) -> int:
    return len(row) - len(row.lstrip())


def _blocks(body: str) -> List[tuple]:
    """``(first row, row after the last, text)`` of each entry: a list item and the deeper-indented rows after it;
    items in fenced code skipped."""
    from src.vault import library
    rows, seen = body.split("\n"), library.vs_lines(body)
    out, i = [], 0
    while i < len(rows):
        if not seen[i] or not _BULLET_RE.match(rows[i]):
            i += 1
            continue
        end = i + 1
        for j in range(i + 1, len(rows)):
            if rows[j].strip():
                if _indent(rows[j]) <= _indent(rows[i]):
                    break
                end = j + 1
        out.append((i, end, "\n".join(r.rstrip() for r in rows[i:end])))
        i = end
    return out


def log_entries(owner, spot: str, *, rel: Optional[str] = None) -> List[str]:
    """Log entries in file order, each with its indented rows (``rel``: the Log page, known)."""
    from src.vault import library
    data = _read(owner, rel or log_file(owner, spot)) if spot else None
    if data is None:
        return []
    return [text for _a, _b, text in _blocks(library._split(data.decode("utf-8", errors="replace"))[1])]


def entries(owner, pid: str) -> List[str]:
    """``log_entries`` of a project, wherever its Log is."""
    return one_off.entries(owner, pid) if one_off.is_local(owner, pid) else log_entries(owner, spot_path(owner, pid))


def in_order(entries: Iterable[str]) -> List[str]:
    """Entries by day, then file order; an undated one stays with the entry before it."""
    day, keyed = "", []
    for e in entries:
        day = dated(e)[0] or day
        keyed.append((day, e))
    return [e for _day, e in sorted(keyed, key=lambda x: x[0])]


def log_tail(owner, spot: str, n: int = C.PROJECT_LOG_CONTEXT_LINES) -> str:
    """Newest ``n`` Log entries as text ('' when none)."""
    entries = in_order(log_entries(owner, spot))
    return "\n".join(entries[-n:]) if n > 0 else ""


def entry_dates(entries: Iterable[str]) -> List[str]:
    """``YYYY-MM-DD`` of each dated Log entry (the card's weekly bars)."""
    return [day for day, _words in map(dated, entries) if day]


def _day(when: Any) -> str:
    """``YYYY-MM-DD`` in the user's zone; unreadable / empty = today."""
    from core import timefmt
    if isinstance(when, date) and not isinstance(when, datetime):
        return when.isoformat()
    text = str(when or "").strip()
    if not isinstance(when, datetime) and re.match(r"^\d{4}-\d{2}-\d{2}$", text[:10]) and len(text) == 10:
        return text
    dt = timefmt.parse_iso(when) if when else None
    return (timefmt.to_user(dt).date() if dt else timefmt.user_today()).isoformat()


_CHAT_LINK_RE = re.compile(r"\s*\(\[chat\]\(#session-[^)]*\)\)")


def _norm(text: str) -> str:
    return re.sub(r"[\W_]+", " ", _CHAT_LINK_RE.sub("", str(text or ""))).strip().casefold()


def written(day: str, kind: str, words: str, tail: str = "") -> str:
    """The one shape of an entry; ``words`` may hold indented rows, ``tail`` (author, chat) ends the first."""
    first, sep, more = words.partition("\n")
    return f"- {day + ': ' if day else ''}{kind + ': ' if kind else ''}{first}{tail}{sep}{more}"


def entry_kind(kind: Any) -> str:
    return " ".join(str(kind or "").split())[:40]


def entry_line(text: Any, *, author: str = "user", kind: Optional[str] = None, when: Any = None,
               chat: Optional[str] = None, whole: bool = False) -> str:
    """``chat``: id of the chat it came from, linked at the end. ``whole``: not cut to ``PROJECT_LOG_LINE_CHARS``."""
    one = " ".join(str(text or "").split())
    if not one:
        raise SpotError("Write the entry.")
    from core.text_clip import clip
    one = one if whole else clip(one, C.PROJECT_LOG_LINE_CHARS)
    who = " ".join(str(author or "").split())[:80]
    tail = f" ({who})" if who and who.lower() != "user" else ""
    return written(_day(when), entry_kind(kind), one, tail + (f" ([chat](#session-{chat}))" if chat else ""))


def _slot(blocks: List[tuple], line: str, place: Optional[Dict[str, Any]]) -> Optional[int]:
    """Row where ``line`` goes; None = the end. ``place`` = where it was (``replace_line``), else by its day."""
    if place:
        at = place["at"] if isinstance(place.get("at"), int) else len(blocks)
        after = [(abs(n + 1 - at), b[1]) for n, b in enumerate(blocks) if place.get("prev") and b[2] == place["prev"]]
        if after:
            return min(after)[1]
        return blocks[at][0] if 0 <= at < len(blocks) else None
    day = dated(line)[0]
    days = [(dated(b[2])[0], b) for b in blocks]
    days = [(d, b) for d, b in days if d]
    if not day or all(d <= day for d, _b in days):
        return None
    before = [b for d, b in days if d <= day]
    return before[-1][1] if before else days[0][1][0]


def _placed(rows: List[str], line: str, place: Optional[Dict[str, Any]] = None) -> List[str]:
    """``rows`` with ``line`` put in; what is there keeps its order."""
    at, new = _slot(_blocks("\n".join(rows)), line, place), line.split("\n")
    if at is not None:
        return rows[:at] + new + rows[at:]
    end = len(rows)
    while end and not rows[end - 1].strip():
        end -= 1
    return rows[:end] + new + [""]


def _log_actor(owner, rel: str, exists: bool, trust: Optional[str] = None):
    """Who writes the Log and at which level: the caller's actor, else system / app; ``trust`` pins it. Never above the
    page's untrusted level."""
    from src.vault import history as vault_history, trust as vault_trust
    cur = vault_history.current()
    explicit = vault_history._ACTOR.get() is not None or cur.get("author") == "agent"
    pin = trust or (cur.get("trust") if explicit else vault_trust.APP)
    if exists:
        prev = vault_trust.level_of_path(owner or None, rel)
        if not vault_trust.is_trusted(prev) and (pin is None or vault_trust.is_trusted(pin)):
            pin = prev
    if explicit:
        return vault_history.actor(cur.get("author") or "system", session=cur.get("session"), job=cur.get("job"),
                                   reason=cur.get("reason") or "project log", trust=pin)
    return vault_history.actor("system", reason="project log", trust=pin)


def append_lines(owner, pid: str, lines: Iterable[str], *, skip_known: bool = False,
                 trust: Optional[str] = None, place: Optional[Dict[str, Any]] = None) -> List[str]:
    """Whole entries put into the Log by their day (the newest and undated ones at the end; ``place``: where one was;
    made with ``format: Log`` when missing). Under the caller's ``vault_history.actor`` when one is active, else
    system / app; ``trust`` pins this write's level (outside text). Never raises the page above its current untrusted
    level (only a direct edit of the page does). ``skip_known``: lines whose words are already in the Log (after the
    date) are left out. Returns the lines added."""
    from src.vault import editor as vault_editor, library
    lines = [ln for ln in lines if str(ln or "").strip()]
    if not lines:
        return []
    if one_off.is_local(owner, pid):
        return one_off.add_lines(owner, pid, lines, trust=trust, skip_known=skip_known, place=place)
    if not _on():
        raise SpotError("The wiki is off; the project log lives in it.", 409)
    with wiki_refusals():
        spot = ensure_spot(owner, pid)
        if not spot:
            raise SpotError("The project has no wiki folder.", 409)
        with _LOG_LOCK:
            rel = log_file(owner, spot)
            data = _read(owner, rel)
            if skip_known:
                known, fresh = {_norm(dated(ln)[1]) for ln in log_entries(owner, spot)}, []
                for ln in lines:
                    key = _norm(dated(ln)[1])
                    if key and key not in known:
                        known.add(key)
                        fresh.append(ln)
                lines = fresh
                if not lines:
                    return []
            rows = library._split(data.decode("utf-8", errors="replace"))[1].split("\n") if data is not None else []
            for ln in lines:
                rows = _placed(rows, ln, place)
            with _log_actor(owner, rel, data is not None, trust):
                if data is None:
                    vault_editor.create_page(owner or None, spot, C.PROJECT_LOG_PAGE, "\n".join(rows),
                                             {"format": C.PROJECT_LOG_FORMAT, "type": C.PROJECT_LOG_TYPE})
                else:
                    vault_editor.save_page(owner or None, rel, body="\n".join(rows), base_hash=_vs()._hash(data), view=False)
    try:
        from src.projects import store as projects
        projects.touch(pid)
    except Exception:
        pass
    return lines


def append_log(owner, pid: str, text: Any, *, author: str, kind: Optional[str] = None,
               when: Any = None, trust: Optional[str] = None, chat: Optional[str] = None, whole: bool = False) -> Dict[str, Any]:
    """One dated entry ``- YYYY-MM-DD: [<Kind>: ]<text> (<author>)`` in the project's Log
    (``author="user"`` not shown). The one Log writer for single entries; ``trust`` = level of outside text
    (``vault_trust.GENERATED`` / ``OUTSIDE_AGENT``), else the caller's actor / app."""
    line = entry_line(text, author=author, kind=kind, when=when, chat=chat, whole=whole)
    append_lines(owner, pid, [line], trust=trust)
    return {"path": log_path(owner, pid), "line": line}


def as_entry(line: Any) -> str:
    """An entry given back by a client, as ``log_entries`` spells it."""
    return "\n".join(r.rstrip() for r in str(line or "").rstrip().split("\n"))


def remove_line(owner, pid: str, line: str) -> bool:
    """Undo of one entry: its newest exact copy leaves the Log; False when it is gone or was reworded."""
    return replace_line(owner, pid, line, "") is not None


def replace_line(owner, pid: str, line: str, new: str, *, place: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The newest exact entry ``line`` becomes ``new`` ("" = leaves the Log); another day or ``place`` moves it.
    -> where it was, for ``restore_line``: ``{at, prev (the entry before it), count (copies)}``; None when it is gone
    or was reworded."""
    from src.vault import editor as vault_editor, library
    line = as_entry(line)
    if one_off.is_local(owner, pid):
        return one_off.replace_line(owner, pid, line, new, place=place)
    if not _on():
        return None
    with wiki_refusals(), _LOG_LOCK:
        rel = log_path(owner, pid)
        data = _read(owner, rel) if rel else None
        if data is None:
            return None
        body = library._split(data.decode("utf-8", errors="replace"))[1]
        rows, blocks = body.split("\n"), _blocks(body)
        same = [n for n, b in enumerate(blocks) if b[2] == line]
        if not same:
            return None
        n = same[-1]
        start, end = blocks[n][:2]
        rest = rows[:start] + rows[end:]
        if new and not place and dated(new)[0] == dated(line)[0]:
            rows = rows[:start] + new.split("\n") + rows[end:]
        else:
            rows = _placed(rest, new, place) if new else rest
        with _log_actor(owner, rel, True):
            vault_editor.save_page(owner or None, rel, body="\n".join(rows), base_hash=_vs()._hash(data), view=False)
    return {"at": n, "prev": blocks[n - 1][2] if n else "", "count": len(same)}


def restore_line(owner, pid: str, line: str, place: Optional[Dict[str, Any]] = None) -> bool:
    """A removed entry back where it was; False when it is there already."""
    count = (place or {}).get("count")
    if one_off.is_local(owner, pid):
        if entries(owner, pid).count(as_entry(line)) >= (count if isinstance(count, int) else 1):
            return False
        return bool(one_off.add_lines(owner, pid, [as_entry(line)], place=place))
    with _LOG_LOCK:
        if log_entries(owner, spot_path(owner, pid)).count(as_entry(line)) >= (count if isinstance(count, int) else 1):
            return False
        append_lines(owner, pid, [as_entry(line)], place=place)
    return True


def _real_day(day: str) -> bool:
    try:
        return bool(date.fromisoformat(day))
    except ValueError:
        return False


def dated(line: str) -> tuple:
    """(``YYYY-MM-DD`` or "", the words after it with their indented rows); an impossible date is no date."""
    first, sep, more = line.partition("\n")
    m = _ENTRY_RE.match(first)
    if m and _real_day(m.group(2)):
        return m.group(2), m.group(3) + sep + more
    return "", _BULLET_RE.sub("", first) + sep + more


def plain(text: str) -> str:
    """Plain words on one line: links by their text, no bold, no chat link."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", _CHAT_LINK_RE.sub("", text))
    text = re.sub(r"!?\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
    return " ".join(text.replace("**", "").split())


def plain_entry(line: str) -> tuple:
    """(``YYYY-MM-DD`` or "", the entry as plain words)."""
    day, words = dated(line)
    return day, plain(words)


def newest_edit(owner, spot: str) -> Optional[datetime]:
    """Newest page change in the spot (index mtime, UTC naive) or None."""
    return newest_edits(owner, [spot]).get(spot) if spot else None


def newest_edits(owner, spots: Iterable[str]) -> Dict[str, Optional[datetime]]:
    """:func:`newest_edit` of many spots, one index read (board list)."""
    from core.database import VaultPage
    want = {s for s in spots if s}
    if not want or not _on():
        return {}
    vs = _vs()
    sess = vs._default_session()
    try:
        got = vs._owner_filter(sess.query(VaultPage.path, VaultPage.mtime_ns), VaultPage.owner, owner or None).all()
    except Exception:
        return {}
    finally:
        sess.close()
    best: Dict[str, int] = {}
    for path, mtime in got:
        folder = str(path or "").rpartition("/")[0]
        while folder:
            if folder in want:
                best[folder] = max(best.get(folder, 0), int(mtime or 0))
            folder = folder.rpartition("/")[0]
    return {s: datetime.fromtimestamp(best[s] / 1e9, tz=timezone.utc).replace(tzinfo=None) if best.get(s) else None
            for s in want}


# ── pull into project (§4) ────────────────────────────────────────────────

def _link_target(rel: str) -> str:
    stem = rel[:-3] if rel.lower().endswith(".md") else rel
    title = stem.rsplit("/", 1)[-1]
    return f"{stem}|{title}" if "/" in stem else title


def pull(owner, pid: str, paths: Iterable[Any], *, how: str = "move", job: Optional[str] = None) -> Dict[str, Any]:
    """Pages / files / folders into the project: ``move`` = into its folder (links follow), ``link`` = page stays,
    listed under the project page's ``## Related``. One job = one Undo. Special pages, app folders and the
    project's own pages are skipped with the reason."""
    from src.vault import editor as vault_editor, library, structure
    if how not in ("move", "link"):
        raise SpotError("how: move or link.")
    if not _on():
        raise SpotError("The wiki is off.", 409)
    want = []
    for p in paths or []:
        rel = str(p or "").replace("\\", "/").strip().strip("/")
        if rel and rel not in want:
            want.append(rel)
    if not want:
        raise SpotError("Pick pages to pull in.")
    if len(want) > C.PROJECT_PULL_MAX:
        raise SpotError(f"At most {C.PROJECT_PULL_MAX} at a time.")
    name = _name(owner, pid)
    spot = ensure_spot(owner, pid, name)
    if not spot:
        raise SpotError("The project has no wiki folder.", 409)
    vs = _vs()
    root = vs.owner_root(owner or None)
    job = job or _job("pull")
    out: Dict[str, Any] = {"moved": [], "linked": [], "skipped": [], "job": job, "spot": spot}
    links: List[str] = []
    with _actor(job, "pull into project"):
        for rel in want:
            try:
                path = vs.find_existing(root, rel)
                if not path.exists():
                    raise FileNotFoundError(rel)
                rel = vs.rel_path(root, path)
            except Exception:
                out["skipped"].append({"path": rel, "why": "not found"})
                continue
            low = rel.lower()
            if low == spot.lower() or low.startswith(spot.lower() + "/"):
                out["skipped"].append({"path": rel, "why": "already in the project"})
                continue
            if structure.is_internal(rel) or rel.split("/", 1)[0].lower() == C.VAULT_INBOX_FOLDER.lower() and \
                    path.is_dir() and "/" not in rel:
                out["skipped"].append({"path": rel, "why": "app folder"})
                continue
            kind = library.special_kind(owner, rel)
            if kind:
                out["skipped"].append({"path": rel, "why": "special page (user, Rules or a project page)"})
                continue
            if how == "link":
                if path.is_dir():
                    out["skipped"].append({"path": rel, "why": "a folder can't be linked; pick its pages"})
                    continue
                links.append(_link_target(rel))
                out["linked"].append(rel)
                continue
            try:
                if path.is_dir():
                    if any(library.special_kind(owner, r) for r in _pages_under(owner, rel)):
                        out["skipped"].append({"path": rel, "why": "holds a special page"})
                        continue
                    dest = f"{spot}/{rel.rsplit('/', 1)[-1]}"
                    got = structure.move_folder(owner or None, rel, dest)
                    out["moved"].append({"from": rel, "to": got.get("to") or dest})
                else:
                    got = vault_editor.move_page(owner or None, rel, folder=spot)
                    out["moved"].append({"from": rel, "to": got.get("path") or f"{spot}/{rel.rsplit('/', 1)[-1]}"})
            except Exception as exc:
                out["skipped"].append({"path": rel, "why": str(exc)[:200]})
        if links:
            library.add_related(owner, pid, name, links)
    return out


def _pages_under(owner, folder: str) -> List[str]:
    from core.database import VaultPage
    vs = _vs()
    sess = vs._default_session()
    try:
        from core.database import startswith
        return [r[0] for r in vs._owner_filter(sess.query(VaultPage.path), VaultPage.owner, owner or None)
                .filter(startswith(VaultPage.path, folder + "/")).all()]
    finally:
        sess.close()


# ── agent proposals: a review list the owner approves (never moved silently) ──

def _state_rw(owner, pid: str, fn):
    from core.jsonutil import loads_or
    from src.projects import store as projects
    db = projects._db()
    try:
        row = projects._row(db, projects._owner(owner), pid, statuses=(projects.ACTIVE, projects.ARCHIVED))
        state = loads_or(row.state, {})
        result = fn(state)
        row.state = json.dumps(state)
        db.commit()
        return result
    finally:
        db.close()


def proposals(owner, pid: str) -> List[Dict[str, Any]]:
    """Open pull proposals, newest first."""
    from core.jsonutil import loads_or
    from src.projects import store as projects
    db = projects._db()
    try:
        row = projects._row(db, projects._owner(owner), pid, statuses=(projects.ACTIVE, projects.ARCHIVED))
        items = loads_or(row.state, {}).get("pull_proposals") or []
    finally:
        db.close()
    return [p for p in reversed(items) if isinstance(p, dict)]


def propose(owner, pid: str, paths: Iterable[Any], *, why: str = "", how: str = "move",
            session_id: Optional[str] = None) -> Dict[str, Any]:
    """Agent proposal: these pages look like they belong to the project. Waits for the owner (Needs you)."""
    if how not in ("move", "link"):
        raise SpotError("how: move or link.")
    vs = _vs()
    root = vs.owner_root(owner or None)
    clean = []
    for p in paths or []:
        rel = str(p or "").replace("\\", "/").strip().strip("/")
        try:
            found = vs.find_existing(root, rel)
            if not found.exists():
                continue
            rel = vs.rel_path(root, found)
        except Exception:
            continue
        if rel and rel not in clean:
            clean.append(rel)
    if not clean:
        raise SpotError("None of those pages exist (use their paths).")
    if len(clean) > C.PROJECT_PULL_MAX:
        raise SpotError(f"At most {C.PROJECT_PULL_MAX} pages per proposal.")
    item = {"id": "pp-" + uuid.uuid4().hex[:10], "paths": clean, "why": " ".join(str(why or "").split())[:400],
            "how": how, "at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z", "session": session_id or ""}

    def _add(state):
        items = [x for x in state.get("pull_proposals") or [] if isinstance(x, dict)]
        if len(items) >= C.PROJECT_PULL_PROPOSALS_MAX:
            raise SpotError(f"{len(items)} proposals already wait for the owner; let them decide first.", 409)
        state["pull_proposals"] = items + [item]
    _state_rw(owner, pid, _add)
    try:
        from src.projects import events
        events.publish(owner, pid, "project")
    except Exception:
        pass
    return item


def decide(owner, pid: str, proposal_id: str, *, approve: Iterable[str] = (), how: Optional[str] = None
           ) -> Dict[str, Any]:
    found: Dict[str, Any] = {}

    def _take(state):
        items = [x for x in state.get("pull_proposals") or [] if isinstance(x, dict)]
        keep = []
        for x in items:
            if x.get("id") == proposal_id and not found:
                found.update(x)
            else:
                keep.append(x)
        state["pull_proposals"] = keep
    _state_rw(owner, pid, _take)
    if not found:
        raise SpotError("That proposal is gone.", 404)
    chosen = [p for p in approve or [] if p in (found.get("paths") or [])]
    if not chosen:
        return {"dismissed": True, "id": proposal_id}
    out = pull(owner, pid, chosen, how=how or found.get("how") or "move")
    return {"dismissed": False, "id": proposal_id, **out}


def needs_you(owner: str):
    """Needs-you provider: open pull proposals of the owner's projects."""
    from core.jsonutil import loads_or
    from core.database import Project
    from src.projects import store as projects
    items = []
    db = projects._db()
    try:
        for row in projects._query(db, projects._owner(owner)).filter(
                Project.status.in_((projects.ACTIVE, projects.ARCHIVED))).all():
            for p in loads_or(row.state, {}).get("pull_proposals") or []:
                if not isinstance(p, dict):
                    continue
                n = len(p.get("paths") or [])
                items.append({"id": f"{row.id}:{p.get('id')}", "title": f"{row.name}: pull in {n} page{'s' if n != 1 else ''}?",
                              "detail": p.get("why") or "", "at": p.get("at"), "project_id": row.id,
                              "link": {"kind": "project", "project_id": row.id, "tab": "overview"}})
    finally:
        db.close()
    return len(items), items
