"""Wiki draw pad: a drawing saved as SVG in the page's attachments folder (``place``), or saved again over the
same file when it is one of ours (``DRAWING_MARKER`` on the root element)."""
from __future__ import annotations

from typing import Dict, Optional

import src.constants as C
from src.vault import store as vs
from src.vault.store import VaultError


def is_drawing(data: bytes) -> bool:
    head = data[:2048].decode("utf-8", errors="replace").lstrip()
    return head.startswith("<svg") and C.DRAWING_MARKER in head.split(">", 1)[0]


def save(owner, page: Optional[str], data: bytes, *, path: str = "", name: str = "Drawing.svg") -> Dict[str, str]:
    """New drawing -> {path, embed} beside ``page``; ``path`` given = that drawing file rewritten in place."""
    from src.vault import attachments, gallery as vault_gallery
    if len(data) > C.DRAWING_MAX_BYTES:
        raise VaultError("The drawing is too large")
    if not is_drawing(data):
        raise VaultError("Not a drawing from the draw pad")
    owner = owner or None
    if not path:
        stem = (name or "Drawing.svg").rsplit(".", 1)[0] or "Drawing"
        return attachments.place(owner, page or None, stem + ".svg", data)
    if not path.lower().endswith(".svg"):
        raise VaultError("A drawing is an .svg file")
    root = vs.owner_root(owner)
    with vs._LOCK:
        dest = vs.confine(root, path)
        if not dest.is_file() or dest.is_symlink():
            raise VaultError("File not found")
        if not is_drawing(dest.read_bytes()):
            raise VaultError("That file is not a drawing from the draw pad; nothing was saved")
        vault_gallery._write_bytes(dest, data)
        rel = vs.rel_path(root, dest)
    vs.bump()  # same file, new bytes: no new media row (its Undo would trash the drawing)
    vault_gallery.forget_sync(owner)
    return {"path": rel, "embed": f"![[{rel}]]"}
