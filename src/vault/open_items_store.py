"""Open items index, queries and page actions.

Index: ``vault_pages.open_items`` (JSON list from ``open_items.parse``, rebuilt with the page; NULL = not read
yet, filled on the first query). Pages: the review's tracked set (ordinary pages + user / project pages), plan
pages out. Every write is one page save under the caller's vault actor / job (page history = Undo).
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from src import constants as C
from core.timefmt import iso_utc
from src.vault import open_items as oi
from src.vault import store as vs

logger = logging.getLogger(__name__)


# ── index ─────────────────────────────────────────────────────────────────

def index_value(rel: str, fm: Dict[str, Any], body: str) -> str:
    """JSON for ``vault_pages.open_items`` ("[]" for plan pages and pages without items)."""
    try:
        from src.plans import pages as plan_pages
        if plan_pages.is_plan_page(fm):
            return "[]"
    except Exception:
        pass
    try:
        return json.dumps(oi.parse(body, fm), ensure_ascii=False)
    except Exception:
        logger.warning("open items of %s not read", rel, exc_info=True)
        return "[]"


def note_changed(owner) -> None:
    from src.vault import open_items_links
    open_items_links.note_changed(owner)


def _today() -> str:
    from src.vault import stale
    return stale._today()


def _page_rows(owner) -> List[Tuple[str, str, str, Dict[str, Any], List[Dict[str, Any]]]]:
    """(page id, path, title, frontmatter, items) of tracked pages with items; fills unread rows."""
    from core.database import VaultPage
    from src.vault import stale
    if not vs.enabled():
        return []
    sess = vs._default_session()
    out = []
    try:
        rows = vs._owner_filter(sess.query(VaultPage.id, VaultPage.path, VaultPage.title, VaultPage.frontmatter,
                                           VaultPage.open_items), VaultPage.owner, owner or None).all()
        fill: Dict[str, str] = {}
        root = vs.owner_root(owner or None)
        for pid, path, title, fm_json, raw in rows:
            fm = json.loads(fm_json) if fm_json else {}
            if not stale.tracked(path, fm):
                continue
            if raw is None:
                try:
                    text = vs.confine(root, path).read_text(encoding="utf-8", errors="replace")
                    raw = index_value(path, fm, vs.split_frontmatter(text)[1])
                except Exception:
                    raw = "[]"
                fill[pid] = raw
            items = json.loads(raw or "[]")
            if items:
                out.append((pid, path, title or path.rsplit("/", 1)[-1][:-3], fm, items))
        if fill:
            for pid, raw in fill.items():
                sess.query(VaultPage).filter(VaultPage.id == pid).update({VaultPage.open_items: raw},
                                                                         synchronize_session=False)
            sess.info[C.LIVE_QUIET_COMMIT] = True
            sess.commit()
    finally:
        sess.close()
    out.sort(key=lambda r: r[1].casefold())
    return out


def linked_tasks(owner) -> Dict[str, Dict[str, Any]]:
    """block id -> {id, status, due, title} of the owner's live tasks scheduled from a wiki line."""
    from core.database import SessionLocal, TaskItem
    from src.tasks.store import task_owner
    out: Dict[str, Dict[str, Any]] = {}
    with SessionLocal() as db:
        for row in db.query(TaskItem).filter(TaskItem.owner == task_owner(owner), TaskItem.wiki_link.isnot(None),
                                             TaskItem.deleted_at.is_(None)).all():
            link = json.loads(row.wiki_link or "{}") or {}
            if link.get("block"):
                out[link["block"]] = {"id": row.id, "title": row.title,
                                      "status": {0: "open", 2: "done"}.get(int(row.status or 0), "open"),
                                      "due": iso_utc(row.due_at),
                                      "all_day": bool(row.all_day)}
    return out


# ── query ─────────────────────────────────────────────────────────────────

def _in_folder(path: str, folder: str) -> bool:
    f = folder.strip().strip("/").casefold()
    return not f or path.casefold().startswith(f + "/")


def _who_matches(item: Dict[str, Any], who: str) -> bool:
    want = who.strip().lstrip("@").casefold()
    names = [o.casefold() for o in item.get("owners") or []]
    names += [str(l).rsplit("/", 1)[-1].casefold() for l in item.get("links") or []]
    return want in names


def _links_there(item: Dict[str, Any], by_line: Dict[int, Dict[str, Any]], targets: set) -> bool:
    """The line, or one it sits under, links to one of ``targets``."""
    seen = set()
    while item and item["line"] not in seen:
        if any(str(x).casefold() in targets for x in item.get("links") or []):
            return True
        seen.add(item["line"])
        item = by_line.get(item.get("parent"))
    return False


def _parked_projects(owner) -> set:
    """Ids of the owner's archived / trashed projects (src/data/lifecycle.py)."""
    try:
        from src.data import lifecycle
        return lifecycle.hidden_project_ids(owner or None)
    except Exception:
        logger.debug("archived projects not read", exc_info=True)
        return set()


def query(owner, *, type: Optional[str] = None, status: Optional[str] = "open", folder: Optional[str] = None,
          project: Optional[str] = None, tag: Optional[str] = None, before: Optional[str] = None,
          after: Optional[str] = None, who: Optional[str] = None, text: Optional[str] = None,
          dated: bool = False, limit: int = C.OPEN_ITEMS_QUERY_MAX) -> Dict[str, Any]:
    """Items matching every filter. ``before`` / ``after`` (YYYY-MM-DD, inclusive) match the due date, else
    the scheduled date; ``dated`` = only items with one. Rows newest-due first within no date last. ``open`` =
    {type: open items of that folder / project}, whatever the other filters; ``pages`` = the project's pages.
    A project's items = every item of its own pages + lines elsewhere that link to its page."""
    if type and type not in C.OPEN_ITEM_TYPES:
        raise oi.ItemError(f"type: one of {', '.join(C.OPEN_ITEM_TYPES)}.")
    if status and status not in C.OPEN_ITEM_STATUSES + ("all",):
        raise oi.ItemError(f"status: one of {', '.join(C.OPEN_ITEM_STATUSES)}, all.")
    paths, linking = None, {}
    if project:
        from src.vault import review
        own, linking = review.project_pages(owner, str(project), review._rows(owner))
        paths = set(own)
    tasks = linked_tasks(owner)
    want_text = " ".join(str(text or "").split()).casefold()
    rows: List[Dict[str, Any]] = []
    total = 0
    still_open = dict.fromkeys(C.OPEN_ITEM_TYPES, 0)
    parked = set() if project else _parked_projects(owner)
    for pid, path, title, fm, items in _page_rows(owner):
        if paths is not None and path not in paths and path not in linking:
            continue
        if parked and str((fm or {}).get("project") or "").strip() in parked:
            continue
        if folder and not _in_folder(path, folder):
            continue
        by_line = {it["line"]: it for it in items if it.get("form") != "fm"}
        for it in items:
            if path in linking and not _links_there(it, by_line, linking[path]):
                continue
            if it["status"] == "open":
                still_open[it["type"]] += 1
            if type and it["type"] != type:
                continue
            if status and status != "all" and it["status"] != status:
                continue
            if tag and tag.lstrip("#").casefold() not in [t.casefold() for t in it.get("tags") or []]:
                continue
            if who and not _who_matches(it, who):
                continue
            if want_text and want_text not in (it.get("text") or "").casefold():
                continue
            day = it.get("due") or it.get("scheduled")
            if (dated or before or after) and not day:
                continue
            if before and day > before:
                continue
            if after and day < after:
                continue
            total += 1
            parent = by_line.get(it.get("parent"))
            row = {"handle": oi.handle(path, it), "path": path, "page_id": pid, "title": title,
                   "line": it["line"], "type": it["type"], "status": it["status"], "form": it["form"],
                   "text": it.get("text") or "", "heading": it.get("heading") or "",
                   "parent": (parent or {}).get("text") or "", "children": it.get("children", 0),
                   "depth": it.get("depth", 0)}
            for key in ("due", "scheduled", "done_on", "owners", "tags", "block"):
                if it.get(key):
                    row[key] = it[key]
            if it.get("block") in tasks:
                row["task"] = tasks[it["block"]]
            rows.append(row)
    rows.sort(key=lambda r: (not (r.get("due") or r.get("scheduled")), r.get("due") or r.get("scheduled") or "",
                             r["path"].casefold(), r["line"]))
    return {"items": rows[:max(0, int(limit or 0)) or C.OPEN_ITEMS_QUERY_MAX], "total": total,
            "open": still_open, **({"pages": sorted(paths)} if paths is not None else {})}


def query_text(result: Dict[str, Any]) -> str:
    """Dense lines for the model: handle, kind, text, date, owners, context."""
    items = result.get("items") or []
    if not items:
        return "No open items match."
    head = f"{result.get('total', len(items))} item(s)" + \
        (f", showing {len(items)}" if len(items) < result.get("total", 0) else "") + ":"
    out = [head]
    for r in items:
        bits = [f"[{r['type']}{'' if r['status'] == 'open' else ' ' + r['status']}] {r['text']}"]
        if r.get("due"):
            bits.append(f"due {r['due']}")
        elif r.get("scheduled"):
            bits.append(f"scheduled {r['scheduled']}")
        if r.get("task"):
            bits.append(f"task {r['task']['id'][:8]} {r['task']['status']}")
        ctx = " > ".join(x for x in (r.get("heading"), r.get("parent")) if x)
        if ctx:
            bits.append(f"(in: {ctx[:120]})")
        if r.get("children"):
            bits.append(f"+{r['children']} sub-step(s)")
        out.append(f"- {r['handle']} " + " · ".join(bits))
    return "\n".join(out)


# ── page writes ───────────────────────────────────────────────────────────

def resolve(owner, ref: Any, plain: bool = False) -> Tuple[str, str, Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]]:
    """(path, anchor, page, items, item) of a handle; ``plain`` = also a line that is no item (an answered
    question, for ``move``). Raises ItemError / VaultError."""
    page_ref, anchor = oi.split_handle(ref)
    path = _locate(owner, page_ref)
    page = vs.read_page(owner or None, path)
    items = oi.parse(page["body"], page["frontmatter"])
    try:
        return path, anchor, page, items, oi.find(items, anchor)
    except oi.ItemError:
        line = oi.plain(page["body"], anchor) if plain else None
        if line is None:
            raise
        return path, anchor, page, items, line


def _locate(owner, ref: str) -> str:
    from src.vault import knowledge
    loc = None
    try:
        loc = knowledge.locate(owner, {"path": ref}, required=False)
    except vs.VaultError:
        loc = None
    return (loc or knowledge.locate(owner, {"target": ref}))[0]


def _save(owner, page: Dict[str, Any], body: str, **props) -> None:
    from src.vault import editor
    editor.save_page(owner or None, page["path"], body=body, base_hash=page["hash"], view=False, **props)


def tick(owner, ref: Any, done: bool = True) -> Dict[str, Any]:
    path, _anchor, page, _items, item = resolve(owner, ref)
    if item.get("form") == "fm":
        if not done:
            raise oi.ItemError("A removed page to-do can't be unticked; add it again.")
        todo = [t for t in (page["frontmatter"].get("todo") or []) if isinstance(t, str)] \
            if isinstance(page["frontmatter"].get("todo"), list) else []
        k = int(item.get("n", 1)) - 1
        rest = todo[:k] + todo[k + 1:]
        _save(owner, page, page["body"], **({"set_props": {"todo": rest}} if rest else {"remove_props": ["todo"]}))
        return {"path": path, "item": item, "text": f"Done (page to-do removed): {item['text']}"}
    want = "done" if done else "open"
    if item["status"] == want or (done and item["status"] == "cancelled"):
        return {"path": path, "item": item, "text": f"Already {item['status']}: {item['text']}", "unchanged": True}
    _save(owner, page, oi.set_done(page["body"], item, done, _today()))
    return {"path": path, "item": item, "text": f"{'Ticked' if done else 'Unticked'}: {item['text']}"}


def answer(owner, ref: Any, text: Any, statement: Any = "", to: Any = None,
           heading: Optional[str] = None) -> Dict[str, Any]:
    """Settle a question in place (``Q → answer`` or ``statement``); ``to`` = then move the line there."""
    path, _anchor, page, _items, item = resolve(owner, ref)
    if item["type"] != "question" or item["status"] != "open":
        raise oi.ItemError("That is not an open question.")
    body = oi.answer(page["body"], item, str(text or ""), _today(), str(statement or ""))
    line = body.split("\n")[item["line"] - 1].strip()
    if not str(to or "").strip():
        _save(owner, page, body)
        return {"path": path, "item": item, "line": line, "handle": oi.handle(path, {"line": item["line"], "block": item.get("block")}),
                "text": f"Answered: {line}"}
    out = _relocate(owner, page, path, body, {"line": item["line"], "form": item["form"]}, to, heading)
    return {**out, "item": item, "line": line, "text": f"Answered and moved to {out['where']}: {line}"}


def _dest(owner, to: Any, heading: Optional[str]) -> Tuple[str, Optional[str], bool]:
    """(path, heading, new) of ``Page`` / ``Page#Heading``; a page that does not exist is made (Inbox/ when
    no folder is given, as write_wiki write)."""
    from src.vault import editor, knowledge
    ref = str(to or "").strip()
    if not ref:
        raise oi.ItemError("Name the page to move it to (to).")
    if "#" in ref and not heading:
        ref, heading = ref.split("#", 1)
        ref, heading = ref.strip(), heading.strip() or None
    try:
        return _locate(owner, ref), heading, False
    except vs.VaultError:
        pass
    folder, _sep, title = ref[:-3].rpartition("/") if ref.lower().endswith(".md") else ref.rpartition("/")
    page = editor.create_page(owner or None, folder or knowledge.new_page_folder(), title.strip(), "")
    return page["path"], heading, True


def _relocate(owner, page: Dict[str, Any], path: str, body: str, item: Dict[str, Any], to: Any,
              heading: Optional[str]) -> Dict[str, Any]:
    """Cut ``item`` (+ sub-lines) out of ``body`` and paste it on ``to``; one or two page saves. No back-link:
    the line is settled knowledge that belongs where it goes; page history keeps where it came from."""
    dest_path, heading, made = _dest(owner, to, heading)
    rest, block = oi.cut(body, item)
    if dest_path == path:
        _save(owner, page, oi.paste(rest, block, heading))
    else:
        dest = vs.read_page(owner or None, dest_path)
        _save(owner, dest, oi.paste(dest["body"], block, heading))
        _save(owner, page, rest)
    where = f"[[{dest_path[:-3]}{'#' + heading if heading else ''}]]" + (" (new page)" if made else "")
    return {"path": path, "to": dest_path, "where": where}


def move(owner, ref: Any, to: Any, heading: Optional[str] = None) -> Dict[str, Any]:
    """Item (or a settled line) and its sub-lines to page ``to`` (``Page#Heading``; heading made when missing;
    a new page is made under the usual rules)."""
    path, _anchor, page, _items, item = resolve(owner, ref, plain=True)
    if item.get("form") == "fm":
        raise oi.ItemError("A page to-do (frontmatter todo) can't be moved; tick it and add it there.")
    out = _relocate(owner, page, path, page["body"], item, to, heading)
    return {**out, "item": item, "text": f"Moved to {out['where']}: {item['text']}"}


def mark_line(owner, ref: Any, fn: Callable[[str, Dict[str, Any]], str]) -> Dict[str, Any]:
    """One body rewrite of the item's line (scheduling): ``fn(body, item)`` -> new body."""
    path, _anchor, page, _items, item = resolve(owner, ref)
    _save(owner, page, fn(page["body"], item))
    return {"path": path, "item": item}
