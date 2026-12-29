"""plain-words tool call card (what was asked, what came back).

Redacted, bounded (TOOL_DESCRIBE_*). Never raises: failure -> ``{}``.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote, urlsplit

from core.log_safety import redact_text
from src.constants import (
    TOOL_DESCRIBE_ARG_CHARS,
    TOOL_DESCRIBE_ARG_KEYS,
    TOOL_DESCRIBE_ARGS_TOTAL_CHARS,
    TOOL_DESCRIBE_ASKED_CHARS,
    TOOL_DESCRIBE_LINE_CHARS,
    TOOL_DESCRIBE_LINK_LABEL_CHARS,
    TOOL_DESCRIBE_MAX_LINES,
    TOOL_DESCRIBE_MAX_LINKS,
    TOOL_DESCRIBE_SCAN_CHARS,
)
from src.constants import TASK_TOOLS
from src.constants import WIKI_TOOLS
from src.constants import VIDEO_TOOLS
from src.tools import wiki_actions

logger = logging.getLogger(__name__)

TARGET_KEYS = ("to", "recipient", "recipients", "title", "name", "summary", "subject", "path",
               "file", "url", "query", "command", "id", "input")

_IN_APP_LINK = re.compile(
    r"\[([^\]\n]{1,200})\]\(\s*/?(#(?:session|note|email|event|document|automation|memory|skill|research|entity)"
    r"-[A-Za-z0-9_.:@%-]{1,200}|#open=(?:library|notes)&[^)\s]{1,400})\s*\)")
_BOLD = re.compile(r"\*\*|(?<!\w)__|__(?!\w)")


# ── helpers ───────────────────────────────────────────────────────────────

def _redact_text(text: Any) -> str:
    try:
        return redact_text(text)
    except Exception:
        return str(text or "")


def _redact(value: Any) -> Any:
    try:
        from src.trust.approvals.decision_log import redact
        return redact(value)
    except Exception:
        return value


def clip(text: Any, limit: int) -> str:
    from core.text_clip import clip as _clip
    return _clip(text, limit)


def _one_line(text: Any, limit: int) -> str:
    return clip(" ".join(str(text if text is not None else "").split()), limit)


def _q(text: Any, limit: int = 120) -> str:
    return f"“{_one_line(text, limit)}”"


def base_tool(tool_name: Any) -> str:
    """"mcp__email__send_email" -> "send_email"; others unchanged."""
    tool = str(tool_name or "")
    parts = tool.split("__", 2)
    if len(parts) == 3 and parts[0] == "mcp" and parts[2]:
        return parts[2]
    return tool


def tool_title(tool_name) -> str:
    """"send_email" -> "Send email"; "mcp__tt__create_task" -> "<server> › create task"."""
    tool = str(tool_name or "tool")
    parts = tool.split("__", 2)
    if len(parts) == 3 and parts[0] == "mcp" and parts[1] and parts[2]:
        try:
            from src.tools.runtime.server_check import server_name
            server = server_name(parts[1])
        except Exception:
            server = parts[1]
        return f"{server} › {parts[2].replace('_', ' ')}"
    words = tool.replace("_", " ").strip()
    return words[:1].upper() + words[1:] if words else "Tool"


def parse_args(tool_name: Any, content: Any) -> Dict[str, Any]:
    """Call args as dict: JSON as is, known text forms mapped, else ``{"input": text}``."""
    text = str(content if content is not None else "").strip()
    if not text:
        return {}
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            return data
    tool = base_tool(tool_name)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if tool == "search_chats":
        out: Dict[str, Any] = {"query": lines[0] if lines else ""}
        for line in lines[1:]:
            if line.lower().startswith("scope:"):
                out["scope"] = line.split(":", 1)[1].strip()
        return out
    if tool == "read_chat":
        out = {}
        for i, line in enumerate(lines):
            key = line.split(":", 1)[0].strip() if ":" in line else ""
            if key in ("session_id", "around", "start", "end", "last"):
                out[key] = line.split(":", 1)[1].strip()
            elif i == 0:
                out["session_id"] = line
        return out
    if tool == "web_search":
        return {"query": lines[0] if lines else text}
    if tool in ("bash", "shell", "host_shell", "python", "run_python"):
        return {"command": text}
    return {"input": text}


def call_args(data: Dict[str, Any]) -> List[List[str]]:
    """Display [key, value] pairs: redacted, empties dropped, bounded."""
    args: List[List[str]] = []
    used = 0
    for key, value in (_redact(data) or {}).items():
        if value in (None, "", [], {}) or len(args) >= TOOL_DESCRIBE_ARG_KEYS or used >= TOOL_DESCRIBE_ARGS_TOTAL_CHARS:
            continue
        shown = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        shown = clip(shown, min(TOOL_DESCRIBE_ARG_CHARS, TOOL_DESCRIBE_ARGS_TOTAL_CHARS - used))
        used += len(shown)
        args.append([str(key), shown])
    return args


def _safe_hash(href: str) -> str:
    href = str(href or "").strip()
    if href.startswith("/#"):
        href = href[1:]
    if re.fullmatch(r"#(?:session|note|email|event|document|automation|memory|skill|research|entity)"
                    r"-[A-Za-z0-9_.:@%-]{1,200}", href):
        return href
    if re.fullmatch(r"#open=(?:library|notes)&[A-Za-z0-9_.:@%=&+~-]{1,400}", href):
        return href
    return ""


def _safe_url(url: str) -> str:
    url = str(url or "").strip()
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return ""
    return clip(_redact_text(url), 600)


def _link(label: Any, href: str) -> Optional[Dict[str, str]]:
    safe = _safe_hash(href) or _safe_url(href)
    if not safe:
        return None
    return {"label": _one_line(_BOLD.sub("", _redact_text(label)), TOOL_DESCRIBE_LINK_LABEL_CHARS) or safe,
            "href": safe}


def _session_link(session_id: Any, label: Any = "") -> Optional[Dict[str, str]]:
    sid = str(session_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{2,120}", sid):
        return None
    return _link(label or f"chat {sid[:8]}", f"#session-{sid}")


def _wiki_link(path: Any) -> Optional[Dict[str, str]]:
    path = str(path or "").strip()
    if not path:
        return None
    return _link(path, "#open=library&tab=wiki&page=" + quote(path, safe=""))


def _in_app_links(text: str) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen = set()
    for match in _IN_APP_LINK.finditer(text or ""):
        link = _link(match.group(1), match.group(2))
        if link and link["href"] not in seen and not link["label"].lower().startswith("open "):
            seen.add(link["href"])
            out.append(link)
        if len(out) >= TOOL_DESCRIBE_MAX_LINKS:
            break
    return out


def _clean_lines(text: str, skip: int = 0) -> List[str]:
    lines = []
    for raw in (text or "").splitlines()[skip:]:
        line = raw.strip()
        if not line or set(line) <= set("=-*_#|`"):
            continue
        lines.append(_one_line(_BOLD.sub("", line), TOOL_DESCRIBE_LINE_CHARS))
        if len(lines) >= TOOL_DESCRIBE_MAX_LINES:
            break
    return lines


def _first(data: Dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = data.get(key)
        if value not in (None, "", [], {}):
            if isinstance(value, (list, tuple)):
                return ", ".join(str(v) for v in value if v not in (None, ""))
            return str(value)
    return ""


# ── per-tool call lines ───────────────────────────────────────────────────

def _ask_search_chats(a):
    scope = str(a.get("scope") or "").strip()
    where = " in this chat" if scope == "this_chat" else ("" if scope in ("", "all") else f" in chat {scope[:8]}")
    links = [l for l in [_session_link(scope)] if l] if scope not in ("", "all", "this_chat") else []
    return f"Search chats{where} for {_q(a.get('query'))}", links


def _ask_read_chat(a):
    sid = str(a.get("session_id") or "").strip()
    which = "this chat" if sid in ("", "current", "this_chat") else f"chat {sid[:8]}"
    if a.get("around"):
        turns = f"messages around {str(a['around'])[:12]}"
    elif a.get("start") not in (None, "") or a.get("end") not in (None, ""):
        turns = f"messages {a.get('start') or 0} to {a.get('end') if a.get('end') not in (None, '') else 'end'}"
    else:
        turns = f"the last {a.get('last') or 20} messages"
    links = [l for l in [_session_link(sid)] if l] if which != "this chat" else []
    return f"Read {which}: {turns}", links


def _ask_web_search(a):
    query = a.get("query") or a.get("command") or (a.get("queries") or [""])[0]
    when = f" (past {a['time_filter']})" if a.get("time_filter") else ""
    return f"Search the web for {_q(query)}{when}", []


_WATCH_VERBS = {"feed": "Read the feed", "changes": "Check for changes on", "price": "Check the price on",
                "release": "Check releases of"}


def _ask_web_fetch(a):
    if a.get("digest") is True:
        return _ask_web_digest(a)
    url = _first(a, "url", "input")
    link = _link(url, url)
    verb = _WATCH_VERBS.get(str(a.get("mode") or "").strip().lower(), "Open")
    return f"{verb} {clip(_redact_text(url), 160)}", [link] if link else []


def _ask_web_digest(a):
    urls = [str(u.get("url") if isinstance(u, dict) else u or "") for u in (a.get("urls") or [])
            if isinstance(a.get("urls"), list)][:TOOL_DESCRIBE_MAX_LINKS]
    links = [link for link in (_link(u, u) for u in urls if u) if link]
    question = str(a.get("question") or a.get("query") or "").strip()
    n = len(a.get("urls") or []) if isinstance(a.get("urls"), list) else 0
    head = f"Digest {n} page{'s' if n != 1 else ''}"
    return (f"{head} for {_q(_redact_text(question))}" if question else head), links


_NOTE_VERBS = {"search": "Search notes for", "read": "Read page", "write": "Write page", "append": "Add to page",
               "add": "Add note", "update": "Update note", "delete": "Delete note", "view": "Open note",
               "list": "List notes", "set_props": "Set properties of", "link": "Link page", "move": "Move page",
               "daily": "Open today's note", "graph": "Show links of", "history": "Show versions of",
               "restore": "Restore a version of", "map": "Outline the wiki", "overview": "Show the wiki's structure", "lint": "Check pages in",
               "manual": "Look up the app manual",
               "format": "Read the writing guide",
               "merge": "Merge page", "consolidate": "Consolidate pages into", "compact": "Compact page", "rewrite": "Rewrite page",
               "file_chat": "File this chat into the wiki",
               "file_email": "File an email into the wiki", "tidy": "Tidy up",
               "file_research": "File a research into the wiki",
               "okf_export": "Export the wiki as an OKF bundle", "okf_import": "Import an OKF bundle into Inbox/",
               "attach": "Copy a workspace file into the wiki media folder:",
               "rehome": "Move wiki files next to the notes linking them",
               "canvas": "Read the canvas", "canvas_edit": "Change the canvas",
               "bulk_tag": "Retag many pages", "bulk_move": "Move many pages", "archive_old": "Archive old notes",
               "retarget": "Repoint links"}
_WIKI_VERBS = {**_NOTE_VERBS, "search": "Search the wiki for", "list": "List wiki pages in",
               "delete": "Delete wiki page", "toggle_item": "Tick an item of"}


def _ask_page(a, verbs=None):
    action = str(a.get("action") or "").lower()
    verb = (verbs or _WIKI_VERBS).get(action, f"Wiki: {action or 'use'}")
    if action == "search":
        extra = " ".join(f"{k} {a[k]}" for k in ("folder", "tag", "type", "entity") if a.get(k))
        return f"{verb} {_q(a.get('query'))}" + (f" ({extra})" if extra else ""), []
    page = _first(a, "path", "target", "title", "folder", "id", "note_id")
    links = [l for l in [_wiki_link(a.get("path"))] if l] if a.get("path") else []
    if action == "link" and a.get("to"):
        return f"Link {_q(page, 80)} to {_q(a['to'], 80)}", links
    if action == "retarget" and a.get("from"):
        return f"Repoint links to {_q(a['from'], 80)} at {_q(a.get('to'), 80)}", links
    return (f"{verb} {_q(page, 120)}" if page else verb), links


def _ask_wiki(tool):
    """One wiki tool's wording; action sent or told from the fields."""
    return lambda a: _ask_wiki_call(tool, a)


def _ask_wiki_call(tool, a):
    raw = wiki_actions.sent_action(tool, a)
    action = wiki_actions.normalize(raw)
    if action in ("bulk_tag", "bulk_move", "move", "undo") and a.get("undo"):
        return f"Undo bulk run {_q(a['undo'], 40)} (puts its pages back)", []
    if action == "write" and raw in ("edit", "update", "replace_section"):
        line, links = _ask_page({**a, "action": "write"}, {**_WIKI_VERBS, "write": "Edit page"})
        return (line + f" (section {_q(a['heading'], 60)})" if raw == "replace_section" and a.get("heading")
                else line), links
    page = _first(a, "path", "target", "title", "id")
    links = [l for l in [_wiki_link(a.get("path"))] if l] if a.get("path") else []
    if action in ("merge", "consolidate", "compact") and a.get("into"):
        src = page or _first(a, "paths")
        return f"{_WIKI_VERBS.get(action, action).split(' into')[0]} {_q(src, 80)} into {_q(a['into'], 80)}", links
    if action == "bulk_move" and (a.get("to_folder") is not None or a.get("folder")) and not a.get("undo"):
        src = _first(a, "paths", "query", "tag") or (f"{a['folder']}/" if a.get("folder") else "")
        to = str(a.get("to_folder") or "").strip().strip("/")
        return f"Move the pages of {_q(src, 80)} to {_q(to + '/', 80) if to else 'the wiki root'}", []
    if action == "move" and page and (a.get("folder") or a.get("to_folder") or a.get("new_title")):
        dest = a.get("new_title") or f"{a.get('folder') or a.get('to_folder')}/"
        return f"Move page {_q(page, 80)} to {_q(dest, 80)}", links
    if action == "delete" and a.get("folder") and not page:
        return f"Remove wiki folder {_q(str(a['folder']) + '/', 80)}", []
    if action == "tidy":
        scope = _first(a, "paths", "path") or (f"{a['folder']}/" if a.get("folder") else "the wiki")
        return f"Tidy up {_q(scope, 100)} (an Organise run)", links
    return _ask_page({**a, "action": action})


_REVIEW_VERBS = {"queue": "Show the review queue", "pack": "Read the review pack", "mark": "Mark reviewed",
                 "move_section": "Move a section of", "close": "Close the review", "checks": "Note review questions",
                 "walk": "Walk", "confirm": "Confirm a claim on", "correct": "Correct a claim on",
                 "ripple": "Offer the same fix on other pages", "ripple_apply": "Apply the same fix on other pages",
                 "issues": "List System review issues", "clear_issues": "Clear System review issues",
                 "restore_issues": "Restore cleared System review issues"}
_WALK_GO = {"start": "start the walk", "next": "next page", "skip": "skip this page", "back": "previous page",
            "goto": "go to a page", "ask": "ask about several items on one card", "pause": "pause", "resume": "resume", "view": "where are we"}


def _ask_manage_review(a):
    action = str(a.get("action") or "").strip().lower()
    verb = _REVIEW_VERBS.get(action, f"Wiki review: {action or 'use'}")
    page = _first(a, "path", "paths", "folder")
    links = [l for l in [_wiki_link(a.get("path"))] if l] if a.get("path") else []
    if action in ("clear_issues", "restore_issues") and isinstance(a.get("ids"), list):
        return f"{verb}: {', '.join(str(x) for x in a['ids'][:8])}", []
    if action == "walk":
        return f"Walk: {_WALK_GO.get(str(a.get('go') or 'view').lower(), a.get('go'))}", links
    if action == "checks" and isinstance(a.get("pages"), list):
        n = len(a["pages"])
        return f"{verb} on {n} page{'s' if n != 1 else ''}", []
    if action == "ripple" and isinstance(a.get("edits"), list):
        n = len(a["edits"])
        return f"Offer the same fix on {n} other page{'s' if n != 1 else ''}", []
    if action == "correct" and a.get("to"):
        return f"{verb} {_q(page, 80)}: {_q(a['to'], 100)}", links
    return (f"{verb} {_q(page, 100)}" if page and action != "queue" else
            f"{verb} of {_q(page, 80)}" if page else verb), links


_OPEN_ITEM_VERBS = {"query": "List open items", "tick": "Tick", "untick": "Untick", "answer": "Answer",
                    "move": "Move", "schedule": "Schedule", "unschedule": "Unschedule"}


def _ask_manage_open_items(a):
    action = str(a.get("action") or "query").strip().lower()
    verb = _OPEN_ITEM_VERBS.get(action, f"Open items: {action}")
    handle = str(a.get("handle") or "")
    page = handle.rpartition("#")[0]
    links = [l for l in [_wiki_link(page + ".md")] if l] if page else []
    if action == "query":
        scope = _first(a, "project", "folder", "who", "tag", "text")
        return (f"{verb} in {_q(scope, 80)}" if scope else verb), []
    if action == "schedule" and a.get("when"):
        return f"{verb} {_q(handle, 100)} for {_q(a['when'], 40)}", links
    if action == "move" and a.get("to"):
        return f"{verb} {_q(handle, 100)} to {_q(a['to'], 80)}", links
    return f"{verb} {_q(handle, 100)}", links


_TIMELINE_VERBS = {"list": "Timeline", "add": "Add to timeline", "update": "Change timeline entry",
                   "remove": "Remove timeline entry", "set_status": "Mark timeline entry",
                   "schedule": "Schedule timeline entry as a task", "unschedule": "Unschedule timeline entry"}


def _ask_manage_gallery(a):
    action = str(a.get("action") or "albums").strip().lower()
    album = _q(a.get("album") or a.get("name") or "", 60)
    ids = a.get("image_ids") or []
    n = len(ids) if isinstance(ids, list) else 1
    if action == "albums":
        return "Gallery albums", []
    if action == "list":
        return f"Images in album {album}", []
    if action == "create":
        return f"Create Gallery album {album}" + (f" with {n} image(s)" if ids else ""), []
    if action == "trash":
        return f"Move {n} Gallery image(s) to the Trash", []
    verb = "Add" if action == "add" else "Remove" if action == "remove" else f"Album {action}:"
    return f"{verb} {n} image(s) {'to' if action == 'add' else 'from'} album {album}", []


_VIDEO_VERBS = {"save": "Save video edit list", "render": "Render video", "cancel": "Cancel video render",
                "thumbnail": "Make video thumbnail", "open": "Load a Gallery video's edit list",
                "get": "Read video edit list", "list": "List videos", "media": "List video media",
                "help": "Video edit list reference", "validate": "Check video edit list",
                "status": "Video render status", "probe": "Probe media", "scenes": "Find scene changes",
                "silences": "Find silences", "loudness": "Measure loudness", "beats": "Mark music beats",
                "sfx": "List sound effects", "chapters": "Video chapters",
                "draft": "Draft video title and description"}


def _ask_video(tool):
    def ask(a):
        from src.tools.video_actions import infer_action
        action = infer_action(tool, a) or tool
        head = _VIDEO_VERBS.get(action, f"{tool} {action}")
        if action == "render":
            head += f" ({str(a.get('mode') or 'preview').strip().lower()})"
        if str(a.get("video") or "").strip():
            head += f" {_q(a.get('video'), 40)}"
        if a.get("src") and action in ("probe", "scenes", "silences", "loudness", "beats", "thumbnail"):
            head += f": {_q(a.get('src'), 80)}"
        return head, []
    return ask


_STORYBOARD_VERBS = {"new": "New storyboard", "seed": "Seed storyboard", "update": "Edit storyboard",
                     "save": "Save storyboard", "restore": "Restore storyboard version", "read": "Read storyboard",
                     "list": "List storyboards", "history": "Storyboard versions", "changes": "Storyboard changes",
                     "help": "Storyboard reference", "save_as": "Save storyboard as", "duplicate": "Duplicate storyboard",
                     "rename": "Rename storyboard", "delete": "Delete storyboard", "undelete": "Bring a storyboard back",
                     "refresh_preview": "Ask for a storyboard draft preview"}


def _ask_manage_storyboard(a):
    action = str(a.get("action") or ("update" if a.get("ops") else "read" if a.get("storyboard") else "help")).strip().lower()
    head = _STORYBOARD_VERBS.get(action, f"manage_storyboard {action}")
    if str(a.get("storyboard") or "").strip():
        head += f" {_q(a.get('storyboard'), 40)}"
    if action == "update" and isinstance(a.get("ops"), list):
        head += f" ({len(a['ops'])} change(s))"
    return head, []


def _ask_manage_timeline(a):
    action = str(a.get("action") or "list").strip().lower()
    verb = _TIMELINE_VERBS.get(action, f"Timeline: {action}")
    subject = a.get("subject") if isinstance(a.get("subject"), dict) else {}
    ref = str(subject.get("ref") or "")
    if action == "list":
        return (f"{verb} of {_q(ref, 80)}" if ref else "Timeline: goals and deadlines ahead"), []
    if action == "add":
        when = " ".join(str(a.get("when") or "").split())[:30]
        head = f"{verb} of {_q(ref, 60)}" if ref else verb
        return f"{head}: {when + ' ' if when else ''}{_q(a.get('text') or '', 100)}", []
    if action == "set_status":
        return f"{verb} {_q(a.get('id') or '', 30)} {_q(a.get('status') or '', 20)}", []
    return f"{verb} {_q(a.get('id') or '', 30)}", []


def _ask_manage_memory(a):
    action = str(a.get("action") or "").lower()
    text = _first(a, "content", "query", "text", "id", "memory_id")
    verb = {"add": "Remember", "save": "Remember", "search": "Search memories for", "list": "List memories",
            "delete": "Forget memory", "update": "Update memory",
            "fold": "Fold memories into wiki pages", "sources": "List where memories came from"}.get(action, f"Memory: {action or 'use'}")
    return (f"{verb} {_q(text)}" if text else verb), []


_TASK_VERBS = {"add": "Add task", "update": "Update task", "complete": "Complete task", "wont_do": "Set to won't do:",
               "reopen": "Reopen task",
               "delete": "Delete task", "view": "Open task", "search": "Search tasks for", "check_item":
               "Tick an item of", "uncheck_item": "Untick an item of",
               "create_list": "Create list", "update_list": "Change list", "delete_list": "Delete list",
               "duplicate": "Duplicate task", "attach": "Attach to task", "detach": "Remove an attachment from"}


def _when(value: Any) -> str:
    """Tool date / datetime arg as user text (``20 Nov 2026 15:00``). Naive = user wall time, aware =
    converted to the user's zone; unparseable -> as given."""
    from datetime import date, datetime, timezone

    from core import timefmt
    raw = str(value or "").strip()
    try:
        if len(raw) <= 10:
            day = date.fromisoformat(raw)
            return timefmt.label_date_short(day, year=True)
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw[:40]
    zone = None if dt.tzinfo else timezone.utc
    local = timefmt.to_user(dt, zone=zone)
    return f"{timefmt.label_date_short(local, zone=local.tzinfo, year=True)} {timefmt.label_time(local, zone=local.tzinfo)}"


def _ask_tasks(a):
    """find_tasks / change_task / organise_tasks cards."""
    action = str(a.get("action") or "").lower()
    if a.get("template") and action in ("", "add"):
        action, a = "use_template", {**a, "name": a["template"]}
    title = _first(a, "title", "query", "id")
    if action == "bulk_update":
        change = f"due {_when(a['due'])}" if a.get("due") else f"by {a['shift_days']} day(s)" if a.get("shift_days") \
            else f"to {a['to_list']}" if a.get("to_list") else "update"
        return f"Move {a.get('filter') or 'overdue'} tasks {change}" + (" (dry run)" if a.get("dry_run") else ""), []
    if action in ("save_template", "use_template", "delete_template", "templates"):
        name = _first(a, "name", "id", "list")
        verb = {"save_template": "Save template", "use_template": "Add from template",
                "delete_template": "Delete template", "templates": "List task templates"}[action]
        return f"{verb}{f' {_q(name)}' if name and action != 'templates' else ''}", []
    if action == "plan_day":
        return f"Plan today: {len(a.get('steps') or [])} task(s)", []
    if action in ("update_folder", "delete_folder", "save_filter", "delete_filter"):
        name = _first(a, "folder", "name")
        verb = {"update_folder": "Rename list folder", "delete_folder": "Delete list folder",
                "save_filter": "Save task filter", "delete_filter": "Delete task filter"}[action]
        return f"{verb}{f' {_q(name)}' if name else ''}", []
    if action in ("create_list", "update_list", "delete_list"):
        name = _first(a, "name", "list")
        tail = f" {_q(name)}" if name else ""
        if isinstance(a.get("sections"), list) and a["sections"]:
            tail += ", sections " + " | ".join(str(s.get("new_name") or s.get("name") if isinstance(s, dict) else s)
                                               for s in a["sections"])
        if action == "delete_list":
            tail += " and its tasks" + ("" if a.get("confirm") else " (counts first)")
        return f"{_TASK_VERBS[action]}{tail}", []
    if action in _TASK_VERBS:
        tail = f" {_q(title)}" if title else ""
        extra = f" in {a['list']}" if a.get("list") and action == "add" else ""
        start = f", {_when(a['start'])}" if a.get("start") and action in ("add", "update") else ""
        due = f", due {_when(a['due'])}" if a.get("due") and action in ("add", "update") else ""
        length = f" for {a['duration']}" if a.get("duration") and action in ("add", "update") else ""
        return f"{_TASK_VERBS[action]}{tail}{extra}{start}{length}{due}", []
    if action in ("agenda", "calendar", "schedule"):
        span = " to ".join(_when(a[k]) for k in ("start", "end") if a.get(k))
        return "Check calendar" + (f", {span}" if span else ""), []
    if action == "calendars":
        return "List subscribed calendars", []
    return f"List tasks: {action or 'today'}" + (f" in {a['list']}" if a.get("list") else ""), []


def _ask_email(tool, a):
    subject = _first(a, "subject")
    to = _first(a, "to", "recipient", "recipients")
    if tool in ("send_email", "draft_email", "draft_email_reply", "reply_email"):
        verb = "Send email" if tool == "send_email" else "Draft email reply" if "reply" in tool else "Draft email"
        bits = [verb + (f" {_q(subject)}" if subject else "")]
        if to:
            bits.append(f"to {_one_line(_redact_text(to), 120)}")
        elif a.get("uid"):
            bits.append(f"replying to email {a['uid']}")
        return " ".join(bits), []
    if tool == "read_email":
        return f"Read email {a.get('uid') or ''} in {a.get('folder') or 'INBOX'}".replace("  ", " "), []
    if tool == "search_emails":
        return f"Search email for {_q(a.get('query'))}", []
    if tool == "list_emails":
        return f"Check {'Sent' if a.get('sent') is True else a.get('folder') or 'INBOX'}" + (f", {a['max_results']} latest" if a.get("max_results") else ""), []
    target = subject or _first(a, "uid", "uids", "query", "folder")
    return tool_title(tool) + (f" {_q(target)}" if target else ""), []


def _ask_command(a):
    return f"Run {_q(a.get('command') or a.get('input'), 200)}", []


def _ask_file(tool, a):
    path = _first(a, "path", "file", "file_path", "input")
    verb = {"read_file": "Read file", "write_file": "Write file", "edit_file": "Edit file",
            "apply_patch": "Patch files"}.get(tool, tool_title(tool))
    return verb + (f" {_q(path, 200)}" if path else ""), []


def _ask_generic(tool_name, a):
    title = tool_title(tool_name)
    key = next((k for k in TARGET_KEYS if a.get(k) not in (None, "", [], {})), "")
    action = a.get("action")
    head = f"{title}: {action}" if isinstance(action, str) and action else title
    if key:
        return f"{head} {_q(_redact_text(a[key]))}", []
    return head, []


_CALL: Dict[str, Callable] = {
    "search_chats": _ask_search_chats,
    "read_chat": _ask_read_chat,
    "web_search": _ask_web_search,
    "web_fetch": _ask_web_fetch,
    **{tool: _ask_wiki(tool) for tool in WIKI_TOOLS},
    "manage_review": _ask_manage_review,
    "manage_open_items": _ask_manage_open_items,
    "manage_timeline": _ask_manage_timeline,
    "manage_gallery": _ask_manage_gallery,
    **{tool: _ask_video(tool) for tool in VIDEO_TOOLS},
    "manage_storyboard": _ask_manage_storyboard,
    "manage_memory": _ask_manage_memory,
    **{tool: _ask_tasks for tool in TASK_TOOLS},
}


_VAULT_SECRET_ARGS = frozenset({"value", "password", "passphrase", "secret"})

_LIST_KEYS = {"read_file": "paths", "web_fetch": "urls", "manage_email": "uids"}
_LIST_SHOWN = 3


def _list_key(tool: str, a: Dict[str, Any]) -> str:
    from src.tools import list_forms
    from src.trust.capabilities import _ACTION_ALIASES
    if tool not in list_forms.FORMS:
        return _LIST_KEYS.get(tool, "")
    action = str(a.get("action") or "").replace("-", "_").strip().lower()
    form = list_forms.form_for(tool, (_ACTION_ALIASES.get(tool) or {}).get(action, action), a)
    return form.plural if form else ""


def _list_suffix(tool: str, a: Dict[str, Any]) -> str:
    """'N items: a, b, c…' for a list-form call, else ''."""
    key = _list_key(tool, a)
    if key:
        items = a.get(key)
        if not isinstance(items, list) or not items:
            return ""
        labels = []
        for item in items[:_LIST_SHOWN]:
            if isinstance(item, dict) and item.get("from") and item.get("to"):
                item = f"{item['from']} -> {item['to']}"
            elif isinstance(item, dict):
                item = next((item[k] for k in ("title", "text", "name", "content", "path", "id", "url")
                             if item.get(k) not in (None, "")), "item")
            labels.append(_one_line(_redact_text(item), 40))
        more = "…" if len(items) > _LIST_SHOWN else ""
        return f" — {len(items)} item{'s' if len(items) != 1 else ''}: {', '.join(labels)}{more}"
    return ""


def describe_call(tool_name: Any, content: Any) -> Dict[str, Any]:
    """Call card: ``title``, ``asked``, ``target`` / ``target_key``, ``args``, ``links``."""
    from src.trust.keyvault.bound_values import split_secrets_header
    content = split_secrets_header(tool_name, content)[1]
    data = parse_args(tool_name, content)
    tool = base_tool(tool_name)
    if tool == "manage_vault" and isinstance(data, dict):
        # Entry secrets never shown, stashed or not
        data = {k: ("[held by the app]" if k in _VAULT_SECRET_ARGS and v else v) for k, v in data.items()}
    red = _redact(data) if isinstance(data, dict) else {}
    if tool in _CALL:
        asked, links = _CALL[tool](red)
    elif "email" in tool:
        asked, links = _ask_email(tool, red)
    elif tool in ("bash", "shell", "host_shell", "python", "run_python"):
        asked, links = _ask_command(red)
    elif tool in ("read_file", "write_file", "edit_file", "apply_patch"):
        asked, links = _ask_file(tool, red)
    else:
        asked, links = _ask_generic(tool_name, red)
    asked += _list_suffix(tool, red)
    args = call_args(data)
    out: Dict[str, Any] = {"title": tool_title(tool_name),
                           "asked": clip(_redact_text(asked), TOOL_DESCRIBE_ASKED_CHARS)}
    lookup = {k: v for k, v in args}
    target_key = next((k for k in TARGET_KEYS if lookup.get(k)), "")
    if target_key:
        out["target"] = " ".join(clip(lookup[target_key], 80).split())
        out["target_key"] = target_key
    if args:
        out["args"] = args
    if links:
        out["links"] = links[:TOOL_DESCRIBE_MAX_LINKS]
    return out


def plain_ask(tool_name: Any, content: Any) -> str:
    """One line for a person who allows or refuses the call: "Send email “Offer” to a@example.org"."""
    try:
        return str(describe_call(tool_name, content).get("asked") or "") or tool_title(tool_name)
    except Exception:
        logger.debug("call of %s not described", tool_name, exc_info=True)
        return tool_title(tool_name)


# ── per-tool result lines ─────────────────────────────────────────────────

def _res_search_chats(text, a):
    if text.lstrip().startswith("No chats found") or text.lstrip().startswith("No current chat"):
        return _one_line(text, TOOL_DESCRIBE_LINE_CHARS), [], []
    m = re.search(r"Found (\d+) match\(es\) in (\d+) chat\(s\)", text)
    headline = (f"{m.group(1)} match{'es' if m.group(1) != '1' else ''} in "
                f"{m.group(2)} chat{'s' if m.group(2) != '1' else ''}") if m else ""
    links = _in_app_links(text)
    lines = []
    for match in re.finditer(r"^\s*Match \((\w+)\): (.+?)(?: \[msg [^\]]*\])?$", text, flags=re.M):
        lines.append(_one_line(f"{match.group(1)}: {match.group(2)}", TOOL_DESCRIBE_LINE_CHARS))
        if len(lines) >= TOOL_DESCRIBE_MAX_LINES:
            break
    return headline, links, lines


def _res_read_chat(text, a):
    m = re.search(r'Chat "([^"\n]{0,200})" \(#session-([A-Za-z0-9_.:-]+)\)[^:\n]*: messages (\d+)-(\d+) of (\d+)', text)
    if not m:
        return "", _in_app_links(text), _clean_lines(text)
    link = _session_link(m.group(2), m.group(1) or "chat")
    lines = []
    for match in re.finditer(r"^#(\d+) (USER|ASSISTANT|SYSTEM|TOOL)[^\n]*:\n([^\n]*)", text, flags=re.M):
        lines.append(_one_line(f"#{match.group(1)} {match.group(2).lower()}: {match.group(3)}",
                               TOOL_DESCRIBE_LINE_CHARS))
        if len(lines) >= TOOL_DESCRIBE_MAX_LINES:
            break
    return f"Messages {m.group(3)} to {m.group(4)} of {m.group(5)}", [link] if link else [], lines


def _res_web_search(text, a):
    links, lines = [], []
    for match in re.finditer(r"\[\d+\]\s+([^\n]+)\n\s+URL:\s+(\S+)", text):
        link = _link(match.group(1), match.group(2))
        if link:
            links.append(link)
        if len(links) >= TOOL_DESCRIBE_MAX_LINKS:
            break
    if not links:
        return "", _in_app_links(text), _clean_lines(text)
    for match in re.finditer(r"Snippet:\s+([^\n]+)", text):
        lines.append(_one_line(match.group(1), TOOL_DESCRIBE_LINE_CHARS))
        if len(lines) >= min(4, TOOL_DESCRIBE_MAX_LINES):
            break
    n = len(links)
    return f"{n} result{'s' if n != 1 else ''}", links, lines


_RESULT: Dict[str, Callable] = {
    "search_chats": _res_search_chats,
    "read_chat": _res_read_chat,
    "web_search": _res_web_search,
}


def describe_result(tool_name: Any, content: Any, output: Any, *, ok: bool = True,
                    structured: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Result card: ``headline``, ``links``, ``lines``, ``failed``, ``chars``.
    Only ``structured`` supplies ``undo``.
    """
    text = _redact_text(str(output if output is not None else "")[:TOOL_DESCRIBE_SCAN_CHARS])
    tool = base_tool(tool_name)
    out: Dict[str, Any] = {"chars": len(str(output or ""))}
    if not text.strip():
        out["headline"] = "Failed with no message" if not ok else "Nothing came back"
        if not ok:
            out["failed"] = True
        return out
    if not ok:
        lines = _clean_lines(text)
        out.update(failed=True, headline="Failed: " + (lines[0] if lines else ""), lines=lines[1:])
        return out
    args = _redact(parse_args(tool_name, content))
    headline, links, lines = "", [], []
    if tool in _RESULT:
        headline, links, lines = _RESULT[tool](text, args)
    else:
        links = _in_app_links(text)
        lines = _clean_lines(text)
    if not headline:
        headline = lines.pop(0) if lines else _one_line(text, TOOL_DESCRIBE_LINE_CHARS)
    out["headline"] = clip(headline, TOOL_DESCRIBE_LINE_CHARS)
    if links:
        out["links"] = links[:TOOL_DESCRIBE_MAX_LINKS]
    if lines:
        out["lines"] = lines[:TOOL_DESCRIBE_MAX_LINES]
    run_id = undo_run_id(structured) if tool in _BULK_UNDO_TOOLS else ""
    listed = isinstance(structured, dict) and (structured.get("list_form") is True
                                               or structured.get("undo_card") is True)
    sent = wiki_actions.sent_action(tool, args) if tool in WIKI_TOOLS else str(args.get("action") or "")
    if run_id and (sent in _BULK_UNDO_ACTIONS or listed) and not args.get("undo"):
        out["undo"] = {"run": run_id}
    return out


_BULK_UNDO_TOOLS = {*WIKI_TOOLS, "manage_documents", "change_task", "organise_tasks",
                    "manage_project", "manage_review", "manage_open_items", "manage_timeline", "manage_memory", "change_entity", "entity_facts", "link_entities", "control_automation", "manage_skills",
                    "manage_research", "manage_session"}
_BULK_UNDO_ACTIONS = {"move", "rename", "bulk_tag", "bulk_move", "archive_old", "bulk_update", "retarget",
                      "move_section"}
_BULK_UNDO_RE = re.compile(r"bulk-[0-9a-f]{12}")


def undo_run_id(structured: Any) -> str:
    """Bulk run id in result dict (``""`` when none)."""
    if not isinstance(structured, dict):
        return ""
    report = structured.get("bulk_report")
    raw = report.get("run_id") if isinstance(report, dict) else structured.get("undo")
    raw = str(raw or "")
    return raw if _BULK_UNDO_RE.fullmatch(raw) else ""


def describe(tool_name: Any, content: Any, output: Any = None, *, ok: bool = True,
             with_result: bool = True, structured: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Call card plus result (unless ``with_result`` False); ``{}`` on failure."""
    try:
        out: Dict[str, Any] = {"v": 1, **describe_call(tool_name, content)}
        if with_result:
            out["result"] = describe_result(tool_name, content, output, ok=ok, structured=structured)
        return out
    except Exception:
        logger.debug("tool describe failed for %s", tool_name, exc_info=True)
        return {}
