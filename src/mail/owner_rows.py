"""Owner rename / purge of the mail database (queued mail, caches)."""
from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from typing import Optional

from core.json_store import register_owner_store


def move_owner(old: Optional[str], new: Optional[str]) -> int:
    """Rows of ``old`` go to ``new``; ``new`` None deletes them."""
    from src.mail.route_helpers import SCHEDULED_DB
    if not old or not os.path.exists(SCHEDULED_DB):
        return 0
    changed = 0
    with closing(sqlite3.connect(SCHEDULED_DB, timeout=30)) as conn, conn:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        for table in tables:
            quoted = '"' + table.replace('"', '""') + '"'
            if "owner" not in {c[1] for c in conn.execute(f"PRAGMA table_info({quoted})")}:
                continue
            if new is None:
                cur = conn.execute(f"DELETE FROM {quoted} WHERE owner = ?", (old,))
            else:
                cur = conn.execute(f"UPDATE OR REPLACE {quoted} SET owner = ? WHERE owner = ?", (new, old))
            changed += cur.rowcount
    return changed


register_owner_store("mail_rows", move_owner)
