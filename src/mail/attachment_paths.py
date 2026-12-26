"""Per-principal email attachment extraction dirs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def attachment_scope_dir(root, folder, uid, *, owner, account_id) -> Path:
    """Extraction dir for one message's attachments.
    One hex segment, never raw UID/folder; containment checked after resolve."""
    scope = json.dumps(
        [str(owner or ""), str(account_id or ""), str(folder or ""), str(uid or "")],
        ensure_ascii=False,
    )
    base = Path(root).resolve()
    target = (base / hashlib.sha256(scope.encode("utf-8")).hexdigest()[:32]).resolve()
    if target.parent != base:
        raise ValueError("attachment directory escapes the extraction root")
    return target
