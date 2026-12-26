"""Journaled file actions (move / rename / copy / move to Trash) with Undo.

Each action returns an entry ``{op, root, from, to?, token?, size, mtime_ns, sha}`` (the file as the action left
it). The entry rides on a run change record (``undo_file``, src/automations/run_changes.py), so "Undo this run"
and per-action Undo (src/automations/run_undo.py) revert it; no separate store. Undo first checks the file is
still as the action left it (hash, else size + mtime) and that nothing took its old place: changed since or a
clash is reported, never overwritten.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, Optional, Tuple

from src import constants as C

logger = logging.getLogger(__name__)

CHANGED = "Changed since the run; left as it is."
GONE = "Gone since the run; left as it is."


class JournalError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def fingerprint(path: str) -> Dict[str, Any]:
    """{size, mtime_ns, sha} of a file (sha None past ``FOLDER_WATCH_HASH_MAX_BYTES``)."""
    from src.workspace.files import _hash_file
    st = os.stat(path, follow_symlinks=False)
    sha = _hash_file(path, C.FOLDER_WATCH_HASH_MAX_BYTES) if st.st_size <= C.FOLDER_WATCH_HASH_MAX_BYTES else None
    return {"size": int(st.st_size), "mtime_ns": int(st.st_mtime_ns), "sha": sha}


def same_file(path: str, fp: Dict[str, Any]) -> bool:
    """File at ``path`` is the one ``fp`` describes (hash when both have one, else size + mtime)."""
    try:
        now = fingerprint(path)
    except OSError:
        return False
    if now["size"] != fp.get("size"):
        return False
    if now.get("sha") and fp.get("sha"):
        return now["sha"] == fp["sha"]
    return now["mtime_ns"] == fp.get("mtime_ns")


def root_for(root_path: Any):
    """Workspace Root for a stored root path (vetted again), else None."""
    from src.workspace import files
    vetted = files._vet(str(root_path or ""))
    if not vetted:
        return None
    return files.Root(vetted, "path", alias=vetted == files.default_root_path())


def _parent_fd(root, rel: str, *, create: bool) -> Tuple[int, str]:
    from src.workspace import files
    parents, name = files._split(rel)
    return files._open_dir(root, parents, create=create), name


def _free_target(root, rel: str) -> str:
    """``rel`` or a free "name (2).ext" beside it; parent folders made."""
    from src.workspace import files
    files.resolve(root, rel, must_exist=False)
    fd, name = _parent_fd(root, rel, create=True)
    try:
        free = files._free_name(fd, name)
    finally:
        os.close(fd)
    parents = rel.rsplit("/", 1)[0] if "/" in rel else ""
    return f"{parents}/{free}" if parents else free


def _entry(op: str, root, src: str, dst: str = "", **extra: Any) -> Dict[str, Any]:
    out = {"op": op, "root": root.path, "from": src}
    if dst:
        out["to"] = dst
    out.update(extra)
    return out


def move(owner: Optional[str], root, rel: Any, to_rel: Any) -> Dict[str, Any]:
    """Move / rename ``rel`` to ``to_rel`` (same root; folders made; a taken name gets " (2)")."""
    from src.workspace import files
    src_path, rel = files.resolve(root, rel)
    if not src_path.is_file():
        raise JournalError("Only files are moved here.")
    to_rel = files.clean(to_rel)
    with files._LOCK:
        if to_rel == rel:
            return _entry("move", root, rel, rel, **fingerprint(str(src_path)), noop=True)
        final = _free_target(root, to_rel)
        files._rename(owner, root, rel, final)
        dst_path, _ = files.resolve(root, final)
    return _entry("move", root, rel, final, **fingerprint(str(dst_path)))


def copy(owner: Optional[str], root, rel: Any, to_folder: Any) -> Dict[str, Any]:
    """Copy ``rel`` into ``to_folder`` (free name)."""
    from src.workspace import files
    src_path, rel = files.resolve(root, rel)
    if not src_path.is_file():
        raise JournalError("Only files are copied here.")
    to_folder = files.clean(to_folder, allow_empty=True)
    if to_folder:
        files.resolve(root, to_folder, must_exist=False)
        os.close(files._open_dir(root, to_folder.split("/"), create=True))
    out = files.copy_items(owner, root, [rel], to_folder)
    made = (out.get("copied") or [{}])[0].get("path")
    if not made:
        raise JournalError("Not copied.")
    dst_path, _ = files.resolve(root, made)
    return _entry("copy", root, rel, made, **fingerprint(str(dst_path)))


def trash(owner: Optional[str], root, rel: Any) -> Dict[str, Any]:
    """Move ``rel`` to the Trash (restorable from Archive & Trash too)."""
    from src.workspace import files
    src_path, rel = files.resolve(root, rel)
    if not src_path.is_file():
        raise JournalError("Only files are moved to the Trash here.")
    fp = fingerprint(str(src_path))
    out = files.trash_paths(owner, root, [rel])
    token = (out.get("trashed") or [{}])[0].get("id")
    if not token:
        raise JournalError("Not moved to the Trash.")
    return _entry("trash", root, rel, token=str(token), **fp)


def describe(entry: Dict[str, Any]) -> str:
    """One line for the run's Changes list."""
    op, src, dst = entry.get("op"), entry.get("from") or "", entry.get("to") or ""
    if op == "move":
        same_dir = src.rsplit("/", 1)[0] == dst.rsplit("/", 1)[0] if "/" in src and "/" in dst else \
            ("/" not in src and "/" not in dst)
        return f"Renamed {src} to {dst.rsplit('/', 1)[-1]}" if same_dir else f"Moved {src} to {dst}"
    if op == "copy":
        return f"Copied {src} to {dst}"
    if op == "trash":
        return f"Moved {src} to the Trash"
    return f"File action on {src}"


def change_record(entry: Dict[str, Any], *, tool: str = "file_action", title: str = "") -> Dict[str, Any]:
    """Run change record carrying the journal entry."""
    from core.text_clip import clip
    return {"tool": tool, "title": clip(title or describe(entry), 200, flat=True), "undo_file": dict(entry)}


def _allowed(owner: Optional[str]) -> bool:
    from src.trust import security as trust_security
    return trust_security.owner_is_admin_or_single_user(owner)


def undo(owner: Optional[str], entry: Dict[str, Any]) -> Tuple[str, str]:
    """(status, message): undone | skipped (gone / changed / clash) | cannot | failed. Never overwrites."""
    from src.workspace import files
    op = entry.get("op")
    if op not in C.FILE_JOURNAL_OPS:
        return "cannot", "Unknown file action."
    if entry.get("noop"):
        return "undone", "Nothing was moved."
    if not _allowed(owner):
        return "cannot", "Workspace files are admin-only."
    root = root_for(entry.get("root"))
    if root is None:
        return "cannot", "Its workspace folder is gone or no longer allowed."
    src = str(entry.get("from") or "")
    try:
        if op == "trash":
            from src.data.trash import TrashError
            try:
                out = files.trash_restore(files.data_owner(owner, root), str(entry.get("token") or ""))
            except TrashError as exc:
                if getattr(exc, "status", 400) in (404, 409):
                    return "skipped", "Not in the Trash any more; left as it is."
                return "failed", str(exc)
            back = str(out.get("path") or src)
            return "undone", "Back from the Trash" + (f" as {back}." if back != src else ".")
        dst = str(entry.get("to") or "")
        try:
            dst_path, dst = files.resolve(root, dst)
        except files.WorkspaceError as exc:
            if exc.status == 404:
                return "skipped", GONE
            return "cannot", str(exc)
        if not same_file(str(dst_path), entry):
            return "skipped", CHANGED
        if op == "copy":
            files.trash_paths(owner, root, [dst])
            return "undone", "The copy went to the Trash."
        try:
            src_path, src = files.resolve(root, src, must_exist=False)
        except files.WorkspaceError as exc:
            return "cannot", str(exc)
        with files._LOCK:
            if os.path.lexists(str(src_path)):
                return "skipped", f"Something else is at {src} now; {dst} left where it is."
            fd, _name = _parent_fd(root, src, create=True)
            os.close(fd)
            try:
                files._rename(owner, root, dst, src)
            except files.WorkspaceError as exc:
                if exc.status == 409:
                    return "skipped", f"Something else is at {src} now; {dst} left where it is."
                raise
        return "undone", f"Back at {src}."
    except files.WorkspaceError as exc:
        return "failed", str(exc)
    except OSError as exc:
        logger.warning("file undo failed", exc_info=True)
        return "failed", f"Couldn't put it back ({type(exc).__name__})."
