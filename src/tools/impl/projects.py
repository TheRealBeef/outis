"""``manage_project`` tool; owner's projects only."""
from __future__ import annotations

from typing import Any, Dict, Optional

from src.constants import PROJECT_TOOL_READ_ACTIONS as READ_ACTIONS, PROJECT_TOOL_WRITE_ACTIONS as WRITE_ACTIONS
from src.tools.impl.wakeup import _truthy
from src.tools.utils import invalid_args, tool_args, tool_err

ACTIONS = READ_ACTIONS | WRITE_ACTIONS


def _err(message: str) -> Dict[str, Any]:
    return tool_err(message, trust="own")


def _status_text(p: Dict[str, Any]) -> str:
    lines = [f"Project {p['name']} (id {p['id']}, {p.get('board_status') or p['status']}); "
             f"{len(p.get('chats') or [])} chats; last activity {p['last_activity']}.", _card_line(p)]
    if p.get("delete_on"):
        lines.append(f"To the Trash on {p['delete_on'][:10]} unless restored.")
    st = p.get("state") or {}
    lines += ["", "One-off project: no wiki folder or page." if st.get("local") else
              f"Wiki folder {st.get('spot') or '(wiki off)'}/ (category {st.get('category') or '-'}); "
              f"project page {st.get('path') or '-'}:",
              "Goals:", (st.get("goals") or "").strip() or "(none)",
              "Rules:", (st.get("rules") or "").strip() or "(none)",
              "Related:", (st.get("related") or "").strip() or "(none)",
              f"Log ({st.get('log_path') or 'Log.md'}, newest):", (st.get("log") or "").strip() or "(none)",
              "", "Workspace notes (PROJECT.md):", "---", (p["main"]["content"] or "").strip() or "(empty)", "---",
              "", f"Files ({len(p['files'])}):"]
    lines += [f"- {f['path']} ({f['kind']}, {f['size']} bytes)" for f in p["files"]]
    lines += _nav_lines(p) + _task_lines(p)
    return "\n".join(lines)


def _card_line(p: Dict[str, Any]) -> str:
    from src.projects import marks
    s = (p.get("code_summary") or {}).get("summary") or {}
    size = f" Size {s['size']}" + (f" ({s['size_reason']})" if s.get("size_reason") else "") + "." if s.get("size") else ""
    return f"Card: {s.get('tldr') or '(no summary)'}{size} " + "; ".join(marks.lines(p))


def _task_lines(p: Dict[str, Any]) -> list:
    """Open tasks (soonest due first) + how many are done."""
    from src.projects import board, code as project_code
    owner = p.get("owner") or ""
    rows = board.tasks_of(owner, p["id"], project_code.get_code(owner, p["id"]))
    todo = sorted((r for r in rows if r["status"] == 0), key=lambda r: (r["due"] is None, r["due"] or r["created"]))
    done = sum(1 for r in rows if r["status"] == 2)
    out = ["", f"Tasks ({len(todo)} open, {done} done; subtasks and details: find_tasks project={p['id']}):"]
    return out + [f"- [{r['title']}](#todo-{r['id']})" + (f", due {r['due']:%Y-%m-%d}" if r["due"] else "") for r in todo]


def _list_line(p: Dict[str, Any]) -> str:
    """One project for ``list``: enough to match new information to it."""
    board = p.get("board") or {}
    s = (p.get("code_summary") or {}).get("summary") or {}
    tasks = board.get("tasks") or {}
    tags = (p.get("nav") or {}).get("tags") or []
    bits = [f"id {p['id']}", p.get("board_status") or p["status"], f"category {p.get('category') or '-'}"]
    bits += [f"size {s['size']}"] if s.get("size") else []
    bits += ["tags " + ", ".join(tags)] if tags else []
    bits += [f"last progress {p['progress']['at'][:10]}"] if p.get("progress") else []
    bits += [f"waiting on {p['waiting']['text']}"] if p.get("waiting") else []
    bits += [f"{p['priority']} priority"] if p.get("priority") not in (None, "none") else []
    bits += [f"target {p['target']}"] if p.get("target") else []
    bits += [f"tasks {tasks.get('open', 0)} open / {tasks.get('done', 0)} done", f"{len(p['chat_ids'])} chats",
             f"{p['file_count']} files"]
    bits += [f"{f['label'].lower()}: {f['text']}" for f in p.get("facts") or []]
    line = f"- {p['name']} ({'; '.join(bits)})" + (f": {' '.join(s['tldr'].split())}" if s.get("tldr") else "")
    return line + (f" Next: {board['next']['text']}" if board.get("next") else "")


def _nav_lines(p: Dict[str, Any]) -> list:
    """Tags and links (both directions) for status."""
    from src.projects import nav
    try:
        links = nav.links_of(p.get("owner") or "", p["id"])
    except Exception:
        links = []
    tags = (p.get("nav") or {}).get("tags") or []
    out = ["", "Tags: " + (", ".join(tags) if tags else "(none)")]
    if links:
        out.append("Linked:")
        arrow = {"out": "->", "in": "<-", "both": "<->"}
        out += [f"- {arrow[ln['dir']]} {ln['kind']} {ln['name']} (id {ln['id']})" + (f": {ln['note']}" if ln["note"] else "")
                for ln in links]
    return out


async def do_manage_project(content: str, owner: Optional[str] = None,
                            session_id: Optional[str] = None) -> Dict[str, Any]:
    from src.projects import spot, store as projects
    try:
        args = tool_args(content, fallback=lambda text: None if text.startswith("{")
                         else {"action": text.split()[0].lower()} if text else {})
    except ValueError as exc:
        return _err(f"manage_project: {exc}")
    action = str(args.get("action") or "").strip().lower()
    if action not in ACTIONS:
        return invalid_args(f"manage_project: action is one of {', '.join(sorted(ACTIONS))}.")
    owner = owner or ""
    from src.tools import list_forms
    if list_forms.undo_requested(args):
        import asyncio
        return await asyncio.to_thread(list_forms.undo, owner, list_forms.undo_requested(args))
    try:
        if action == "list":
            rows = projects.list_projects(owner, str(args.get("status") or "active"))
            from src.projects import board
            text = "\n".join(_list_line(p) for p in board.decorate(owner, rows)) or "No projects."
            folders = spot.folder_line(owner)
            text += f"\n\nWiki folders (a project sits in one of these, category, or takes one over, folder): {folders}" \
                if folders else ""
            return {"output": text, "exit_code": 0, "projects": [{"id": p["id"], "name": p["name"]} for p in rows]}
        info = projects.project_of_session(session_id, owner)
        if action in ("timeline", "ideas"):
            return await (_thread(_timeline, owner, args) if action == "timeline" else _thread(_ideas, owner))
        if action in ("create", "delete") or (action == "update_card" and args.get("projects")):
            return await _many(owner, action, args, session_id)
        pid = projects.resolve(owner, args["id"]) if str(args.get("id") or "").strip() else ""
        if info is not None:
            pid = pid or info["id"]
        elif not pid:
            return invalid_args("manage_project: this chat is in no project; pass id (see action=list).")
        if action == "delete_preview":
            return await _thread(_delete_preview, owner, pid)
        if action == "status":
            return {"output": _status_text(projects.get(owner, pid)), "exit_code": 0, "project_id": pid}
        if action == "update_main":
            goals = args.get("goals")
            if goals is None:
                return invalid_args("manage_project update_main needs goals (history: action log).")
            st = projects.write_state(owner, pid, goals=str(goals), source="agent", session_id=session_id)
            return {"output": f"Project page {st['path']} updated.\nGoals:\n{st['goals'] or '(none)'}",
                    "exit_code": 0, "project_id": pid}
        if action in ("change_log", "sort_idea", "keep"):
            return _with_undo(owner, action, _log_action(owner, pid, action, args, session_id))
        if action == "story":
            from src.projects import story
            return {"output": _story_text(await _thread(story.story, owner, pid)), "exit_code": 0, "project_id": pid}
        if action == "draft_story":
            from src.projects import story
            path = await story.draft(owner, pid, session_id=session_id)
            return {"output": f"Draft written to {path}. It stays in the project; the user publishes it by hand.\n\n"
                              + _story_text(await _thread(story.story, owner, pid)), "exit_code": 0, "project_id": pid}
        if action in ("log", "propose_pull"):
            return _spot_action(owner, pid, action, args, session_id)
        if action == "recap":
            if not session_id:
                return _err("manage_project recap runs in a chat of the project.")
            from core.models import get_session_manager_instance
            sm = get_session_manager_instance()
            if sm is None:
                return _err("manage_project recap: chats are not available.")
            out = await projects.recap(owner, pid, sm.get_session(session_id))
            if out.get("reason") == "running":
                msg = "A recap of this chat is already running; check the project page in a moment."
            else:
                msg = (f"Added {out['added']} entr{'ies' if out['added'] != 1 else 'y'} to the project's Log."
                       if out["updated"] else "Nothing new for the project's Log.")
            return {"output": msg, "exit_code": 0, "project_id": pid}
        if action == "file_to_wiki":
            if list_forms.form_for("manage_project", action, args):
                def one(single):
                    try:
                        page = projects.file_to_wiki(owner, pid, str(single.get("path") or "").strip(),
                                                     session_id=session_id)["page"]
                    except projects.ProjectError as exc:
                        return _err(str(exc))
                    return {"output": f"Filed into the wiki at {page['path']}.", "exit_code": 0, "page": page}
                out = await list_forms.run("manage_project", action, {**args, "id": pid}, one, owner=owner)
                return {**out, "project_id": pid}
            path = str(args.get("path") or "").strip()
            if not path:
                return invalid_args("manage_project file_to_wiki needs path.")
            page = projects.file_to_wiki(owner, pid, path, session_id=session_id)["page"]
            return {"output": f"Filed into the wiki at {page['path']}.", "exit_code": 0, "page": page}
        if action in ("sections", "update_section"):
            return _with_undo(owner, action, _sections_action(owner, pid, action, args))
        if action == "update_card":
            return _with_undo(owner, action, _card_action(owner, pid, args, session_id))
        if action == "move_chats":
            return _with_undo(owner, action, _chats_action(owner, pid, args, session_id))
        if action == "start_lead":
            return _err(_NO_LEAD)
        if action in ("link", "tags"):
            return _nav_action(owner, pid, action, args)
    except (projects.ProjectError, spot.SpotError) as exc:
        return _err(f"manage_project {action}: {exc}")
    return invalid_args("manage_project: unknown action.")


async def _thread(fn, *args, **kw):
    import asyncio
    return await asyncio.to_thread(fn, *args, **kw)


def _timeline(owner: str, args: Dict[str, Any]) -> Dict[str, Any]:
    from src.projects import log_book
    try:
        weeks = int(args.get("weeks") or 4)
    except (TypeError, ValueError):
        return invalid_args("manage_project timeline: weeks is a number.")
    got = log_book.timeline(owner, weeks, 0)
    out = [f"Logged {got['start']} to {got['end']}, by project (each line exactly as in its Log):"]
    for p in got["projects"]:
        if p["entries"]:
            out += ["", f"{p['name']} (id {p['id']}):"] + [e["line"] or f"- {e['day']}: {e['text']} added to its album" for e in p["entries"]]
    quiet = log_book.weekly(owner)
    if quiet["quiet"]:
        out += ["", f"Active without progress for {quiet['stale_days']}+ days ({quiet['quiet_total']}), longest first:"]
        out += [f"- {q['name']} (id {q['id']}), since {q['since'][:10]}" for q in quiet["quiet"]]
    return {"output": "\n".join(out if len(out) > 1 else [*out, "(nothing)"]), "exit_code": 0}


def _ideas(owner: str) -> Dict[str, Any]:
    from src.projects import ideas
    got = ideas.view(owner)

    def line(i: Dict[str, Any]) -> str:
        where = f"from {i['from_name']} (id {i['from']})" if i.get("from_name") else f"no project (id {i['from']})"
        hint = f"; suggested topic: {i['suggested']['name']}" if i.get("suggested") else ""
        return f"- [{i['key']}] {i.get('day')}: {i['text']} ({where}{hint})"
    out = []
    for t in got["topics"]:
        out += [f"Topic {t['name']} (id {t['id']}), {len(t['ideas'])} ideas, projects: {', '.join(p['name'] for p in t['projects']) or '-'}",
                *map(line, t["ideas"]), ""]
    out += [f"Not sorted yet ({len(got['unsorted'])}):", *map(line, got["unsorted"])]
    return {"output": "\n".join(out), "exit_code": 0}


def _story_text(s: Dict[str, Any]) -> str:
    parts = (("What was tried", "tried"), ("What didn't work", "failed"), ("Decisions", "decisions"), ("Result" if s["finished"] else "Result so far", "result"),
             ("Ideas", "ideas"), ("Also logged", "notes"))
    out = [f"Story of {s['project']['name']} (id {s['project']['id']})", f"Why: {s['why'] or '(not written)'}"]
    for title, key in parts:
        out += ["", f"{title}:"] + ([e.get("line") or f"- {e['day']}: {e['text']}" for e in s[key]] or ["(nothing logged)"])
    out += ["", "Missing for a write-up:"] + ([f"- {g['text']}" for g in s["gaps"]] or ["(nothing)"])
    out += ["", f"Photos ({s['photo_total']}): " + (", ".join(f"gallery:{p['id']} ({p['title']})" for p in s["photos"]) or "none"),
            "Drafts: " + (", ".join(d["path"] for d in s["drafts"]) or "none")]
    return "\n".join(out)


def _log_action(owner: str, pid: str, action: str, args: Dict[str, Any], session_id: Optional[str]) -> Dict[str, Any]:
    from src.projects import ideas, log_book, spot
    name = projects_name(owner, pid)

    def done(text: str, step: str, undo: Dict[str, Any], label: str) -> Dict[str, Any]:
        return {"output": text, "exit_code": 0, "project_id": pid, "undo_label": name,
                "undo_steps": [{"op": "internal", "name": step, "label": label, "args": undo}]}
    try:
        if action == "keep":
            log_book.keep(owner, pid)
            return done(f"{name} stays active; Weekly review won't ask about it for a while.", "project_keep", {"project_id": pid}, "kept")
        if action == "sort_idea":
            if args.get("topic") is None or not str(args.get("line") or "").strip():
                return invalid_args('manage_project sort_idea needs line (the idea\'s key from action=ideas, or its Log line) and topic (name or id; "" = out of its topic).')
            got = ideas.place(owner, pid, args["line"], args["topic"])
            where = f"in topic {got['topic']['name']} (id {got['topic']['id']})" if got["topic"] else "in no topic"
            return done(f"The idea is {where}.", "project_idea", got["undo"], "idea topic")
        if not str(args.get("line") or "").strip():
            return invalid_args("manage_project change_log needs line: the Log line exactly as it is (action=timeline or status).")
        remove = _truthy(args.get("remove"))
        if remove and any(args.get(k) is not None for k in ("text", "kind", "progress_on", "target")):
            return invalid_args("manage_project change_log: remove=true, or what to change; not both.")
        got = log_book.change(owner, pid, args["line"], text=args.get("text"), kind=args.get("kind"), day=args.get("progress_on"),
                              to=args.get("target"), remove=remove, by="agent", session_id=session_id)
        said = "Removed from the Log." if not got["line"] else \
            (f"Moved to {projects_name(owner, got['project_id'])}: " if got["project_id"] != pid else "Log line now: ") + got["line"]
        return done(said, "project_log_change", got["undo"], "Log entry")
    except spot.SpotError as exc:
        return _err(f"manage_project {action}: {exc}")


def _spot_action(owner: str, pid: str, action: str, args: Dict[str, Any],
                 session_id: Optional[str]) -> Dict[str, Any]:
    from src.projects import spot, store as projects
    try:
        projects.active_row_for_write(owner, pid)
        if action == "log":
            text = str(args.get("text") or "").strip()
            if not text:
                return invalid_args("manage_project log needs text (one entry).")
            from src.projects import record
            out = record.note(owner, pid, text, kind=args.get("kind"), on=args.get("progress_on"), session_id=session_id)
            if out.get("known"):
                return {"output": f"In the Log already: {out['line']}", "exit_code": 0, "project_id": pid}
            said = f"Logged in {out['path']}: {out['line']}" if out["line"] else "The wiki is off: no Log line."
            return _with_undo(owner, action, {
                "output": said + (" Marked as the card's last progress." if out["mark"] else ""),
                "exit_code": 0, "project_id": pid, "undo_label": projects_name(owner, pid),
                "undo_steps": [{"op": "internal", "name": "project_note", "label": "Log entry", "args": out["undo"]}]})
        paths = args.get("paths") if isinstance(args.get("paths"), list) else [args.get("path")] if args.get("path") else []
        item = spot.propose(owner, pid, paths, why=str(args.get("note") or args.get("why") or ""),
                            how=str(args.get("how") or "move"), session_id=session_id)
        return {"output": f"Proposed {len(item['paths'])} page(s) for the project ({item['how']}); the user decides "
                          "in Needs you / the project's Overview. Nothing moved yet.", "exit_code": 0,
                "project_id": pid, "proposal": item["id"]}
    except spot.SpotError as exc:
        return _err(f"manage_project {action}: {exc}")


_NO_LEAD = ("manage_project start_lead was removed with the project lead; nothing started. A larger goal is worked on in a "
            "normal chat: propose_plan here (wait_for_start for work the user must release), hand parts to helpers "
            "with delegate_task, or tell the user to press \"Start a chat with this goal\" on the project page.")


def _with_undo(owner: str, action: str, result: Dict[str, Any]) -> Dict[str, Any]:
    """One call's ``undo_steps`` -> its Undo run."""
    from src.tools import list_forms
    steps = result.pop("undo_steps", None)
    if not steps:
        return result
    undo = list_forms.single_undo("manage_project", action, result.pop("undo_label", "project"), steps, owner=owner)
    if undo:
        result["output"] += "\n" + undo.pop("undo_hint")
        result.update(undo)
    return result


async def _many(owner: str, action: str, args: Dict[str, Any], session_id: Optional[str]) -> Dict[str, Any]:
    """``create`` (one, or each of ``projects``) and ``update_card`` over ``projects``: one Undo run. Links are
    made last, so projects of one call can name each other."""
    from src.projects import store as projects
    from src.tools import list_forms
    links: list = []

    async def one(single: Dict[str, Any]) -> Dict[str, Any]:
        bad = _unknown(single)
        if bad:
            return invalid_args(bad)
        try:
            if action == "create":
                return await _create(owner, single, session_id, links)
            if action == "delete":
                return await _thread(_delete, owner, single, session_id)
            return _card_action(owner, projects.resolve(owner, single.get("id")), single, session_id)
        except projects.ProjectError as exc:
            return _err(str(exc))
    if list_forms.form_for("manage_project", action, args):
        out = await list_forms.run("manage_project", action, {k: v for k, v in args.items() if k != "action"}, one,
                                   owner=owner)
        out["output"] = out.pop("response")
    else:
        out = _with_undo(owner, action, await one({k: v for k, v in args.items() if k != "action"}))
    notes = _add_links(owner, links)
    if notes:
        out["output"] += "\n" + "\n".join(notes)
    return out


def _delete_preview(owner: str, pid: str) -> Dict[str, Any]:
    """What a delete would do: its chats, wiki folder and files with where each goes."""
    from src.constants import PROJECT_DELETE_PREVIEW_ITEMS as CAP, PROJECT_PURGE_GROUP_LABELS as LABELS
    from src.projects import spot, store as projects
    p, view = projects.get(owner, pid), projects.purge_sort_view(owner, pid)
    folder = spot.spot_path(owner, pid, create=False)
    out = [f"Delete of {p['name']} (id {pid}); nothing is deleted yet.",
           f"To the Trash with it: {len(p.get('chats') or [])} chats, {p['file_count']} files.",
           f"Wiki folder: {folder}/ (wiki = keep | archive | delete)" if folder else "Wiki folder: none (wiki = keep)."]
    if view["items"]:
        out.append("Files, and where each goes when it is deleted for good (change with files = {path: group}):")
        out += [f"- {i['path']}{'/' if i['dir'] else ''} ({i['files']} files, {i['size']} bytes): {i['group']} = "
                f"{LABELS[i['group']]}" + (" (unclear, a guess)" if i.get("unclear") and not i["chosen"] else "")
                for i in view["items"][:CAP]]
        if len(view["items"]) > CAP:
            out.append(f"- ... {len(view['items']) - CAP} more")
        out.append(f"Zips go to {view['archive']}/" + (f", kept documents to {view['wiki']}/." if view["wiki"] else "."))
    return {"output": "\n".join(out), "exit_code": 0, "project_id": pid}


def _delete(owner: str, single: Dict[str, Any], session_id: Optional[str]) -> Dict[str, Any]:
    from src.constants import PROJECT_WIKI_ON_DELETE as WIKI
    from src.projects import store as projects
    if not str(single.get("id") or "").strip():
        return invalid_args("manage_project delete needs id (see action=list).")
    pid = projects.resolve(owner, single["id"])
    here = projects.project_of_session(session_id, owner)
    if here is not None and here["id"] == pid:
        return _err("manage_project delete: this chat is in that project and would go to the Trash with it. Take the "
                    'chat out first (move_chats chats ["current"] remove=true) or do it from another chat.')
    wiki = str(single.get("wiki") or "").strip().lower()
    if wiki not in WIKI:
        return invalid_args(f"manage_project delete needs wiki: {', '.join(WIKI)} (what happens to the project's wiki "
                            "folder). Ask the user when they did not say.")
    name, plan = projects_name(owner, pid), single.get("files")
    if plan:
        if not isinstance(plan, dict):
            return invalid_args("manage_project delete: files = {path: group}.")
        items = {i["path"]: i for i in projects.purge_sort_view(owner, pid)["items"]}
        plan = {str(k).strip("/"): v for k, v in plan.items()}
        lost = [k for k in plan if k not in items and not any(i.startswith(k + "/") for i in items)]
        if lost:
            return invalid_args(f"manage_project delete: not in delete_preview: {', '.join(lost[:5])}.")
        repo = [k for k, v in plan.items() if v == "code" and k in items and not items[k]["repo"]]
        if repo:
            return invalid_args(f"manage_project delete: code is for repositories only: {', '.join(repo[:5])}.")
        projects.set_purge_plan(owner, pid, plan)
    done = projects.delete_project(owner, pid, wiki=wiki)["wiki"]
    spot = done.get("spot") or ""
    said = {"keep": f"its wiki folder {spot}/ stays" if spot else "it had no wiki folder",
            "archive": "its wiki folder is in the wiki's archive now", "delete": f"its wiki folder {spot}/ is in the wiki Trash"}
    return {"output": f"{name} is in the Trash with its chats and files; {said[done['wiki']]}.", "exit_code": 0,
            "project_id": pid, "undo_label": name, "undo_steps": [{"op": "trash", "source": "projects", "id": pid}]}


def _unknown(single: Dict[str, Any]) -> str:
    from src.tools.schemas import unknown_params_error
    return unknown_params_error("manage_project", single)


def _add_links(owner: str, links: list) -> list:
    from src.projects import nav, store as projects
    notes = []
    for pid, name, raw in links:
        ln = raw if isinstance(raw, dict) else {"target": raw}
        try:
            kind, target = nav.resolve_target(owner, ln.get("target"))
            nav.link(owner, pid, kind, target, ln.get("note") or "", by="agent")
        except (nav.NavError, projects.ProjectError) as exc:
            notes.append(f"Note: {name}: link {ln.get('target')!r} not made: {exc}")
    return notes


def _tasks_allowed() -> bool:
    """change_task switched off for this turn = no tasks through this tool either."""
    from src.tools.turn_contract import active_turn_contract
    contract = active_turn_contract()
    return contract is None or "change_task" in contract.executable


async def _create(owner: str, args: Dict[str, Any], session_id: Optional[str], links: list) -> Dict[str, Any]:
    import asyncio
    from src.projects import compose
    from src.tools.impl import task_batch
    tasks = args.get("tasks") or []
    batch = {"items": tasks if isinstance(tasks, list) else [tasks], "list": args.get("task_list")}
    args = await asyncio.to_thread(_with_picture, owner, args, session_id)
    spec = await asyncio.to_thread(compose.check, owner, args)
    if tasks:
        if not _tasks_allowed():
            return _err("tasks: change_task is switched off here; nothing was made. Leave tasks out.")
        why = await asyncio.to_thread(task_batch.missing_lists, owner, batch)
        if why:
            return invalid_args(f"nothing was made: {why}")
    p = await asyncio.to_thread(compose.make, owner, spec, session_id=session_id)
    pid = p["id"]
    links += [(pid, p["name"], ln) for ln in (args.get("links") or [])]
    steps = [{"op": "internal", "name": "project_create", "label": p["name"],
              "args": {"project_id": pid, "keep_folder": bool(spec["folder"])}}]
    line = f"Created project {p['name']} (id {pid}, wiki folder {p.get('spot') or '(wiki off)'}/"
    if tasks:
        made = await task_batch.add_tasks(owner, {**batch, "project": pid})
        steps += [{"op": "call", "tool": "change_task", "args": {"action": "delete", "id": i}} for i in made["ids"]]
        line += f", {len(made['ids'])} tasks"
        problems = [*(f"task not added: {f}" for f in made["failed"]), *made["notes"]]
        line += ")." + (f" {'; '.join(problems)}. Fix with change_task (project {pid})." if problems else "")
    else:
        line += ")."
    if spec["place_note"]:
        line += f" Note: {spec['place_note']}."
    return {"output": line, "exit_code": 0, "project_id": pid, "undo_steps": steps, "undo_label": p["name"]}


def _with_picture(owner: str, args: Dict[str, Any], session_id: Optional[str]) -> Dict[str, Any]:
    """``picture`` as a Gallery image: a workspace image file is stored there first (the same bytes once)."""
    from src.projects import marks, store as projects
    ref = str(args.get("picture") or "").strip()
    if not ref:
        return args
    try:
        return {**args, "picture": marks.picture(owner, ref)["id"]}
    except projects.ProjectError as exc:
        if exc.status != 404 or ref.startswith(("gallery:", "wiki:")):
            raise
    if "://" in ref:
        raise projects.ProjectError("picture: a web address is not saved from here; web_fetch mode=images with "
                                    "save puts it in the Gallery, then picture = that gallery:<id>.")
    from pathlib import Path
    from src.gallery import image_worker
    from src.gallery.visual_sources import _workspace_path
    from src.gallery.visuals.schema import VisualError
    from src.vault import gallery
    from src.vault.store import VaultError
    try:
        path = Path(_workspace_path({"source": ref}, owner, session_id, label="picture"))
        if not gallery.is_media_name(path.name) or gallery.is_video_name(path.name):
            raise projects.ProjectError("picture: an image file (png, jpg, webp, gif).")
        if path.stat().st_size > gallery._max_bytes(path.name):
            raise projects.ProjectError("picture: the file is too large for the Gallery.")
        image_worker.info(path)
        row = gallery.store_outside(owner, path.read_bytes(), path.suffix, name=path.stem, session_id=session_id)
    except (VisualError, VaultError, OSError, image_worker.ImageFailed) as exc:
        raise projects.ProjectError(f"picture: {ref} is no Gallery image and no readable workspace image ({exc})")
    return {**args, "picture": row.id}


def _card_action(owner: str, pid: str, args: Dict[str, Any], session_id: Optional[str] = None) -> Dict[str, Any]:
    """The project's card and name (src/projects/compose.py ``card``)."""
    from src import constants as C
    from src.projects import compose, marks
    given = {k: args[k] for k in C.PROJECT_CARD_FIELDS if args.get(k) is not None}
    if not given:
        return invalid_args(f"manage_project update_card needs one of {', '.join(C.PROJECT_CARD_FIELDS)}.")
    now, steps = compose.card(owner, pid, _with_picture(owner, given, session_id), session_id=session_id)
    s = now["summary"]
    lines = [f"Card of {now['name']} (id {pid}):", f"Summary: {s['tldr'] or '(none)'}",
             f"Size: {s['size'] or '(none)'}" + (f" ({s['size_reason']})" if s["size_reason"] else ""),
             f"Status: {now['stage']}", f"Wiki folder: {now['spot'] or '(none)'}/" + (f" ({now['place_note']})" if now["place_note"] else ""),
             f"Tags: {', '.join(now['tags']) or '(none)'}", *marks.lines(now)]
    return {"output": "\n".join(lines), "exit_code": 0, "project_id": pid, "undo_steps": steps,
            "undo_label": now["name"]}


def _chats_action(owner: str, pid: str, args: Dict[str, Any], session_id: Optional[str]) -> Dict[str, Any]:
    from src.projects import compose
    raw = args.get("chats")
    ids = [str(c or "").strip().removeprefix("#session-") for c in (raw if isinstance(raw, list) else [raw])]
    ids = [session_id if c.lower() == "current" else c for c in ids if c]
    if not ids or None in ids:
        return invalid_args('manage_project move_chats needs chats: chat ids (list_sessions), or "current" for this chat.')
    out = _truthy(args.get("remove"))
    got = compose.move_chats(owner, pid, ids, out=out)
    name = projects_name(owner, pid)
    failed = "".join(f"\nNot moved: {line}" for line in got["failed"])
    if not got["moved"]:
        return _err(f"manage_project move_chats: no chat moved.{failed}")
    text = f"Moved {len(got['moved'])} chat(s) {'out of' if out else 'into'} {name}: {', '.join(got['moved'])}.{failed}"
    if any(s["args"]["session_id"] == session_id for s in got["steps"]):
        text += ("\nThis chat " + ("left the project" if out else "works in the project's folder, with its rules,")
                 + " from the next message on.")
    return {"output": text, "exit_code": 0, "project_id": pid, "undo_steps": got["steps"], "undo_label": name}


def _nav_action(owner: str, pid: str, action: str, args: Dict[str, Any]) -> Dict[str, Any]:
    from src.projects import nav
    try:
        if action == "tags":
            if not isinstance(args.get("tags"), list):
                return invalid_args("manage_project tags needs tags (a list; [] clears).")
            out = nav.set_tags(owner, pid, args["tags"])
            return {"output": "Tags: " + (", ".join(out["tags"]) or "(none)"), "exit_code": 0, "project_id": pid}
        kind, target = nav.resolve_target(owner, args.get("target"))
        if args.get("remove"):
            nav.unlink(owner, pid, kind, target)
            return {"output": f"Unlinked {kind} {target}.", "exit_code": 0, "project_id": pid}
        nav.link(owner, pid, kind, target, args.get("note") or "", by="agent")
        return {"output": f"Linked {kind} {target}; both sides show it.", "exit_code": 0, "project_id": pid}
    except nav.NavError as exc:
        return _err(f"manage_project {action}: {exc}")


def _sections_text(owner: str, pid: str, view: Dict[str, Any]) -> str:
    from src import constants as C
    from src.projects import sections as S
    name = projects_name(owner, pid)
    lines = ["Sections on: " + (", ".join(f"{C.PROJECT_SECTION_WORDS[k]} ({k})" for k in view["on"]) or "none")
             + " + Log. Code data: the Code section in the app."]
    data = {"build": view["build"], "place": view["place"], "media": view["media"]}
    for sec in S.DATA_SECTIONS:
        if sec in view["on"]:
            body = S.render_page(sec, data, name).split("\n", 2)[-1].strip()
            rows = [f"{t}: " + ", ".join(f"{r['id']}={r.get('part') or r.get('order') or r.get('name') or r.get('path') or (r.get('entity') or {}).get('name')}"
                                         for r in data[sec][t]) for t in S.TABLES[sec] if data[sec][t]]
            lines += ["", f"# {C.PROJECT_SECTION_WORDS[sec]} ({sec})", body] + (["Row ids: " + "; ".join(rows)] if rows else [])
    return "\n".join(lines)


def projects_name(owner: str, pid: str) -> str:
    from src.projects import store as projects
    return projects.get(owner, pid, detail=False)["name"]


def _sections_action(owner: str, pid: str, action: str, args: Dict[str, Any]) -> Dict[str, Any]:
    from src.projects import sections as S
    try:
        before = S.raw(owner, pid)
        if action == "sections":
            view = S.get_data(owner, pid)
        elif args.get("on") is not None:
            view = S.set_sections(owner, pid, args["on"])
        else:
            if not args.get("section"):
                return invalid_args("manage_project update_section needs section (build / place / media) or on.")
            view = S.update_section(owner, pid, args["section"], fields=args.get("fields"), table=args.get("table"),
                                    rows=args.get("rows"), remove=args.get("drop"), by="agent")
        out = {"output": _sections_text(owner, pid, view), "exit_code": 0, "project_id": pid}
        after = S.raw(owner, pid)
        if after != before:
            out["undo_steps"] = [{"op": "internal", "name": "project_section", "label": "sections",
                                  "args": {"project_id": pid, "before": before, "after": after}}]
            out["undo_label"] = projects_name(owner, pid)
        return out
    except S.SectionError as exc:
        return _err(f"manage_project {action}: {exc}")
