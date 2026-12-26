"""One address for a picture, video or audio shown in a chat (``![caption](ref)``, tool cards).

``ref``: an agent path (``/workspace/...``, or relative to the chat's own folder), ``gallery:<Image ID>`` or
``wiki:<path>``. Same access rules as the Workspace window and the wiki file route; media types only."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, BinaryIO, Dict, Iterator, List, Optional, Tuple

from src import constants as C
from src.workspace import files as wf

_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _roots(owner: Optional[str], session_id: Optional[str]) -> List[wf.Root]:
    """The chat's root, then the whole workspace (admin); the first refusal when neither is open to them."""
    out: List[wf.Root] = []
    first: Optional[wf.WorkspaceError] = None
    for sid in ([session_id] if session_id else []) + [None]:
        try:
            out.append(wf.resolve_root(owner, session_id=sid))
        except wf.WorkspaceError as exc:
            first = first or exc
    if not out:
        raise first or wf.WorkspaceError("No workspace folder is set up.", 404)
    return out


def _real_path(owner: Optional[str], ref: str, session_id: Optional[str], roots: List[wf.Root]) -> str:
    mount = C.WORKSPACE_MOUNT
    if ref == mount or ref.startswith(mount + "/"):
        base = wf.default_root_path()
        if not base:
            raise wf.WorkspaceError("No workspace folder is set up.", 404)
        return os.path.normpath(os.path.join(base, ref[len(mount):].lstrip("/")))
    if ref.startswith("/"):
        return os.path.normpath(ref)
    if roots[0].kind == "project":
        home = roots[0].path
    else:
        home = wf.chat_home(owner, session_id, create=False) if session_id else None
    return os.path.normpath(os.path.join(home or roots[0].path, ref))


def workspace_file(owner: Optional[str], ref: str, session_id: Optional[str] = None) -> Tuple[wf.Root, str]:
    """(root, path in it) of an agent path the user may read."""
    from core.path_confinement import is_inside
    roots = _roots(owner, session_id)
    real = _real_path(owner, ref, session_id, roots)
    for root in roots:
        if real != root.path and is_inside(root.path, real):
            return root, os.path.relpath(real, root.path).replace(os.sep, "/")
    raise wf.WorkspaceError("That file is outside your workspace.", 404)


def wiki_path(owner: Optional[str], ref: str) -> Optional[str]:
    """Wiki path of a ``gallery:`` / ``wiki:`` ref; None = a workspace path."""
    low = ref.lower()
    if low.startswith("wiki:"):
        return ref[5:].strip()
    if not low.startswith("gallery:"):
        return None
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == ref[8:].strip(), GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is None or not row.vault_path:
            raise wf.WorkspaceError("Not found.", 404)
        return str(row.vault_path)


def require_media(name: str) -> None:
    from src.vault import file_types
    if file_types.group_of(name) not in C.CHAT_MEDIA_KINDS:
        raise wf.WorkspaceError("Only pictures, video and audio are shown here.", 415)


def open_media(owner: Optional[str], ref: str, session_id: Optional[str] = None) -> Tuple[BinaryIO, int, Path]:
    root, rel = workspace_file(owner, ref, session_id)
    require_media(rel)
    fh, size, path, _rel = wf.open_file(root, rel)
    return fh, size, path


def byte_range(header: Optional[str], size: int) -> Optional[Tuple[int, int]]:
    """(first, last) of a single-range header; None = send it whole. ValueError = not satisfiable."""
    m = _RANGE.match(str(header or "").strip())
    if not m or not (m.group(1) or m.group(2)):
        return None
    if not m.group(1):
        first, last = max(0, size - int(m.group(2))), size - 1
        if not int(m.group(2)):
            raise ValueError("empty range")
    else:
        first = int(m.group(1))
        last = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
    if first >= size or last < first:
        raise ValueError("range outside the file")
    return first, last


def headers_for(name: str) -> Tuple[str, Dict[str, str]]:
    from src.vault import file_types
    return file_types.serving(name)


def iter_range(fh: BinaryIO, first: int, last: int) -> Iterator[bytes]:
    fh.seek(first)
    return wf.iter_handle(fh, last - first + 1)


def clean_ref(raw: Any) -> str:
    ref = str(raw or "").strip()
    return ref[len("sandbox:"):] if ref.lower().startswith("sandbox:/") else ref
