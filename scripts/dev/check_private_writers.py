#!/usr/bin/env python3
"""Every place in src/ and core/ that writes to disk, and every table with text, against incognito chats.

A writer passes when its function asks ``core/private_chats.py`` (``private_work`` / ``has`` / ``text_hidden``) or uses
``core/private_files.py``. Any other one is on the list ``baselines/private_writers.txt`` under the reason why nothing
of an incognito chat reaches the disk there. Senders have one check each and are not listed: ``notify()``
(src/notify/notifications.py), ``fire_and_forget()`` (src/automations/webhooks.py).

    python scripts/dev/check_private_writers.py           # new or gone writers; exit 1
    python scripts/dev/check_private_writers.py --all     # the whole inventory

A new writer: does it get words of a chat (message, tool input or output, a query, a name)? Then ask
``private_chats.private_work(session_id)`` and skip, or keep it in memory. Else add it to the list.
"""
from __future__ import annotations

import ast
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
LIST = Path(__file__).with_name("baselines") / "private_writers.txt"
CHECKS = {"private_chats", "private_files"}
WRITERS = {"write_text", "write_bytes", "write_json", "atomic_write_json", "atomic_write_text", "mkstemp",
           "NamedTemporaryFile", "JsonStore", "OwnerKeyedStore", "OwnerFileStore", "FileHandler",
           "RotatingFileHandler"}
COPIES = {"copy", "copy2", "copyfile", "copytree"}
SEALED = "text kept in memory by core/private_rows.py"


def _writes(call: ast.Call) -> bool:
    func = call.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    on = ast.unparse(func.value) if isinstance(func, ast.Attribute) else ""
    if name in ("open", "fdopen"):
        if on == "os" and name == "open":
            return "O_CREAT" in ast.unparse(call) or "O_WRONLY" in ast.unparse(call)
        modes = [a.value for a in (*call.args, *(k.value for k in call.keywords if k.arg == "mode"))
                 if isinstance(a, ast.Constant) and isinstance(a.value, str) and len(a.value) < 4]
        return any(set(m) & set("wax+") for m in modes)
    return name in WRITERS or (name in COPIES and on == "shutil") or (name == "connect" and on == "sqlite3")


def writers() -> dict[str, bool]:
    """{"path::function": it asks}."""
    out: dict[str, bool] = {}
    for path in sorted([*(ROOT / "src").rglob("*.py"), *(ROOT / "core").rglob("*.py"), ROOT / "app.py"]):
        text = path.read_text(encoding="utf-8")

        def walk(node, names, asks):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    walk(child, [*names, child.name], asks or (not isinstance(child, ast.ClassDef) and any(
                        isinstance(n, ast.Name) and n.id in CHECKS for n in ast.walk(child))))
                    continue
                if isinstance(child, ast.Call) and _writes(child):
                    out[f"{path.relative_to(ROOT).as_posix()}::{'.'.join(names) or '-'}"] = asks
                walk(child, names, asks)
        walk(ast.parse(text), [], False)
    return out


def tables() -> dict[str, bool]:
    """{"table::Name": sealed}, those with a text column."""
    from sqlalchemy import JSON, Text
    from core import database, private_rows
    return {f"table::{m.class_.__name__}": m.class_.__name__ in private_rows._TABLES
            for m in database.Base.registry.mappers
            if any(isinstance(c.type, (Text, JSON)) for c in m.columns)}


def listed() -> dict[str, str]:
    """{writer: reason}; a reason is a line ending in ":", its writers follow."""
    out, reason = {}, ""
    for line in LIST.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.endswith(":"):
            reason = line[:-1]
        elif line and not line.startswith("#"):
            out[line] = reason
    return out


def problems() -> list[str]:
    found, known = {**writers(), **tables()}, listed()
    return ([f"new, not checked and not listed: {w}" for w, ok in sorted(found.items()) if not ok and w not in known]
            + [f"listed but gone or checked now: {w}" for w in sorted(known) if found.get(w, True)])


def main() -> int:
    if "--all" in sys.argv:
        groups = defaultdict(list)
        known = listed()
        for name, ok in {**writers(), **tables()}.items():
            groups[(SEALED if name.startswith("table::") else "asks") if ok else known.get(name, "?")].append(name)
        for reason, names in groups.items():
            print(f"{reason} ({len(names)}):", *(f"  {n}" for n in names), sep="\n")
        return 0
    bad = problems()
    print("\n".join(bad) or f"ok: {len(listed())} listed writers")
    return int(bool(bad))


if __name__ == "__main__":
    raise SystemExit(main())
