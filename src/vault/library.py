"""Knowledge library special pages and the always-on set.

Special pages are known by path, never by a frontmatter field: the user page ``Profile/<user>.md``, the
global Rules page ``Profile/Rules.md`` (both in the internal Profile/ folder), and a project's page: the
folder note ``<Category>/<Project>/<Project>.md`` of its wiki spot carrying ``project: <pj-id>``
(src/projects/spot.py). Always-on text is trusted text only: an untrusted current page falls back to its
newest trusted history version; the change waits in Trust.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from core.jsonutil import loads_or
from core.lru import LRU

logger = logging.getLogger(__name__)

USER, RULES, PROJECT = "user", "rules", "project"
ALWAYS_LABEL = "knowledge: always on"
ALWAYS_HEAD = "[Context — always on: the user's standing rules and preferences.]"
ALWAYS_DELTA_LABEL = "knowledge: always on, changed"
ALWAYS_DELTA_HEAD = ("[Context — the user's standing rules and preferences changed since this chat's always-on block; "
                     "these lines win over it.]")
ALWAYS_DROPPED_HEAD = "No longer in force:"
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^\s{0,3}(?:[-*+]|\d+[.)])\s+")
_COMMENT = re.compile(r"\s*<!--.*?-->", re.S)
_TEXT_CACHE = LRU(128)  # untrusted text -> fallback
_ENSURE_LOCK = threading.Lock()
RULES_SUMMARY = ("Standing rules (must) and preferences (defaults), one line each (\"Use metric units\"); sent with "
                 "every chat.")


class LibraryError(ValueError):
    """Special page missing or not writable."""


# ── paths ─────────────────────────────────────────────────────────────────

def _user_title(owner) -> str:
    from src.constants import VAULT_USER_PAGE_DEFAULT
    from src.vault import store as vs
    try:
        from core.owner_identity import is_default_local_owner
        default = not owner or is_default_local_owner(owner)
    except Exception:
        default = not owner
    return VAULT_USER_PAGE_DEFAULT if default else (vs.safe_filename(str(owner)) or VAULT_USER_PAGE_DEFAULT)


def user_rel(owner) -> str:
    from src.constants import VAULT_PROFILE_FOLDER
    from src.vault import store as vs
    return f"{VAULT_PROFILE_FOLDER}/{vs.safe_filename(_user_title(owner))}.md"


def rules_rel() -> str:
    from src.constants import VAULT_PROFILE_FOLDER, VAULT_RULES_PAGE
    return f"{VAULT_PROFILE_FOLDER}/{VAULT_RULES_PAGE}.md"


def short_id(pid: str) -> str:
    """A few chars of a pj- id: the suffix of a same-name project's page."""
    from src.constants import PROJECT_PAGE_SHORT_ID
    return str(pid or "").split("-", 1)[-1][:PROJECT_PAGE_SHORT_ID]


def _page_fm(owner, rel: str) -> Optional[Dict[str, Any]]:
    """Frontmatter of the page at ``rel``; None = no page."""
    from src.vault import store as vs
    try:
        path = vs.confine(vs.owner_root(owner or None), rel)
        if not path.is_file():
            return None
        fm_text, _body = vs.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None
    return vs.parse_frontmatter(fm_text) or {}


def _page_pid(owner, rel: str) -> Optional[str]:
    """``project`` frontmatter of the page at ``rel``: None = no page, '' = page without one."""
    fm = _page_fm(owner, rel)
    return None if fm is None else str(fm.get("project") or "").strip()


def has_history(owner, folder: str) -> bool:
    """``folder`` was a project's (its note has ``former_project``, or a project Log is in it)."""
    from src.constants import PROJECT_FORMER_KEY, PROJECT_LOG_PAGE, PROJECT_LOG_TYPE
    from src.vault import store as vs
    folder = str(folder or "").strip().strip("/")
    if not folder:
        return False
    try:
        root = vs.owner_root(owner or None)
        notes = vs.case_variants(root, f"{folder}/{folder.rsplit('/', 1)[-1]}.md")
        logs = vs.case_variants(root, f"{folder}/{PROJECT_LOG_PAGE}.md")
    except Exception:
        return False
    return any(str((_page_fm(owner, r) or {}).get("type") or "") == PROJECT_LOG_TYPE for r in logs) or \
        any(str((_page_fm(owner, r) or {}).get(PROJECT_FORMER_KEY) or "").strip() for r in notes)


def spot_shaped(rel: Optional[str]) -> bool:
    """``<...>/<Name>/<Name>.md``: a folder note, the only shape a project's page has."""
    parts = str(rel or "").replace("\\", "/").strip("/").split("/")
    return (len(parts) >= 2 and parts[-1].lower().endswith(".md") and len(parts[-1]) > 3
            and parts[-1][:-3].lower() == parts[-2].lower())


def project_pages(owner) -> Dict[str, str]:
    """{pj-id: path} of project pages: folder notes whose index frontmatter has ``project`` (any folder)."""
    from core.database import VaultPage
    from src.vault import store as vs
    if not vs.enabled():
        return {}
    out: Dict[str, str] = {}
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage.path, VaultPage.frontmatter), VaultPage.owner,
                                owner or None).filter(VaultPage.frontmatter.like('%"project"%')).all()
    except Exception as exc:
        logger.debug("project pages not read: %s", exc)
        return {}
    finally:
        sess.close()
    from src.projects.spot_move import OLD_FOLDER
    old = OLD_FOLDER.casefold()
    for path, fm in sorted(rows, key=lambda r: r[0] or ""):
        if not spot_shaped(path) or str(path).rsplit("/", 1)[0].casefold() == old:
            continue
        try:
            pid = str((loads_or(fm, {}) or {}).get("project") or "").strip()
        except (ValueError, AttributeError):
            pid = ""
        if pid and pid not in out:
            out[pid] = path
    return out


def free_spot(owner, pid: str, name: str, category: str) -> str:
    """``<category>/<name>``, or ``<category>/<name> (<short id>)`` when that folder's page is another
    project's, or the folder holds an earlier project's history (``former_project`` / a Log). Any other existing
    folder is taken over."""
    from src.vault import store as vs
    cat = str(category or "").strip().strip("/")
    base = "/".join(x for x in (cat, vs.safe_filename(name)) if x)
    note = f"{base}/{base.rsplit('/', 1)[-1]}.md"
    try:
        held = vs.case_variants(vs.owner_root(owner or None), note) or [note]
    except Exception:
        held = [note]
    pids = [_page_pid(owner, r) for r in held]
    if any(p == pid for p in pids if p) or (all(p in (None, "") for p in pids) and not has_history(owner, base)):
        return base
    return "/".join(x for x in (cat, vs.safe_filename(f"{name} ({short_id(pid)})")) if x)


def project_rel(name: str, *, owner=None, pid: Optional[str] = None) -> str:
    """Path of a project's page: the page carrying ``project: <pid>`` wherever it is, else where it would be
    made (its stored spot, else the default category)."""
    if pid:
        got = project_pages(owner).get(pid)
        if got:
            return got
    spot = _stored_spot(owner, pid) if pid else ""
    if not spot:
        from src.constants import PROJECT_DEFAULT_CATEGORY
        spot = free_spot(owner, pid or "", name, PROJECT_DEFAULT_CATEGORY) if pid else \
            f"{PROJECT_DEFAULT_CATEGORY}/{name}"
    return f"{spot}/{spot.rsplit('/', 1)[-1]}.md"


def project_spot(owner, pid: Optional[str], name: str) -> str:
    """The project's wiki folder ``<Category>/<Project>`` (where its page is, or would be made)."""
    return project_rel(name, owner=owner, pid=pid).rsplit("/", 1)[0]


def _stored_spot(owner, pid: Optional[str]) -> str:
    try:
        from src.projects import store as projects
        return projects.stored_spot(owner, pid) if pid else ""
    except Exception:
        return ""


def project_of_rel(owner, rel: str) -> Optional[str]:
    """pj-id whose page is (or would be made) at ``rel``, else None."""
    try:
        from src.projects import store as projects
        rows = projects.list_projects(owner, "all")
    except Exception:
        return None
    from src.vault import store as vs
    want = str(rel or "").replace("\\", "/").strip("/")
    rels = {p["id"]: project_rel(p.get("name") or "", owner=owner, pid=p["id"]) for p in rows
            if p.get("id") and (p.get("spot") or not p.get("one_off"))}
    try:
        hit = vs.pick_case(list(rels.values()), want)
    except Exception:
        return None
    return next((pid for pid, r in rels.items() if r == hit), None) if hit else None


def _row_exists(owner, pid: str) -> bool:
    """Project row present (any status, the Trash included)."""
    try:
        from src.projects import store as projects
    except Exception:
        return False
    try:
        if projects.exists(owner, pid):
            return True
    except Exception:
        pass
    try:
        projects.get(owner, pid, detail=False)
        return True
    except Exception:
        return False


def special_kind(owner, rel: Optional[str]) -> str:
    """``user`` / ``rules`` / ``project`` for a special page path, '' otherwise (case-insensitive)."""
    from src.constants import VAULT_PROFILE_FOLDER
    path = str(rel or "").replace("\\", "/").strip("/")
    low = path.lower()
    if low == rules_rel().lower():
        return RULES
    if low == user_rel(owner).lower():
        return USER
    if low.split("/", 1)[0] != VAULT_PROFILE_FOLDER.lower() and spot_shaped(path):
        pid = _page_pid(owner, path)
        return PROJECT if pid and _row_exists(owner, pid) else ""
    if low.split("/", 1)[0] == VAULT_PROFILE_FOLDER.lower():
        return "profile"
    return ""


_WHAT = {USER: "the user page", RULES: "the Rules page", PROJECT: "a project's page"}
STAYS = ("{rel} is {what}: it stays at its path (delete / move refused). Edit its text instead; a project's page "
         "moves with its folder (the project's category or name).")


KEPT = ("{rel} is a project's {what}, kept by Outis: it stays at its path (delete / move refused) and moves with "
        "the project's folder. {how}")
_KEPT_HOW = {"log": "Add entries with manage_project log (or edit its text).",
             "section": "Change the section in the project (manage_project update_section); the page is rewritten."}


def app_kept(owner, rel: Optional[str]) -> str:
    """``log`` / ``section`` for a live project's Log page / section mirror page in its folder (found by name or
    frontmatter), '' otherwise."""
    from src.constants import PROJECT_LOG_FORMAT, PROJECT_LOG_PAGE, PROJECT_LOG_TYPE
    path = str(rel or "").replace("\\", "/").strip("/")
    if "/" not in path or not path.lower().endswith(".md"):
        return ""
    folder, fname = path.rsplit("/", 1)
    pid = next((p for p, page in project_pages(owner).items()
                if page.rsplit("/", 1)[0].casefold() == folder.casefold()), None)
    if not pid:
        return ""
    fm = _page_fm(owner, path)
    if fm is None or not _row_exists(owner, pid):
        return ""
    if fname[:-3].casefold() == PROJECT_LOG_PAGE.casefold() or (
            str(fm.get("type") or "") == PROJECT_LOG_TYPE and str(fm.get("format") or "") == PROJECT_LOG_FORMAT):
        return "log"
    if fm.get("project_section") and str(fm.get("project_id") or "") == pid:
        return "section"
    return ""


def guard_wiki(owner, rel: Optional[str], *, dest_folder: Optional[str] = None) -> None:
    """Refuse a user / wiki-side delete or move of a special page or an app-kept project page (Log, section
    mirror), or a move into Profile/ (VaultError)."""
    from src.constants import VAULT_PROFILE_FOLDER
    from src.vault.store import VaultError
    kind = special_kind(owner, rel)
    if kind in _WHAT:
        raise VaultError(STAYS.format(rel=rel, what=_WHAT[kind]))
    kept = app_kept(owner, rel)
    if kept:
        raise VaultError(KEPT.format(rel=rel, what="Log" if kept == "log" else "section page", how=_KEPT_HOW[kept]))
    top = str(dest_folder or "").replace("\\", "/").strip("/").split("/", 1)[0]
    if dest_folder is not None and top.lower() == VAULT_PROFILE_FOLDER.lower():
        raise VaultError(f"Pages can't be moved into {VAULT_PROFILE_FOLDER}/: it holds only the user page and the "
                         "Rules page.")


def follow_owner_rename(old: str, new: str) -> None:
    """Vault renamed to ``new``: the user page ``Profile/<old>.md`` follows to ``Profile/<new>.md`` (history and
    links follow; level kept). Kept in place when the new path is taken."""
    from src.constants import VAULT_PROFILE_FOLDER
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    if not vs.enabled():
        return
    src_rel, dst_rel = user_rel(old), user_rel(new)
    if src_rel.lower() == dst_rel.lower():
        return
    root = vs.owner_root(new or None)
    try:
        if not (root / src_rel).is_file() or (root / dst_rel).exists():
            return
        level = vault_trust.level_of_path(new or None, src_rel)
        with vault_history.actor("system", reason="rename", trust=level):
            vault_editor.move_page(new or None, src_rel, folder=VAULT_PROFILE_FOLDER, title=_user_title(new),
                                   special=True)
    except Exception as exc:
        logger.warning("Knowledge library: user page %s not moved to %s: %s", src_rel, dst_rel, exc)


def _page_at(owner, rel: str) -> Optional[Dict[str, Any]]:
    from core.database import VaultPage
    from src.vault import store as vs
    if not vs.enabled():
        return None
    sess = vs._default_session()
    try:
        q = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner or None)
        row = q.filter(VaultPage.path == rel).first()
        if row is None:
            return None
        return {"id": row.id, "path": row.path, "title": row.title or "", "hash": row.hash}
    except Exception as exc:
        logger.debug("library page %s not read: %s", rel, exc)
        return None
    finally:
        sess.close()


def _project_row(owner, pid: str) -> Optional[Dict[str, Any]]:
    try:
        from src.projects import store as projects
        return projects.get(owner, pid, detail=False)
    except Exception:
        return None


def find(owner, which: str, *, project: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Special page index row by its fixed path (``project``: the pj-id, for ``which == project``)."""
    if which == USER:
        return _page_at(owner, user_rel(owner))
    if which == RULES:
        return _page_at(owner, rules_rel())
    if which == PROJECT and project:
        row = _project_row(owner, project)
        if not row or not row.get("name"):
            return None
        rel = project_pages(owner).get(project)  # by id: a same-name project's page is never this one
        return _page_at(owner, rel) if rel else None
    return None


def ensure_pages(owner) -> Dict[str, Dict[str, Any]]:
    """User page and Rules page, created empty in Profile/ when missing (level ``app``)."""
    from src.constants import VAULT_PROFILE_FOLDER, VAULT_RULES_PAGE
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    if not vs.enabled():
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    specs = ((RULES, VAULT_RULES_PAGE, RULES_SUMMARY, rules_body()), (USER, _user_title(owner), "", ""))
    with _ENSURE_LOCK:
        for which, title, summary, body in specs:
            page = find(owner, which)
            if page is None:
                try:
                    with vault_history.actor("system", reason="library", trust=vault_trust.APP):
                        vault_editor.create_page(owner or None, VAULT_PROFILE_FOLDER, title, body,
                                                 {"summary": summary} if summary else {})
                except Exception as exc:
                    logger.warning("Knowledge library: %s page not created: %s", which, exc)
                    continue
                page = find(owner, which)
            if page is not None:
                out[which] = page
    return out


def rules_body() -> str:
    """A new Rules page: ``## Rules`` and ``## Preferences``."""
    from src.constants import VAULT_RULES_PAGE_SECTIONS
    return "\n\n".join(f"## {h}" for h in VAULT_RULES_PAGE_SECTIONS) + "\n"


def project_body() -> str:
    """A new project page: its fixed sections, in order."""
    from src.constants import VAULT_PROJECT_SECTIONS
    return "\n\n".join(f"## {h}" for h in VAULT_PROJECT_SECTIONS) + "\n"


def ensure_project_page(owner, pid: str, name: str, *, folder: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The project's page, found by its ``project: <pid>``; made when missing as the folder note of ``folder``
    (else the stored spot, else ``<PROJECT_DEFAULT_CATEGORY>/<name>``; level ``app``)."""
    from src.constants import PROJECT_DEFAULT_CATEGORY
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    # None for a one-off project: it has no page
    if not vs.enabled() or not pid or not str(name or "").strip():
        return None
    rel = project_pages(owner).get(pid)
    if not rel:
        from src.projects import one_off
        if one_off.is_one_off(owner, pid):
            return None
        from src.projects import spot_move
        spot_move.ensure_moved(owner)
    with _ENSURE_LOCK:
        rel = project_pages(owner).get(pid)
        page = _page_at(owner, rel) if rel else None
        if page is not None:
            return page
        spot = str(folder or "").strip().strip("/") or _stored_spot(owner, pid)
        if not spot or (_page_pid(owner, f"{spot}/{spot.rsplit('/', 1)[-1]}.md") or pid) != pid:
            spot = free_spot(owner, pid, name, spot.rpartition("/")[0] if spot else PROJECT_DEFAULT_CATEGORY)
        title = spot.rsplit("/", 1)[-1]
        note = f"{spot}/{title}.md"
        try:
            with vault_history.actor("system", reason="project", trust=vault_trust.APP):
                if _page_pid(owner, note) == "":
                    from src.constants import PROJECT_FORMER_KEY
                    set_props(owner, note, {"project": pid}, remove=[PROJECT_FORMER_KEY])
                    made = {"path": note}
                else:
                    made = vault_editor.create_page(owner or None, spot, title, project_body(), {"project": pid})
        except Exception as exc:
            logger.warning("Knowledge library: project page for %s not created: %s", pid, exc)
            return None
        _remember_spot(owner, pid, spot)
        return _page_at(owner, made.get("path") or note)


def set_props(owner, rel: str, props: Dict[str, Any], *, remove: Iterable[str] = ()) -> None:
    """Frontmatter keys of the page at ``rel`` set / removed (body unchanged; caller's actor)."""
    from src.vault import editor as vault_editor, store as vs
    data = vs.confine(vs.owner_root(owner or None), rel).read_bytes()
    body = _split(data.decode("utf-8", errors="replace"))[1]
    vault_editor.save_page(owner or None, rel, body=body, base_hash=vs._hash(data), set_props=props,
                           remove_props=list(remove), view=False)


def _remember_spot(owner, pid: str, spot: str) -> None:
    try:
        from src.projects import store as projects
        projects.remember_spot(owner, pid, spot)
    except Exception:
        logger.debug("project spot not stored", exc_info=True)


def rename_project_page(owner, pid: str, old: str, new: str) -> None:
    """Project renamed: its spot folder (and the page, its folder note) follows; links follow."""
    from src.vault import history as vault_history, store as vs, structure, trust as vault_trust
    if not vs.enabled():
        return
    rel = project_pages(owner).get(pid)
    if rel is None:
        ensure_project_page(owner, pid, new)
        return
    spot = rel.rsplit("/", 1)[0]
    dest = free_spot(owner, pid, new, spot.rpartition("/")[0])
    if dest == spot:
        return
    try:
        with vault_history.actor("system", reason="project", trust=vault_trust.APP):
            structure.move_folder(owner or None, spot, dest)
        _remember_spot(owner, pid, dest)
    except Exception as exc:
        logger.warning("Knowledge library: project folder for %s not moved: %s", pid, exc)


# ── project state: ## Goals on the project page, history in its Log ───────

def _insert_at(lines: List[str], heading: str, order: Tuple[str, ...]) -> int:
    """Line index for a missing ``## heading``: before the first later section of ``order``, else the end."""
    want = heading.strip().lower()
    names = [h.lower() for h in order]
    if want not in names:
        return len(lines)
    later = set(names[names.index(want) + 1:])
    fence = False
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith(("```", "~~~")):
            fence = not fence
        m = None if fence else _HEADING.match(ln)
        if m and len(m.group(1)) == 2 and m.group(2).strip().lower() in later:
            return i
    return len(lines)


def _add_heading(lines: List[str], heading: str, block: List[str], order: Tuple[str, ...]) -> str:
    """``lines`` with ``## heading`` + ``block`` added at its place in ``order``."""
    at = _insert_at(lines, heading, order)
    head = lines[:at]
    while head and not head[-1].strip():
        head.pop()
    tail = lines[at:]
    added = [f"## {heading}"] + block
    while added and not added[-1].strip():
        added.pop()
    out = head + ([""] if head else []) + added + ([""] + tail if tail else [])
    return "\n".join(out).strip("\n") + "\n"


def _set_section(body: str, heading: str, content: str) -> str:
    """``body`` with the text under ``## heading`` replaced (a missing heading goes in at its place among the
    project page sections)."""
    from src.constants import VAULT_PROJECT_SECTIONS
    lines = (body or "").rstrip("\n").split("\n") if (body or "").strip() else []
    start = level = None
    fence = False
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith(("```", "~~~")):
            fence = not fence
        m = None if fence else _HEADING.match(ln)
        if m and start is None and m.group(2).strip().lower() == heading.lower():
            start, level = i, len(m.group(1))
        elif m and start is not None and len(m.group(1)) <= level:
            new = _section_block(content, heading, level)
            return "\n".join(lines[:start + 1] + new + lines[i:]).strip("\n") + "\n"
    if start is None:
        return _add_heading(lines, heading, _section_block(content, heading, 2), tuple(VAULT_PROJECT_SECTIONS))
    return "\n".join(lines[:start + 1] + _section_block(content, heading, level)).strip("\n") + "\n"


def _section_block(content: str, heading: str, level: int) -> List[str]:
    """Lines put under a level-``level`` heading: a leading copy of that heading dropped, the content's own
    headings shifted below it so they stay inside the section (else the next read ends the section there)."""
    lines = str(content or "").strip("\n").split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    m = _HEADING.match(lines[0]) if lines else None
    if m and m.group(2).strip().lower() == heading.lower():
        lines = lines[1:]
    fence, found = False, []
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith(("```", "~~~")):
            fence = not fence
        h = None if fence else _HEADING.match(ln)
        if h:
            found.append((i, len(h.group(1)), h.group(2)))
    shift = max(0, level + 1 - min((n for _i, n, _t in found), default=level + 1))
    for i, n, text in found:
        if shift:
            lines[i] = "#" * min(6, n + shift) + " " + text
    text = "\n".join(lines).strip()
    return [""] + ([text, ""] if text else [])


def project_status(body: str) -> str:
    """The page's live ``- Status:`` / ``- Next step:`` lines (or ``## Status`` / ``## Next step`` first lines),
    "Status: x; Next step: y", capped; '' when none. Structure only."""
    from src.constants import PROJECT_STATUS_CHARS, PROJECT_STATUS_LABELS
    want = {lab.lower(): lab for lab in PROJECT_STATUS_LABELS}
    found: Dict[str, str] = {}
    head = ""
    for line in vs_lines(body):
        m = _HEADING.match(line)
        if m:
            head = m.group(2).strip().lower()
            continue
        text = line.strip()
        if not text:
            continue
        if head in want and head not in found:
            found[head] = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", text)
            continue
        lab = re.match(r"^[-*+]\s+\**([^:*]{1,30}?)\**\s*:\**\s+(.+)$", text)
        if lab and lab.group(1).strip().lower() in want and lab.group(1).strip().lower() not in found:
            found[lab.group(1).strip().lower()] = lab.group(2).strip()
    out = "; ".join(f"{want[k]}: {' '.join(found[k].split())}" for k in want if found.get(k))
    from core.text_clip import clip
    return clip(out, PROJECT_STATUS_CHARS)


def vs_lines(body: str) -> List[str]:
    """Body lines with fenced code blanked."""
    from src.vault import store as vs
    return vs._without_code(body or "")


def project_state(owner, pid: str, name: str) -> Dict[str, Any]:
    """``{path, page, spot, category, goals, rules, preferences, related, status, summary, hash, updated, log,
    log_path}`` of the project's page (made when missing; ``log`` = newest Log.md entries); empty fields when
    the wiki is off."""
    from src.constants import (PROJECT_RELATED_HEADING, VAULT_GOALS_HEADING, VAULT_PREFERENCES_HEADING,
                               VAULT_RULES_HEADING)
    from src.vault import store as vs
    out = {"path": "", "page": "", "spot": "", "category": "", "goals": "", "rules": "", "preferences": "",
           "related": "", "status": "", "summary": "", "hash": "", "updated": None, "log": "", "log_path": ""}
    page = ensure_project_page(owner, pid, name)
    if page is None:
        return out
    try:
        path = vs.confine(vs.owner_root(owner or None), page["path"])
        data = path.read_bytes()
        mtime = path.stat().st_mtime
    except Exception:
        return out
    fm, body = _split(data.decode("utf-8", errors="replace"))
    spot = page["path"].rsplit("/", 1)[0]
    from src.projects import spot as project_spot
    out.update(path=page["path"], page=page["id"], hash=vs._hash(data), spot=spot,
               category=spot.rpartition("/")[0],
               goals=section(body, VAULT_GOALS_HEADING),
               rules=section(body, VAULT_RULES_HEADING), preferences=section(body, VAULT_PREFERENCES_HEADING),
               related=section(body, PROJECT_RELATED_HEADING),
               status=project_status(body),
               summary=_summary_text((fm or {}).get("summary")),
               updated=datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat(),
               log=project_spot.log_tail(owner, spot), log_path=project_spot.log_file(owner, spot))
    return out


def set_project_state(owner, pid: str, name: str, *, goals: Optional[str] = None, notes: Optional[str] = None,
                      base_hash: Optional[str] = None, author: str = "user", reason: str = "project",
                      session: Optional[str] = None, trust: Optional[str] = None) -> Dict[str, Any]:
    """Replace ``## Goals`` / ``## Notes`` of the project page; stale ``base_hash`` -> VaultConflict. Other sections
    (``## Rules``, the agent's notes) are kept. History goes to the Log (``spot.append_log``)."""
    from src.constants import VAULT_GOALS_HEADING, VAULT_NOTES_HEADING
    from src.vault import editor as vault_editor, history as vault_history, store as vs
    page = ensure_project_page(owner, pid, name)
    if page is None:
        raise LibraryError("the wiki is off; a project's goals live on its page")
    with vault_history.actor(author, reason=reason, session=session, trust=trust):
        path = vs.confine(vs.owner_root(owner or None), page["path"])
        data = path.read_bytes()
        if base_hash and base_hash != vs._hash(data):
            raise vs.VaultConflict("The project page changed meanwhile; reload it.")
        body = old = _split(data.decode("utf-8", errors="replace"))[1]
        if goals is not None:
            body = _set_section(body, VAULT_GOALS_HEADING, str(goals))
        if notes is not None:
            body = _set_section(body, VAULT_NOTES_HEADING, str(notes))
        if body != old:
            vault_editor.save_page(owner or None, page["path"], body=body, base_hash=vs._hash(data))
    return project_state(owner, pid, name)


def add_related(owner, pid: str, name: str, links: Iterable[str]) -> int:
    """``- [[Page]]`` lines under the project page's ``## Related`` (ones already there skipped); caller's
    actor. Returns lines added."""
    from src.constants import PROJECT_RELATED_HEADING
    from src.vault import editor as vault_editor, store as vs
    page = ensure_project_page(owner, pid, name)
    if page is None:
        raise LibraryError("the wiki is off")
    path = vs.confine(vs.owner_root(owner or None), page["path"])
    data = path.read_bytes()
    body = _split(data.decode("utf-8", errors="replace"))[1]
    have = section(body, PROJECT_RELATED_HEADING)
    seen = {ln.strip().lower() for ln in have.splitlines()}
    new = [f"- [[{t}]]" for t in links if f"- [[{t}]]".lower() not in seen]
    if not new:
        return 0
    text = (have.rstrip() + "\n" if have.strip() else "") + "\n".join(new)
    vault_editor.save_page(owner or None, page["path"], body=_set_section(body, PROJECT_RELATED_HEADING, text),
                           base_hash=vs._hash(data), view=False)
    return len(new)


# ── trusted text ──────────────────────────────────────────────────────────

def trusted_text(owner, page: Dict[str, Any]) -> Tuple[Optional[str], bool]:
    """(text, current): the page's text when trusted, else its newest trusted version (current False);
    (None, False) when no trusted version is kept."""
    from src.vault import history as vault_history, store as vs, trust as vault_trust
    try:
        data = vs.confine(vs.owner_root(owner or None), page["path"]).read_bytes()
    except Exception:
        return None, False
    digest = vs._hash(data)
    if vault_trust.is_trusted(vault_trust.page_level(owner or None, page["id"], digest)):
        return data.decode("utf-8", errors="replace"), True
    key = (str(owner or ""), page["id"], digest)
    hit = _TEXT_CACHE.get(key)
    if hit is not None:
        return hit
    try:
        out = (vault_history.last_trusted(owner or None, page["id"]), False)
    except Exception as exc:
        logger.debug("last trusted version not read: %s", exc)
        return None, False
    return _TEXT_CACHE.put(key, out)


def _split(text: Optional[str]) -> Tuple[Dict[str, Any], str]:
    from src.vault import store as vs
    if not text:
        return {}, ""
    fm_text, body = vs.split_frontmatter(text)
    return vs.parse_frontmatter(fm_text), body


def section(body: str, heading: str) -> str:
    """Text under ``heading`` (any level, case-insensitive) up to the next heading of that level or higher."""
    out: List[str] = []
    level = 0
    fence = False
    for line in (body or "").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        m = None if fence else _HEADING.match(line)
        if level:
            if m and len(m.group(1)) <= level:
                break
            out.append(line)
        elif m and m.group(2).strip().lower() == heading.strip().lower():
            level = len(m.group(1))
    return "\n".join(out).strip()


def blocks(body: str) -> List[str]:
    """Markdown blocks: a list item with its continuation lines, a heading, or a paragraph."""
    out: List[List[str]] = []
    fence = False
    for line in (body or "").splitlines():
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            fence = not fence
        if not fence and not stripped:
            out.append([])
            continue
        starts = not fence and (_ITEM.match(line) or _HEADING.match(line))
        if starts or not out or not out[-1]:
            out.append([line.rstrip()])
        else:
            out[-1].append(line.rstrip())
    return ["\n".join(b) for b in out if b and any(x.strip() for x in b)]


def _summary_text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "\n".join(str(v).strip() for v in value if str(v).strip())
    return str(value or "").strip()


# ── user page summary ─────────────────────────────────────────────────────

def user_summary(owner) -> str:
    """Trusted ``summary`` of the user page ('' when missing or never trusted)."""
    page = find(owner, USER)
    if page is None:
        return ""
    text, _current = trusted_text(owner, page)
    return _summary_text(_split(text)[0].get("summary"))


def profile_text(owner) -> str:
    """The user page's current summary, any trust (what the user edits)."""
    from src.vault import store as vs
    page = find(owner, USER)
    if page is None:
        return ""
    try:
        text = vs.confine(vs.owner_root(owner or None), page["path"]).read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""
    return _summary_text(_split(text)[0].get("summary"))


def _profile_limit() -> int:
    from src.constants import PROFILE_MAX_CHARS
    return int(PROFILE_MAX_CHARS)


def set_profile(owner, text: str) -> str:
    """User edit of the user page summary (created when missing); returns the saved text."""
    from src.vault import editor as vault_editor, history as vault_history, store as vs
    text = "\n".join(ln.rstrip() for ln in str(text or "").replace("\r\n", "\n").split("\n")).strip()
    limit = _profile_limit()
    if len(text) > limit:
        raise LibraryError(f"profile is {len(text)} characters; the limit is {limit}")
    pages = ensure_pages(owner)
    page = pages.get(USER)
    if page is None:
        raise LibraryError("the wiki is off; the profile lives on your user page")
    path = vs.confine(vs.owner_root(owner or None), page["path"])
    with vault_history.actor("user", reason="profile"):
        data = path.read_bytes()
        if text:
            vault_editor.save_page(owner or None, page["path"], body=_split(data.decode("utf-8", "replace"))[1],
                                   base_hash=vs._hash(data), set_props={"summary": text})
        else:
            vault_editor.save_page(owner or None, page["path"], body=_split(data.decode("utf-8", "replace"))[1],
                                   base_hash=vs._hash(data), remove_props=["summary"])
    return text


def add_profile_line(owner, line: str) -> str:
    """Append one line to the user page summary (skipped when already there); returns the new text."""
    line = re.sub(r"\s+", " ", str(line or "")).strip()
    if not line:
        raise LibraryError("empty text")
    current = profile_text(owner)
    if line.lower() in current.lower():
        return current
    return set_profile(owner, (current.rstrip() + "\n" if current.strip() else "") + line)


# ── rules at capture ──────────────────────────────────────────────────────

def _as_of(ts: Any) -> str:
    try:
        return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def rule_line(entry: Dict[str, Any]) -> str:
    """``- <rule / target> ([inferred by <job>, ]as of YYYY-MM-DD) <!-- from:m:<id> -->``."""
    from src.memory.context import inferred_by
    text = " ".join(str(entry.get("text") or "").split()).replace("<!--", "<! --").replace("-->", "-- >")
    found = inferred_by(entry)
    note = f"inferred by {found}, " if found else ""
    mark = "; kind:pref" if (str(entry.get("kind") or "") == "pref" and entry.get("anchor")) else ""
    return f"- {text} ({note}as of {_as_of(entry.get('timestamp'))}) <!-- from:m:{entry['id']}{mark} -->"


def _with_rule(body: str, line: str, heading: Optional[str], order: Tuple[str, ...] = ()) -> str:
    """``body`` with ``line`` added: at the end (no heading) or at the end of ``## heading`` (added when
    missing: at its place in ``order``, else at the end)."""
    lines = (body or "").rstrip("\n").split("\n") if (body or "").strip() else []
    if heading is None:
        return "\n".join(lines + [line]).strip("\n") + "\n"
    start = level = None
    fence = False
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith(("```", "~~~")):
            fence = not fence
        m = None if fence else _HEADING.match(ln)
        if m and start is None and m.group(2).strip().lower() == heading.lower():
            start, level = i, len(m.group(1))
        elif m and start is not None and len(m.group(1)) <= level:
            end = i
            while end > start + 1 and not lines[end - 1].strip():
                end -= 1
            gap = [""] if end == start + 1 else []
            return "\n".join(lines[:end] + gap + [line] + [""] + lines[i:]).strip("\n") + "\n"
    if start is None:
        return _add_heading(lines, heading, ["", line], order)
    while len(lines) > start + 1 and not lines[-1].strip():
        lines.pop()
    gap = [""] if len(lines) == start + 1 else []
    return "\n".join(lines + gap + [line]).strip("\n") + "\n"


def add_to_section(body: str, text: str, heading: str, *, project: bool = False) -> str:
    """``text`` appended under ``## heading`` (``project``: a missing heading goes in at its place among the
    project page sections)."""
    from src.constants import VAULT_PROJECT_SECTIONS
    return _with_rule(body, str(text or "").strip("\n"), heading, tuple(VAULT_PROJECT_SECTIONS) if project else ())


def _write_level(source: str) -> Tuple[str, Optional[str]]:
    """(history author, pinned level) for an atom's source; only trusted atoms are written."""
    from src.memory.context import USER_ONLY_SOURCES
    from src.vault import trust as vault_trust
    return ("user", None) if source in USER_ONLY_SOURCES else ("agent", vault_trust.AGENT)


def operator_heading(kind: str, scope: str, anchor: str = "") -> Tuple[str, Tuple[str, ...]]:
    """(``##`` heading, section order) a rule / preference atom goes under on its scope's page: ``## Rules`` / ``##
    Preferences``; anchor ``tool:<name>`` -> ``## When using <name>``; ``folder:<F>`` -> ``## In <F>/``."""
    from src.constants import (VAULT_FOLDER_RULES_PREFIX, VAULT_PREFERENCES_HEADING, VAULT_PROJECT_SECTIONS,
                               VAULT_RULES_HEADING, VAULT_RULES_PAGE_SECTIONS, VAULT_TOOL_RULES_PREFIX)
    scope, anchor = str(scope or ""), str(anchor or "")
    if anchor.startswith("tool:"):
        return f"{VAULT_TOOL_RULES_PREFIX} {anchor[5:]}", ()
    if anchor.startswith("folder:"):
        return f"{VAULT_FOLDER_RULES_PREFIX} {anchor[7:].strip('/')}/", ()
    heading = VAULT_PREFERENCES_HEADING if kind == "pref" else VAULT_RULES_HEADING
    return heading, tuple(VAULT_PROJECT_SECTIONS if scope.startswith("project:") else VAULT_RULES_PAGE_SECTIONS)


def capture_rule(owner, entry: Dict[str, Any], manager, *, job: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Trusted rule / preference atom -> a line on the Rules page under ``## Rules`` / ``## Preferences`` (``scope:
    project:<pj-id>`` -> that project's page; ``anchor`` tool: / folder: -> that page's anchor section),
    then the atom leaves Memory/Facts.md (tombstone, ``folded`` recorded). Returns ``{page, path, over?}``
    or None (untrusted atom or page, not a rule / preference, or no page): the atom stays. Over the
    always-on target the write still goes in, ``over`` = the new size."""
    from src.memory.context import kind_of
    kind = kind_of(entry)
    if kind not in ("rule", "pref"):
        return None
    return _place_atom(owner, entry, manager, kind=kind, user_page=RULES, user_heading="",
                       project_heading="", job=job)


def marker_rx(memory_id: str) -> "re.Pattern":
    """Provenance ``from:m:<id>`` in any one-line comment."""
    return re.compile(r"<!--[^\n]*?(?<![\w:])from:m:" + re.escape(str(memory_id)) + r"(?![\w-])[^\n]*?-->")


def rule_undo_step(entry: Dict[str, Any], path: str) -> Dict[str, Any]:
    """Run undo step for a placed rule / target: removes its own line only."""
    return {"op": "rule_line", "path": str(path or ""), "memory": str(entry.get("id") or ""),
            "line": rule_line(entry)}


def remove_rule_line(owner, path: str, memory_id: str, line: str) -> Dict[str, int]:
    """Strip the placed line ``line`` (by its ``from:m:<id>`` marker) from ``path``; a line edited since =
    conflict, kept. -> ``{"undone", "conflicts"}``."""
    import uuid
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    rx = marker_rx(memory_id)
    try:
        file = vs.confine(vs.owner_root(owner or None), path)
        data = file.read_bytes()
    except (OSError, ValueError):
        return {"undone": 0, "conflicts": 0}
    _fm, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
    lines = body.splitlines(keepends=True)
    hits = [ln for ln in lines if rx.search(ln)]
    if not hits:
        return {"undone": 0, "conflicts": 0}
    if any(ln.strip() != line.strip() for ln in hits):
        return {"undone": 0, "conflicts": 1}
    level = vault_trust.level_of_path(owner or None, path)
    level = None if level == vault_trust.UNKNOWN else level
    with vault_history.actor("system", job=f"unrule-{uuid.uuid4().hex[:10]}", reason="undo rule", trust=level):
        vault_editor.save_page(owner or None, path, body="".join(ln for ln in lines if not rx.search(ln)),
                               base_hash=vs._hash(data))
    return {"undone": 1, "conflicts": 0}


def place_target(owner, entry: Dict[str, Any], manager, *, job: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Trusted target atom -> a line under ``## Goals`` of the user page (``scope: project:<pj-id>`` ->
    that project's page), then the atom leaves Memory/Facts.md. Returns ``{page, path}`` or None."""
    from src.constants import VAULT_GOALS_HEADING
    return _place_atom(owner, entry, manager, kind="target", user_page=USER, user_heading=VAULT_GOALS_HEADING,
                       project_heading=VAULT_GOALS_HEADING, job=job)


def _place_atom(owner, entry: Dict[str, Any], manager, *, kind: str, user_page: str,
                user_heading: Optional[str], project_heading: str, job: Optional[str] = None
                ) -> Optional[Dict[str, Any]]:
    from src.memory.context import kind_of, memory_is_untrusted, scope_chat, scope_project
    from src.vault import editor as vault_editor, history as vault_history, memories as vault_memories
    from src.vault import store as vs, trust as vault_trust
    if kind_of(entry) != kind or memory_is_untrusted(entry) or not entry.get("id") or not vs.enabled():
        return None
    if scope_chat(entry):
        return None
    pid = scope_project(entry)
    order: Tuple[str, ...] = ()
    if pid:
        from src.constants import VAULT_PROJECT_SECTIONS
        row = _project_row(owner, pid)
        page = ensure_project_page(owner, pid, row["name"]) if row and row.get("name") else None
        heading: Optional[str] = project_heading
        order = tuple(VAULT_PROJECT_SECTIONS)
    else:
        page = ensure_pages(owner).get(user_page)
        heading = user_heading
    if kind in ("rule", "pref"):
        from src.memory.context import anchor_of
        heading, order = operator_heading(kind, str(entry.get("scope") or ""), anchor_of(entry))
    if page is None:
        return None
    author, level = _write_level(str(entry.get("source") or ""))
    over = False
    job = job or vault_history.current().get("job")
    marker = f"from:m:{entry['id']}"
    try:
        with vault_history.actor(author, reason=kind, trust=level, job=job,
                                 session=entry.get("session_id") or None):
            path = vs.confine(vs.owner_root(owner or None), page["path"])
            data = path.read_bytes()
            text = data.decode("utf-8", errors="replace")
            # never relabel an untrusted page trusted: the atom waits until the page is marked trusted
            if not vault_trust.is_trusted(vault_trust.page_level(owner or None, page["id"], vs._hash(data))):
                return None
            if marker not in text:
                body = _with_rule(_split(text)[1], rule_line(entry), heading, order)
                if kind in ("rule", "pref"):
                    over = _over_budget(owner, pid, page, body)
                vault_editor.save_page(owner or None, page["path"], body=body, base_hash=vs._hash(data))
                if kind in ("rule", "pref"):
                    note_budget(owner, over)
    except Exception as exc:
        logger.warning("%s %s not written to %s: %s", kind.capitalize(), entry.get("id"), page.get("path"), exc)
        return None
    entries = manager.load_all_for_update()
    manager.save([e for e in entries if e.get("id") != entry["id"]])
    vault_memories.mark_folded(entry["id"], page["id"], heading or "")
    out = {"page": page["id"], "path": page["path"]}
    if over:
        out["over"] = over
    return out


def _over_budget(owner, pid: str, page: Dict[str, Any], body: str) -> int:
    """Always-on characters (global + project ``pid``) once ``page`` holds ``body``, when over
    ``KNOWLEDGE_ALWAYS_ON_TARGET_CHARS``; else 0."""
    from src.constants import KNOWLEDGE_ALWAYS_ON_TARGET_CHARS
    from src.vault import operators
    chars = operators.always_chars(operators.items(page, "project" if pid else "global", body, project=bool(pid)))
    other = find(owner, RULES) if pid else None
    if other is not None:
        text, _cur = trusted_text(owner, other)
        chars += operators.always_chars(operators.items(other, "global", _split(text)[1], project=False))
    return chars if chars > KNOWLEDGE_ALWAYS_ON_TARGET_CHARS else 0


def target_label() -> str:
    """``KNOWLEDGE_ALWAYS_ON_TARGET_CHARS`` as people say it ("2.5k")."""
    from src.constants import KNOWLEDGE_ALWAYS_ON_TARGET_CHARS
    return f"{KNOWLEDGE_ALWAYS_ON_TARGET_CHARS / 1000:g}k"


def consolidate_text(chars: int) -> str:
    """Model-facing nudge after a saved always-on write that left the set over the target (one line)."""
    from src.constants import VAULT_ON_REQUEST_HEADING
    return (f"Always-on rules and preferences now {chars} chars (aim for about {target_label()}): when convenient "
            f"consolidate: merge overlapping lines, move rarely needed ones to '## {VAULT_ON_REQUEST_HEADING}' or a "
            "tool: / folder: anchor.")


def note_budget(owner, over: int) -> None:
    """Record the always-on size for the one-time Needs-you note (``over`` 0 = back under: cleared)."""
    try:
        from src.organise import library_state
        library_state.note_always_on(owner, over)
    except Exception:
        logger.debug("always-on size not recorded", exc_info=True)


# ── always-on set ─────────────────────────────────────────────────────────

def _items(owner, page: Dict[str, Any], scope: str, body: str, *, project: bool = False) -> List[Dict[str, Any]]:
    from src.vault import operators
    return operators.items(page, scope, body, project=project)


def always_on(owner, session_id: Optional[str] = None, *, create: bool = True) -> Dict[str, Any]:
    """{items (global first, then project; every operator line with kind / anchor / target, see
    ``vault.operators``), project (name or ''), pending: [page title] whose current text is untrusted (older
    trusted version used)}. ``create``: make missing user / Rules pages. Which items a turn shows:
    :func:`message` (``tools`` = the turn's offered set)."""
    out: Dict[str, Any] = {"items": [], "project": "", "pending": []}
    pages = ensure_pages(owner) if create else {}
    rules = pages.get(RULES) or find(owner, RULES)
    if rules is not None:
        text, current = trusted_text(owner, rules)
        if not current:
            out["pending"].append(rules["title"] or rules["path"])
        out["items"].extend(_items(owner, rules, "global", _split(text)[1]))
    if session_id:
        try:
            from src.projects import store as projects
            proj = projects.project_of_session(session_id, owner)
        except Exception:
            proj = None
        page = find(owner, PROJECT, project=proj["id"]) if proj else None
        if page is not None:
            text, current = trusted_text(owner, page)
            got = _items(owner, page, "project", _split(text)[1], project=True)
            if got and not current:
                out["pending"].append(page["title"] or page["path"])
            out["project"] = proj.get("name") or page["title"]
            out["items"].extend(got)
    return out


def shown_rows(items: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    from src.vault import uses
    return [r for r in (uses._row("rule", i["item"], "always", "", uses.tokens(i.get("text") or ""))
                        for i in items if not i["heading"]) if r]


def message(items: List[Dict[str, Any]], project: str = "", tools: Optional[Any] = None
            ) -> Optional[Dict[str, Any]]:
    """Early always-on context message for ``items`` (None when empty); trusted text only, so no untrusted frame.
    ``tools``: tool names whose ``When using <tool>`` sections apply (None = none). On NInfer the chat
    freezes this block (``chat.turn_recall.place_always_on``); metadata ``rules.lines`` = the [id, text]
    lines it carries."""
    from src.vault import operators
    text, shown = operators.render(items, project, tools)
    if not text:
        return None
    from src.vault import uses
    return uses.tag({"role": "user", "content": text,
                     "metadata": {"source": ALWAYS_LABEL, "trusted": True,
                                  "rules": {"lines": [[i["item"], i["text"]] for i in shown]}}}, shown_rows(shown))


def delta_message(added: List[Dict[str, Any]], dropped: List[Dict[str, Any]], project: str = "",
                  tools: Optional[Any] = None) -> Optional[Dict[str, Any]]:
    """Late message for always-on lines changed since the chat's frozen block: ``added`` (new, edited, or a tool
    section that now applies) and ``dropped`` (deleted or edited away). Kept in history as the turn's late
    context (append-only); None when both are empty."""
    from src.vault import operators
    parts: List[str] = []
    shown: List[Dict[str, Any]] = []
    if added:
        text, shown = operators.render(added, project, tools)
        body = text.split("\n", 1)[1] if text and "\n" in text else ""
        if body.strip():
            parts.append(body)
    gone = list(dropped)
    if gone:
        parts.append(ALWAYS_DROPPED_HEAD)
        parts.extend(i["text"] for i in gone)
    if not parts:
        return None
    from src.vault import uses
    return uses.tag({"role": "user", "content": ALWAYS_DELTA_HEAD + "\n" + "\n".join(parts), "_placement": "late",
                     "metadata": {"source": ALWAYS_DELTA_LABEL, "trusted": True,
                                  "rules": {"add": [[i["item"], i["text"]] for i in shown],
                                            "drop": [[i["item"], i["text"]] for i in gone]}}},
                    shown_rows(shown))


def has_tool_lines(items: List[Dict[str, Any]], tools: Any) -> bool:
    """Any ``When using`` section in ``items`` applies to ``tools``."""
    from src.vault import operators
    return bool(operators.offered_tools(items, tools or ()))


def folder_lines(owner, rel: str, session_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """``## In <Folder>/`` lines (Rules page, then the chat's project page) whose folder holds ``rel``;
    trusted text only."""
    from src.vault import operators
    got = always_on(owner, session_id, create=False)["items"]
    return [i for i in got if i["anchor"] == operators.FOLDER and not i["heading"]
            and operators.in_folder(i["target"], rel)]


def entity_rules(entity: Dict[str, Any], *, trusted: bool) -> List[str]:
    """Lines of an entity page's ``## Rules`` section, only when ``trusted`` (the caller's check that the page text
    is the user's or a clean write: ``entities.context.trusted_source``): loaded on an @-pick or
    ``find_entities get``, never by name match."""
    from src.constants import VAULT_RULES_HEADING
    if not trusted:
        return []
    notes = str(entity.get("notes") or "")
    body = section(notes, VAULT_RULES_HEADING)
    return [b for b in blocks(_COMMENT.sub("", body)) if b.strip() and not _HEADING.match(b)]


def context_lines(owner, session_id: Optional[str] = None) -> List[str]:
    """Always-on set as plain lines for side consumers (Lookout, research): user summary, then rules and
    preferences (global, then project). Trusted text only; tool / folder / on-request lines left out."""
    from src.vault import operators
    out: List[str] = []
    summary = user_summary(owner)
    if summary:
        out.append("User: " + " ".join(summary.split()))
    got = always_on(owner, session_id, create=False)
    for i in operators.shown(got["items"]):
        if i["heading"]:
            continue
        word = "Rule" if i["kind"] == operators.RULE else "Preference"
        label = word if i["scope"] == "global" else f"Project {got['project']} {word.lower()}".replace("  ", " ")
        out.append(f"{label}: " + " ".join(_ITEM.sub("", i["text"], count=1).split()))
    return out


_FOLDER_SHOWN = LRU(256)


def folder_note(owner, rel: str, session_id: Optional[str] = None, *, turn: Any = None) -> str:
    """``## In <Folder>/`` lines for page ``rel`` not yet shown this turn (``turn`` = the caller's bound turn
    contract; None: every call), as a text block for the tool result; '' when none."""
    from src.constants import VAULT_FOLDER_RULES_PREFIX
    try:
        got = folder_lines(owner, rel, session_id)
    except Exception:
        logger.debug("folder rules not read", exc_info=True)
        return ""
    if not got:
        return ""
    if turn is not None:
        hit = _FOLDER_SHOWN.get(id(turn))
        seen = hit[1] if hit and hit[0] is turn else set()
        got = [i for i in got if i["id"] not in seen]
        _FOLDER_SHOWN.put(id(turn), (turn, seen | {i["id"] for i in got}))
    if not got:
        return ""
    out = []
    for folder in dict.fromkeys(i["target"] for i in got):
        mine = [i for i in got if i["target"] == folder]
        out.append(f"[The user's standing rules / preferences {VAULT_FOLDER_RULES_PREFIX.lower()} {folder}/ "
                   "(rules: must follow; preferences: defaults):]")
        out.extend(("Rule: " if i["kind"] == "rule" else "Preference: ") + " ".join(_ITEM.sub("", i["text"], count=1)
                                                                                     .split()) for i in mine)
    return "\n".join(out)
