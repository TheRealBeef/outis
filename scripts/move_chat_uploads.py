#!/usr/bin/env python3
"""one-off idempotent move of chat uploads into chat workspace folders.

Step 1: referenced UPLOAD_DIR attachments -> chat's Uploads (same id).
Step 2: old ``Uploads/<chat> (<id8>)/`` copies -> ``Chats/<chat>/Uploads/``.
Never replaces a file; never removes before copy checked.

    docker exec -u 1000:1500 outis python -m scripts.move_chat_uploads --data /app/data --workspace /workspace
    python -m scripts.move_chat_uploads --dry-run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple


def _setup(data: Optional[str], workspace: Optional[str]) -> None:
    if data:
        os.environ["OUTIS_DATA_DIR"] = os.path.abspath(data)
    if workspace:
        os.environ["OUTIS_WORKSPACE_DEFAULT"] = os.path.abspath(workspace)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)


def _sha(path: str) -> Tuple[int, str]:
    h, size = hashlib.sha256(), 0
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            size += len(chunk)
            h.update(chunk)
    return size, h.hexdigest()


def attachment_sessions() -> Dict[str, List[Tuple[str, str]]]:
    """upload id -> [(message time, session id)] from user message metadata."""
    from core.database import ChatMessage, ChatMessageArchive, SessionLocal
    from core.attachment_refs import attachment_refs_from_metadata
    out: Dict[str, List[Tuple[str, str]]] = {}
    with SessionLocal() as db:
        rows = []
        for model in (ChatMessage, ChatMessageArchive):
            rows += db.query(model.session_id, model.meta_data, model.timestamp).all()
        for sid, meta, ts in rows:
            if not meta:
                continue
            try:
                data = json.loads(meta) if isinstance(meta, str) else meta
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            for ref in attachment_refs_from_metadata(data):
                aid = str(ref.get("attachment_id") or "")
                if aid:
                    out.setdefault(aid, []).append((str(ts or ""), str(sid)))
    return out


def _sessions() -> Dict[str, Dict[str, Any]]:
    from core.database import Session, SessionLocal
    with SessionLocal() as db:
        return {r.id: {"owner": r.owner, "name": r.name or "", "archived": bool(r.archived),
                       "trashed": r.trashed_at is not None} for r in db.query(Session).all()}


def move_upload_dir(handler, sessions: Dict[str, Dict[str, Any]], *, dry_run: bool,
                    say) -> Tuple[int, int]:
    """Step 1. Returns (moved, failed)."""
    from src.workspace import files as wf
    refs = attachment_sessions()
    index = handler._load_upload_index(fail_on_error=True)
    rows: Dict[str, Dict[str, Any]] = {}
    for row in index.values():
        if isinstance(row, dict) and row.get("id"):
            rows.setdefault(str(row["id"]), row)
    moved = failed = 0
    for aid in sorted(refs):
        row = rows.get(aid)
        if row is None or row.get("workspace"):
            continue
        path = str(row.get("path") or "")
        if not path or not os.path.isfile(path) or not handler._inside_upload_dir(path):
            say(f"uploads: {aid}: no file in the upload folder; left alone")
            continue
        chats = [sid for _ts, sid in sorted(refs[aid]) if sid in sessions and not sessions[sid]["trashed"]]
        chats = list(dict.fromkeys(chats))
        if not chats:
            say(f"uploads: {aid}: only chats in the Trash (or gone) use it; left in the upload folder")
            continue
        sid = chats[0]
        extra = f" (also in {len(chats) - 1} other chat(s), shown from this one)" if len(chats) > 1 else ""
        name = row.get("original_name") or row.get("name") or aid
        if dry_run:
            say(f"uploads: would move {path} ({name}) into chat {sid[:8]} '{sessions[sid]['name']}'{extra}")
            moved += 1
            continue
        real = wf.place_chat_upload(sessions[sid]["owner"], sid, aid, handler)
        if real and not handler._inside_upload_dir(real):
            say(f"uploads: moved {path} -> {real}{extra}")
            moved += 1
        else:
            say(f"uploads: {aid} ({name}): NOT moved (left in the upload folder)")
            failed += 1
    return moved, failed


def _ensure_archived_folder(root, name: str, sid: str) -> str:
    """``Chats/Archived/<name>`` with the chat's marker (made when missing)."""
    from src import constants as C
    from src.workspace import files as wf
    rel = f"{C.CHATS_WORKSPACE_FOLDER}/{C.WORKSPACE_ARCHIVED_FOLDER}/{name}"
    fd = wf._open_dir(root, rel.split("/"), create=True)
    try:
        if wf._read_marker(fd) is None:
            mfd = os.open(C.WORKSPACE_CHAT_MARKER, wf._NEW_FILE_FLAGS, 0o644, dir_fd=fd)
            wf._share_new_file(mfd, fd)
            with os.fdopen(mfd, "w", encoding="utf-8") as fh:
                json.dump({"session_id": sid}, fh)
    finally:
        os.close(fd)
    return rel


def _files_under(base: str) -> List[str]:
    out = []
    for cur, dirs, files in os.walk(base, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(cur, d)))
        for name in sorted(files):
            out.append(os.path.relpath(os.path.join(cur, name), base))
    return out


def _move_file(root, owner, src_abs: str, dst_folder: str, rel: str, *, dry_run: bool, say) -> bool:
    """Move one old copy into ``dst_folder``/``rel``; same bytes there = just remove."""
    from src import constants as C
    from src.workspace import files as wf
    if os.path.islink(src_abs) or not os.path.isfile(src_abs):
        say(f"workspace: {src_abs}: not a plain file; left alone")
        return False
    if os.path.basename(rel) == C.WORKSPACE_CHAT_MARKER:
        return True
    size, sha = _sha(src_abs)
    parts = rel.split(os.sep)
    folder = "/".join([dst_folder, *parts[:-1]])
    target = os.path.join(root.path, folder, parts[-1])
    if os.path.isfile(target) and not os.path.islink(target) and _sha(target) == (size, sha):
        if dry_run:
            say(f"workspace: would drop {src_abs} (same file at {target})")
            return True
        os.unlink(src_abs)
        wf._prov_take(owner, src_abs)
        say(f"workspace: dropped {src_abs} (same file at {target})")
        return True
    if dry_run:
        say(f"workspace: would move {src_abs} -> {os.path.join(root.path, folder)}/")
        return True
    new_rel, _new = wf._store_in_folder(root, folder, src_abs, parts[-1], size, sha)
    new_abs = os.path.join(root.path, new_rel)
    if _sha(new_abs) != (size, sha):
        say(f"workspace: {src_abs}: copy does not match; left alone")
        return False
    wf._prov_move(owner, src_abs, new_abs)
    os.unlink(src_abs)
    say(f"workspace: moved {src_abs} -> {new_abs}")
    return True


def _remove_empty(base: str) -> None:
    from src import constants as C
    for cur, dirs, files in os.walk(base, topdown=False, followlinks=False):
        if files == [C.WORKSPACE_CHAT_MARKER] and not dirs:
            try:
                os.unlink(os.path.join(cur, C.WORKSPACE_CHAT_MARKER))
            except OSError:
                continue
        try:
            os.rmdir(cur)
        except OSError:
            pass


def move_old_folders(sessions: Dict[str, Dict[str, Any]], *, dry_run: bool, say) -> Tuple[int, int]:
    """Step 2. Returns (moved or dropped files, failures)."""
    from src import constants as C
    from src.workspace import files as wf
    root = wf.default_root()
    if root is None:
        return 0, 0
    done = failed = 0
    old_bases = (C.WORKSPACE_UPLOADS_FOLDER, f"{C.WORKSPACE_UPLOADS_FOLDER}/{C.WORKSPACE_ARCHIVED_FOLDER}")
    for base in old_bases:
        for rel, sid in wf._scan_chat_folders(root, base):
            if rel == f"{C.WORKSPACE_UPLOADS_FOLDER}/{C.WORKSPACE_ARCHIVED_FOLDER}":
                continue
            info = sessions.get(sid)
            name = rel.rsplit("/", 1)[-1]
            owner = info["owner"] if info else None
            live = bool(info) and not info["archived"] and not info["trashed"]
            if dry_run:
                where = f"Chats/<{name}>/Uploads" if live else f"Chats/Archived/{name}/Uploads"
                dst = None
            else:
                try:
                    folder = (wf.chat_folder(owner, root, sid) if live
                              else _ensure_archived_folder(root, name, sid))
                except Exception as exc:
                    say(f"workspace: {rel}: no chat folder ({exc}); left alone")
                    failed += 1
                    continue
                dst = f"{folder}/{C.WORKSPACE_UPLOADS_FOLDER}"
                where = dst
            src_abs = os.path.join(root.path, rel)
            say(f"workspace: {rel} -> {where}")
            for item in _files_under(src_abs):
                try:
                    ok = _move_file(root, owner, os.path.join(src_abs, item), dst or "", item,
                                    dry_run=dry_run, say=say)
                except Exception as exc:
                    say(f"workspace: {os.path.join(src_abs, item)}: {exc}; left alone")
                    ok = False
                if ok:
                    done += 1
                else:
                    failed += 1
            if not dry_run:
                _remove_empty(src_abs)
    if not dry_run:
        for base in reversed(old_bases):
            try:
                os.rmdir(os.path.join(root.path, base))
            except OSError:
                pass
    return done, failed


def run(*, dry_run: bool = False, say=print) -> int:
    from src.constants import UPLOAD_DIR
    from src.documents.uploads import UploadHandler
    handler = UploadHandler(os.path.dirname(os.path.realpath(UPLOAD_DIR)), os.path.realpath(UPLOAD_DIR))
    sessions = _sessions()
    moved, failed = move_upload_dir(handler, sessions, dry_run=dry_run, say=say)
    done, failed2 = move_old_folders(sessions, dry_run=dry_run, say=say)
    verb = "would move" if dry_run else "moved"
    say(f"chat uploads: {verb} {moved} attachment(s) from the upload folder, {done} file(s) from old "
        f"workspace Uploads/ folders; {failed + failed2} left alone after a problem.")
    return 1 if failed + failed2 else 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--data", help="the app's data folder (OUTIS_DATA_DIR)")
    parser.add_argument("--workspace", help="the default workspace (OUTIS_WORKSPACE_DEFAULT)")
    parser.add_argument("--dry-run", action="store_true", help="print what would move, change nothing")
    args = parser.parse_args(argv)
    _setup(args.data, args.workspace)
    return run(dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
