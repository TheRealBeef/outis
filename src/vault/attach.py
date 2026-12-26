"""``organise_wiki attach`` / editor upload: a file (any allowed type, src/vault/file_types.py) copied into the
wiki media folder or a note's attachments folder (undoable)."""
from __future__ import annotations

import hashlib
import os
from typing import Any, Dict, Optional

from src.vault import store as vs
from src.vault.store import VaultError


def media_subfolder(value: Any) -> str:
    """Optional folder under the media folder: safe parts only."""
    from core.path_policy import RelPathRules, clean_rel_path
    clean = clean_rel_path(value, RelPathRules(
        absolute="strip", spaces="strip", dot="drop", allow_empty=True, max_len=None, error=VaultError,
        message="folder must be a folder under the wiki media folder"))
    return "/".join(vs.safe_filename(p) for p in clean.split("/")) if clean else ""


def attach(owner, name: str, data: bytes, *, folder: Any = "", outside: bool = False,
           home: Optional[str] = None) -> Dict[str, str]:
    """Write ``data`` (file ``name``) under the media folder (or a note's folder ``home``: same bytes reused,
    embed by full path); free name on clash. Returns {path, embed}."""
    from src.vault import file_types, gallery as vault_gallery, history as vault_history
    owner = owner or None
    stem, ext = os.path.splitext(os.path.basename(str(name or "")))
    ext = ext.lower()
    file_types.check(name, data)
    if len(data) > vault_gallery._max_bytes(name):
        raise VaultError("The file is too large for the wiki")
    sub = media_subfolder(folder)
    root = vs.owner_root(owner, create=True)
    digest = hashlib.sha256(data).hexdigest()
    with vs._LOCK:
        base = vs.confine(root, home if home else "/".join(p for p in (vs.media_folder(), sub) if p))
        base.mkdir(parents=True, exist_ok=True)
        want = base / f"{vs.safe_filename(stem)}{ext}"
        if home and want.is_file() and not want.is_symlink() and hashlib.sha256(want.read_bytes()).hexdigest() == digest:
            rel = vs.rel_path(root, want)
            return {"path": rel, "embed": _embed(rel, rel)}
        dest = vs._unique(want)
        n = 2
        while (root / vault_gallery._spec_rel(vs.rel_path(root, dest))).exists():
            dest = vs._unique(want.with_name(f"{want.stem} {n}{ext}"))
            n += 1
        vs.confine(root, vs.rel_path(root, dest))
        vault_gallery._write_bytes(dest, data)
        rel = vs.rel_path(root, dest)
    vault_history.record_media(owner, rel, digest, outside=outside)
    vault_gallery.forget_sync(owner)
    return {"path": rel, "embed": _embed(rel, rel if home else vault_gallery.embed_target(owner, rel))}


def _embed(rel: str, target: str) -> str:
    """Images / videos / audio embed (``![[x]]``); other files a link pill (``[[x|name]]``, preview card)."""
    from src.vault import file_types
    if file_types.group_of(rel) in ("image", "video", "audio"):
        return f"![[{target}]]"
    return f"[[{target}|{os.path.basename(rel)}]]"


def read_workspace_file(path: str, cap: int) -> bytes:
    """Regular, single-link file at real ``path``, no symlink followed; refused over ``cap`` bytes."""
    import stat
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise VaultError("attach takes a file")
        if st.st_size > cap:
            raise VaultError("The file is too large for the wiki")
        with os.fdopen(fd, "rb", closefd=False) as fh:
            data = fh.read(cap + 1)
    finally:
        os.close(fd)
    if len(data) > cap:
        raise VaultError("The file is too large for the wiki")
    return data


def lexical_path(base: str, home: str, raw: str, mount: str) -> str:
    """Model path as written, joined but not resolved (symlink check)."""
    p = os.path.expanduser(str(raw or "").strip())
    if p == mount:
        p = base
    elif p.startswith(mount + "/"):
        p = os.path.join(base, p[len(mount) + 1:])
    elif not os.path.isabs(p):
        p = os.path.join(home or base, p)
    return os.path.normpath(p)

