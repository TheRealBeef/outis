"""State kept beside wiki files follows them when they move or are renamed: a canvas's history (versions keyed
by its path id, src/vault/canvas.py) and a PDF's highlights (src/vault/pdf_highlights.py). Called with every
file move mapping (attachments._chat_refs: note folders, folder moves, re-home) and by ``editor.move_file``."""
from __future__ import annotations

import logging
from typing import Dict

logger = logging.getLogger(__name__)


def carry(owner, mapping: Dict[str, str]) -> None:
    """``mapping`` = {old vault path: new vault path} of files already moved."""
    from src.vault import canvas as vault_canvas, history as vault_history, pdf_highlights
    for old, new in (mapping or {}).items():
        if not old or not new or old == new:
            continue
        try:
            if vault_canvas.is_canvas(old) and vault_canvas.is_canvas(new):
                vault_history.move_canvas(owner, old, new)
            elif old.lower().endswith(".pdf") and new.lower().endswith(".pdf"):
                pdf_highlights.move(owner, old, new)
        except Exception:
            logger.warning("file moves: state of %s not carried to %s", old, new, exc_info=True)
