"""Every per-owner store is registered and follows user delete / rename."""
import os
import time

import pytest

from core import json_store as js
from src.data import owner_data as od

CENTRAL = {
    "prefs", "tasks", "entities", "templates", "persona_state", "profile", "projects", "organise_cards",
    "organise_harvest_marks", "effect_log_owners", "skill_history", "knowledge_uses",
    "lookout_effects", "workspace_files", "keyvault", "skill_usage", "owner_folders", "vault",
    "seen_marks", "chats", "research_reports", "uploads", "owner_rows",
}


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Every DATA_DIR path constant and every generic store path under tmp_path."""
    import src.constants as C
    data = os.path.abspath(C.DATA_DIR)
    for name in dir(C):
        value = getattr(C, name)
        if name.isupper() and isinstance(value, str) and os.path.abspath(value).startswith(data + os.sep):
            monkeypatch.setattr(C, name, str(tmp_path / os.path.relpath(value, data)))
    stores = od.registered_owner_stores()
    for name, entry in stores.items():
        st = entry.store
        if isinstance(st, js.OwnerFileStore):
            monkeypatch.setattr(st, "_folder", str(tmp_path / "generic" / name))
        elif isinstance(st, js.OwnerDirStore):
            monkeypatch.setattr(st, "_base", str(tmp_path / "generic" / name))
        elif isinstance(st, js.JsonStore):
            monkeypatch.setattr(st, "_path", str(tmp_path / "generic" / f"{name}.json"))
    return stores


def _lookout_log():
    from src.lookout import log
    return (lambda o: log.record(o, "offered", card="c1", kind="hint"),
            lambda o: any(e.get("owner") == o for e in log._read()))


def _plan_cache():
    from src.organise import plan_cache
    return (lambda o: plan_cache.put(o, "fp1", [{"op": "keep"}]),
            lambda o: bool(plan_cache.load(o)))


def _trash_ledger():
    from src.data import trash
    return (lambda o: trash.stamp(o, "docs", f"{o}-1"),
            lambda o: any(e.get("owner") == o for e in trash._ledger_read().values()))


def _held_calls():
    from src.automations import held_calls
    return (lambda o: held_calls.hold(f"auto-{o}", owner=o, tool="send_email", content="{}"),
            lambda o: any(e.get("owner") == o for e in held_calls.snapshot().values()))


def _mcp_held():
    from src.mcp_host import held
    return (lambda o: held.hold(owner=o, where="outis", tool="mcp__s__t", args={}),
            lambda o: any(e.get("owner") == o for e in held._load().values()))


def _memory_trash():
    from src.memory import trash
    return (lambda o: trash.keep({"id": f"m-{o}", "owner": o, "text": "x"}),
            lambda o: bool(trash.list_trashed(o)) and all(
                r["entry"]["owner"] == o for r in trash.list_trashed(o)))


def _skill_trash():
    from src.skills import trash
    return (lambda o: trash._write({**trash._read(), trash._key(o, "s"): "active"}),
            lambda o: trash._key(o, "s") in trash._read())


def _message_undo():
    from src.chat import message_undo
    return (lambda o: message_undo.hold(o, "chat1", [{"id": 1}]),
            lambda o: any(i.get("owner") == o for i in message_undo._read().values()))


def _knowledge_state():
    from src.organise import library_state
    return (lambda o: library_state._update(o, lambda e: e.update(last_lift=time.time())),
            lambda o: bool(library_state.get(o)))


def _lookout_trends():
    from src.lookout import effects
    return (lambda o: effects._bump(o, "hint", "chat", "offered"),
            lambda o: o in effects._tread())


def _mail_rows():
    import sqlite3
    from src.mail import route_helpers as rh
    rh._init_scheduled_db()

    def seed(o):
        with sqlite3.connect(rh.SCHEDULED_DB) as conn:
            conn.execute("INSERT INTO email_summaries (message_id, owner, summary, created_at) VALUES ('m', ?, 's', '')", (o,))

    def holds(o):
        with sqlite3.connect(rh.SCHEDULED_DB) as conn:
            return bool(conn.execute("SELECT 1 FROM email_summaries WHERE owner = ?", (o,)).fetchone())
    return seed, holds


CUSTOM = {
    "mail_rows": _mail_rows,
    "lookout_log": _lookout_log, "organise_plan_cache": _plan_cache, "trash_ledger": _trash_ledger,
    "automation_held_calls": _held_calls, "memory_trash": _memory_trash, "skill_trash": _skill_trash,
    "message_undo": _message_undo, "knowledge_state": _knowledge_state, "lookout_trends": _lookout_trends,
    "mcp_held_calls": _mcp_held,
}


def _generic_ops(st):
    if isinstance(st, js.OwnerKeyedStore):
        return (lambda o: st.put(o, {"v": 1}), lambda o: st.get(o) is not None)
    if isinstance(st, js.OwnerFileStore):
        return (lambda o: st.write(o, {"owner": o, "v": 1} if st.owner_field else {"v": 1}),
                lambda o: os.path.exists(st.path(o)) and (not st.owner_field or st.read(o).get("owner") == o))

    def seed(o):
        os.makedirs(st.path(o), exist_ok=True)
        (open(os.path.join(st.path(o), "f.json"), "w")).close()
    return seed, lambda o: os.path.isfile(os.path.join(st.path(o), "f.json"))


def _ops(name, entry):
    return CUSTOM[name]() if name in CUSTOM else _generic_ops(entry.store)


def _walkable(stores):
    return {n: e for n, e in stores.items() if n not in CENTRAL}


def test_every_store_drops_a_deleted_user(isolated):
    for name, entry in _walkable(isolated).items():
        seed, holds = _ops(name, entry)
        seed("alice")
        seed("bob")
        entry.move("alice", None)
        assert not holds("alice"), name
        assert holds("bob"), name


def test_a_corrupt_trash_ledger_is_not_rewritten_empty(isolated, caplog):
    from src.data import trash
    trash.stamp("alice", "docs", "1")
    trash.stamp("bob", "docs", "2")
    trash.stamp("bob", "docs", "3")
    trash._ledger_path().write_text('{"docs:1": ', encoding="utf-8")
    trash.stamp("carol", "docs", "4")
    # backup = the file before the last write: one write behind, never empty
    assert sorted(trash._ledger_read()) == ["docs:1", "docs:2", "docs:4"]
    assert "using its backup" in caplog.text
