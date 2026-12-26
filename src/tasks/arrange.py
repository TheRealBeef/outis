"""How task lists are arranged: board sections, folder, view, saved filters (``organise_tasks``).

Each change returns what its Undo needs; the ``undo_*`` functions are called by ``src/data/bulk_tidy._INTERNAL_UNDO``
and raise when the thing changed since.
"""
from __future__ import annotations

from typing import Any

from src.constants import TASK_LIST_VIEWS
from src.tasks import filters, store, write


def _key(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def sections_of(db, owner: str, list_id: str | None = None) -> dict[str, list]:
    """{list id: its sections, in board order}."""
    from core.database import TaskColumn
    q = db.query(TaskColumn).filter(TaskColumn.owner == owner)
    if list_id:
        q = q.filter(TaskColumn.list_id == list_id)
    out: dict[str, list] = {}
    for col in sorted(q.all(), key=lambda c: (int(c.sort_order or 0), _key(c.name))):
        if write.column_visible(col):
            out.setdefault(col.list_id, []).append(col)
    return out


def folders_of(db, owner: str) -> list:
    from core.database import TaskFolder
    rows = db.query(TaskFolder).filter(TaskFolder.owner == owner, TaskFolder.deleted_at.is_(None)).all()
    return sorted(rows, key=lambda f: (int(f.sort_order or 0), _key(f.name)))


def find_folder(db, owner: str, value: Any):
    """By id or name; None = no such folder."""
    rows = folders_of(db, owner)
    return next((f for f in rows if f.id == str(value or "").strip()), None) \
        or next((f for f in rows if _key(f.name) == _key(value)), None)


def need_folder(db, owner: str, value: Any):
    row = find_folder(db, owner, value)
    if row is None:
        names = ", ".join(f.name for f in folders_of(db, owner))
        raise ValueError(f"no list folder '{value or ''}'; folders: {names or 'none'}")
    return row


def _wanted(sections: Any) -> list[tuple[str, str]]:
    """[(name, new name or "")] of the ``sections`` argument."""
    if not isinstance(sections, (list, tuple)):
        raise ValueError('sections is a list in board order, e.g. ["To do", "Doing", "Done"]')
    out = []
    for item in sections:
        name, new = (item.get("name"), item.get("new_name")) if isinstance(item, dict) else (item, "")
        name, new = " ".join(str(name or "").split()), " ".join(str(new or "").split())
        if not name:
            raise ValueError('each section is a name, or {"name": ..., "new_name": ...} to rename it')
        out.append((name, new))
    final = [_key(new or name) for name, new in out]
    if len(set(final)) != len(final):
        raise ValueError("sections names one section twice")
    return out


def set_sections(db, owner: str, list_id: str, sections: Any = None, remove: Any = None) -> dict:
    """``sections`` in board order: missing ones made, ``{name, new_name}`` renamed, sections it leaves out stay
    behind them; ``remove`` = names taken off (their tasks stay in the list). -> Undo data."""
    cols = sections_of(db, owner, list_id).get(list_id, [])
    names = ", ".join(c.name for c in cols) or "none"

    def find(value: str):
        return next((c for c in cols if c.id == value), None) or next((c for c in cols if _key(c.name) == _key(value)), None)

    wanted = _wanted(sections) if sections is not None else []
    if remove is not None and not isinstance(remove, (list, tuple)):
        remove = [remove]
    drop = []
    for value in remove or []:
        col = find(str(value or "").strip())
        if col is None:
            raise ValueError(f"no section '{value}' in that list; sections: {names}")
        if col not in drop:
            drop.append(col)
    undo: dict = {"order": [c.id for c in cols], "made": [], "renamed": [], "removed": []}
    order = []
    for name, new in wanted:
        col = find(name)
        if col is not None and col in drop:
            raise ValueError(f"section '{col.name}' is in both sections and remove_sections")
        if col is None and new:
            col = find(new)
            if col is None:
                raise ValueError(f"no section '{name}' to rename in that list; sections: {names}")
        elif col is None:
            col = write.create_column(db, owner, list_id, name)
            undo["made"].append(col.id)
        elif new and col.name != new:
            undo["renamed"].append([col.id, col.name, new])
            write.rename_column(db, owner, col.id, new)
        if col in order:
            raise ValueError(f"sections names section '{col.name}' twice")
        order.append(col)
    now = [_key(c.name) for c in {*order, *cols} if c not in drop]
    if len(set(now)) != len(now):
        raise ValueError(f"that rename gives two sections one name; sections: {names}")
    for col in drop:
        undo["removed"].append(write.delete_column(db, owner, col.id))
    if order:
        write.reorder_columns(db, owner, list_id, [c.id for c in order + [c for c in cols if c not in order and c not in drop]])
    return undo


def _undo_sections(db, owner: str, list_id: str, undo: dict) -> list[str]:
    """-> names left behind (TickTick has them and its API can't delete sections)."""
    live = {c.id: c for c in sections_of(db, owner, list_id).get(list_id, [])}
    for cid, _old, new in undo.get("renamed") or []:
        if cid not in live or live[cid].name != new:
            raise ValueError("a section changed again since")
    left = []
    for cid, old, _new in undo.get("renamed") or []:
        write.rename_column(db, owner, cid, old)
    for cid in undo.get("made") or []:
        if cid in live and live[cid].remote_id:
            left.append(live[cid].name)
        elif cid in live:
            write.delete_column(db, owner, cid)
    for gone in undo.get("removed") or []:
        write.restore_column(db, owner, gone)
    back = {c.id for c in sections_of(db, owner, list_id).get(list_id, [])}
    write.reorder_columns(db, owner, list_id, [i for i in undo.get("order") or [] if i in back])
    return left


def arrange_list(db, owner: str, lst, args: dict) -> dict:
    """``folder`` (made when missing, "" = none), ``view``, ``sections``, ``remove_sections`` of one list -> Undo
    data ({} = none of them given)."""
    undo: dict = {}
    if args.get("view") not in (None, ""):
        mode = TASK_LIST_VIEWS.get(str(args["view"]).strip().lower())
        if mode is None:
            raise ValueError(f"view must be {', '.join(TASK_LIST_VIEWS)}")
        undo["view"] = [lst.view_mode, mode]
        write.update_list(db, owner, lst.id, view_mode=mode)
    if args.get("folder") is not None:
        name, folder = " ".join(str(args["folder"]).split()), None
        if name:
            folder = find_folder(db, owner, name)
            if folder is None:
                folder = write.create_folder(db, owner, name)
                undo["new_folder"] = folder.id
        undo["folder"] = [lst.folder_id, folder.id if folder is not None else None]
        write.update_list(db, owner, lst.id, folder_id=folder.id if folder is not None else "")
    if args.get("sections") is not None or args.get("remove_sections"):
        undo["sections"] = set_sections(db, owner, lst.id, args.get("sections"), args.get("remove_sections"))
    return undo


def _drop_empty_folder(db, owner: str, folder_id: Any) -> None:
    from core.database import TaskFolder, TaskList
    if not folder_id or write._owned(db, TaskFolder, owner, folder_id) is None:
        return
    db.flush()
    used = db.query(TaskList.id).filter(TaskList.owner == owner, TaskList.folder_id == folder_id,
                                        TaskList.deleted_at.is_(None)).first()
    if used is None:
        write.delete_folder(db, owner, folder_id)


def _nudge(owner: str) -> None:
    from src.tasks import external
    try:
        if external.synced(owner):
            external.changed(owner)
    except Exception:  # noqa: BLE001
        pass


def undo_arrange(owner: str, *, list_id: str, undo: dict) -> None:
    from core.database import SessionLocal, TaskFolder, TaskList
    left: list[str] = []
    with write.owner_lock(owner), SessionLocal() as db:
        lst = write._owned(db, TaskList, owner, list_id)
        if lst is None:
            raise ValueError("list not found")
        for key, now in (("view", lst.view_mode), ("folder", lst.folder_id)):
            if undo.get(key) and (undo[key][1] or None) != (now or None):
                raise ValueError(f"the list's {key} changed again since")
        if undo.get("sections"):
            left = _undo_sections(db, owner, list_id, undo["sections"])
        if undo.get("view"):
            lst.view_mode = undo["view"][0]
        if undo.get("folder"):
            before = undo["folder"][0]
            if before and write._owned(db, TaskFolder, owner, before) is None:
                before = None
            write.update_list(db, owner, list_id, folder_id=before or "")
            _drop_empty_folder(db, owner, undo.get("new_folder"))
        db.commit()
    _nudge(owner)
    if left:
        raise ValueError(f"TickTick has the new section(s) {', '.join(left)}: delete them there")


def undo_new_list(owner: str, *, list_id: str, new_folder: str | None = None) -> None:
    """A made list goes again; one that has tasks now stays."""
    from core.database import SessionLocal, TaskItem
    with write.owner_lock(owner), SessionLocal() as db:
        if db.query(TaskItem.id).filter(TaskItem.owner == owner, TaskItem.list_id == list_id,
                                        TaskItem.deleted_at.is_(None)).first() is not None:
            raise ValueError("the list has tasks now")
        write.delete_list(db, owner, list_id)
        _drop_empty_folder(db, owner, new_folder)
        db.commit()
    _nudge(owner)


def undo_folder(owner: str, *, folder_id: str, renamed: list | None = None, deleted: dict | None = None) -> None:
    """``renamed`` [old, new] or ``deleted`` (``write.delete_folder``'s data)."""
    from core.database import SessionLocal, TaskFolder
    with write.owner_lock(owner), SessionLocal() as db:
        if deleted:
            write.restore_folder(db, owner, deleted)
        else:
            row = write._owned(db, TaskFolder, owner, folder_id)
            if row is None or row.name != renamed[1]:
                raise ValueError("the folder changed again since")
            write.rename_folder(db, owner, folder_id, renamed[0])
        db.commit()
    _nudge(owner)


def filter_text(f: dict, lists: dict) -> str:
    """'name: lists Work; due week; #tag'."""
    bits = []
    if f["lists"]:
        bits.append("lists " + ", ".join(lists[i].name if i in lists else i for i in f["lists"]))
    if f["due"] != "any":
        bits.append(f"due {f['due']}")
    if f["priority"]:
        bits.append("priority " + ", ".join(f["priority"]))
    if f["tags"]:
        bits.append("#" + " #".join(f["tags"]))
    if f["sources"]:
        bits.append("sources " + ", ".join(f["sources"]))
    if f["status"] != "open":
        bits.append(f"status {f['status']}")
    return f"{f['name']}: " + ("; ".join(bits) or "every open task")


_WHERE = ("lists", "tags", "priority", "due", "sources", "status")


def save_filter(db, owner: str, name: Any, where: Any, new_name: Any = "") -> tuple[dict | None, dict]:
    """New filter, or the given parts of the one of that name -> (before, after)."""
    if where is not None and not isinstance(where, dict):
        raise ValueError("where is an object, e.g. {\"lists\": [\"Work\"], \"due\": \"week\"}")
    where = dict(where or {})
    unknown = sorted(set(where) - set(_WHERE))
    if unknown:
        raise ValueError(f"where has no {', '.join(unknown)}; it takes {', '.join(_WHERE)}")
    if where.get("lists"):
        ids = []
        for value in where["lists"] if isinstance(where["lists"], (list, tuple)) else [where["lists"]]:
            lst = store.find_list(db, owner, value)
            if lst is None:
                raise ValueError(f"no list '{value}'; find_tasks action=lists shows them")
            ids.append(lst.id)
        where["lists"] = ids
    before = filters.find(owner, str(name or ""))
    if before is None and not where:
        raise ValueError("save_filter needs where: which tasks the filter shows")
    raw = {**(before or {}), **where, "name": new_name or (before or {}).get("name") or name}
    return before, filters.save(owner, raw, filter_id=before["id"] if before else None)


def undo_filter(owner: str, *, before: dict | None, after: dict | None) -> None:
    now = filters.find(owner, (after or before or {}).get("id") or "")
    if now != after:
        raise ValueError("the filter changed again since")
    if before is None:
        filters.delete(owner, after["id"])
    else:
        filters.save(owner, before, filter_id=before["id"] if after else None)


def undo_day_plan(owner: str, *, run_id: str) -> None:
    from src.tasks import batches
    out = batches.undo(owner, run_id)
    if out.get("skipped"):
        raise ValueError("changed again since: " + ", ".join(out["skipped"]))
