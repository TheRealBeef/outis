"""Many new tasks in one ``change_task`` add: ``items`` with nested ``subtasks``; ``parent`` and ``blocked_by``
may name another task of the same call by its exact title, in any order.

``expand`` flattens the call to plain items (parents first); ``Batch.one`` runs an item with those names turned
into ids; ``Batch.finish`` sets the blockers that came later in the call.
"""
from __future__ import annotations

import inspect
import json
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional

from src.tools.utils import invalid_args

_KEY, _PARENT = "_key", "_parent"
_INHERIT = ("list", "project", "mirror", "mirror_list")


def _norm(title: Any) -> str:
    return " ".join(str(title or "").split()).casefold()


def _as_list(value: Any) -> List[Any]:
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    return value if isinstance(value, list) else [value]


def wants(args: Mapping[str, Any]) -> bool:
    return bool(args.get("items") or args.get("subtasks"))


def flatten(args: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Plain add args per task, parents before their subtasks, keyed for ``Batch``. ValueError: nothing to add."""
    roots = [i for i in _as_list(args.get("items")) if i not in (None, "", {})]
    own = {k: v for k, v in args.items() if k not in ("items", "action")}
    if roots:
        shared = {k: v for k, v in own.items() if k not in ("title", "subtasks")}
        if own.get("title"):
            roots.insert(0, {k: own[k] for k in ("title", "subtasks") if own.get(k)})
        elif own.get("subtasks"):
            raise ValueError("subtasks goes on a task: inside its item, or with title")
    else:
        shared, roots = {}, [own]
    out: List[Dict[str, Any]] = []

    def add(item: Any, base: Dict[str, Any], parent: Optional[int]) -> None:
        one = {**base, **({k: v for k, v in item.items() if k != "action"} if isinstance(item, Mapping)
                          else {"title": item})}
        subs = one.pop("subtasks", None)
        key = len(out)
        out.append({**one, _KEY: key, **({_PARENT: parent} if parent is not None else {})})
        if subs:
            below = {k: one[k] for k in _INHERIT if one.get(k) not in (None, "")}
            for sub in _as_list(subs):
                add(sub, below, key)
    for root in roots:
        add(root, shared, None)
    return _parents_first(out)


def _by_title(items: List[Dict[str, Any]]) -> Dict[str, List[int]]:
    out: Dict[str, List[int]] = {}
    for i in items:
        out.setdefault(_norm(i.get("title")), []).append(i[_KEY])
    return out


def _parents_first(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    titles = _by_title(items)
    for i in items:
        hits = titles.get(_norm(i["parent"])) if i.get("parent") and _PARENT not in i else None
        if hits and len(hits) == 1 and hits[0] != i[_KEY]:
            i[_PARENT] = hits[0]
            i.pop("parent")
    left, done, out = list(items), set(), []
    while left:
        ready = [i for i in left if i.get(_PARENT) is None or i[_PARENT] in done]
        if not ready:
            return out + left
        out += ready
        done.update(i[_KEY] for i in ready)
        left = [i for i in left if i[_KEY] not in done]
    return out


class Batch:
    def __init__(self, run: Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]],
                 items: List[Dict[str, Any]], *, check_names: bool = False) -> None:
        self._run, self._check = run, check_names
        self._titles = _by_title(items)
        self._names = {i[_KEY]: str(i.get("title") or "") for i in items}
        self._late: Dict[int, List[Any]] = {}
        self.made: Dict[int, str] = {}

    def _refuse(self, one: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        from src.tools.schemas import unknown_params_error
        bad = unknown_params_error("change_task", {k: v for k, v in one.items()}) if self._check else ""
        return invalid_args(bad) if bad else None

    async def one(self, single: Dict[str, Any]) -> Dict[str, Any]:
        one = dict(single)
        key, parent = one.pop(_KEY), one.pop(_PARENT, None)
        if refused := self._refuse(one):
            return refused
        if parent is not None:
            if parent not in self.made:
                return invalid_args(f"its parent task '{self._names[parent]}' was not added")
            one["parent"] = self.made[parent]
        late = False
        if one.get("blocked_by") not in (None, "", []):
            refs: List[Any] = []
            for ref in _as_list(one["blocked_by"]):
                hits = self._titles.get(_norm(ref)) or []
                if len(hits) > 1:
                    return invalid_args(f"blocked_by '{ref}': {len(hits)} tasks of this call have that title")
                refs.append(hits[0] if hits else ref)
            late = any(isinstance(r, int) and r not in self.made for r in refs)
            if late:
                self._late[key] = refs
                one.pop("blocked_by")
            else:
                one["blocked_by"] = [self.made[r] if isinstance(r, int) else r for r in refs]
        res = self._run(one)
        res = await res if inspect.isawaitable(res) else res
        if isinstance(res, Mapping) and res.get("id") and not res.get("error"):
            self.made[key] = str(res["id"])
        elif late:
            self._late.pop(key, None)
        return res

    async def finish(self) -> List[str]:
        """Blockers named before their task existed -> set now; what could not be set, as lines."""
        notes = []
        for key, refs in self._late.items():
            gone = [self._names[r] for r in refs if isinstance(r, int) and r not in self.made]
            ids = [self.made[r] if isinstance(r, int) else r for r in refs if not isinstance(r, int) or r in self.made]
            why = f"not added: {', '.join(gone)}" if gone else ""
            if ids:
                res = await self._run({"action": "update", "id": self.made[key], "blocked_by": ids})
                if isinstance(res, Mapping) and res.get("error"):
                    why = "; ".join(x for x in (why, str(res["error"])) if x)
            if why:
                notes.append(f"'{self._names[key]}' blocked_by incomplete: {why}")
        return notes


async def add_tasks(owner: str, args: Mapping[str, Any]) -> Dict[str, Any]:
    """Tasks of another tool's call (``manage_project`` create): added one by one, no Undo run of their own ->
    ``{"ids", "failed": ["title: why"], "notes"}``. ``args``: ``items`` + shared fields."""
    from src.tools.impl.todos import run_task_action
    from src.tools.list_forms import ok, text_of
    items = flatten(args)
    batch = Batch(lambda one: run_task_action(json.dumps({**one, "action": one.get("action") or "add"}), owner,
                                              agent=True), items, check_names=True)
    failed = []
    for item in items:
        res = await batch.one(item)
        if not ok(res):
            failed.append(f"{item.get('title') or 'task'}: {(text_of(res) or 'failed').splitlines()[0][:200]}")
    return {"ids": list(batch.made.values()), "failed": failed, "notes": await batch.finish()}


def missing_lists(owner: str, args: Mapping[str, Any]) -> str:
    """Why the tasks' lists don't work ("" = fine), before anything is made."""
    from core.database import SessionLocal
    from src.tools.impl.todos import _list_or_error
    names = {str(i.get("list") or "").strip() for i in flatten(args)}
    with SessionLocal() as db:
        if "" in names:
            from src.tasks import store
            have = ", ".join(x.name for x in store.load_lists(db, owner) if x.name)
            return f"tasks need task_list (or list on each task): one of {have or 'inbox'}, or organise_tasks create_list first"
        for name in sorted(names):
            try:
                _list_or_error(db, owner, name)
            except ValueError as exc:
                return str(exc)
    return ""
