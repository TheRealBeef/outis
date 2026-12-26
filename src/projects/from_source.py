"""New project from a Forgejo repo, a workspace folder, an email (thread) or a research run.

One "New project from…" entry in the New project form: ``picks(owner, kind, q)`` lists choices (each carries
``name``, ``goals``, ``template`` for the form); ``POST /api/projects`` with ``from: {kind, ...}`` runs
``check`` before the project is made and ``attach`` after it (``undo`` when a later step of the create fails).

- repo ``{"kind": "repo", "repo": "owner/name", "issue_sync"?: bool}``: links the repo (``code.repo``, checked on
  the forge), turns the Code section on, optionally starts the issue sync.
- folder ``{"kind": "folder", "path": "Shared/x"}`` (workspace-relative; never under ``Projects/``, no links):
  the folder moves into the project's files.
- email ``{"kind": "email", "message_id": "<...>"}``: must be in the owner's mail index; a Log entry names it
  (untrusted: its subject is someone else's text).
- research ``{"kind": "research", "id": "..."}``: a Log entry links the run and its report page.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import stat
from pathlib import Path
from typing import Any, Dict, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)

_CTRL = re.compile(r"[\x00-\x1f\x7f]")


class FromError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _flat(text: Any, n: int = 200) -> str:
    return " ".join(_CTRL.sub(" ", str(text or "")).split())[:n]


def _kind(value: Any) -> str:
    kind = str(value or "").strip().lower()
    if kind not in C.PROJECT_FROM_KINDS:
        raise FromError(f"New project from: kind is one of {', '.join(C.PROJECT_FROM_KINDS)}.")
    return kind


def _match(q: str, *texts: Any) -> bool:
    q = q.strip().lower()
    return not q or any(q in str(t or "").lower() for t in texts)


def _root() -> Path:
    from src.projects import store as projects
    return projects.workspace_base().parent


def _is_dir(path: Path) -> bool:
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def _chat_owner_ok(owner: str, folder: Path) -> bool:
    """A chat folder (marker file) belongs to one of the owner's chats."""
    import json
    marker = folder / C.WORKSPACE_CHAT_MARKER
    try:
        if not stat.S_ISREG(os.lstat(marker).st_mode):
            return False
        sid = str(json.loads(marker.read_text(encoding="utf-8")).get("session_id") or "")
    except (OSError, ValueError, AttributeError):
        return False
    from core.database import Session, SessionLocal
    with SessionLocal() as db:
        row = db.query(Session.owner).filter(Session.id == sid).first()
    return row is not None and str(row[0] or "") == owner


def _folder_rel(owner: str, rel: Any) -> Path:
    """Checked absolute path of a workspace folder the owner may turn into a project."""
    text = str(rel or "").strip().strip("/")
    parts = text.split("/") if text else []
    if not parts or any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        raise FromError("Pick a workspace folder (e.g. Shared/robot).")
    if parts[0] not in (C.SHARED_WORKSPACE_FOLDER, C.CHATS_WORKSPACE_FOLDER):
        raise FromError(f"Only folders under {C.SHARED_WORKSPACE_FOLDER}/ or {C.CHATS_WORKSPACE_FOLDER}/ can "
                        "become a project.")
    root = _root()
    path = root
    for p in parts:
        path = path / p
        if not _is_dir(path):
            raise FromError(f"No folder {text} in the workspace.", 404)
    if parts[0] == C.CHATS_WORKSPACE_FOLDER:
        if len(parts) < 2 or not _chat_owner_ok(owner, root / parts[0] / parts[1]):
            raise FromError("That chat folder is not one of yours.", 403)
    elif len(parts) < 2:
        raise FromError(f"Pick a folder inside {C.SHARED_WORKSPACE_FOLDER}/.")
    return path


def _template_of(path: Path) -> str:
    """By file types inside (top two levels): code markers -> code, CAD / 3D files -> build, both -> hybrid."""
    code = build = False
    try:
        names = [e.name for e in os.scandir(path)]
        for e in os.scandir(path):
            if e.is_dir(follow_symlinks=False) and not e.name.startswith("."):
                try:
                    names += [x.name for x in os.scandir(e.path)][:200]
                except OSError:
                    pass
    except OSError:
        return "general"
    for n in names:
        low = n.lower()
        if low in (".git", "pyproject.toml", "package.json", "requirements.txt", "cargo.toml", "go.mod",
                   "makefile", "platformio.ini") or low.endswith((".py", ".ino", ".c", ".cpp", ".js", ".ts", ".rs")):
            code = True
        if low.endswith((".stl", ".step", ".stp", ".f3d", ".3mf", ".scad", ".dxf", ".fcstd", ".kicad_pcb")):
            build = True
    return "hybrid" if code and build else "code" if code else "build" if build else "general"


def _folder_picks(owner: str, q: str) -> List[Dict[str, Any]]:
    root = _root()
    out: List[Dict[str, Any]] = []

    def add(path: Path, rel: str) -> None:
        if len(out) < C.PROJECT_FROM_PICKS_MAX and _match(q, rel):
            out.append({"id": rel, "label": rel, "detail": "", "name": path.name.split(" (")[0],
                        "goals": "", "template": _template_of(path)})

    def subdirs(path: Path) -> List[Path]:
        try:
            return sorted((Path(e.path) for e in os.scandir(path)
                           if not e.name.startswith(".") and e.is_dir(follow_symlinks=False)),
                          key=lambda p: p.name.lower())
        except OSError:
            return []

    for top in (C.SHARED_WORKSPACE_FOLDER, C.CHATS_WORKSPACE_FOLDER):
        base = root / top
        if not _is_dir(base):
            continue
        for first in subdirs(base):
            if top == C.CHATS_WORKSPACE_FOLDER and not _chat_owner_ok(owner, first):
                continue
            add(first, f"{top}/{first.name}")
            if C.PROJECT_FROM_FOLDER_DEPTH > 1:
                for second in subdirs(first):
                    add(second, f"{top}/{first.name}/{second.name}")
    return out


def _move_folder(src: Path, pid: str) -> Path:
    from src.projects import store as projects
    dest_dir = projects.files_dir(pid, create=True)
    dest = dest_dir / src.name
    n = 2
    while dest.exists():
        dest = dest_dir / f"{src.name} {n}"
        n += 1
    try:
        os.rename(src, dest)
    except OSError:
        shutil.move(str(src), str(dest))
    return dest


def _email_rows(owner: str, *, q: str = "", message_id: str = "", limit: int) -> List[Dict[str, Any]]:
    import sqlite3
    from core.database import like_escape
    from src.mail.route_helpers import SCHEDULED_DB
    sql = ("SELECT message_id, subject, from_name, from_address, date_iso FROM email_message_index "
           "WHERE owner=? AND message_id != ''")
    params: List[Any] = [owner or ""]
    if message_id:
        sql += " AND message_id=?"
        params.append(message_id)
    for term in q.split()[:6]:
        like = "%" + like_escape(term) + "%"
        sql += " AND (subject LIKE ? ESCAPE '\\' OR from_name LIKE ? ESCAPE '\\' OR from_address LIKE ? ESCAPE '\\')"
        params += [like, like, like]
    sql += " ORDER BY date_epoch DESC LIMIT ?"
    params.append(int(limit) * 3)
    try:
        conn = sqlite3.connect(SCHEDULED_DB)
        try:
            rows = conn.execute(sql, params).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        logger.debug("mail index not read", exc_info=True)
        return []
    out, seen = [], set()
    for mid, subject, from_name, from_address, date_iso in rows:
        if mid in seen:
            continue
        seen.add(mid)
        out.append({"message_id": str(mid).strip(), "subject": _flat(subject) or "(no subject)",
                    "from": _flat(from_name or from_address, 120), "date": str(date_iso or "")[:10]})
        if len(out) >= limit:
            break
    return out


def _subject_name(subject: str) -> str:
    name = re.sub(r"^\s*((re|fwd?|aw|wg|odp|pd)\s*:\s*)+", "", subject, flags=re.IGNORECASE).strip()
    return _flat(name, 120) or "Email project"


def picks(owner: Any, kind: Any, q: Any = "") -> List[Dict[str, Any]]:
    """Choices for the New project form: ``{"id", "label", "detail", "name", "goals", "template", ...}``."""
    owner, kind, q = str(owner or ""), _kind(kind), _flat(q, 200)
    if kind == "repo":
        from src.integrations import forge, forge_watch
        linked = {k for k, v in forge_watch.known_repos(owner).items() if v["projects"]}
        with forge.client_for(owner, by="new-project") as client:
            rows = client.list_repos(limit=C.FORGE_REPOS_PICK_MAX)
        out = []
        for r in rows:
            full, desc = str(r.get("full_name") or ""), _flat(r.get("description"), 300)
            if r.get("archived") or not _match(q, full, desc):
                continue
            out.append({"id": full, "label": full, "detail": desc, "name": full.split("/")[-1], "goals": desc,
                        "template": "code", "linked": full.lower() in linked,
                        "default_branch": str(r.get("default_branch") or ""), "private": bool(r.get("private"))})
            if len(out) >= C.PROJECT_FROM_PICKS_MAX:
                break
        return out
    if kind == "folder":
        return _folder_picks(owner, q)
    if kind == "email":
        return [{"id": e["message_id"], "label": e["subject"], "detail": " · ".join(x for x in (e["from"], e["date"])
                                                                                     if x),
                 "name": _subject_name(e["subject"]), "goals": "", "template": "general"}
                for e in _email_rows(owner, q=q, limit=C.PROJECT_FROM_PICKS_MAX)]
    from src.research import store as research_store
    rows = research_store.list_projects(owner, search=q, limit=C.PROJECT_FROM_PICKS_MAX).get("projects") or []
    return [{"id": r["id"], "label": _flat(r.get("title") or r.get("question")), "detail": " · ".join(
                x for x in (str(r.get("status") or ""), str(r.get("updated_at") or "")[:10]) if x),
             "name": _flat(r.get("title") or r.get("question"), 120), "goals": _flat(r.get("question"), 2000),
             "template": "general"} for r in rows]


def check(owner: Any, src: Any) -> Dict[str, Any]:
    """Validated ``from`` (before the project is made). FromError with a user message."""
    owner = str(owner or "")
    if not isinstance(src, dict):
        raise FromError("from must be {kind, ...}.")
    kind = _kind(src.get("kind"))
    if kind == "repo":
        from src.projects import code as project_code
        try:
            repo = project_code._repo(src.get("repo"))
        except project_code.CodeError as exc:
            raise FromError(str(exc))
        info = project_code.forge_repo(owner, repo["full_name"])
        if info["ok"] and not info["found"]:
            raise FromError(info["error"], 404)
        if not info["ok"]:
            raise FromError(f"Repository not checked: {info['error']}.", 502)
        if info["default_branch"]:
            repo["default_branch"] = info["default_branch"]
        return {"kind": kind, "repo": {"full_name": repo["full_name"], "default_branch": repo["default_branch"]},
                "issue_sync": bool(src.get("issue_sync"))}
    if kind == "folder":
        path = _folder_rel(owner, src.get("path"))
        return {"kind": kind, "path": str(path.relative_to(_root()))}
    if kind == "email":
        mid = str(src.get("message_id") or "").strip()
        if not mid or len(mid) > 300 or _CTRL.search(mid):
            raise FromError("Pick an email.")
        rows = _email_rows(owner, message_id=mid, limit=1)
        if not rows:
            raise FromError("That email is not in your mail index.", 404)
        return {"kind": kind, **rows[0]}
    rid = str(src.get("id") or "").strip()
    from src.research import store as research_store
    proj = research_store.get_project(owner, rid) if rid and len(rid) <= 100 else None
    if not proj:
        raise FromError("That research run was not found.", 404)
    return {"kind": kind, "id": rid, "title": _flat(proj.get("title") or proj.get("question")),
            "report_path": str(proj.get("report_path") or "")}


def _log(owner: str, pid: str, text: str, *, outside: bool) -> List[str]:
    from src.projects import spot
    from src.vault import trust as vault_trust
    try:
        spot.append_log(owner, pid, text, author="Outis", kind="Start",
                        trust=vault_trust.GENERATED if outside else vault_trust.APP)
        return []
    except Exception as exc:
        logger.info("project Log not written for %s: %s", pid, exc)
        return ["The project Log was not written (wiki off?)."]


def attach(owner: Any, pid: str, src: Dict[str, Any]) -> Dict[str, Any]:
    """Apply a checked ``from`` to the new project: ``{"kind", "message", "warnings", "undo"}``."""
    owner = str(owner or "")
    kind, warnings = src["kind"], []
    if kind == "repo":
        from src.projects import code as project_code
        full = src["repo"]["full_name"]
        project_code.set_code(owner, pid, {"repo": src["repo"]}, by="user")
        try:
            from src.projects import sections
            on = sections.sections(owner, pid)
            if "code" not in on:
                sections.set_sections(owner, pid, sorted(on | {"code"}))
        except Exception as exc:
            warnings.append(f"Code section not switched on ({exc}).")
        if src.get("issue_sync"):
            try:
                from core import off_loop
                from src.integrations import forge_issues_sync
                forge_issues_sync.enable(owner, pid)
                off_loop.fire(forge_issues_sync.sync_project, owner, pid)
            except Exception as exc:
                warnings.append(f"Issue sync not started: {getattr(exc, 'message', None) or exc}.")
        warnings += _log(owner, pid, f"Started from Forgejo repo {full}", outside=False)
        return {"kind": kind, "message": f"Linked {full}", "warnings": warnings, "undo": None}
    if kind == "folder":
        path = _folder_rel(owner, src["path"])
        dest = _move_folder(path, pid)
        warnings += _log(owner, pid, f"Started from workspace folder {src['path']} (moved into the project files "
                                     f"as {dest.name})", outside=False)
        return {"kind": kind, "message": f"Moved {src['path']} into the project files", "warnings": warnings,
                "undo": {"from": str(path), "to": str(dest)}}
    if kind == "email":
        line = f"Started from the email \"{src['subject']}\"" + (f" from {src['from']}" if src["from"] else "") + \
               (f", {src['date']}" if src["date"] else "") + f" (email:{src['message_id']})"
        warnings += _log(owner, pid, line, outside=True)
        return {"kind": kind, "message": "Email noted in the project Log", "warnings": warnings, "undo": None}
    link = f" [[{src['report_path'][:-3] if src['report_path'].endswith('.md') else src['report_path']}]]" \
        if src.get("report_path") else ""
    warnings += _log(owner, pid, f"Started from research run \"{src['title']}\"{link} (#open=research:{src['id']})",
                     outside=False)
    return {"kind": kind, "message": "Research run linked in the project Log", "warnings": warnings, "undo": None}


def undo(owner: Any, pid: str, attached: Optional[Dict[str, Any]]) -> None:
    """A later create step failed: a moved folder goes back where it was."""
    move = (attached or {}).get("undo") or {}
    if not move:
        return
    src, dest = Path(move["to"]), Path(move["from"])
    try:
        if _is_dir(src) and not dest.exists():
            os.rename(src, dest)
    except OSError:
        logger.warning("New project %s: folder %s not moved back to %s", pid, src, dest, exc_info=True)
