"""draft-card adapters for skills, entities, tasks, documents. Never run tool."""
from __future__ import annotations

import asyncio
import difflib
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

CREATE, UPDATE, DELETE = "create", "update", "delete"


class AdapterError(ValueError):
    """Call can't be proposed; message returns to model as tool error."""


# ── helpers ───────────────────────────────────────────────────────────────

def _json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value if str(v).strip())
    return str(value)


def _field(key: str, label: str, value: Any, kind: str = "text") -> Dict[str, str]:
    return {"key": key, "label": label, "value": _text(value), "kind": kind}


def changed_lines(before: str, after: str) -> int:
    """Lines added/removed between texts (replaced line counts once per side)."""
    a, b = str(before or "").splitlines(), str(after or "").splitlines()
    n = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            n += max(i2 - i1, j2 - j1)
    return n


def long_change_is_big(before: str, after: str) -> bool:
    from src.constants import DRAFT_BIG_LINES, DRAFT_BIG_MIN_LINES
    n = changed_lines(before, after)
    total = max(len(str(before or "").splitlines()), len(str(after or "").splitlines()), 1)
    return n >= DRAFT_BIG_LINES or (n >= DRAFT_BIG_MIN_LINES and n * 2 >= total)


def changes(before_fields: List[Dict[str, str]], after_fields: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Changed fields between field lists (diff rows)."""
    old = {f["key"]: f for f in before_fields}
    new = {f["key"]: f for f in after_fields}
    out = []
    for key in list(new) + [k for k in old if k not in new]:
        a, b = old.get(key), new.get(key)
        if (a or {}).get("value", "") == (b or {}).get("value", ""):
            continue
        ref = b or a
        out.append({"key": key, "label": ref["label"], "before": (a or {}).get("value", ""),
                    "after": (b or {}).get("value", ""), "kind": ref["kind"]})
    return out


def _local_time(value: Any, *, all_day: bool = False, is_utc: bool = True) -> str:
    """Stored naive datetime as local wall time; all-day -> date."""
    if value in (None, ""):
        return ""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    if all_day:
        try:
            if is_utc:
                from src.settings.user_time import user_timezone
                return value.replace(tzinfo=timezone.utc).astimezone(user_timezone()).date().isoformat()
        except Exception:
            pass
        return value.date().isoformat()
    try:
        if is_utc:
            from src.settings.user_time import user_timezone
            value = value.replace(tzinfo=timezone.utc).astimezone(user_timezone())
    except Exception:
        pass
    return value.strftime("%Y-%m-%d %H:%M")


def _run_async(coro) -> Any:
    """Run coroutine from sync code (undo in worker thread)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    import threading
    box: Dict[str, Any] = {}

    def _target():
        try:
            box["value"] = asyncio.run(coro)
        except Exception as exc:  # pragma: no cover
            box["error"] = exc
    t = threading.Thread(target=_target)
    t.start()
    t.join()
    if "error" in box:
        raise box["error"]
    return box.get("value")


# ── base ──────────────────────────────────────────────────────────────────

class Adapter:
    object_type = ""
    label = ""
    actions: Dict[str, Dict[str, str]] = {}
    aliases: Dict[str, str] = {}
    long_keys: frozenset = frozenset()
    big_keys: frozenset = frozenset()
    create_is_big = False
    editable: frozenset = frozenset()
    has_amend = True
    starts = False  # The card starts something: always asks, no "don't ask again", no Undo
    save_label = ""

    def parse(self, tool: str, content: str) -> Optional[Dict[str, Any]]:
        try:
            from src.tools.impl._common import tool_args
            value = tool_args(content)
        except (TypeError, ValueError):
            return None
        return value if isinstance(value, dict) else None

    def action_of(self, tool: str, args: Dict[str, Any]) -> Optional[str]:
        raw = str(args.get("action") or "").replace("-", "_").strip().lower()
        action = self.aliases.get(raw, raw)
        return action if action in self.actions.get(tool, {}) else None

    def kind(self, tool: str, action: str) -> str:
        return self.actions[tool][action]

    def exempt(self, tool: str, action: str, args: Dict[str, Any], owner: str) -> bool:
        """Known call never shown as card."""
        return False

    def prepare(self, tool: str, action: str, args: Dict[str, Any], owner: str,
                session_id: Optional[str]) -> Dict[str, Any]:
        """Args with what only this chat knows filled in; raises AdapterError."""
        return args

    async def run_save(self, row, args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """The click does this instead of re-running the tool (None = run the tool)."""
        return None

    def locate(self, tool: str, action: str, args: Dict[str, Any], owner: str,
               ctx: Dict[str, Any]) -> str:
        raise NotImplementedError

    def snapshot(self, owner: str, target_id: Optional[str]) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    def digest_view(self, snap: Optional[Dict[str, Any]]) -> Any:
        return snap

    def created_id(self, tool: str, result: Dict[str, Any], args: Dict[str, Any]) -> Optional[str]:
        return None

    def succeeded(self, result: Any) -> bool:
        return (isinstance(result, dict) and not result.get("error")
                and result.get("exit_code") in (0, None) and not result.get("duplicate"))

    def name_of(self, snap: Optional[Dict[str, Any]]) -> str:
        return str((snap or {}).get("name") or (snap or {}).get("title") or "")

    def fields(self, snap: Dict[str, Any]) -> List[Dict[str, str]]:
        raise NotImplementedError

    def preview_after(self, tool: str, action: str, before: Optional[Dict[str, Any]],
                      args: Dict[str, Any], owner: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    def is_big(self, kind: str, before: Optional[Dict[str, Any]], after: Optional[Dict[str, Any]],
               args: Dict[str, Any]) -> bool:
        from src.constants import DRAFT_BIG_FIELDS
        if kind == DELETE:
            return True
        if kind == CREATE:
            return self.create_is_big
        rows = changes(self.fields(before or {}), self.fields(after or {}))
        if len(rows) > DRAFT_BIG_FIELDS:
            return True
        for row in rows:
            if row["key"] in self.big_keys:
                return True
            if row["kind"] == "long" and long_change_is_big(row["before"], row["after"]):
                return True
        return False

    def title(self, kind: str, before: Optional[Dict[str, Any]], after: Optional[Dict[str, Any]]) -> str:
        if kind == CREATE:
            return f"New {self.label} '{self.name_of(after)}'"
        if kind == DELETE:
            return f"Delete {self.label} '{self.name_of(before)}'"
        return f"Change to {self.label} '{self.name_of(before) or self.name_of(after)}'"

    def pin(self, tool: str, action: str, args: Dict[str, Any], target_id: Optional[str]) -> Dict[str, Any]:
        return dict(args)

    def save_call(self, tool: str, action: str, args: Dict[str, Any]) -> Tuple[str, str]:
        return tool, _canon({k: v for k, v in args.items() if not str(k).startswith("_")})

    def merge(self, tool: str, action: str, args: Dict[str, Any], edited: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(args)
        out.update(edited)
        return out

    def form(self, tool: str, kind: str, args: Dict[str, Any],
             after: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return []

    def amend_call(self, target_id: str, edited: Dict[str, Any],
                   snap: Dict[str, Any]) -> Optional[Tuple[str, str]]:
        return None

    def post_save(self, tool: str, action: str, args: Dict[str, Any],
                  result_id: Optional[str]) -> Optional[Tuple[str, str]]:
        """Extra call after ask-card Save (skills: publish)."""
        return None

    def duplicate_of(self, result: Any) -> Optional[str]:
        """Existing object id save matched instead (skills dedupe)."""
        return None

    def post_save_blocked(self, owner: Optional[str], result_id: str) -> Optional[str]:
        """Why post_save must not run (skills: lint errors)."""
        return None

    def saved_text(self, text: str, followed: bool) -> str:
        """Saved result text after post_save (``followed``)."""
        return text

    def undo(self, owner: str, kind: str, target_id: str, before: Optional[Dict[str, Any]],
             after: Optional[Dict[str, Any]]) -> str:
        raise NotImplementedError

    def open_href(self, target_id: Optional[str]) -> str:
        return ""


def _form_field(key: str, label: str, kind: str, value: Any, options: Optional[Iterable[str]] = None):
    out = {"key": key, "label": label, "kind": kind, "value": value}
    if options:
        out["options"] = list(options)
    return out


# ── checklist helpers (shared) ────────────────────────────────────────────

def _checklist_lines(items: Any) -> str:
    rows = loads_or(items, items, type=object) or []
    if not isinstance(rows, list):
        return ""
    out = []
    for item in rows:
        if isinstance(item, dict):
            done = bool(item.get("done") or item.get("status") in (1, 2, "done"))
            out.append(f"[{'x' if done else ' '}] {item.get('text') or item.get('title') or ''}")
        else:
            out.append(f"[ ] {item}")
    return "\n".join(out)


def _lines_to_items(text: Any) -> List[Dict[str, Any]]:
    if isinstance(text, list):
        return text
    items = []
    for line in str(text or "").splitlines():
        m = re.match(r"^\s*\[(x|X| )\]\s*(.*)$", line)
        body = (m.group(2) if m else line).strip()
        if body:
            items.append({"text": body, "done": bool(m and m.group(1).lower() == "x")})
    return items


# ── tasks (TickTick-synced) ───────────────────────────────────────────────

_TASK_COLS = ("title", "content", "desc", "kind", "list_id", "parent_id", "column_id", "start_at", "due_at",
              "all_day", "timezone", "rrule", "repeat_from", "reminders", "priority", "tags", "status",
              "completed_at", "checklist", "sort_order", "undo_due_at", "undo_start_at", "undo_checklist",
              "undo_at")
_TASK_DATETIMES = frozenset({"start_at", "due_at", "completed_at", "undo_due_at", "undo_start_at", "undo_at"})
_PRIORITY_NAMES = {0: "none", 1: "low", 3: "medium", 5: "high"}


class TasksAdapter(Adapter):
    object_type, label = "tasks", "task"
    actions = {"change_task": {"add": CREATE, "update": UPDATE, "complete": UPDATE, "wont_do": UPDATE,
                               "reopen": UPDATE,
                               "check_item": UPDATE, "uncheck_item": UPDATE, "delete": DELETE}}
    aliases = {"create": "add", "new": "add", "edit": "update", "done": "complete", "finish": "complete",
               "uncomplete": "reopen", "undone": "reopen", "remove": "delete"}
    long_keys = frozenset({"content", "checklist"})
    editable = frozenset({"title", "new_title", "content", "start", "due", "duration", "list", "priority", "tags",
                          "repeat"})

    def parse(self, tool, content):
        try:
            value = json.loads(content) if content else {}
        except (TypeError, ValueError):
            return None
        return value if isinstance(value, dict) else None

    def action_of(self, tool, args):
        raw = str(args.get("action") or "today").strip().lower()
        action = self.aliases.get(raw, raw)
        return action if action in self.actions[tool] else None

    def locate(self, tool, action, args, owner, ctx):
        from core.database import SessionLocal
        from src.tools.impl.todos import _resolve
        with SessionLocal() as db:
            try:
                return _resolve(db, owner or "", args).id
            except ValueError as exc:
                raise AdapterError(str(exc))

    def _row(self, db, owner, target_id, include_deleted=False):
        from core.database import TaskItem
        q = db.query(TaskItem).filter(TaskItem.id == str(target_id or ""), TaskItem.owner == (owner or ""))
        if not include_deleted:
            q = q.filter(TaskItem.deleted_at.is_(None))
        return q.first()

    def snapshot(self, owner, target_id):
        from core.database import SessionLocal
        if not target_id:
            return None
        with SessionLocal() as db:
            row = self._row(db, owner, target_id)
            if row is None:
                return None
            snap = {"id": row.id, "sync_pending": row.sync_pending}
            for col in _TASK_COLS:
                snap[col] = _json_value(getattr(row, col, None))
            from src.tasks import store as tasks_store
            lst = tasks_store.lists_by_id(db, owner or "").get(row.list_id)
            snap["list"] = lst.name if lst is not None else ""
            return snap

    def digest_view(self, snap):
        if snap is None:
            return None
        return {k: snap.get(k) for k in _TASK_COLS if not k.startswith("undo_")}

    def created_id(self, tool, result, args):
        m = re.search(r"\(id: ([0-9a-f]{32})\)", str(result.get("output") or ""))
        return m.group(1) if m else None

    def name_of(self, snap):
        return str((snap or {}).get("title") or "")

    def fields(self, snap):
        if not snap:
            return []
        due = snap.get("due") if "due" in snap else _local_time(snap.get("due_at"), all_day=bool(snap.get("all_day")))
        priority = snap.get("priority")
        if isinstance(priority, int):
            priority = _PRIORITY_NAMES.get(priority, str(priority))
        status = snap.get("status")
        if isinstance(status, int):
            status = {0: "open", 2: "done", -1: "won't do"}.get(status, "open")
        tags = loads_or(snap.get("tags"), snap.get("tags"), type=object) or []
        out = [_field("title", "Title", snap.get("title") or ""), _field("list", "List", snap.get("list") or "")]
        start = snap.get("start") if "start" in snap else _local_time(snap.get("start_at"),
                                                                        all_day=bool(snap.get("all_day")))
        if start and start != due:
            out.append(_field("start", "Start", start))
        if snap.get("duration"):
            out.append(_field("duration", "Duration", snap.get("duration")))
        if due:
            out.append(_field("due", "Due", due))
        if snap.get("rrule"):
            out.append(_field("rrule", "Repeat", str(snap.get("rrule")).removeprefix("RRULE:")))
        if priority and priority != "none":
            out.append(_field("priority", "Priority", priority))
        if tags:
            out.append(_field("tags", "Tags", tags))
        out.append(_field("status", "Status", status or "open"))
        if snap.get("content"):
            out.append(_field("content", "Notes", snap.get("content"), "long"))
        if snap.get("checklist"):
            out.append(_field("checklist", "Checklist", _checklist_lines(snap.get("checklist")), "long"))
        return out

    def preview_after(self, tool, action, before, args, owner):
        after = dict(before or {})
        if action == "add":
            if not str(args.get("title") or "").strip():
                raise AdapterError("add needs a title")
            after = {"title": args.get("title"), "list": args.get("list") or "Inbox", "status": "open"}
        if action == "update":
            if args.get("new_title"):
                after["title"] = args["new_title"]
            elif (args.get("id") or args.get("task_id")) and args.get("title"):
                after["title"] = args["title"]
            if args.get("list"):
                after["list"] = args["list"]
        if action in ("add", "update"):
            if "start" in args:
                after["start"] = str(args.get("start") or "")
            if "duration" in args:
                after["duration"] = str(args.get("duration") or "")
            if "due" in args:
                after["due"] = str(args.get("due") or "")
            if "repeat" in args:
                after["rrule"] = str(args.get("repeat") or "")
            if "priority" in args:
                after["priority"] = str(args.get("priority") or "none")
            if "tags" in args:
                tags = args["tags"]
                after["tags"] = tags if isinstance(tags, list) else re.split(r"[,\s]+", str(tags))
            if "content" in args or "notes" in args:
                after["content"] = str(args.get("content", args.get("notes")) or "")
            if "checklist" in args:
                items = args["checklist"] if isinstance(args["checklist"], list) else str(args["checklist"]).split("\n")
                after["checklist"] = json.dumps([{"title": str(i), "done": False} for i in items if str(i).strip()])
        elif action in ("complete", "wont_do", "reopen"):
            after["status"] = {"complete": "done", "wont_do": "won't do"}.get(action, "open")
        elif action in ("check_item", "uncheck_item"):
            items = loads_or(after.get("checklist"), []) or []
            key = args.get("item", 0)
            for i, item in enumerate(items):
                if str(item.get("id")) == str(key) or (str(key).isdigit() and i == int(key)):
                    item["done"] = action == "check_item"
                    break
            else:
                raise AdapterError("checklist item not found")
            after["checklist"] = json.dumps(items)
        return after

    def pin(self, tool, action, args, target_id):
        out = dict(args)
        if target_id and action != "add":
            if action == "update" and not (args.get("id") or args.get("task_id")) and args.get("title") \
                    and not args.get("new_title"):
                out.pop("title", None)
            out.pop("task_id", None)
            out["id"] = target_id
        return out

    def merge(self, tool, action, args, edited):
        out = dict(args)
        for key, value in edited.items():
            if key in ("title", "new_title") and action != "add":
                out["new_title"] = value
                continue
            out[key] = value
        return out

    def form(self, tool, kind, args, after):
        if kind == DELETE or after is None:
            return []
        title_key = "title" if kind == CREATE else "new_title"
        return [
            _form_field(title_key, "Title", "text", (after or {}).get("title") or ""),
            _form_field("list", "List", "text", (after or {}).get("list") or ""),
            _form_field("start", "Start", "text", args.get("start") if "start" in args else
                        _local_time(after.get("start_at"), all_day=bool(after.get("all_day")))
                        if after.get("start_at") else (after.get("start") or "")),
            _form_field("duration", "Duration", "text", str(args.get("duration") or after.get("duration") or "")),
            _form_field("due", "Due", "text", args.get("due") if "due" in args else
                        _local_time(after.get("due_at"), all_day=bool(after.get("all_day"))) if after.get("due_at")
                        else (after.get("due") or "")),
            _form_field("priority", "Priority", "select", str(after.get("priority") if not isinstance(
                after.get("priority"), int) else _PRIORITY_NAMES.get(after.get("priority"), "none")) or "none",
                        ["none", "low", "medium", "high"]),
            _form_field("tags", "Tags", "text", _text(loads_or(after.get("tags"), after.get("tags"), type=object) or [])),
            _form_field("content", "Notes", "long", after.get("content") or ""),
        ]

    def amend_call(self, target_id, edited, snap):
        return "change_task", _canon(self.merge("change_task", "update",
                                                {"action": "update", "id": target_id}, edited))

    def undo(self, owner, kind, target_id, before, after):
        from core.database import SessionLocal
        from src.tasks import write
        owner = owner or ""
        with write.owner_lock(owner):
            with SessionLocal() as db:
                if kind == CREATE:
                    if self._row(db, owner, target_id) is not None:
                        write.delete_item(db, owner, target_id)
                    db.commit()
                    text = "deleted"
                elif kind == DELETE:
                    row = self._row(db, owner, target_id, include_deleted=True)
                    if row is not None and row.deleted_at is not None and row.sync_pending != "purge":
                        write.restore_item(db, owner, target_id)
                        text = "restored"
                    elif row is None:
                        fields = {c: (before or {}).get(c) for c in ("content", "kind", "rrule", "priority", "tags",
                                                                      "checklist", "all_day", "timezone")}
                        row = write.create_item(db, owner, list_id=(before or {}).get("list_id"),
                                                title=(before or {}).get("title") or "",
                                                **{k: v for k, v in fields.items() if v is not None
                                                   and k not in ("priority", "tags", "checklist")})
                        self._restore(row, before)
                        text = "restored as a new task"
                    else:
                        text = "already restored"
                    db.commit()
                else:
                    row = self._row(db, owner, target_id)
                    if row is None:
                        raise AdapterError("The task no longer exists.")
                    self._restore(row, before)
                    write._mark(row, "update")
                    db.commit()
                    text = "restored to its earlier version"
        try:
            from src.tasks import external
            external.changed(owner)
        except Exception:
            logger.debug("draft undo: task sync not started", exc_info=True)
        return text

    @staticmethod
    def _restore(row, before):
        for col in _TASK_COLS:
            if col in ("list_id",) and not (before or {}).get(col):
                continue
            value = (before or {}).get(col)
            if col in _TASK_DATETIMES and isinstance(value, str):
                value = datetime.fromisoformat(value)
            setattr(row, col, value)

    def open_href(self, target_id):
        return f"#todo-{target_id}" if target_id else ""


# ── entities ──────────────────────────────────────────────────────────────

_ENTITY_KEYS = ("name", "kind", "aliases", "summary", "context_words", "facts", "emails", "phones", "address",
                "birthday", "org", "title", "notes", "status")


class EntitiesAdapter(Adapter):
    object_type, label = "entities", "entity"
    actions = {"change_entity": {"add": CREATE, "update": UPDATE, "edit": UPDATE, "delete": DELETE,
                                 "archive": DELETE},
               "entity_facts": {"add_fact": UPDATE, "add_alias": UPDATE}}
    long_keys = frozenset({"notes", "facts"})
    editable = frozenset({"name", "summary", "emails", "phones", "address", "org", "title", "notes", "kind"})

    def exempt(self, tool, action, args, owner):
        """Entity writes not carded; kept for older cards."""
        return True

    def locate(self, tool, action, args, owner, ctx):
        from src.entities import store as entity_store
        from src.tools.impl.entities import _pick_id
        try:
            entity_id = _pick_id(owner, args)
            entity_store.get_entity(owner, entity_id)
        except entity_store.EntityError as exc:
            raise AdapterError(str(exc))
        return entity_id

    def snapshot(self, owner, target_id):
        from src.entities import store as entity_store
        if not target_id:
            return None
        try:
            entity = entity_store.get_entity(owner, target_id)
        except entity_store.EntityError:
            return None
        snap = {"id": entity["id"]}
        for key in _ENTITY_KEYS:
            snap[key] = entity.get(key)
        return snap

    def digest_view(self, snap):
        return None if snap is None else {k: snap.get(k) for k in _ENTITY_KEYS}

    def created_id(self, tool, result, args):
        out = str(result.get("output") or "")
        if out.startswith("Already saved"):
            return None
        m = re.search(r"\[id=([^\]\s]+)\]", out)
        return m.group(1) if m else None

    def fields(self, snap):
        if not snap:
            return []
        out = [_field("name", "Name", snap.get("name") or ""), _field("kind", "Kind", snap.get("kind") or "person")]
        for key, label in (("summary", "Summary"), ("emails", "Email"), ("phones", "Phone"), ("address", "Address"),
                           ("org", "Organisation"), ("title", "Role"), ("birthday", "Birthday"),
                           ("aliases", "Also called")):
            if snap.get(key):
                out.append(_field(key, label, snap.get(key)))
        facts = [f.get("text") if isinstance(f, dict) else str(f) for f in (snap.get("facts") or [])]
        if facts:
            out.append(_field("facts", "Facts", "\n".join(str(f) for f in facts if f), "long"))
        if snap.get("notes"):
            out.append(_field("notes", "Notes", snap.get("notes"), "long"))
        if snap.get("status") and snap.get("status") != "confirmed":
            out.append(_field("status", "Status", snap.get("status")))
        return out

    def preview_after(self, tool, action, before, args, owner):
        from src.tools.impl.entities import _card_from_args
        data = _card_from_args(args)
        if action == "add":
            if not str(data.get("name") or "").strip() and not data.get("emails"):
                raise AdapterError("name is required for add")
            after = {"kind": "person", "status": "confirmed", **data}
            if not after.get("name") and data.get("emails"):
                after["name"] = str(data["emails"][0]).split("@")[0]
            return after
        after = dict(before or {})
        if action in ("update", "edit"):
            if "status" in data and str(data.get("status") or "").strip().lower() == "archived":
                raise AdapterError("To archive an entity use action=delete.")
            if not data:
                raise AdapterError("Provide the fields to change (name, emails, phones, address, summary, ...)")
            after.update(data)
        elif action == "add_fact":
            text = str(args.get("fact") or args.get("text") or "").strip()
            if not text:
                raise AdapterError("fact text is required")
            after["facts"] = list(after.get("facts") or []) + [{"text": text}]
        elif action == "add_alias":
            alias = str(args.get("alias") or "").strip()
            if not alias:
                raise AdapterError("alias is required")
            after["aliases"] = list(after.get("aliases") or []) + [alias]
        return after

    def pin(self, tool, action, args, target_id):
        out = dict(args)
        if target_id and action != "add":
            out.pop("uid", None)
            out["id"] = target_id
        return out

    def merge(self, tool, action, args, edited):
        out = dict(args)
        for key, value in edited.items():
            if key in ("emails", "phones") and isinstance(value, str):
                value = [v.strip() for v in re.split(r"[,;\n]+", value) if v.strip()]
                out.pop(key[:-1], None)
            out[key] = value
        return out

    def form(self, tool, kind, args, after):
        if kind == DELETE or after is None:
            return []
        a = after or {}
        return [_form_field("name", "Name", "text", a.get("name") or ""),
                _form_field("summary", "Summary", "text", a.get("summary") or ""),
                _form_field("emails", "Email", "text", _text(a.get("emails") or [])),
                _form_field("phones", "Phone", "text", _text(a.get("phones") or [])),
                _form_field("address", "Address", "text", a.get("address") or ""),
                _form_field("org", "Organisation", "text", a.get("org") or ""),
                _form_field("title", "Role", "text", a.get("title") or ""),
                _form_field("notes", "Notes", "long", a.get("notes") or "")]

    def amend_call(self, target_id, edited, snap):
        return "change_entity", _canon(self.merge("change_entity", "update",
                                                  {"action": "update", "id": target_id}, edited))

    def undo(self, owner, kind, target_id, before, after):
        from src.entities import store as entity_store
        if kind == CREATE:
            entity_store.delete_entity(owner, target_id)
            return "deleted"
        data = {k: (before or {}).get(k) for k in ("name", "kind", "aliases", "summary", "context_words", "emails",
                                                     "phones", "address", "birthday", "org", "title", "notes",
                                                     "status")}
        entity_store.update_entity(owner, target_id, data, source="user")
        facts = (before or {}).get("facts")
        if facts is not None:
            entity_store.set_facts(owner, target_id, facts, source="user")
        return "restored" if kind == DELETE else "restored to its earlier version"

    def open_href(self, target_id):
        return f"#entity-{target_id}" if target_id else ""


# ── documents ─────────────────────────────────────────────────────────────

_DOC_TOOLS = {"create_document": {"create": CREATE}, "update_document": {"update": UPDATE},
              "edit_document": {"edit": UPDATE}, "manage_documents": {"delete": DELETE}}


def _parse_create_document(raw: str) -> Dict[str, Any]:
    """Title / language / content create_document would store (XML-tag or line format)."""
    from src.tools.impl.document_tools import _looks_like_email_document, _sniff_doc_language
    known = {"python", "javascript", "typescript", "html", "css", "richtext", "markdown", "json", "yaml", "bash",
             "sql", "rust", "go", "java", "c", "cpp", "xml", "toml", "ini", "ruby", "php", "csv", "email", "text",
             "plain", "svg"}
    title = language = content = None
    mt = re.search(r"<title>\s*(.*?)\s*</title>", raw, re.DOTALL | re.IGNORECASE)
    ml = re.search(r"<language>\s*(.*?)\s*</language>", raw, re.DOTALL | re.IGNORECASE)
    mc = re.search(r"<content>\s*(.*?)\s*</content>", raw, re.DOTALL | re.IGNORECASE)
    if mt or mc:
        title = mt.group(1).strip() if mt else None
        language = ml.group(1).strip().lower() if ml else None
        content = mc.group(1) if mc else None
    if title is None or content is None:
        lines = re.sub(r"</?(?:title|language|content)>", "", raw).strip().split("\n")
        if title is None:
            title = lines[0].strip() if lines else "Untitled"
            lines = lines[1:]
        if language is None and lines and lines[0].strip().lower() in known:
            language = lines[0].strip().lower()
            lines = lines[1:]
        if content is None:
            content = "\n".join(lines)
    if language not in known:
        language = _sniff_doc_language(content)
    if _looks_like_email_document(content, title):
        language = "email"
    return {"title": title or "Untitled", "language": language, "content": content}


class DocumentsAdapter(Adapter):
    object_type, label = "documents", "document"
    actions = _DOC_TOOLS
    long_keys = frozenset({"content"})
    editable = frozenset({"title", "content"})
    has_amend = False

    def parse(self, tool, content):
        raw = str(content or "")
        if tool == "manage_documents":
            return super().parse(tool, raw)
        if tool == "create_document":
            return {"_raw": raw, **_parse_create_document(raw)}
        if tool == "update_document":
            return {"content": raw}
        from src.tools.impl.document_tools import parse_edit_blocks
        edits = parse_edit_blocks(raw)
        return {"_raw": raw, "edits": edits} if edits else None

    def action_of(self, tool, args):
        if tool == "manage_documents":
            return "delete" if str(args.get("action") or "").strip().lower() == "delete" else None
        return next(iter(self.actions[tool]))

    def _owned(self, db, owner, doc_id, active_only=False):
        from core.database import Document
        from src.tools.impl.document_tools import _get_owned_document
        return _get_owned_document(db, Document, str(doc_id or ""), owner or None, active_only=active_only)

    def locate(self, tool, action, args, owner, ctx):
        from core.database import Document, SessionLocal
        from src.tools.impl.document_tools import _most_recent_owned_document, _research_read_only
        with SessionLocal() as db:
            if tool == "manage_documents":
                doc_id = args.get("document_id") or args.get("id") or args.get("uid") or ctx.get("active_document_id")
                doc = self._owned(db, owner, doc_id) if doc_id else _most_recent_owned_document(
                    db, Document, owner or None, active_only=True)
            else:
                doc_id = ctx.get("active_document_id")
                doc = self._owned(db, owner, doc_id) if doc_id else _most_recent_owned_document(
                    db, Document, owner or None)
            if doc is None:
                raise AdapterError("Requested document not found; no document was changed")
            if tool != "manage_documents":
                blocked = _research_read_only(doc)
                if blocked:
                    raise AdapterError(blocked["error"])
            return doc.id

    def snapshot(self, owner, target_id):
        from core.database import SessionLocal
        if not target_id:
            return None
        with SessionLocal() as db:
            doc = self._owned(db, owner, target_id)
            if doc is None:
                return None
            return {"id": doc.id, "title": doc.title, "language": doc.language,
                    "content": doc.current_content or "", "version": int(doc.version_count or 0),
                    "is_active": bool(doc.is_active)}

    def created_id(self, tool, result, args):
        return result.get("doc_id")

    def name_of(self, snap):
        return str((snap or {}).get("title") or "")

    def fields(self, snap):
        from src.constants import DRAFT_CARD_TEXT_CHARS
        if not snap:
            return []
        content = str(snap.get("content") or "")
        out = [_field("title", "Title", snap.get("title") or ""),
               _field("language", "Format", snap.get("language") or "text"),
               _field("content", "Content", content[:DRAFT_CARD_TEXT_CHARS], "long")]
        if snap.get("is_active") is False:
            out.append(_field("is_active", "Deleted", True))
        return out

    def apply_edits(self, content: str, edits: List[Dict[str, Any]]) -> str:
        from src.tools.impl.document_tools import _document_find_repair_hint, _visible_text_match_source
        text = content
        for edit in edits:
            find, repl = str(edit.get("find") or ""), str(edit.get("replace") or "")
            if not find:
                raise AdapterError("An edit has an empty FIND; no change made.")
            source = find if find in text else (_visible_text_match_source(text, find) or "")
            count = text.count(source) if source else 0
            if count == 0:
                hint = ""
                try:
                    hint = _document_find_repair_hint(text, find, 0)
                except Exception:
                    pass
                raise AdapterError("FIND text not found in the document; no change made." + (f" {hint}" if hint else ""))
            if count > 1 and not edit.get("replace_all"):
                raise AdapterError(f"FIND text appears {count} times; make it unique or set replace_all.")
            text = text.replace(source, repl) if edit.get("replace_all") else text.replace(source, repl, 1)
        return text

    def preview_after(self, tool, action, before, args, owner):
        if tool == "create_document":
            return {"title": args.get("title"), "language": args.get("language"),
                    "content": args.get("content") or "", "version": 1, "is_active": True}
        after = dict(before or {})
        if tool == "update_document":
            from src.tools.impl.document_tools import (
                _coerce_email_document_content, _looks_like_email_document,
            )
            content = str(args.get("content") or "")
            is_email = (before or {}).get("language") == "email" or _looks_like_email_document(
                (before or {}).get("content") or "", (before or {}).get("title") or "")
            after["content"] = (_coerce_email_document_content((before or {}).get("content") or "", content)
                                if is_email else content.strip())
        elif tool == "edit_document":
            after["content"] = self.apply_edits((before or {}).get("content") or "", args.get("edits") or [])
        if after.get("content") == (before or {}).get("content"):
            raise AdapterError("No update applied — the content would not change.")
        after["version"] = int((before or {}).get("version") or 0) + 1
        return after

    def is_big(self, kind, before, after, args):
        if kind == DELETE:
            return True
        if kind == CREATE:
            return False
        return long_change_is_big((before or {}).get("content") or "", (after or {}).get("content") or "")

    def digest_view(self, snap):
        return None if snap is None else {k: snap.get(k) for k in ("title", "language", "content", "version",
                                                                    "is_active")}

    def pin(self, tool, action, args, target_id):
        out = dict(args)
        if tool == "manage_documents" and target_id:
            out.pop("id", None)
            out.pop("uid", None)
            out["document_id"] = target_id
        return out

    def save_call(self, tool, action, args):
        if tool == "create_document":
            if "_raw" in args and not args.get("_edited"):
                return tool, args["_raw"]
            lang = f"<language>{args.get('language')}</language>\n" if args.get("language") else ""
            return tool, f"<title>{args.get('title') or 'Untitled'}</title>\n{lang}<content>{args.get('content') or ''}</content>"
        if tool == "update_document":
            return tool, str(args.get("content") or "")
        if tool == "edit_document":
            if args.get("_full") is not None:
                return "update_document", str(args["_full"])
            return tool, str(args.get("_raw") or "")
        return super().save_call(tool, action, args)

    def merge(self, tool, action, args, edited):
        out = dict(args)
        if tool == "create_document":
            out.update({k: v for k, v in edited.items() if k in ("title", "content")})
            out["_edited"] = True
            return out
        if "content" in edited:
            if tool == "edit_document":
                out["_full"] = edited["content"]
            else:
                out["content"] = edited["content"]
        return out

    def form(self, tool, kind, args, after):
        if kind == DELETE or after is None:
            return []
        rows = []
        if kind == CREATE:
            rows.append(_form_field("title", "Title", "text", after.get("title") or ""))
        rows.append(_form_field("content", "Content", "long", after.get("content") or ""))
        return rows

    def undo(self, owner, kind, target_id, before, after):
        import uuid
        from core.database import DocumentVersion, SessionLocal
        from src.tools.impl.document_tools import clear_active_document
        with SessionLocal() as db:
            doc = self._owned(db, owner, target_id)
            if doc is None:
                raise AdapterError("The document no longer exists.")
            if kind == CREATE:
                doc.is_active = False
                db.commit()
                clear_active_document(doc.id)
                return "deleted"
            if kind == DELETE:
                doc.is_active = True
                db.commit()
                return "restored"
            version = int(doc.version_count or 0) + 1
            content = (before or {}).get("content") or ""
            prior = (db.query(DocumentVersion.source, DocumentVersion.version_number)
                     .filter(DocumentVersion.document_id == doc.id, DocumentVersion.content == content)
                     .order_by(DocumentVersion.version_number.desc()).first())
            from src.documents.wiki import restore_version_source
            source = restore_version_source(doc, prior[0], prior[1]) if prior is not None else "restore"
            db.add(DocumentVersion(id=str(uuid.uuid4()), document_id=doc.id, version_number=version,
                                   content=content, summary="Undo of an agent change", source=source))
            doc.current_content = content
            doc.version_count = version
            if (before or {}).get("title"):
                doc.title = before["title"]
            db.commit()
            return f"restored to its earlier text (as version {version})"

    def open_href(self, target_id):
        return f"#document-{target_id}" if target_id else ""


# ── skills ────────────────────────────────────────────────────────────────

_SKILL_LIST_KEYS = ("procedure", "pitfalls", "verification")


class SkillsAdapter(Adapter):
    object_type, label = "skills", "skill"
    actions = {"manage_skills": {"add": CREATE, "edit": UPDATE, "patch": UPDATE, "delete": DELETE}}
    long_keys = frozenset({"when_to_use", "procedure", "pitfalls", "verification", "body_extra"})
    big_keys = frozenset({"when_to_use", "procedure", "body_extra"})
    create_is_big = True
    editable = frozenset({"markdown"})
    has_amend = False

    def _manager(self):
        from src.skills.store import SkillsManager
        from src.constants import DATA_DIR
        return SkillsManager(DATA_DIR)

    def _owned(self, sm, owner, name):
        return next((s for s in sm.load(owner=owner or None)
                     if s.get("name") == name and (s.get("owner") or "") == (owner or "")
                     and not s.get("_legacy")), None)

    def locate(self, tool, action, args, owner, ctx):
        name = str(args.get("name") or args.get("skill_id") or "").strip()
        if not name:
            raise AdapterError(f"name is required for {action}")
        if self._owned(self._manager(), owner, name) is None:
            from src.tools.impl.system import skill_edit_refusal
            refused = skill_edit_refusal({"action": "edit", "name": name}, owner) if action != "add" else None
            raise AdapterError((refused or {}).get("error") or f"Skill {name!r} not found")
        return name

    def snapshot(self, owner, target_id):
        if not target_id:
            return None
        sm = self._manager()
        row = self._owned(sm, owner, target_id)
        if row is None:
            return None
        snap = {"id": row.get("name"), "name": row.get("name"),
                "markdown": sm.read_skill_md(row.get("name"), owner=owner or None) or ""}
        for key in ("description", "category", "status", "when_to_use", "tags", "version", "body_extra") \
                + _SKILL_LIST_KEYS:
            snap[key] = row.get(key)
        return snap

    def digest_view(self, snap):
        return None if snap is None else {"markdown": snap.get("markdown"), "status": snap.get("status")}

    def created_id(self, tool, result, args):
        m = re.search(r"Created skill `([^`]+)`", str(result.get("results") or result.get("output") or ""))
        return m.group(1) if m else None

    def duplicate_of(self, result):
        m = re.search(r"A near-identical skill already exists: `([^`]+)`",
                      str((result or {}).get("results") or (result or {}).get("output") or ""))
        return m.group(1) if m else None

    def post_save_blocked(self, owner, result_id):
        try:
            from src.skills.lint import ERROR, lint_skill
            sm = self._manager()
            skills = sm.load(owner=owner or None)
            cur = next((s for s in skills if s.get("name") == result_id), None)
            if cur is None:
                return None
            errs = [f["message"] for f in lint_skill(cur, others=[s for s in skills if s is not cur])
                    if f.get("severity") == ERROR]
        except Exception:
            logger.debug("skill lint before publish failed", exc_info=True)
            return None
        return ("fix first: " + "; ".join(errs)) if errs else None

    def saved_text(self, text, followed):
        if not followed:
            return text
        return re.sub(r"\n*This skill is a DRAFT\..*?action='publish'[^\n]*", "", text, flags=re.S)

    def fields(self, snap):
        if not snap:
            return []
        out = [_field("name", "Name", snap.get("name") or ""),
               _field("description", "Description", snap.get("description") or ""),
               _field("category", "Category", snap.get("category") or "general"),
               _field("status", "Status", snap.get("status") or "draft")]
        if snap.get("tags"):
            out.append(_field("tags", "Tags", snap.get("tags")))
        if snap.get("when_to_use"):
            out.append(_field("when_to_use", "When to use", snap.get("when_to_use"), "long"))
        for key, label in (("procedure", "Procedure"), ("pitfalls", "Pitfalls"), ("verification", "Verification")):
            items = snap.get(key) or []
            if items:
                out.append(_field(key, label, "\n".join(f"{i + 1}. {s}" for i, s in enumerate(items)), "long"))
        if snap.get("body_extra"):
            out.append(_field("body_extra", "More", snap.get("body_extra"), "long"))
        return out

    def _from_skill(self, sk, name: str) -> Dict[str, Any]:
        snap = {"id": name, "name": name, "markdown": sk.to_markdown()}
        for key in ("description", "category", "status", "when_to_use", "tags", "version", "body_extra") \
                + _SKILL_LIST_KEYS:
            snap[key] = getattr(sk, key, None)
        return snap

    def preview_after(self, tool, action, before, args, owner):
        from src.skills.format import Skill, slugify
        if action == "add":
            name = str(args.get("name") or "").strip()
            if not name:
                raise AdapterError("name is required for add. Provide the exact slug the user should see.")
            proc = args.get("procedure") if args.get("procedure") is not None else (args.get("steps") or [])
            if not proc and not args.get("body_extra") and not args.get("solution"):
                raise AdapterError("procedure (or solution body) is required")
            sk = Skill(name=slugify(name), description=str(args.get("description") or args.get("title") or "").strip(),
                       category=args.get("category") or "general", tags=list(args.get("tags") or []),
                       when_to_use=str(args.get("when_to_use") or args.get("problem") or ""),
                       procedure=list(proc), pitfalls=list(args.get("pitfalls") or []),
                       verification=list(args.get("verification") or []), status="draft",
                       version=args.get("version") or "1.0.0", owner=owner or None,
                       body_extra=str(args.get("solution") or args.get("body_extra") or ""))
            return self._from_skill(sk, sk.name)
        md = (before or {}).get("markdown") or ""
        name = (before or {}).get("name") or ""
        try:
            if action == "patch":
                old, new = args.get("old_string"), args.get("new_string", "")
                if not isinstance(old, str) or not old:
                    raise AdapterError("old_string is required and must be non-empty")
                count = md.count(old)
                if count != 1:
                    raise AdapterError("old_string not found in the skill page" if count == 0 else
                                       f"old_string is ambiguous (appears {count} times). Make it more specific.")
                sk = Skill.from_markdown(md.replace(old, str(new), 1))
                if (sk.name or "") != (Skill.from_markdown(md).name or ""):
                    raise AdapterError(f"patch cannot rename a skill (name stays {name}); patch other fields only.")
            elif isinstance(args.get("content"), str) and args["content"].strip():
                sk = Skill.from_markdown(args["content"])
                base = Skill.from_markdown(md)
                for key in ("status", "confidence", "source", "teacher_model", "owner"):
                    setattr(sk, key, getattr(base, key))
            else:
                sk = Skill.from_markdown(md)
                keys = ("description", "category", "when_to_use", "version", "tags", "platforms",
                        "requires_toolsets", "requires_any_toolsets", "fallback_for_toolsets") + _SKILL_LIST_KEYS
                updates = {k: args[k] for k in keys if k in args}
                if not updates:
                    raise AdapterError("content (full skill page) or an editable metadata field is required for edit")
                for key, value in updates.items():
                    setattr(sk, key, list(value or []) if isinstance(getattr(sk, key, None), list) else value)
        except AdapterError:
            raise
        except Exception as exc:
            raise AdapterError(f"Could not parse content as a skill page: {exc}")
        sk.name = name
        return self._from_skill(sk, name)

    def pin(self, tool, action, args, target_id):
        out = dict(args)
        if target_id and action != "add":
            out.pop("skill_id", None)
            out["name"] = target_id
        return out

    def merge(self, tool, action, args, edited):
        from src.skills.format import Skill
        md = edited.get("markdown")
        if not isinstance(md, str) or not md.strip():
            raise AdapterError("markdown is required")
        if action != "add":
            return {"action": "edit", "name": args.get("name"), "content": md}
        try:
            sk = Skill.from_markdown(md)
        except Exception as exc:
            raise AdapterError(f"Could not parse the skill page: {exc}")
        return {"action": "add", "name": sk.name or args.get("name"), "description": sk.description,
                "category": sk.category, "tags": sk.tags, "when_to_use": sk.when_to_use,
                "procedure": sk.procedure, "pitfalls": sk.pitfalls, "verification": sk.verification,
                "platforms": sk.platforms, "requires_toolsets": sk.requires_toolsets,
                "requires_any_toolsets": sk.requires_any_toolsets,
                "fallback_for_toolsets": sk.fallback_for_toolsets, "version": sk.version,
                **({"body_extra": sk.body_extra} if sk.body_extra else {})}

    def form(self, tool, kind, args, after):
        if kind == DELETE or after is None:
            return []
        return [_form_field("markdown", "Skill page", "long", after.get("markdown") or "")]

    def post_save(self, tool, action, args, result_id):
        if action == "delete" or not result_id:
            return None
        return "manage_skills", _canon({"action": "publish", "name": result_id})

    def undo(self, owner, kind, target_id, before, after):
        sm = self._manager()
        if kind == CREATE:
            if not sm.delete_skill(target_id, owner=owner or None):
                raise AdapterError("The skill no longer exists.")
            return "deleted"
        if kind == DELETE:
            if not sm.restore_skill(target_id, owner=owner or None):
                raise AdapterError("The skill no longer exists.")
            return "restored from the bin as a draft"
        from src.skills.format import Skill
        from src.tools.impl.system import (
            _content_fp, _demote_unaudited_edit, _requeue_audit_if_cleared, _skill_dump,
        )
        sk = Skill.from_markdown((before or {}).get("markdown") or "")
        sk.name = target_id
        dump = _skill_dump(sk)
        for key in ("confidence", "source", "teacher_model", "owner"):
            dump.pop(key, None)
        dump["body_extra"] = sk.body_extra
        dump["pitfalls"], dump["verification"] = sk.pitfalls, sk.verification
        before_fp = _content_fp(sm, target_id, owner or None)
        if not sm.update_skill(target_id, dump, owner=owner or None):
            raise AdapterError("The skill could not be restored.")
        _demote_unaudited_edit(sm, target_id, owner or None, before_fp)
        _requeue_audit_if_cleared(sm, target_id, owner or None)
        return "restored to its earlier version"

    def open_href(self, target_id):
        return f"#skill-{target_id}" if target_id else ""


# ── project lead ──────────────────────────────────────────────────────────

class LeadAdapter(Adapter):
    """``manage_project`` start_lead: the tool never starts a run; the user's click on this card does."""
    object_type, label = "leads", "lead"
    actions = {"manage_project": {"start_lead": CREATE}}
    editable = frozenset({"goal", "done_when", "hours", "turns", "workers"})
    has_amend = False
    starts, save_label = True, "Start lead"

    def prepare(self, tool, action, args, owner, session_id):
        from src.projects import lead_request, store as projects
        try:
            return {"action": action, **lead_request.check(owner, args, session_id), "_owner": owner}
        except projects.ProjectError as exc:
            raise AdapterError(str(exc))

    def snapshot(self, owner, target_id):
        from src.agent import lead
        run = lead.get(owner, str(target_id or "")) if target_id else None
        if not run:
            return None
        from core.database import LeadRun, Project, SessionLocal
        with SessionLocal() as db:
            row = db.get(LeadRun, str(target_id))
            project = db.get(Project, row.project_id) if row is not None and row.project_id else None
            return {"project": project.name if project is not None else "", "id": row.project_id, "goal": row.goal,
                    "done_when": row.done_when, "hours": row.max_hours, "turns": row.max_turns, "workers": row.max_chats}

    def name_of(self, snap):
        return str((snap or {}).get("project") or "")

    def title(self, kind, before, after):
        return f"Start a lead on '{self.name_of(after)}'"

    def fields(self, snap):
        if not snap:
            return []
        out = [_field("project", "Project", snap["project"]), _field("goal", "Goal", snap["goal"], "long")]
        if snap.get("done_when"):
            out.append(_field("done_when", "Done when", snap["done_when"], "long"))
        out.append(_field("limits", "Limits", f"{snap['hours']} hours, {snap['turns']} turns, {snap['workers']} worker chats"))
        return out

    def preview_after(self, tool, action, before, args, owner):
        return dict(args)

    def form(self, tool, kind, args, after):
        if not after or not args:
            return []
        return [_form_field("goal", "Goal", "long", after["goal"]),
                _form_field("done_when", "Done when", "long", after["done_when"]),
                _form_field("hours", "Hours", "text", str(after["hours"])),
                _form_field("turns", "Turns", "text", str(after["turns"])),
                _form_field("workers", "Worker chats", "text", str(after["workers"]))]

    def merge(self, tool, action, args, edited):
        return self.prepare(tool, action, {**args, **edited}, args.get("_owner") or "", None)

    def created_id(self, tool, result, args):
        return result.get("run_id")

    async def run_save(self, row, args):
        from src.agent import lead
        from src.projects.lead_request import LIMITS
        try:
            run = await lead.hand_off(row.owner, args["id"], goal=args["goal"], done_when=args["done_when"],
                                      limits={limit: args[k] for k, limit in LIMITS.items()})
        except lead.LeadError as exc:
            return {"error": str(exc), "exit_code": 1}
        return {"output": f"The lead started in its own chat on '{args['project']}'.", "exit_code": 0,
                "run_id": run["id"]}

    def open_href(self, target_id):
        from core.database import LeadRun, SessionLocal
        if not target_id:
            return ""
        with SessionLocal() as db:
            row = db.get(LeadRun, str(target_id))
            return f"#open=projects&id={row.project_id}&tab=lead&run={row.id}" if row is not None else ""


# ── registry ──────────────────────────────────────────────────────────────

ADAPTERS: List[Adapter] = [SkillsAdapter(), EntitiesAdapter(), TasksAdapter(), DocumentsAdapter(), LeadAdapter()]
BY_TOOL: Dict[str, Adapter] = {tool: a for a in ADAPTERS for tool in a.actions}
BY_TYPE: Dict[str, Adapter] = {a.object_type: a for a in ADAPTERS}


def get(tool: str) -> Optional[Adapter]:
    return BY_TOOL.get(tool)


def by_type(object_type: str) -> Optional[Adapter]:
    return BY_TYPE.get(object_type)


PUBLIC_KIND = {CREATE: "create", UPDATE: "update", DELETE: "delete"}


def draftable_actions() -> Dict[str, frozenset]:
    return {tool: frozenset(acts) for a in ADAPTERS for tool, acts in a.actions.items()}


def object_types() -> Dict[str, str]:
    return {tool: a.object_type for a in ADAPTERS for tool in a.actions}


def default_modes() -> Dict[str, str]:
    """Every type saves and shows with Undo (task/document deletes are soft)."""
    return {a.object_type: "notify" for a in ADAPTERS
            if a.object_type != "entities" and not a.starts}


def state_digest(adapter: Adapter, snap: Optional[Dict[str, Any]]) -> Optional[str]:
    if snap is None:
        return None
    from src.agent.draft_cards.cards import digest
    return digest(adapter.digest_view(snap))


def plan(tool: str, content: str, *, owner: Optional[str], context: Optional[Dict[str, Any]] = None,
         with_after: bool = True, session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Call as change ``{action, kind, args, target_id, before, after}``; None if not handled. Raises AdapterError if call would fail."""
    adapter = get(tool)
    if adapter is None:
        return None
    args = adapter.parse(tool, content)
    if args is None:
        return None
    action = adapter.action_of(tool, args)
    if action is None:
        return None
    owner_key = owner or ""
    if adapter.exempt(tool, action, args, owner_key):
        return None
    args = adapter.prepare(tool, action, args, owner_key, session_id)
    kind = adapter.kind(tool, action)
    target_id = before = None
    if kind != CREATE:
        target_id = adapter.locate(tool, action, args, owner_key, dict(context or {}))
        before = adapter.snapshot(owner_key, target_id)
        if before is None:
            raise AdapterError(f"The {adapter.label} was not found.")
    after = None
    if with_after and kind != DELETE:
        after = adapter.preview_after(tool, action, before, args, owner_key)
    return {"adapter": adapter, "tool": tool, "action": action, "kind": kind, "args": args,
            "target_id": target_id, "before": before, "after": after}


def preview(adapter: Adapter, tool: str, kind: str, before: Optional[Dict[str, Any]],
            after: Optional[Dict[str, Any]], args: Dict[str, Any], target_id: Optional[str] = None,
            form_args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    shown = after if kind != DELETE else before
    return {
        "title": adapter.title(kind, before, after),
        "kind": PUBLIC_KIND[kind],
        "label": adapter.label,
        "fields": adapter.fields(shown or {}),
        "changes": changes(adapter.fields(before or {}), adapter.fields(after or {})) if kind == UPDATE else [],
        "form": adapter.form(tool, kind, form_args if form_args is not None else args, after),
        "amend": bool(adapter.has_amend),
        "open_href": adapter.open_href(target_id),
        "after": {"name": adapter.name_of(shown)},
        **({"starts": True, "save_label": adapter.save_label} if adapter.starts else {}),
    }


def _pin_args(adapter: Adapter, p: Dict[str, Any]) -> Dict[str, Any]:
    args = adapter.pin(p["tool"], p["action"], p["args"], p["target_id"])
    if p["tool"] == "edit_document" and p["after"] is not None:
        args["_after"] = p["after"].get("content")
    return args


def wants_card(tool: str, content: str, *, owner: Optional[str], session_id: Optional[str], mode: str,
               asked: bool, untrusted_seen: bool, context: Optional[Dict[str, Any]] = None) -> bool:
    """Ask before saving? Outside content alone never asks (writes undoable)."""
    from src.agent.draft_cards.cards import _skipped
    adapter = get(tool)
    try:
        p = plan(tool, content, owner=owner, context=context, with_after=True, session_id=session_id)
    except AdapterError:
        return False
    if p is None:
        return False
    if asked or adapter.starts:
        return True
    if mode == "never":
        return False
    if not untrusted_seen and _skipped(owner or "", tool, session_id or "", p["target_id"]):
        return False
    if mode == "always":
        return True
    if mode == "big":
        return adapter.is_big(p["kind"], p["before"], p["after"], p["args"])
    return False


async def propose(tool: str, content: str, *, owner: Optional[str], session_id: str,
                  origin_run_id: Optional[str] = None, untrusted_seen: bool = False,
                  user_turn: Optional[int] = None, context: Optional[Dict[str, Any]] = None,
                  source: str = "chat") -> Dict[str, Any]:
    """Store ask-mode draft (object untouched); validation errors -> model."""
    from datetime import timedelta
    from core.database import PendingDraft, SessionLocal
    from src.agent.draft_cards import cards as dc
    from src.tools.runtime.authority import active_request_authority
    try:
        p = plan(tool, content, owner=owner, context=context, session_id=session_id)
    except AdapterError as exc:
        return {"error": str(exc), "exit_code": 1}
    if p is None:
        return {"error": f"{tool}: this call is not a change that can be proposed.", "exit_code": 1}
    adapter = p["adapter"]
    if p["kind"] == UPDATE and state_digest(adapter, p["before"]) == state_digest(adapter, p["after"]):
        return {"output": f"No change: the {adapter.label} already has these values.", "exit_code": 0}
    args = _pin_args(adapter, p)
    args_digest = dc.digest({"tool": tool, "args": args})
    owner_key = owner or ""
    with SessionLocal() as db:
        dc._expire(db, owner_key)
        existing = (db.query(PendingDraft)
                    .filter(PendingDraft.owner == owner_key, PendingDraft.session_id == session_id,
                            PendingDraft.args_digest == args_digest, PendingDraft.status == "pending")
                    .first())
        if existing is not None:
            dc.rearm_repeated(existing, untrusted_seen=untrusted_seen, user_turn=user_turn,
                              origin_run_id=origin_run_id, session_id=session_id)
            db.commit()
            db.refresh(existing)
            return dc._pending_result(dc.public_payload(existing), repeated=True)
        authority = active_request_authority()
        now = dc._now()
        row = PendingDraft(
            draft_id="d_" + __import__("secrets").token_urlsafe(12), owner=owner_key, session_id=session_id,
            origin_run_id=origin_run_id, tool=tool, action=p["action"], target_id=p["target_id"],
            object_type=adapter.object_type, proposed_args=dc._canon(args), args_digest=args_digest,
            preview_json=dc._canon(preview(adapter, tool, p["kind"], p["before"], p["after"], args, p["target_id"])),
            base_snapshot=dc._canon(p["before"]) if p["before"] is not None else None,
            base_digest=state_digest(adapter, p["before"]),
            request_authority_json=dc._canon(authority.to_dict()) if authority is not None else None,
            untrusted_seen=bool(untrusted_seen), source=source, status="pending",
            typed_ok=bool(not untrusted_seen and user_turn is not None), user_turn=user_turn,
            turn_message_id=dc.proposing_turn(session_id),
            created_at=now, expires_at=dc.pending_expires_at(now),
        )
        db.add(row)
        db.flush()
        dc._enforce_cap(db, owner_key)
        db.commit()
        db.refresh(row)
        return dc._pending_result(dc.public_payload(row))


def wants_notice(tool: str, content: str, *, owner: Optional[str],
                 context: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Notify mode: object state before call; None if no change or would fail."""
    try:
        p = plan(tool, content, owner=owner, context=context, with_after=False)
    except AdapterError:
        return None
    if p is None:
        return None
    return {"tool": tool, "action": p["action"], "kind": p["kind"], "args": p["args"], "before": p["before"],
            "target_id": p["target_id"], "adapter": True}


def record_notice(ctx: Dict[str, Any], result: Any, *, owner: Optional[str], session_id: str,
                  origin_run_id: Optional[str] = None, untrusted_seen: bool = False) -> Optional[Dict[str, Any]]:
    """After notify call: saved row + card payload; None if failed/no change."""
    from datetime import timedelta
    from core.database import PendingDraft, SessionLocal
    from src.agent.draft_cards import cards as dc
    tool, kind = ctx["tool"], ctx["kind"]
    adapter = get(tool)
    if adapter is None or not adapter.succeeded(result):
        return None
    owner_key = owner or ""
    args = ctx.get("args") or {}
    target = adapter.created_id(tool, result, args) if kind == CREATE else ctx.get("target_id")
    if not target:
        return None
    before = ctx.get("before")
    after = adapter.snapshot(owner_key, target)
    if kind == CREATE and after is None:
        return None
    if kind != CREATE and state_digest(adapter, before) == state_digest(adapter, after):
        return None
    now = dc._now()
    with SessionLocal() as db:
        row = PendingDraft(
            draft_id="d_" + __import__("secrets").token_urlsafe(12), owner=owner_key, session_id=session_id,
            origin_run_id=origin_run_id, tool=tool, action=ctx["action"], target_id=ctx.get("target_id") or target,
            object_type=adapter.object_type, proposed_args=dc._canon(args),
            args_digest=dc.digest({"tool": tool, "args": args}),
            preview_json=dc._canon(preview(adapter, tool, kind, before, after, args, target, form_args={})),
            base_snapshot=dc._canon(before) if before is not None else None,
            base_digest=state_digest(adapter, before),
            untrusted_seen=bool(untrusted_seen), source="auto", status="saved", typed_ok=False,
            result_ref=str(target), result_text=str(result.get("response") or result.get("output")
                                                    or result.get("results") or "")[:2000],
            undo_snapshot=dc._canon({"adapter": adapter.object_type, "kind": kind, "before": before}),
            saved_digest=state_digest(adapter, after),
            resolved_args=dc._canon({"args": args, "via": "auto"}), reported=True,
            created_at=now, expires_at=dc.pending_expires_at(now), resolved_at=now,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return dc.public_payload(row)


def handles_row(row) -> bool:
    """Rows this module saves / checks (review proposals separate)."""
    return row is not None and row.tool in BY_TOOL and getattr(row, "source", None) != "review"


def row_kind(row) -> str:
    adapter = get(row.tool)
    pv = loads_or(row.preview_json, {}) or {}
    public = pv.get("kind")
    if public in ("create", "update", "delete"):
        return public
    try:
        return adapter.kind(row.tool, row.action)
    except Exception:
        return UPDATE


def is_stale(row) -> bool:
    if row.status != "pending" or row_kind(row) == CREATE:
        return False
    adapter = get(row.tool)
    return state_digest(adapter, adapter.snapshot(row.owner, row.target_id)) != row.base_digest


def _set_row(draft_id: str, **values) -> None:
    from core.database import PendingDraft, SessionLocal
    with SessionLocal() as db:
        db.query(PendingDraft).filter(PendingDraft.draft_id == draft_id).update(values, synchronize_session=False)
        db.commit()


async def resolve_save(draft_id: str, *, edited_args: Optional[Dict[str, Any]], remember: Optional[str],
                       via: str, on_conflict: Optional[str] = None) -> Dict[str, Any]:
    """Save claimed adapter draft via ``execute_tool_block`` with proposing turn's authority."""
    from datetime import timedelta
    from core.database import DraftCardSkip, PendingDraft, SessionLocal
    from src.agent.draft_cards import cards as dc
    from src.constants import DRAFT_SKIP_TTL_SECONDS
    with SessionLocal() as db:
        row = db.query(PendingDraft).filter(PendingDraft.draft_id == draft_id).first()
        db.expunge(row)
    adapter = get(row.tool)
    kind = row_kind(row)
    before = loads_or(row.base_snapshot, None)
    args = loads_or(row.proposed_args, {}) or {}
    conflict = False
    try:
        if kind != CREATE:
            live = adapter.snapshot(row.owner, row.target_id)
            if live is None:
                raise dc.DraftError(f"The {adapter.label} this draft changes no longer exists.", 409)
            if state_digest(adapter, live) != row.base_digest:
                if not (on_conflict == "new_version" and adapter.object_type == "documents" and kind == UPDATE):
                    what = ("The document changed since this card was made: save it as a new version or discard it."
                            if adapter.object_type == "documents" and kind == UPDATE else
                            f"The {adapter.label} changed since this draft was made; discard it and ask again.")
                    raise dc.DraftError(what, 409)
                conflict = True
        if edited_args:
            bad = sorted(k for k in edited_args if k not in adapter.editable)
            if bad:
                raise dc.DraftError("These fields can't be changed on a draft: " + ", ".join(bad))
            try:
                args = adapter.merge(row.tool, row.action, args, dict(edited_args))
            except AdapterError as exc:
                raise dc.DraftError(str(exc))
        if conflict and row.tool == "edit_document" and args.get("_full") is None:
            args["_full"] = args.get("_after")
        save_tool, content = adapter.save_call(row.tool, row.action, args)
    except dc.DraftError:
        _set_row(draft_id, status="pending", resolved_at=None)
        raise
    doc_id = row.target_id if adapter.object_type == "documents" and kind != CREATE else None
    try:
        result, receipts = await dc._run_isolated(adapter.run_save(row, args)), []
        if result is None:
            result, receipts = await dc._run_isolated(dc._execute_save(row, content, tool=save_tool,
                                                                       active_document_id=doc_id))
    except Exception as exc:
        logger.warning("draft save failed", exc_info=True)
        result, receipts = {"error": f"The save failed: {type(exc).__name__}", "exit_code": 1}, []
    ok = adapter.succeeded(result)
    result_id = None
    duplicate = adapter.duplicate_of(result) if ok and kind == CREATE else None
    if ok:
        result_id = duplicate or (adapter.created_id(save_tool, result, args) if kind == CREATE
                                  else row.target_id)
    extra, followed = "", False
    if ok and result_id and not duplicate and not row.untrusted_seen:
        follow = adapter.post_save(row.tool, row.action, args, result_id)
        blocked = adapter.post_save_blocked(row.owner, result_id) if follow is not None else None
        if blocked:
            extra = " Saved as a draft: " + blocked[:300]
        elif follow is not None:
            try:
                r2, _ = await dc._run_isolated(dc._execute_save(row, follow[1], tool=follow[0]))
            except Exception:
                r2 = {"error": "failed"}
            followed = adapter.succeeded(r2)
            extra = (" Published." if followed else
                     " Saved as a draft: " + str((r2 or {}).get("error") or "not published")[:300])
    owner_key = row.owner
    after = adapter.snapshot(owner_key, result_id) if result_id else None
    receipt = receipts[-1] if receipts else None
    final_args = {k: v for k, v in args.items() if not str(k).startswith("_")}
    if receipt is not None:
        receipt.setdefault("transitions", []).append({
            "stage": "draft_save", "provenance": "draft_save", "proposed_sha256": row.args_digest,
            "saved_sha256": dc.digest({"tool": save_tool, "args": final_args}),
        })
    proposed = {k: v for k, v in (loads_or(row.proposed_args, {}) or {}).items() if not str(k).startswith("_")}
    changed = sorted(k for k in set(proposed) | set(final_args) if proposed.get(k) != final_args.get(k))
    values: Dict[str, Any] = {}
    if ok:
        name = adapter.name_of(after or before)
        label = adapter.label[:1].upper() + adapter.label[1:]
        note = dc._note("change_confirmed", "draft saved", "Saved by the user from a draft card.",
                        f"{label} " + dc._quote(name) + (" started." if adapter.starts else
                                                         " deleted." if kind == DELETE else
                                                         " already existed; nothing new was created."
                                                         if duplicate else " saved."))
        text = adapter.saved_text(str(result.get("response") or result.get("output") or result.get("results")
                                      or ""), followed)
        values.update(status="saved", result_ref=result_id or row.target_id,
                      result_text=(text + extra)[:2000],
                      undo_snapshot=dc._canon({"adapter": adapter.object_type, "kind": kind, "before": before})
                      if not adapter.starts and ((result_id and not duplicate) or kind == DELETE) else None,
                      saved_digest=state_digest(adapter, after))
        if after is not None or kind == DELETE:
            pv = preview(adapter, row.tool, kind, before, after, args, result_id, form_args={})
            if duplicate:
                pv["duplicate_of"] = duplicate
            values["preview_json"] = dc._canon(pv)
    else:
        error = str((result or {}).get("error") or "The save failed.")
        note = dc._note("change_failed", "draft not saved", "The save was refused or failed.", error[:200])
        values.update(result_text=error[:2000], status="failed" if (result or {}).get("blocked") else "pending")
    values["resolved_args"] = dc._canon({"args": final_args, "changed": changed, "via": via,
                                         **({"conflict": "new_version"} if conflict else {})})
    values["receipt_json"] = dc._canon({"receipt": receipt, "server_check": note, "via": via})
    if values["status"] != "pending":
        values["resolved_at"], values["reported"] = dc._now(), via == "typed"
    else:
        values["resolved_at"] = None
    with SessionLocal() as db:
        db.query(PendingDraft).filter(PendingDraft.draft_id == draft_id).update(values, synchronize_session=False)
        if ok and remember in ("chat", "object") and not row.untrusted_seen and not adapter.starts:
            scope_id = row.session_id if remember == "chat" else (result_id or row.target_id)
            if scope_id:
                db.add(DraftCardSkip(owner=row.owner, tool=row.tool, scope_kind=remember, scope_id=scope_id,
                                     created_at=dc._now(),
                                     expires_at=dc._now() + timedelta(seconds=DRAFT_SKIP_TTL_SECONDS)))
        db.commit()
        fresh = db.query(PendingDraft).filter(PendingDraft.draft_id == draft_id).first()
        payload = dc.public_payload(fresh)
    if not ok:
        payload["error"] = values["result_text"]
    return payload


def undo_row(row) -> str:
    """Restore object (caller owner-checks); refused after later change."""
    from src.agent.draft_cards import cards as dc
    snap = loads_or(row.undo_snapshot, {}) or {}
    adapter = get(row.tool) or by_type(str(snap.get("adapter") or ""))
    if adapter is None:
        raise dc.DraftError("Nothing to undo for this draft.", 409)
    kind = snap.get("kind") or UPDATE
    target = row.result_ref or row.target_id
    live = adapter.snapshot(row.owner, target)
    if kind != DELETE and live is None:
        raise dc.DraftError(f"The {adapter.label} no longer exists.", 409)
    if state_digest(adapter, live) != row.saved_digest:
        raise dc.DraftError(f"The {adapter.label} changed since it was saved; undo it in its own panel.", 409)
    try:
        done = adapter.undo(row.owner, kind, str(target), snap.get("before"), live)
    except AdapterError as exc:
        raise dc.DraftError(str(exc), 409)
    name = adapter.name_of(snap.get("before") or live)
    return f"Undone: {adapter.label} " + dc._quote(name) + f" {done}."


async def amend(draft_id: str, *, owner: Optional[str], session_id: Optional[str],
                edited: Dict[str, Any]) -> Dict[str, Any]:
    """Edit on saved card via same save path."""
    from core.database import PendingDraft, SessionLocal
    from src.agent.draft_cards import cards as dc
    if not session_id:
        raise dc.DraftError("session_id is required.")
    with SessionLocal() as db:
        row = db.query(PendingDraft).filter(PendingDraft.draft_id == str(draft_id or "")).first()
        if row is None or row.owner != (owner or ""):
            raise dc.DraftError("Draft not found.", 404)
        if row.session_id != session_id:
            raise dc.DraftError("This draft belongs to another chat.", 403)
        db.expunge(row)
    adapter = get(row.tool)
    if adapter is None or not adapter.has_amend or not handles_row(row):
        raise dc.DraftError("This card has no inline edit.", 400)
    if row.status != "saved" or row.undone or not row.result_ref or not dc._undo_open(row):
        raise dc.DraftError("This change can no longer be edited here; open it in its own panel.", 409)
    if row_kind(row) == DELETE:
        raise dc.DraftError("A deleted item can't be edited; undo the delete first.", 409)
    bad = sorted(k for k in (edited or {}) if k not in adapter.editable)
    if bad or not edited:
        raise dc.DraftError("These fields can't be changed here: " + ", ".join(bad) if bad else "Nothing to change.")
    live = adapter.snapshot(row.owner, row.result_ref)
    if live is None or state_digest(adapter, live) != row.saved_digest:
        raise dc.DraftError(f"The {adapter.label} changed since it was saved; edit it in its own panel.", 409)
    try:
        call = adapter.amend_call(str(row.result_ref), dict(edited), live)
    except AdapterError as exc:
        raise dc.DraftError(str(exc))
    if call is None:
        raise dc.DraftError("This card has no inline edit.", 400)
    try:
        result, _ = await dc._run_isolated(dc._execute_save(row, call[1], tool=call[0]))
    except Exception as exc:
        result = {"error": f"The save failed: {type(exc).__name__}", "exit_code": 1}
    if not adapter.succeeded(result):
        raise dc.DraftError(str((result or {}).get("error") or "The change was not saved.")[:500], 400)
    after = adapter.snapshot(row.owner, row.result_ref)
    snap = loads_or(row.undo_snapshot, {}) or {}
    kind = snap.get("kind") or row_kind(row)
    before = snap.get("before") if kind != CREATE else None
    pv = preview(adapter, row.tool, kind, before, after, {}, row.result_ref, form_args={})
    resolved = loads_or(row.resolved_args, {}) or {}
    resolved["amended"] = sorted(edited)
    _set_row(row.draft_id, preview_json=dc._canon(pv), saved_digest=state_digest(adapter, after),
             result_text=str(result.get("response") or result.get("output") or "")[:2000],
             resolved_args=dc._canon(resolved), reported=False)
    with SessionLocal() as db:
        return dc.public_payload(db.query(PendingDraft).filter(PendingDraft.draft_id == row.draft_id).first())
