"""one-time move of project pages into their wiki spots (src/projects/spot.py).

Old layout: ``Profile/Projects/<name>.md`` (the page, ``project: <pj-id>``, sections Goals / Progress / Rules /
Preferences / Notes) + ``Projects/<name>/`` (subject pages). New: ``<PROJECT_DEFAULT_CATEGORY>/<name>/`` holds
both, the page as the folder note, and ``Log.md`` starts with the old ``## Progress`` lines (the section leaves
the page only after the Log has them). Runs at startup whenever ``Profile/Projects/`` still holds pages, and
before any project page is made for an owner with old pages left (``ensure_moved``; fresh start: no compat
paths). A full backup first, pinned (``PROJECT_SPOT_MOVE_FILE`` keeps its id; a missing backup is made again, a
failed pin stops the move). A page whose project already has a new-layout page is merged into it. One failing
page or owner never stops the rest; unfinished pages (with the page's id and project), the old -> new map for
markdown links and a per-owner backoff are recorded and finished on the next run.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)

OLD_FOLDER = "Profile/Projects"
_LOCK = threading.RLock()
_MOVING: contextvars.ContextVar[bool] = contextvars.ContextVar("project_spot_moving", default=False)
_BACKUP_ID: Dict[str, str] = {}


def _state() -> Dict[str, Any]:
    try:
        return json.loads(Path(C.PROJECT_SPOT_MOVE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(state: Dict[str, Any]) -> None:
    """State written; raises when it can't be (progress unrecorded = no move)."""
    path = Path(C.PROJECT_SPOT_MOVE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1), encoding="utf-8")


def pending(owner) -> List[str]:
    """Old project pages still in ``Profile/Projects/`` of ``owner``."""
    from src.vault import store as vs
    try:
        folder = vs.confine(vs.owner_root(owner or None), OLD_FOLDER)
    except Exception:
        return []
    if not folder.is_dir():
        return []
    return sorted(f"{OLD_FOLDER}/{p.name}" for p in folder.glob("*.md") if p.is_file())


def _owners() -> List[Optional[str]]:
    from src.vault import store as vs
    try:
        return [o for o, _root in vs.known_owner_roots()]
    except Exception:
        return []


def _backup_exists(backup_id: str) -> bool:
    from src.data import backups
    try:
        backups.path_for(backup_id)
        return True
    except FileNotFoundError:
        return False


def _backup(state: Dict[str, Any]) -> None:
    """A full backup that still exists, pinned (kept through rotation); a failed pin raises (no move)."""
    from src.data import backups, registry
    if not state.get("backup") and _BACKUP_ID.get("id"):
        state["backup"] = _BACKUP_ID["id"]
    if state.get("backup") and not _backup_exists(state["backup"]):
        logger.warning("Project spot move: backup %s gone, making a new one", state["backup"])
        state.pop("backup", None)
        _BACKUP_ID.pop("id", None)
    if not state.get("backup"):
        got = backups.create("backup", area_ids=list(registry.AREA_IDS), user=None, prune_old=False)
        if not got.get("id"):
            raise RuntimeError("backup not made")
        state["backup"] = _BACKUP_ID["id"] = got["id"]
    backups.pin(state["backup"])
    _save(state)


def _split_progress(body: str):
    """(body without ``## Progress``, its lines)."""
    from src.vault import library
    lines = body.split("\n")
    out, taken, skip = [], [], None
    fence = False
    for ln in lines:
        if ln.lstrip().startswith(("```", "~~~")):
            fence = not fence
        m = None if fence else library._HEADING.match(ln)
        if m and skip is not None and len(m.group(1)) <= skip:
            skip = None
        if m and skip is None and m.group(2).strip().lower() == C.VAULT_PROGRESS_HEADING.lower():
            skip = len(m.group(1))
            continue
        (taken if skip is not None else out).append(ln)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip("\n") + "\n"
    return text, [ln for ln in taken if ln.strip()]


def _blocks(body: str):
    """(preamble lines, [(heading line, lines)]) outside fenced code."""
    from src.vault import library
    pre: List[str] = []
    out: List[list] = []
    fence = False
    for ln in body.split("\n"):
        if ln.lstrip().startswith(("```", "~~~")):
            fence = not fence
        m = None if fence else library._HEADING.match(ln)
        if m:
            out.append([ln, []])
        else:
            (out[-1][1] if out else pre).append(ln)
    return pre, out


def merge_bodies(cur: str, old: str) -> str:
    """``cur`` kept; ``old``'s lines missing from it added under the same heading (new headings at the end)."""
    pre, blocks = _blocks(cur)
    opre, oblocks = _blocks(old)

    def add(into: List[str], lines: List[str]) -> None:
        have = {ln.strip() for ln in into if ln.strip()}
        extra = [ln for ln in lines if ln.strip() and ln.strip() not in have]
        if not extra:
            return
        while into and not into[-1].strip():
            into.pop()
        into += ([""] if into else []) + extra + [""]
    add(pre, opre)
    by_head = {h.strip().lstrip("#").strip().casefold(): lines for h, lines in blocks}
    for head, lines in oblocks:
        key = head.strip().lstrip("#").strip().casefold()
        if key in by_head:
            add(by_head[key], lines)
        else:
            blocks.append([head, [""] + [ln for ln in lines]])
            by_head[key] = blocks[-1][1]
    text = "\n".join(pre + [x for h, lines in blocks for x in [h, *lines]])
    return re.sub(r"\n{3,}", "\n\n", text).strip("\n") + "\n"


def _free(owner, pid: str, name: str) -> str:
    """Spot for an old page: ``free_spot`` (taken by another or a dead project, or holding history = suffix)."""
    from src.vault import library, store as vs
    if pid:
        return library.free_spot(owner, pid, name, C.PROJECT_DEFAULT_CATEGORY)
    root = vs.owner_root(owner or None)
    base = vs.safe_filename(name)
    n = 1
    while True:
        cand = f"{C.PROJECT_DEFAULT_CATEGORY}/{base}" + (f" {n}" if n > 1 else "")
        note = f"{cand}/{cand.rsplit('/', 1)[-1]}.md"
        if all(library._page_pid(owner, r) in (None, "") for r in (vs.case_variants(root, note) or [note])) \
                and not library.has_history(owner, cand):
            return cand
        n += 1


def _entry(owner, note: str, pid: str, rel: str) -> Dict[str, str]:
    """Unfinished-list entry: the page (by its frontmatter id, read at ``rel``) and its project."""
    from src.vault import library
    return {"note": note, "pid": pid, "id": str((library._page_fm(owner, rel) or {}).get("id") or "")}


def _same_page(owner, entry: Dict[str, str]) -> bool:
    from src.vault import library
    fm = library._page_fm(owner, entry["note"])
    if fm is None:
        return False
    return (not entry.get("id") or str(fm.get("id") or "") == entry["id"]) and \
        (not entry.get("pid") or str(fm.get("project") or "").strip() == entry["pid"])


def _finish(owner, entry: Dict[str, str], job: str) -> int:
    """``## Progress`` of the entry's page into the Log (missing lines, oldest first, before what it holds), then
    off the page; another page at that path now is left alone. Idempotent. Returns lines written."""
    from src.projects import spot
    from src.vault import editor as vault_editor, history as vault_history, library, store as vs
    from src.vault import trust as vault_trust
    note = entry["note"]
    root = vs.owner_root(owner or None)
    path = root / note
    if not path.is_file() or not _same_page(owner, entry):
        return 0
    data = path.read_bytes()
    kept, progress = _split_progress(library._split(data.decode("utf-8", errors="replace"))[1])
    if not progress:
        return 0
    folder = note.rsplit("/", 1)[0]
    lines = [ln if re.match(r"^\s*[-*+]\s", ln) else f"- {ln.strip()}" for ln in progress]
    level = vault_trust.level_of_path(owner or None, note)
    log_rel = spot.log_file(owner, folder)
    with vault_history.actor("system", job=job, reason="project page moved to its wiki folder", trust=level):
        if (root / log_rel).is_file():
            ldata = (root / log_rel).read_bytes()
            lbody = library._split(ldata.decode("utf-8", errors="replace"))[1]
            have = {ln.strip() for ln in lbody.split("\n") if ln.strip()}
            fresh = [ln for ln in lines if ln.strip() not in have]
            if fresh:
                lev = vault_trust.least([level, vault_trust.level_of_path(owner or None, log_rel)])
                with vault_history.actor("system", job=job, reason="project page moved to its wiki folder",
                                         trust=lev):
                    vault_editor.save_page(owner or None, log_rel, body="\n".join(fresh) + "\n\n" + lbody,
                                           base_hash=vs._hash(ldata), view=False)
        else:
            fresh = lines
            vault_editor.create_page(owner or None, folder, C.PROJECT_LOG_PAGE, "\n".join(lines) + "\n",
                                     {"format": C.PROJECT_LOG_FORMAT, "type": "log"})
        # Log holds them: now the page loses the section
        vault_editor.save_page(owner or None, note, body=kept, base_hash=vs._hash(data), view=False)
    return len(fresh)


def _merge_into(owner, rel: str, note: str, job: str) -> None:
    """Old page ``rel`` folded into ``note`` (same project), then binned (restorable)."""
    from src.vault import editor as vault_editor, history as vault_history, library, store as vs
    from src.vault import trust as vault_trust
    root = vs.owner_root(owner or None)
    old = library._split((root / rel).read_bytes().decode("utf-8", errors="replace"))[1]
    data = (root / note).read_bytes()
    cur = library._split(data.decode("utf-8", errors="replace"))[1]
    level = vault_trust.least([vault_trust.level_of_path(owner or None, rel),
                               vault_trust.level_of_path(owner or None, note)])
    with vault_history.actor("system", job=job, reason="project page moved to its wiki folder", trust=level):
        merged = merge_bodies(cur, old)
        if merged.strip() != cur.strip():
            vault_editor.save_page(owner or None, note, body=merged, base_hash=vs._hash(data), view=False)
        page = library._page_at(owner, rel)
        sess = vs._default_session()
        try:
            with vs._LOCK:
                if page:
                    vs.delete_note_file(sess, page["id"], owner or None)
                else:
                    (root / rel).unlink()
            sess.commit()
        finally:
            sess.close()


_MD_LINK = re.compile(r"(\]\()(<[^>\n]*>|[^)\s]*)(\))")


def _relink_markdown(owner, mapping: Dict[str, str], job: str):
    """``[text](Profile/Projects/<name>.md)`` links repointed to the moved pages. -> (pages changed, pages that
    could not be changed)."""
    from urllib.parse import quote, unquote
    from src.vault import editor as vault_editor, history as vault_history, store as vs, trust as vault_trust
    if not mapping:
        return 0, []
    root = vs.owner_root(owner or None)
    low = {k.casefold(): v for k, v in mapping.items()}
    changed, failed = 0, []

    def sub(m):
        raw = m.group(2)
        angle = raw.startswith("<")
        target = unquote(raw[1:-1] if angle else raw)
        lead = "/" if target.startswith("/") else ""
        base, hash_, frag = target.lstrip("/").partition("#")
        new = low.get(base.casefold())
        if not new:
            return m.group(0)
        new = lead + new + (hash_ + frag)
        rep = f"<{new}>" if angle or (" " in new and "%" not in raw) else (quote(new) if "%" in raw else new)
        return m.group(1) + rep + m.group(3)
    for path in sorted(root.rglob("*.md")):
        rel = vs.rel_path(root, path)
        if rel.split("/", 1)[0].startswith("."):
            continue
        try:
            data = path.read_bytes()
        except OSError:
            failed.append(rel)
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if OLD_FOLDER.casefold() not in unquote(text).casefold():
            continue
        from src.vault import library
        _fm, body = library._split(text)
        new_body = _MD_LINK.sub(sub, body)
        if new_body == body:
            continue
        level = vault_trust.level_of_path(owner or None, rel)
        try:
            with vault_history.actor("system", job=job, reason="links to moved project pages", trust=level):
                vault_editor.save_page(owner or None, rel, body=new_body, base_hash=vs._hash(data), view=False)
            changed += 1
        except Exception:
            logger.warning("Project spot move: links in %s not rewritten", rel, exc_info=True)
            failed.append(rel)
    return changed, failed


def move_owner(owner, *, job: Optional[str] = None, state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Move one owner's old project pages. Returns {moved, logs, merged, failed, relinked, job}; one failing
    page leaves the others moving (it stays pending); links still pointing at old paths count as failed and are
    retried on the next run (the old -> new map is recorded)."""
    from src.projects import store as projects
    from src.vault import editor as vault_editor, history as vault_history, library, store as vs
    from src.vault import trust as vault_trust
    job = job or f"project-spots-{uuid.uuid4().hex[:10]}"
    state = state if state is not None else _state()
    key = owner or ""
    todo = state.setdefault("unfinished", {}).setdefault(key, [])
    todo[:] = [e for e in todo if isinstance(e, dict) and e.get("note")]
    mapping = state.setdefault("relink", {}).setdefault(key, {})
    root = vs.owner_root(owner or None)
    out: Dict[str, Any] = {"moved": 0, "logs": 0, "merged": 0, "failed": [], "relinked": 0, "job": job}
    old_folder = OLD_FOLDER.casefold()
    token = _MOVING.set(True)
    try:
        with vs._history().actor("external", reason="changed outside Outis"):
            vs.scan_owner(owner or None)
        for entry in list(todo):
            try:
                out["logs"] += bool(_finish(owner, entry, job))
                todo.remove(entry)
                _save(state)
            except Exception as exc:
                out["failed"].append({"path": entry["note"], "error": str(exc)[:200]})
        for rel in pending(owner):
            try:
                name = rel.rsplit("/", 1)[-1][:-3]
                pid = library._page_pid(owner, rel) or ""
                cur = library.project_pages(owner).get(pid) if pid else None
                if cur and (cur == rel or cur.rsplit("/", 1)[0].casefold() == old_folder):
                    cur = None
                if cur:
                    entry = _entry(owner, cur, pid, cur)
                    todo.append(entry)
                    _save(state)
                    _merge_into(owner, rel, cur, job)
                    mapping[rel] = cur
                    _save(state)
                    out["merged"] += 1
                else:
                    spot = _free(owner, pid, name)
                    title = spot.rsplit("/", 1)[-1]
                    note = f"{spot}/{title}.md"
                    entry = _entry(owner, note, pid, rel)
                    todo.append(entry)
                    _save(state)
                    level = vault_trust.level_of_path(owner or None, rel)
                    with vault_history.actor("system", job=job, reason="project page moved to its wiki folder",
                                             trust=level):
                        if (root / note).exists():
                            taken = vs._unique(root / spot / f"{title} notes.md")
                            vault_editor.move_page(owner or None, note, folder=spot, title=taken.stem)
                        vault_editor.move_page(owner or None, rel, folder=spot, title=title, special=True)
                    mapping[rel] = note
                    _save(state)
                    if pid and library._row_exists(owner, pid):
                        projects.remember_spot(owner, pid, spot)
                    out["moved"] += 1
                out["logs"] += bool(_finish(owner, entry, job))
                todo.remove(entry)
                _save(state)
            except Exception as exc:
                logger.warning("Project spot move: %s not moved: %s", rel, exc)
                out["failed"].append({"path": rel, "error": str(exc)[:200]})
        if mapping:
            try:
                out["relinked"], bad = _relink_markdown(owner, dict(mapping), job)
            except Exception as exc:
                logger.warning("Project spot move: markdown links not rewritten", exc_info=True)
                bad = [f"links ({type(exc).__name__})"]
            if bad:
                out["failed"].extend({"path": b, "error": "links to moved project pages not rewritten"}
                                     for b in bad[:20])
            else:
                mapping.clear()
    finally:
        _MOVING.reset(token)
    if not todo:
        state["unfinished"].pop(key, None)
    if not mapping:
        state["relink"].pop(key, None)
    try:
        old = vs.confine(root, OLD_FOLDER)
        if old.is_dir() and not any(old.iterdir()):
            old.rmdir()
    except OSError:
        pass
    return out


def _owner_due(owner, state: Dict[str, Any]) -> bool:
    key = owner or ""
    return bool(pending(owner)) or bool((state.get("unfinished") or {}).get(key)) or \
        bool((state.get("relink") or {}).get(key))


def _note_result(state: Dict[str, Any], owner, got: Dict[str, Any]) -> None:
    """Per-owner backoff: failures push the next on-demand try out (``ensure_moved``); success clears it."""
    key = owner or ""
    backoff = state.setdefault("backoff", {})
    if got.get("failed"):
        fails = int((backoff.get(key) or {}).get("fails") or 0) + 1
        backoff[key] = {"fails": fails, "at": time.time()}
    else:
        backoff.pop(key, None)


def _backed_off(state: Dict[str, Any], owner) -> bool:
    got = (state.get("backoff") or {}).get(owner or "")
    if not got:
        return False
    wait = min(C.PROJECT_SPOT_MOVE_BACKOFF_SECONDS * 2 ** (int(got.get("fails") or 1) - 1),
               C.PROJECT_SPOT_MOVE_BACKOFF_MAX_SECONDS)
    return time.time() < float(got.get("at") or 0) + wait


def apply() -> Dict[str, Any]:
    """Backup, then every owner's move (backoff ignored: startup and its retries). No old pages anywhere =
    nothing (no backup). ``failed`` lists pages left for the next run."""
    from src.vault import store as vs
    if not vs.enabled():
        return {"status": "off"}
    with _LOCK:
        state = _state()
        owners = [o for o in _owners() if _owner_due(o, state)]
        if not owners:
            return {"status": "clean"}
        _backup(state)
        done = []
        for owner in owners:
            try:
                got = move_owner(owner, state=state)
            except Exception as exc:
                logger.warning("Project spot move: owner %s stopped: %s", owner or "default", exc)
                got = {"failed": [{"path": "", "error": str(exc)[:200]}]}
            _note_result(state, owner, got)
            done.append({"owner": owner or "", **got})
            logger.info("Project pages moved to their wiki folders (%s): %s", owner or "default", got)
        state.setdefault("runs", []).append({"owners": done})
        _save(state)
    failed = any(d.get("failed") for d in done)
    return {"status": "partial" if failed else "done", "owners": done}


def status(owner, *, admin: bool = False) -> Dict[str, Any]:
    """Caller's pending pages and unfinished moves; the backup id and every owner's runs for admins only."""
    state = _state()
    out: Dict[str, Any] = {"pending": pending(owner),
                           "unfinished": [e.get("note") for e in (state.get("unfinished") or {}).get(owner or "")
                                          or [] if isinstance(e, dict)]}
    if admin:
        out["state"] = state
    return out


def ensure_moved(owner) -> None:
    """Old pages of ``owner`` moved now (before a project page is made); best effort, never raises; after a
    failed try it waits out the owner's backoff."""
    if _MOVING.get() or not pending(owner):
        return
    from src.vault import store as vs
    if not vs.enabled():
        return
    try:
        with _LOCK:
            if not pending(owner):
                return
            state = _state()
            if _backed_off(state, owner):
                return
            _backup(state)
            got = move_owner(owner, state=state)
            _note_result(state, owner, got)
            state.setdefault("runs", []).append({"owners": [{"owner": owner or "", **got}]})
            _save(state)
    except Exception:
        logger.warning("Project spot move for %s not run yet", owner or "default", exc_info=True)
        try:
            with _LOCK:
                state = _state()
                _note_result(state, owner, {"failed": [{"path": ""}]})
                _save(state)
        except Exception:
            pass


async def startup_loop() -> None:
    """After startup (vault scan first): move when old project pages are found; failures retried."""
    await asyncio.sleep(C.KNOWLEDGE_MIGRATION_START_DELAY_SECONDS)
    for _ in range(3):
        try:
            got = await asyncio.to_thread(apply)
            if got.get("status") != "partial":
                return
            logger.warning("Project spot move: some pages left (retry in %ss)", C.KNOWLEDGE_MIGRATION_RETRY_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Project spot move paused (retry in %ss): %s", C.KNOWLEDGE_MIGRATION_RETRY_SECONDS, exc)
        await asyncio.sleep(C.KNOWLEDGE_MIGRATION_RETRY_SECONDS)
