"""AI interaction tools, model resolution, session-manager singleton."""

import asyncio
import json
import logging
import re
import uuid
import time
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

from src.models.image_model_ids import looks_like_image_generation_model, model_id_leaf
from src.memory.store import MemoryStoreUnreadable
from src.tools.utils import invalid_args
from src.models import resolve as model_resolve

logger = logging.getLogger(__name__)

MAX_DEBATE_ROUNDS = 5

_session_manager = None
_memory_manager = None
_memory_vector = None


def set_session_manager(mgr):
    """Set session manager; syncs cache + core singleton."""
    global _session_manager
    _session_manager = mgr
    from core.models import set_session_manager_instance
    set_session_manager_instance(mgr)


def get_session_manager():
    return _session_manager


def set_memory_manager(mgr, vector=None):
    global _memory_manager, _memory_vector
    _memory_manager = mgr
    _memory_vector = vector


async def stream_ai_tool(tool: str, content: str, session_id: Optional[str] = None, owner: Optional[str] = None):
    """Streaming AI tool dispatcher (async generator)."""
    desc, result = await dispatch_ai_tool(tool, content, session_id, owner=owner)
    yield {"_final": True, "desc": desc, "result": result}


_OPEN_PANEL_EXTRA = ("settings",)
_LIBRARY_VIEWS = ("wiki", "documents", "archive", "chats")
_TASKS_VIEWS = ("board", "matrix", "gantt", "list")
_OPEN_PANEL_ALIASES = {
    "document": "documents", "doc": "documents", "docs": "documents",
    "images": "gallery", "cal": "calendar", "agenda": "calendar",
    "emails": "email", "inbox": "email", "mail": "email",
    "history": "chats", "sessions": "chats",
    "note": "library", "notes": "library", "wiki": "library",
    "task": "tasks", "reminders": "tasks",
    "automation": "automations",
    "memories": "memory",
    "skill": "skills",
    "entity": "entities", "people": "entities",
    "project": "projects",
    "preferences": "settings", "models": "model_settings",
    "themes": "theme", "appearance": "theme",
}


def _open_panel_names() -> list:
    """open_panel targets: registry keys plus extras."""
    from src.vault.manual.reference import window_registry
    keys = [r["key"] for r in window_registry()]
    return keys + [k for k in _OPEN_PANEL_EXTRA if k not in keys]


def _open_panel_target(name: str) -> str:
    """Panel word -> open_panel target ("" if unknown)."""
    word = str(name or "").strip().lower()
    word = _OPEN_PANEL_ALIASES.get(word, word)
    return word if word in _open_panel_names() else ""


def _manage_memory_lines(content: str) -> list[str]:
    """Public JSON contract -> legacy line protocol."""
    raw_content = content.strip()
    if not raw_content.startswith("{"):
        return raw_content.split("\n")
    try:
        payload = json.loads(raw_content)
    except (TypeError, json.JSONDecodeError):
        return raw_content.split("\n")
    if not isinstance(payload, dict):
        return raw_content.split("\n")
    action = str(payload.get("action") or "").strip().lower()
    command = payload.get("command")
    if not action and isinstance(command, str) and command.strip():
        return command.strip().split("\n")
    command_lines: list[str] = []
    if isinstance(command, str) and command.strip():
        command_lines = command.strip().split("\n")
        if command_lines and command_lines[0].strip().lower() == action:
            command_lines = command_lines[1:]
    limit_line = [f"limit: {payload['limit']}"] if payload.get("limit") not in (None, "") else []
    if action == "list":
        return [action, *([f"kind: {payload['kind']}"] if payload.get("kind") else []),
                *([f"source: {payload['source']}"] if payload.get("source") else []), *limit_line]
    if action == "sources":
        return [action, *limit_line]
    if action == "add":
        text = payload.get("text") or (command_lines[0] if command_lines else "")
        fields = [f"{k}: {payload[k]}" for k in _ATOM_FIELDS if payload.get(k)]
        return [action, str(text), *(fields or command_lines[1:])]
    if action == "edit":
        memory_id = payload.get("memory_id") or payload.get("id") or (command_lines[0] if command_lines else "")
        text = payload.get("text") or ("\n".join(command_lines[1:]) if len(command_lines) > 1 else "")
        return [action, str(memory_id), str(text)]
    if action == "delete":
        memory_id = payload.get("memory_id") or payload.get("id") or (command_lines[0] if command_lines else "")
        return [action, str(memory_id)]
    if action == "search":
        query = payload.get("text") or payload.get("query") or "\n".join(command_lines)
        return [action, str(query), *limit_line]
    if action == "fold":
        ids = payload.get("memory_id") or payload.get("id") or ",".join(command_lines)
        return [action, str(ids or "")]
    return [action] if action else raw_content.split("\n")

_ATOM_FIELDS = ("kind", "scope", "anchor", "subject", "about")


def _turn_evidence(owner: Optional[str], session_id: Optional[str]) -> list:
    """This turn's evidence ids for an agent-saved atom's provenance; [] when none / no chat."""
    if not session_id:
        return []
    try:
        from core.models import get_session_manager_instance
        from src.memory.extractor import turn_evidence
        mgr = get_session_manager_instance()
        sess = mgr.get_session(session_id) if mgr else None
        hist = [m.to_dict() if hasattr(m, "to_dict") else m for m in (getattr(sess, "history", None) or [])]
        last_user = next((m for m in reversed(hist) if isinstance(m, dict) and m.get("role") == "user"), None)
        return turn_evidence(owner, session_id, [last_user] if last_user else [])
    except Exception:
        logger.debug("turn evidence not read", exc_info=True)
        return []


def _atom_fields(lines: list[str]) -> dict:
    """``kind: / scope: / subject: / source:`` lines -> dict; a bare first word = kind."""
    out: dict = {}
    for n, line in enumerate(lines):
        key, sep, value = line.partition(":")
        if sep and key.strip().lower() in (*_ATOM_FIELDS, "source"):
            out[key.strip().lower()] = value.strip()
        elif n == 0 and line.strip():
            out["kind"] = line.strip()
    return out


def _memory_limit(lines: list[str]) -> tuple[list[str], int]:
    """Strip trailing ``limit: N``; 0 / missing / bad = all."""
    if len(lines) > 1 and lines[-1].strip().lower().startswith("limit:"):
        raw = lines[-1].split(":", 1)[1].strip()
        lines = lines[:-1]
        try:
            return lines, max(0, int(raw))
        except ValueError:
            return lines, 0
    return lines, 0


def _match_memory(memories: list, memory_id: str, owner: Optional[str], exact: bool):
    """One owned memory by id (prefix unless ``exact``) -> (memory, error)."""
    hits = [m for m in memories
            if (not owner or m.get("owner") == owner)
            and (m.get("id", "") == memory_id if exact else m.get("id", "").startswith(memory_id))]
    if not hits:
        return None, f"Memory '{memory_id}' not found"
    if len(hits) > 1:
        return None, f"Memory id '{memory_id}' matches {len(hits)} memories; give more of the id"
    return hits[0], None


def memory_id_hits(text: str, owner: Optional[str]) -> list:
    """Owned live memories closest to ``text`` (substring, then shared content words)."""
    from src.constants import MEMORY_ID_HINT_MAX
    query = re.sub(r"\s+", " ", str(text or "")).strip()
    if not query or not _memory_manager:
        return []
    try:
        memories = [m for m in _memory_manager.load(owner=owner) if not m.get("archived") and m.get("id")]
    except Exception:
        logger.debug("memory id hint: load failed", exc_info=True)
        return []
    from src.memory.context import _content_tokens
    low = query.lower()
    terms = set(_content_tokens(query))
    scored = []
    for m in memories:
        body = str(m.get("text") or "")
        if low in body.lower() or body.lower() in low:
            scored.append((10_000, m))
            continue
        overlap = len(terms & set(_content_tokens(body)))
        if overlap:
            scored.append((overlap, m))
    scored.sort(key=lambda item: (-item[0], -int(item[1].get("timestamp") or 0), str(item[1].get("id"))))
    return [m for _, m in scored[:MEMORY_ID_HINT_MAX]]


def missing_memory_id(action: str, text: str, owner: Optional[str]) -> str:
    """Edit / delete without memory_id: error naming the closest ids by the call's text. Ids first: a repeated
    call's refusal keeps the start of this text."""
    from src.constants import MEMORY_ID_HINT_TEXT_CHARS
    from src.memory.context import MEMORY_ID_CHARS, memory_is_untrusted
    hits = memory_id_hits(text, owner)
    head = f"manage_memory {action} needs memory_id"
    if not str(text or "").strip():
        return f"{head}; no text to look it up by: search / list shows the ids ([m:<id>])."
    if not hits:
        return f"{head}; no memory matches its text: search / list shows the ids ([m:<id>])."
    ids = [f"m:{str(m['id'])[:MEMORY_ID_CHARS]}" for m in hits]
    shown = []
    for ref, m in zip(ids, hits):
        if memory_is_untrusted(m):
            shown.append(f"{ref} (from outside content: search shows it)")
            continue
        line = re.sub(r"\s+", " ", str(m.get("text") or "")).strip()
        if len(line) > MEMORY_ID_HINT_TEXT_CHARS:
            line = line[:MEMORY_ID_HINT_TEXT_CHARS].rsplit(" ", 1)[0] + "…"
        shown.append(f'{ref} "{line}"')
    return (f"{head}; closest by its text: {', '.join(ids)}. Resend with memory_id set to the right one "
            f"({'; '.join(shown)}).")


def memory_hint_text(lines: list, payload: Optional[dict] = None) -> str:
    """Text an edit / delete call carries to look its id up by."""
    payload = payload if isinstance(payload, dict) else {}
    for key in ("text", "query"):
        if isinstance(payload.get(key), str) and payload[key].strip():
            return payload[key]
    return lines[2] if len(lines) > 2 and str(lines[0]).strip().lower() == "edit" else ""


async def _memory_list_form(content: str, session_id: Optional[str], owner: Optional[str]) -> Optional[Dict]:
    """Add ``items`` / delete ``ids`` in one call; None = single form."""
    raw = str(content or "").strip()
    if not raw.startswith("{"):
        return None
    try:
        args = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(args, dict):
        return None
    from src.tools import list_forms
    action = str(args.get("action") or "").strip().lower()
    if action in list_forms.FORMS["manage_memory"] and list_forms.undo_requested(args):
        import asyncio
        return await asyncio.to_thread(list_forms.undo, owner, list_forms.undo_requested(args))
    form = list_forms.form_for("manage_memory", action, args)
    if form is None:
        return None
    from src.constants import MEMORY_ADD_LIST_MAX
    if action == "add" and len(list_forms.split(args, form)) > MEMORY_ADD_LIST_MAX:
        return {"error": f"add takes at most {MEMORY_ADD_LIST_MAX} items per call; longer knowledge is a wiki page "
                         "(write_wiki write).", "exit_code": 1}
    args = {k: v for k, v in args.items() if k != "command"}
    return await list_forms.run("manage_memory", action, args,
                                lambda single: do_manage_memory(json.dumps(single), session_id, owner), owner=owner)


def _bound_to_record(bound) -> bool:
    """The call was bound to one memory (its full id is in the input); a list form's per-item call is bound to the
    collection and still names prefixes ."""
    return bound is not None and any(getattr(r, "record_id", "*") != "*" for r in getattr(bound, "resources", ()))


_ID_PREFIX = re.compile(r"[0-9a-fA-F][0-9a-fA-F-]{3,}")


def _folded_entries(owner: Optional[str]) -> list:
    """Folded atoms (lines on wiki pages, placed rules / preferences) as tool entries, marked ``_folded`` with
    their ``path``."""
    from src.memory import sources as memory_sources
    try:
        rows = memory_sources.folded(owner)
    except Exception:
        logger.debug("manage_memory: folded atoms not read", exc_info=True)
        return []
    return [{**f, "_folded": True} for f in rows]


def _tool_line(m: dict) -> str:
    """One memory line as list / search show it; a folded atom says the page it lives on."""
    from src.memory.context import format_memory_line
    line = format_memory_line(m)
    if m.get("_folded"):
        line += f" [folded into {m.get('path') or 'a page that is gone'}; delete moves it to Trash]"
    return line


def _id_hits(query: str, pool: list) -> Optional[list]:
    """The query names memory ids (``m:<prefix>`` / ``[m:<prefix>]`` / a bare prefix of 6+ characters, several
    separated by commas or spaces): those memories; None = not an id query."""
    from src.memory.context import memory_ref_id
    tokens = [t for t in re.split(r"[,\s]+", str(query or "").strip()) if t]
    if not tokens:
        return None
    marked = all(t.strip("[]").lower().startswith("m:") for t in tokens)
    ids = [memory_ref_id(t) for t in tokens]
    if not all(_ID_PREFIX.fullmatch(i) and (marked or len(i) >= 6) for i in ids):
        return None
    hits, seen = [], set()
    for i in ids:
        for m in pool:
            mid = str(m.get("id") or "")
            if mid.lower().startswith(i.lower()) and mid not in seen:
                seen.add(mid)
                hits.append(m)
    return hits if (hits or marked) else None


async def do_manage_memory(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """Manage memories (atoms): list, add, dedupe, edit, delete, search, fold."""
    from src.memory.context import clean_kind, format_memory_line, kind_of
    if not _memory_manager:
        return {"error": "Memory manager not available"}

    from src.tools.runtime.owned_resources import active_owned_operation
    bound = active_owned_operation()
    if bound is not None:
        bound.validate()

    listed = await _memory_list_form(content, session_id, owner)
    if listed is not None:
        return listed

    lines = _manage_memory_lines(content)
    if not lines:
        return {"error": "Need at least 1 line: action"}

    action = lines[0].strip().lower()
    if action in ("edit", "delete") and len(lines) > 1:
        from src.memory.context import memory_ref_id
        lines = [lines[0], memory_ref_id(lines[1]), *lines[2:]]
    limit = 0
    if action in ("list", "search", "sources"):
        lines, limit = _memory_limit(lines)

    if action == "sources":
        from src.memory import sources as memory_sources
        groups = memory_sources.groups(owner, memory_sources.all_entries(_memory_manager, owner))
        if not groups:
            return {"results": "No memories.", "memory_trusted_result": True}
        shown = groups[:limit] if limit else groups
        out = [f"{len(groups)} sources, most memories first (live + folded; source key in brackets, "
               "list source=<key> shows its memories):"]
        for g in shown:
            where = f", project {g['project_name']}" if g.get("project_name") else ""
            gone = " (deleted)" if g.get("gone") else " (in Trash)" if g.get("trashed") else ""
            name = g["label"] if g["title"] == g["label"] else f"{g['label']}: {g['title']}"
            out.append(f"- [{g['key']}] {name}{gone}{where}: {g['count']}")
        return {"results": "\n".join(out), "memory_trusted_result": True}

    if action == "list":
        fields = _atom_fields(lines[1:])
        kind_filter = fields.get("kind") or None
        if kind_filter and clean_kind(kind_filter) is None:
            return {"error": "kind is fact, pref, rule or target"}
        kind_filter = clean_kind(kind_filter) if kind_filter else None
        from src.memory import sources as memory_sources
        source_filter = str(fields.get("source") or "").strip()
        if source_filter.lower() in ("this chat", "this_chat", "current", "chat"):
            if not session_id:
                return {"error": "source 'this chat' needs a chat; give a key from manage_memory sources"}
            source_filter = f"chat:{session_id}"
        project_filter = source_filter[8:] if source_filter.startswith("project:") else ""
        if project_filter:
            source_filter = ""
        live = _memory_manager.load(owner=owner)
        archived_count = sum(1 for m in live if m.get("archived"))
        memories = memory_sources.annotate(owner, [m for m in live if not m.get("archived")]
                                           + _folded_entries(owner))
        if kind_filter:
            memories = [m for m in memories if kind_of(m) == kind_filter]
        if source_filter or project_filter:
            memories = [m for m in memories if memory_sources.matches(m, source=source_filter, project=project_filter)]
        if not memories:
            return {"results": "No memories found" + (f" of kind '{kind_filter}'" if kind_filter else "")
                    + (f" from {fields.get('source')}" if fields.get("source") else "") + "."
                    + " Trusted rules are on the Rules page (find_wiki read Profile/Rules.md).",
                    "memory_trusted_result": True}

        total = len(memories)
        if limit:
            memories = memories[:limit]
        result_lines = [f"Found {total} memory entries" + (f" (showing {len(memories)}; limit=0 lists all)"
                                                          if len(memories) < total else "") + ":\n"]
        for m in memories:
            f = m.get("from") or {}
            what = f.get("label") or ""
            if f.get("title") and f.get("title") != what:
                what = f"{what.lower()} {f['title']}"
            result_lines.append(_tool_line(m) + (f" [from {what}]" if what else ""))
        if archived_count:
            result_lines.append(f"\n({archived_count} archived memories not shown.)")
        from src.memory.context import arms_tool_gate
        return {"results": "\n".join(result_lines), "memory_trusted_result": not arms_tool_gate(memories)}

    elif action == "add":
        if len(lines) < 2:
            return {"error": "Add needs line 2: memory text"}
        text = lines[1].strip()
        fields = _atom_fields(lines[2:])
        if not text:
            return {"error": "Memory text cannot be empty"}

        # Dedup save; strict load so failed read can't overwrite.
        from src.memory import dedupe as memory_dedupe
        try:
            from src.memory.context import agent_source
            from src.trust import taint
            _sid = str(session_id or "") or taint.run_session()
            _msg = taint.turn_message_id(_sid)
            result = memory_dedupe.capture(_memory_manager, text, kind=fields.get("kind") or "fact",
                                           scope=fields.get("scope"), anchor=fields.get("anchor"),
                                           subject=fields.get("subject"), about=fields.get("about") or "",
                                           evidence=_turn_evidence(owner, _sid),
                                           source=agent_source(), owner=owner, session_id=_sid or None,
                                           vector=_memory_vector, source_ref=f"msg:{_msg}" if _msg else None)
        except ValueError as e:
            return {"error": str(e)}
        except MemoryStoreUnreadable as e:
            logger.error("Refusing to add memory, store unreadable: %s", e)
            return {"error": "Memory store is temporarily unreadable — nothing was saved."}
        entry = result["entry"]
        if result["action"] in ("added", "conflict", "merged"):
            try:
                from src.automations.event_bus import fire_event
                fire_event("memory_added", owner)
            except Exception:
                logger.debug("memory_added event dispatch failed", exc_info=True)

        out = {"action": "add", "memory_id": entry["id"], "outcome": result["action"],
               "results": memory_dedupe.describe(result)}
        if result.get("rule_page"):
            out["rule_page"] = result["rule_page"]
        return out

    elif action == "dedupe":
        from src.memory import dedupe as memory_dedupe
        try:
            report = await memory_dedupe.dedupe_judged(_memory_manager, owner, vector=_memory_vector)
        except MemoryStoreUnreadable as e:
            logger.error("Refusing to dedupe memories, store unreadable: %s", e)
            return {"error": "Memory store is temporarily unreadable — nothing was changed."}
        run = None
        try:
            run = memory_dedupe.record_run(owner, report)
        except Exception:
            logger.warning("Memory dedupe: run not recorded in Activity", exc_info=True)
        extra = "; ".join(x for x in (report.get("note"), memory_dedupe.coverage(report)
                                      if report.get("mode") != "text" else "") if x)
        note = f" ({extra})" if extra else ""
        out = []
        for g in report["merged"]:
            gone = "; ".join(f'"{r["text"]}"' for r in g["removed"])
            out.append(f'- kept "{g["kept"]["text"]}", merged {gone}')
        for c in report["conflicts"]:
            out.append(f'- conflict flagged for the user: "{c["a"]["text"]}" vs "{c["b"]["text"]}"')
        if report.get("failed"):
            warn = (f"Dedupe incomplete: the model check failed ({report['failed']}). Memories that say the "
                    "same thing in other words or another kind were not checked; say so to the user "
                    "instead of reporting that there are no duplicates.")
            body = ("\n" + "\n".join(out)) if out else "\nThe text match found nothing."
            return {"action": "dedupe", "incomplete": True, "job": report.get("job"),
                    "run_id": (run or {}).get("id"), "results": warn + note + body}
        if not out:
            return {"action": "dedupe", "results": f"No duplicate or conflicting memories found{note}."}
        head = f"Merged {report['removed']} duplicate memories" if report["removed"] else "Nothing merged"
        if report["conflicts"]:
            head += f", flagged {len(report['conflicts'])} conflict(s)"
        tail = ("\nThe user can undo it: Running > Activity (Memory Tidy run) or the Memory view."
                if report.get("job") else "")
        return {"action": "dedupe", "job": report.get("job"), "run_id": (run or {}).get("id"),
                "results": head + note + ":\n" + "\n".join(out) + tail}

    elif action == "edit":
        if len(lines) < 3:
            if len(lines) < 2 or not lines[1].strip():
                return {"error": missing_memory_id("edit", "", owner)}
            return {"error": "Edit needs line 2: memory_id, line 3: new text"}
        memory_id = lines[1].strip()
        new_text = lines[2].strip()
        if not memory_id:
            return {"error": missing_memory_id("edit", new_text, owner)}
        if not new_text:
            return {"error": "New text cannot be empty: text = the memory's whole new line"}

        memories = _memory_manager.load_all()
        m, err = _match_memory(memories, memory_id, owner, exact=_bound_to_record(bound))
        if err:
            return {"error": err}
        from src.memory.context import stamp_provenance, strip_rendered
        m["text"] = new_text = strip_rendered(new_text) or new_text
        m["timestamp"] = int(time.time())
        stamp_provenance(m)
        from src.memory.context import agent_source
        m["source"] = agent_source()
        full_id = m["id"]
        _memory_manager.save(memories)

        reindex_failed = ""
        if _memory_vector and hasattr(_memory_vector, 'healthy') and _memory_vector.healthy:
            try:
                _memory_vector.add(full_id, new_text)
            except Exception as exc:
                logger.warning("memory edit: vector re-index failed for %s: %s", full_id, exc)
                reindex_failed = type(exc).__name__

        def _told(result: dict) -> dict:
            if reindex_failed:
                from src.tools import outcome as _outcome
                _outcome.set_outcome(result, "partial", "saved; search index not updated")
                _outcome.add_note(result, "lost", f"vector re-index failed ({reindex_failed}); meaning search may "
                                                  "still find the old text until the next re-index")
            return result

        from src.vault import library
        placed = library.capture_rule(owner, m, _memory_manager)
        if placed:
            what = "Preference" if kind_of(m) == "pref" else "Rule"
            nudge = (". " + library.consolidate_text(placed["over"])) if placed.get("over") else ""
            return _told({"action": "edit", "memory_id": memory_id, "rule_page": placed["path"],
                          "results": f"{what} moved to {placed['path']} (always on): {new_text}{nudge}"})
        return _told({"action": "edit", "memory_id": memory_id,
                      "results": f"Memory updated: {new_text}"})

    elif action == "fold":
        from src.organise import fold as organise_fold
        from src.organise.memory_review import may_manage_memory
        if not may_manage_memory(owner):
            return {"error": "Your account may not change memories."}
        raw = lines[1] if len(lines) > 1 else ""
        ids = [x.strip().strip("[]").removeprefix("m:").strip() for x in re.split(r"[,\s]+", raw) if x.strip()]
        try:
            out = await organise_fold.run_now(owner, ids=ids or None, manager=_memory_manager, vector=_memory_vector)
        except Exception as e:
            logger.warning("manage_memory fold failed", exc_info=True)
            return {"error": f"Fold failed: {e}"}
        head = out["summary"]
        notes = [f"{out[k]} {w}" for k, w in (("stayed", "stayed atoms (no page fits yet)"),
                                               ("untrusted", "untrusted (wait for the user's trust)"),
                                               ("rejected", "refused by the checks"), ("skipped", "left for later"))
                 if out.get(k)]
        tail = "; ".join(notes)
        res = head + (f" ({tail})" if tail else "") + "."
        if out.get("conflicts"):
            res += " Conflicts wait for the user in the Memory window."
        if out.get("run_id"):
            res += " The user can undo it in Running > Activity."
        if out.get("errors"):
            res += " Problems: " + "; ".join(out["errors"][:3])
        return {"action": "fold", "run_id": out.get("run_id"), "results": res}

    elif action == "delete":
        from src.memory.context import memory_ref_id
        tokens = [memory_ref_id(t) for t in re.split(r"[,\s]+", lines[1] if len(lines) > 1 else "") if memory_ref_id(t)]
        if len(tokens) > 1:
            return await _memory_list_form(json.dumps({"action": "delete", "ids": tokens}), session_id, owner)
        memory_id = tokens[0] if tokens else ""
        if not memory_id:
            try:
                payload = json.loads(content) if str(content or "").lstrip().startswith("{") else {}
            except ValueError:
                payload = {}
            return {"error": missing_memory_id("delete", memory_hint_text(lines, payload), owner)}

        memories = _memory_manager.load_all()
        m, err = _match_memory(memories, memory_id, owner, exact=_bound_to_record(bound))
        if err:
            from src.memory import trash as memory_trash
            from src.organise import fold as organise_fold
            try:
                row = organise_fold.find_folded(owner, memory_id)
                gone = memory_trash.trash_folded(owner, row["id"] if row else memory_id)
            except memory_trash.MemoryTrashError as e:
                return {"error": err if e.status == 404 else f"Folded memory not removed: {e}"}
            except Exception as e:
                return {"error": f"Folded memory not removed: {e}"}
            full_id = gone["entry"]["id"]
            try:
                from src.data import trash as trash_mod
                trash_mod.stamp(owner, "memories", full_id)
            except Exception:
                logger.debug("trash stamp failed", exc_info=True)
            still = "".join(f" Still mentioned on {x['path']} ({'its summary' if x['where'] == 'summary' else 'a was note'}"
                            f"): edit it there if it should go." for x in gone.get("leftovers") or [])
            where = gone.get("path") or "a page"
            return {"action": "delete", "memory_id": memory_id, "trash": {"source": "memories", "id": full_id},
                    "results": f"Memory '{memory_id}' was folded into {where}; its line left the page and the "
                               f"memory is in the Trash (restorable: restore puts the line back).{still}"}
        full_id = m["id"]
        memories = [x for x in memories if x.get("id") != full_id]
        _memory_manager.save(memories)
        trashed = None
        try:
            from src.memory import trash as memory_trash
            memory_trash.keep(m)
            trashed = {"source": "memories", "id": full_id}
        except Exception:
            logger.debug("deleted memory not kept in Trash", exc_info=True)

        if _memory_vector and full_id and hasattr(_memory_vector, 'healthy') and _memory_vector.healthy:
            try:
                _memory_vector.remove(full_id)
            except Exception:
                pass

        return {"action": "delete", "memory_id": memory_id,
                "results": f"Memory '{memory_id}' deleted (restorable from Trash)",
                **({"trash": trashed} if trashed else {})}

    elif action == "search":
        if len(lines) < 2:
            return {"error": "Search needs line 2: query"}
        query = lines[1].strip()
        live = [m for m in _memory_manager.load(owner=owner) if not m.get("archived")]
        folded = _folded_entries(owner)
        memories = live + folded
        by_id = _id_hits(query, memories)
        if by_id is not None:
            if not by_id:
                return {"results": f"No memory has the id {query}.", "memory_trusted_result": True}
            from src.memory.context import arms_tool_gate
            return {"results": "\n".join([f"Found {len(by_id)} memories by id:\n", *map(_tool_line, by_id)]),
                    "memory_trusted_result": not arms_tool_gate(by_id)}
        query_lower = query.lower()
        exact_results = [m for m in memories if query_lower in (m.get("text", "").lower())]

        # Exact marker: no fuzzy neighbours, never wrong target for destructive op.
        exact_marker_query = bool(
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{12,}", query)
        )
        if exact_results or exact_marker_query:
            vector_results = []
        else:
            vector_results = _memory_manager.get_relevant_memories(query, live, max_items=None,
                                                                   memory_vector=_memory_vector)
        seen = set()
        results = []
        for m in [*exact_results, *vector_results]:
            mid = m.get("id")
            if mid in seen:
                continue
            seen.add(mid)
            results.append(m)

        if not exact_results and not exact_marker_query:
            from src.memory.context import _content_tokens
            query_terms = set(_content_tokens(query))
            lexical = []
            for memory in memories:
                words = set(_content_tokens(memory.get("text") or ""))
                overlap = len(query_terms & words)
                if overlap:
                    lexical.append((overlap, memory))
            for _, memory in sorted(lexical, key=lambda item: (-item[0], str(item[1].get("id", "")))):
                mid = memory.get("id")
                if mid in seen:
                    continue
                seen.add(mid)
                results.append(memory)

        if not results:
            return {"results": f"No memories found matching '{query}'.", "memory_trusted_result": True}
        if not exact_marker_query:
            from src.memory.context import rank_hits
            results = rank_hits(query, results, memories, memory_vector=_memory_vector)
        total = len(results)
        if limit:
            results = results[:limit]
        result_lines = [f"Found {total} matching memories" + (f" (showing the best {len(results)}; limit=0 lists all)"
                                                             if len(results) < total else "") + ":\n"]
        for m in results:
            result_lines.append(_tool_line(m))
        from src.memory.context import arms_tool_gate
        return {"results": "\n".join(result_lines), "memory_trusted_result": not arms_tool_gate(results)}

    else:
        return invalid_args(f"Unknown action '{action}'. Use: list, add, edit, delete, search, dedupe, fold")


UI_CONTROL_NO_CHANGE_ACTIONS = frozenset({"open_panel", "get_theme", "get_toggles"})


def ui_control_changes_nothing(content: Any) -> bool:
    """ui_control call that only opens / reads; plan-first doesn't hold it."""
    text = str(content or "").strip()
    if text.startswith("{"):
        try:
            action = str((json.loads(text) or {}).get("action") or "")
        except (TypeError, ValueError, AttributeError):
            return False
    else:
        action = (text.split(None, 1) or [""])[0]
    return action.strip().lower() in UI_CONTROL_NO_CHANGE_ACTIONS


async def do_ui_control(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """Window / toggle / theme / layout results arm nothing; ``switch_model`` stays outside."""
    result = await _ui_control(content, session_id=session_id, owner=owner)
    action = (str(content or "").strip().split(None, 1) or [""])[0].lower()
    if (isinstance(result, dict) and not result.get("error")
            and "switch_model" not in (action, result.get("ui_event"))):
        result.setdefault("exit_code", 0)
        result["own_data_result"] = True
    return result


async def _ui_control(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """Control frontend UI: toggle, switch_model, themes, layout, open_panel, get_toggles."""
    lines = content.strip().split("\n")
    if not lines:
        return invalid_args("No action specified")

    theme_args = None
    if content.lstrip().startswith('{'):
        import json
        try:
            theme_args = json.loads(content)
        except ValueError:
            return invalid_args("Invalid UI action JSON.")
        if not isinstance(theme_args, dict) or theme_args.get('action') != 'create_theme':
            return invalid_args("Structured UI action must be create_theme.")
        lines = ['create_theme']
    parts = lines[0].strip().split(None, 2)
    action = parts[0].lower()

    if action == "toggle":
        if len(parts) < 3:
            return {"error": "toggle needs: toggle <name> <on|off>"}
        toggle_name = parts[1].lower()
        state = parts[2].lower() in ("on", "true", "1", "yes", "enable", "enabled")
        _toggle_aliases = {
            "shell": "bash",
            "terminal": "bash",
            "search": "web",
            "websearch": "web",
            "web_search": "web",
        }
        toggle_name = _toggle_aliases.get(toggle_name, toggle_name)
        if toggle_name in ("incognito", "private", "nobody"):
            return {"error": "A chat can't be made private from inside: the user opens a new private chat with the "
                             "Nobody button on the start page."}
        valid_toggles = {"web", "bash"}
        if toggle_name not in valid_toggles:
            return {"error": f"Unknown toggle '{toggle_name}'. Valid: {', '.join(sorted(valid_toggles))}"}
        return {
            "ui_event": "toggle",
            "toggle_name": toggle_name,
            "state": state,
            "results": f"Toggle '{toggle_name}' set to {'on' if state else 'off'}",
        }

    elif action == "switch_model":
        model_spec = " ".join(parts[1:]) if len(parts) > 1 else ""
        if not model_spec:
            model_spec = lines[1].strip() if len(lines) > 1 else ""
        if not model_spec:
            return {"error": "switch_model needs a model name"}

        try:
            url, model_id, headers = await asyncio.to_thread(model_resolve.resolve_model, model_spec, owner=owner)
        except ValueError as e:
            return {"error": str(e)}

        if session_id and _session_manager:
            from core.database import SessionLocal as SL2, Session as DbSess2
            db2 = SL2()
            try:
                db_s = db2.query(DbSess2).filter(DbSess2.id == session_id).first()
                if db_s:
                    db_s.endpoint_url = url
                    db_s.model = model_id
                    db2.commit()
            finally:
                db2.close()

            sess = _session_manager.get_session(session_id)
            if sess:
                sess.endpoint_url = url
                sess.model = model_id
                if headers:
                    sess.headers = headers

        return {
            "ui_event": "switch_model",
            "model": model_id,
            "endpoint_url": url,
            "results": f"Model switched to '{model_id}'",
        }

    elif action == "set_theme":
        from src.ui.theme_palette import preset_slug
        theme_name = preset_slug(content.strip().partition(' ')[2])
        from src.ui.theme_palette import THEME_PRESETS
        known_presets = THEME_PRESETS
        custom_themes = {}
        try:
            from src.settings.routes.prefs import _load_for_user
            custom_themes = _load_for_user(owner).get("custom-themes", {}) or {}
        except Exception:
            pass
        all_known = set(known_presets) | set(custom_themes.keys())
        if theme_name not in all_known:
            custom_label = f" | Custom: {', '.join(sorted(custom_themes.keys()))}" if custom_themes else ""
            return {"error": f"Unknown theme '{theme_name}'. Available: {', '.join(sorted(known_presets))}{custom_label}"}
        try:
            from src.settings.routes.prefs import PREFS_LOCK, _load_for_user, _save_for_user
            with PREFS_LOCK:  # No lost prefs write
                prefs = _load_for_user(owner)
                previous = prefs.get("theme") if isinstance(prefs.get("theme"), dict) else {}
                stored = {"name": theme_name}
                if previous.get("name") == theme_name and isinstance(previous.get("colors"), dict):
                    stored["colors"] = previous["colors"]
                elif isinstance(custom_themes.get(theme_name), dict):
                    stored["colors"] = custom_themes[theme_name]
                theme_source = custom_themes.get(theme_name)
                if not theme_source and previous.get('name') == theme_name:
                    theme_source = previous
                if isinstance(theme_source, dict):
                    stored.update({k: v for k, v in theme_source.items() if k.startswith('bgEffect') or k in ('bgPattern', 'frosted')})
                prefs["theme"] = stored
                _save_for_user(owner, prefs)
        except Exception:
            pass
        return {
            "ui_event": "set_theme",
            "theme_name": theme_name,
            "results": f"Theme changed to '{theme_name}'",
        }

    elif action == "create_theme":
        import shlex
        try:
            if theme_args is not None:
                from src.ui.theme_palette import normalize_theme_colors
                palette = normalize_theme_colors(theme_args.get('colors'))
                theme_name = theme_args.get('name')
                if not isinstance(theme_name, str) or not theme_name.strip():
                    return {"error": "name must be a nonempty theme name."}
                base = ('bg', 'fg', 'panel', 'border', 'accent')
                parts = ['create_theme', theme_name.strip(), *(palette[k] for k in base)]
                parts.extend(f'{k}={v}' for k, v in palette.items() if k not in base)
                from src.ui.theme_palette import normalize_theme_background
                background = normalize_theme_background(theme_args.get('background'), palette['accent'])
                parts.extend(f'{k}={v}' for k, v in background.items())
            else:
                parts = shlex.split(content.strip())
        except ValueError as exc:
            return {"error": f"Invalid theme arguments: {exc}"}
        if len(parts) < 7:
            return {"error": "create_theme needs: create_theme <name> <bg> <fg> <panel> <border> <accent> (all hex colors). Optional advanced color key=value pairs (userBubbleBg, aiBubbleBg, bubbleBorder, sectionAccent, brandColor, inputBg, inputBorder, sendBtnBg, sendBtnHover, codeBg, codeFg, toggleBg, toggleActive, accentPrimary, accentError). Optional background EFFECTS: bgPattern=<none|dots|synapse|rain|constellations|perlin-flow|petals|sparkles|embers>, bgEffectColor=#RRGGBB, bgEffectIntensity=<num e.g. 1>, bgEffectSize=<num e.g. 1>, frosted=true|false"}
        colors = {"bg": parts[2], "fg": parts[3], "panel": parts[4], "border": parts[5], "red": parts[6]}
        import re as _re
        for k, v in colors.items():
            if not _re.match(r'^#[0-9a-fA-F]{6}$', v):
                return {"error": f"Invalid hex color for {k}: '{v}'. Use format #RRGGBB"}
        adv_keys = {
            "userBubbleBg", "aiBubbleBg", "bubbleBorder",
            "sectionAccent", "brandColor", "inputBg", "inputBorder",
            "sendBtnBg", "sendBtnHover", "codeBg", "codeFg",
            "toggleBg", "toggleActive", "accentPrimary", "accentError",
        }
        advanced = {}
        _BG_PATTERNS = {"none", "dots", "synapse", "rain", "constellations",
                        "perlin-flow", "petals", "sparkles", "embers",
                        "starfield-depth", "ascii-fireflies"}
        bg = {}
        for part in parts[7:]:
            if "=" not in part:
                continue
            ak, av = part.split("=", 1)
            if ak in adv_keys:
                if not _re.match(r'^#[0-9a-fA-F]{6}$', av):
                    return {"error": f"Invalid hex color for advanced key {ak}: '{av}'. Use format #RRGGBB"}
                advanced[ak] = av
            elif ak == "bgPattern":
                if av not in _BG_PATTERNS:
                    return {"error": f"Invalid bgPattern '{av}'. Use one of: {', '.join(sorted(_BG_PATTERNS))}"}
                bg["pattern"] = av
            elif ak == "bgEffectColor":
                if not _re.match(r'^#[0-9a-fA-F]{6}$', av):
                    return {"error": f"Invalid hex color for bgEffectColor: '{av}'. Use format #RRGGBB"}
                bg["effectColor"] = av
            elif ak in ("bgEffectIntensity", "bgEffectSize", "bgEffectSpeed"):
                try:
                    bg[ak[2].lower() + ak[3:]] = float(av)
                except ValueError:
                    return {"error": f"Invalid number for {ak}: '{av}'"}
            elif ak == "frosted":
                bg["frosted"] = av.lower() in ("true", "1", "yes", "on")
        if advanced:
            colors["advanced"] = advanced
        from src.ui.theme_palette import MAX_PRESETS, new_preset_id, unique_preset_name
        try:
            from src.settings.routes.prefs import PREFS_LOCK, _load_for_user, _save_for_user
            with PREFS_LOCK:  # No lost prefs write
                prefs = _load_for_user(owner)
                custom_themes = prefs.get("custom-themes")
                custom_themes = dict(custom_themes) if isinstance(custom_themes, dict) else {}
                if len(custom_themes) >= MAX_PRESETS:
                    return {"error": f"Preset limit ({MAX_PRESETS}) reached. Ask the user to delete a preset in the Theme window first."}
                name = unique_preset_name(parts[1], custom_themes)
                preset_id = new_preset_id()
                custom_themes[name] = {**colors, "id": preset_id}
                prefs["custom-themes"] = custom_themes
                prefs["theme"] = {"name": name, "colors": dict(colors)}
                for key, value in bg.items():
                    stored_key = 'frosted' if key == 'frosted' else 'bg' + key[0].upper() + key[1:]
                    custom_themes[name][stored_key] = value
                    prefs['theme'][stored_key] = value
                _save_for_user(owner, prefs)
        except Exception:
            return {"error": "Could not save the theme. No theme change was applied; retry when preferences storage is available."}
        return {
            "ui_event": "create_theme",
            "theme_name": name,
            "preset_id": preset_id,
            "colors": colors,
            "bg": bg or None,
            "results": f"Custom theme '{name}' created and applied"
                       + (f" with {len(advanced)} advanced overrides" if advanced else "")
                       + (f" + background effect ({bg.get('pattern', 'frosted' if bg.get('frosted') else 'custom')})" if bg else ""),
        }

    elif action == "highlight":
        selector = parts[1] if len(parts) > 1 else ""
        label = " ".join(parts[2:]) if len(parts) > 2 else ""
        if not selector:
            return {"error": "highlight needs: highlight <css-selector> [label]"}
        return {
            "ui_event": "highlight",
            "selector": selector,
            "label": label,
            "results": f"Highlighting '{selector}'",
        }

    elif action == "clear_highlight":
        return {
            "ui_event": "clear_highlight",
            "results": "Highlights cleared",
        }

    elif action == "open_panel":
        panel = parts[1].lower() if len(parts) > 1 else ""
        view = ""
        view_label = ""
        target_date = ""
        target = _open_panel_target(panel)
        if not target:
            return {"error": f"Unknown panel '{panel}'. Valid: {', '.join(_open_panel_names())}."}
        if target == "library":
            requested_view = (parts[2].split() or [""])[0].lower() if len(parts) > 2 else ""
            view = requested_view if requested_view in _LIBRARY_VIEWS else "wiki"
            view_label = view.capitalize()
        if target == "tasks":
            requested_view = (parts[2].split() or [""])[0].lower() if len(parts) > 2 else ""
            if requested_view in _TASKS_VIEWS:
                view = requested_view
                view_label = view.capitalize()
        if target == "calendar":
            view_words = {"day", "week", "month", "year", "agenda"}
            tail_text = ""
            if len(parts) > 2:
                tail_text = parts[2]
            if len(lines) > 1:
                tail_text = " ".join(p for p in [tail_text, " ".join(line.strip() for line in lines[1:] if line.strip())] if p)
            tail = [p.strip().lower() for p in tail_text.split() if p.strip()]
            for i, token in enumerate(tail):
                if token in view_words:
                    view = token
                    target_date = " ".join(t for t in tail[i + 1:] if t != "view").strip()
                    break
            if not view and tail and tail[0] in view_words:
                view = tail[0]
                target_date = " ".join(tail[1:]).strip()
        payload = {
            "ui_event": "open_panel",
            "panel": target,
            "results": f"Opening {target} panel",
        }
        if panel != target:
            payload["requested_panel"] = panel
        if view:
            payload["view"] = view
            if view_label:
                payload["view_label"] = view_label
            payload["results"] = f"Opening {target} panel in {view_label or view} view"
        if target_date:
            payload["target_date"] = target_date
        return payload

    elif action == "get_theme":
        from src.ui.theme_palette import BACKGROUND_PATTERNS, THEME_PRESETS
        prefs = {}
        try:
            from src.settings.routes.prefs import _load_for_user
            prefs = _load_for_user(owner)
            saved = prefs.get("theme")
        except Exception:
            saved = None
        available = {'presets': list(THEME_PRESETS),
                     'custom_themes': sorted((prefs.get('custom-themes') or {}).keys()),
                     'background_patterns': list(BACKGROUND_PATTERNS)}
        name = str(saved.get("name") or "").strip() if isinstance(saved, dict) else ""
        if not name:
            return {
                "results": "The current client theme has not been synchronized to the server.",
                "theme_known": False,
                **available,
            }
        return {
            "results": f"Current theme: {name}",
            "current_theme": name,
            "theme_known": True,
            'colors': saved.get('colors'),
            'background': {k: v for k, v in saved.items() if k.startswith('bg') or k == 'frosted'},
            **available,
        }

    elif action == "set_layout":
        from src.constants import LAYOUT_PRESET_IDS, LAYOUT_PRESETS_PREF_KEY
        from src.ui.layout_presets import saved_names
        wanted = " ".join(content.strip().split()[1:]).strip()
        saved = []
        try:
            from src.settings.routes.prefs import _load_for_user
            saved = saved_names(_load_for_user(owner).get(LAYOUT_PRESETS_PREF_KEY))
        except Exception:
            saved = []
        match = next((p for p in LAYOUT_PRESET_IDS if p == wanted.lower()), None) \
            or next((n for n in saved if n.lower() == wanted.lower()), None)
        if not match:
            saved_label = f" | Saved: {', '.join(saved)}" if saved else ""
            return {"error": f"Unknown layout '{wanted}'. Presets: {', '.join(LAYOUT_PRESET_IDS)}{saved_label}"}
        return {
            "ui_event": "set_layout",
            "layout_name": match,
            "results": f"Layout changed to '{match}' (Undo in the toast)",
        }

    elif action == "get_toggles":
        return {
            "results": (
                "Toggle states are managed client-side in localStorage. "
                "Available toggles: web, bash. "
                "Use 'toggle <name> <on|off>' to change them."
            )
        }

    else:
        return invalid_args(f"Unknown action '{action}'. Use: toggle, switch_model, set_theme, create_theme, get_theme, set_layout, highlight, clear_highlight, get_toggles")


async def do_generate_image(content: str, session_id: Optional[str] = None, owner: Optional[str] = None) -> Dict:
    """Generate image. Lines: prompt, model (auto), size, quality."""
    import base64
    import httpx
    import os
    from src.trust.url_safety import result_url_ok

    if content.lstrip().startswith('{'):
        try:
            args = json.loads(content)
        except (TypeError, ValueError):
            return {"error": "Image arguments must be a JSON object"}
        if not isinstance(args, dict):
            return {"error": "Image arguments must be a JSON object"}
        prompt = str(args.get('prompt') or '').strip()
        model_spec = str(args.get('model') or '').strip()
        size = str(args.get('size') or '1024x1024')
        quality = str(args.get('quality') or '')
        image_style = str(args.get('style') or '').strip().lower()
        image_seed = args.get('seed')
    else:
        image_style, image_seed = "", None
        lines = content.strip().split("\n")
        prompt = lines[0].strip() if lines else ""
        model_spec = lines[1].strip() if len(lines) > 1 and lines[1].strip() else ""
        size = lines[2].strip() if len(lines) > 2 and lines[2].strip() else "1024x1024"
        quality = lines[3].strip() if len(lines) > 3 and lines[3].strip() else ""

    if not prompt:
        return {"error": "Image prompt is required (line 1)"}

    try:
        from src.settings.store import load_settings
        _settings = load_settings()
    except Exception:
        _settings = {}

    if not _settings.get("image_gen_enabled", False):
        return {"error": "Image generation is disabled by the administrator."}

    _image_role = None
    if not model_spec:
        model_spec = _settings.get("image_model", "")
        from src.models.endpoints import resolve_role_route
        _image_role = resolve_role_route("image", owner=owner)
    quality = quality or _settings.get("image_quality") or "medium"

    if not model_spec:
        for candidate in ("gpt-image-1.5", "gpt-image-1", "dall-e-3"):
            try:
                await asyncio.to_thread(model_resolve.resolve_model, candidate, owner=owner)
                model_spec = candidate
                break
            except ValueError:
                continue
        if not model_spec:
            try:
                from core.database import SessionLocal, ModelEndpoint
                from core.deps import owner_filter
                import httpx as _req
                with SessionLocal() as _idb:
                    _img_q = _idb.query(ModelEndpoint).filter(
                        ModelEndpoint.is_enabled == True,
                        ModelEndpoint.model_type == "image",
                    )
                    if owner:
                        _img_q = owner_filter(_img_q, ModelEndpoint, owner)
                    _img_eps = _img_q.all()
                    for _iep in _img_eps:
                        _ibase = _iep.base_url.rstrip("/")
                        if not _ibase.endswith("/v1"):
                            _ibase += "/v1"
                        try:
                            _r = _req.get(_ibase + "/models", timeout=3)
                            _r.raise_for_status()
                            _data = _r.json()
                            _ditems = _data if isinstance(_data, list) else (_data.get("data") or [])
                            _mids = [m.get("id") for m in _ditems if isinstance(m, dict) and m.get("id")]
                            if _mids:
                                model_spec = _mids[0]
                                break
                        except Exception:
                            continue
            except Exception:
                pass
        if not model_spec:
            return {"error": "No image model found. Configure one in Admin → Image Generation."}

    async def _resolve_image_model(model_name: str):
        def _call():
            try:
                return model_resolve.resolve_model(model_name, owner=owner, model_type="image")
            except TypeError as exc:
                if "model_type" not in str(exc):
                    raise
                return model_resolve.resolve_model(model_name, owner=owner)
        return await asyncio.to_thread(_call)

    try:
        try:
            if _image_role:
                url, model_id, headers = _image_role
            else:
                url, model_id, headers = await _resolve_image_model(model_spec)
        except ValueError:
            _lower_model_spec = model_spec.lower()
            if not (
                any(_name in _lower_model_spec for _name in ("gpt-image", "dall-e"))
                or looks_like_image_generation_model(_lower_model_spec)
            ):
                raise
            url, model_id, headers = await asyncio.to_thread(model_resolve.resolve_model, model_spec, owner=owner)
    except ValueError:
        return {"error": f"No endpoint found with image model '{model_spec}'. "
                "Configure an OpenAI-compatible endpoint with image generation support."}

    _model_leaf = model_id_leaf(model_id)
    is_gpt_image = _model_leaf.startswith("gpt-image") or (_model_leaf.startswith("gpt-") and "-image" in _model_leaf)
    is_dalle = _model_leaf.startswith("dall-e")
    is_local_diffusion = not is_gpt_image and not is_dalle

    base_url = url.replace("/chat/completions", "").replace("/v1/messages", "").rstrip("/")
    images_url = base_url + "/images/generations"
    from src.models.capability_readers.base import detect_vendor
    if detect_vendor(url) == "openrouter":
        images_url = base_url + "/images"

    valid_gpt_sizes = {"1024x1024", "1024x1536", "1536x1024", "auto"}
    valid_dalle3_sizes = {"1024x1024", "1024x1792", "1792x1024"}
    if is_gpt_image and size not in valid_gpt_sizes:
        size = "1024x1024"
    elif is_dalle and size not in valid_dalle3_sizes:
        size = "1024x1024"

    payload = {
        "model": model_id,
        "prompt": prompt,
        "n": 1,
        "size": size,
    }

    if is_gpt_image or is_local_diffusion:
        if quality in ("low", "medium", "high", "auto"):
            payload["quality"] = quality
        else:
            payload["quality"] = "medium"

    if is_dalle and _model_leaf.startswith("dall-e-3") and image_style in ("vivid", "natural"):
        payload["style"] = image_style
    if is_local_diffusion and image_seed not in (None, ""):
        try:
            payload["seed"] = int(image_seed)
        except (TypeError, ValueError):
            pass

    logger.info(f"Image generation: model={model_id}, size={size}, quality={quality}, prompt={prompt[:80]}")

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=30.0, read=300.0, write=30.0, pool=30.0)) as client:
            resp = await client.post(images_url, json=payload, headers=headers)

            if resp.status_code != 200:
                error_text = resp.text[:500]
                try:
                    err_json = resp.json()
                    error_text = err_json.get("error", {}).get("message", error_text) if isinstance(err_json.get("error"), dict) else str(err_json.get("error", error_text))
                except Exception:
                    pass
                return {
                    "error": f"Image generation failed ({resp.status_code}): {error_text}",
                    "untrusted_content": True,
                }

            data = resp.json()
            images = data.get("data", [])
            if not images:
                return {"error": "No images returned from API"}

            img = images[0]
            image_url = None
            image_id = None

            vault_path = None

            async def _store(image_bytes: bytes) -> Dict[str, Any]:
                from src.vault import gallery as vault_gallery
                from src.gallery import image_worker
                image_bytes, ext = await asyncio.to_thread(image_worker.model_output, image_bytes, "png")
                return await asyncio.to_thread(
                    vault_gallery.store_chat_image, owner, image_bytes, ext, prompt=prompt,
                    model=model_id, size=size, quality=payload.get("quality", "medium"), session_id=session_id)

            if img.get("b64_json"):
                stored = await _store(base64.b64decode(img.get("b64_json")))
                image_url, image_id, vault_path = stored["image_url"], stored["image_id"], stored["vault_path"]

            elif img.get("url"):
                result_url = img["url"]
                ok, reason = result_url_ok(
                    result_url, endpoint_url=images_url,
                    block_private=os.getenv("IMAGE_BLOCK_PRIVATE_IPS", "false").lower() == "true",
                )
                if not ok:
                    return {"error": f"Image API returned unsafe image URL: {reason}"}
                try:
                    dl_resp = httpx.get(result_url, timeout=60)
                except Exception as _dl_e:
                    return {"error": f"Could not download the generated image: {_dl_e}"}
                if dl_resp.status_code != 200:
                    return {"error": f"Could not download the generated image ({dl_resp.status_code})"}
                stored = await _store(dl_resp.content)
                image_url, image_id, vault_path = stored["image_url"], stored["image_id"], stored["vault_path"]
            else:
                return {"error": "Image API returned unexpected format (no b64_json or url)"}

            return {
                "results": f"Generated image for: {prompt[:100]}",
                "image_url": image_url,
                "image_id": image_id,
                "vault_path": vault_path,
                "image_prompt": prompt,
                "image_model": model_id,
                "image_size": size,
                "image_quality": payload.get("quality", "medium"),
            }

    except httpx.TimeoutException:
        return {"error": "Image generation timed out (300s). The model may be overloaded — try again or use quality=low."}
    except Exception as e:
        return {
            "error": f"Image generation error: {str(e)}",
            "untrusted_content": True,
        }


async def do_edit_image(
    prompt: str,
    image_path: str,
    model_spec: str = "",
    session_id: Optional[str] = None,
    owner: Optional[str] = None,
    size: str = "auto",
    quality: str = "",
    progress_callback: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
) -> Dict:
    """Edit uploaded image via configured image endpoint."""
    import base64
    import httpx
    import mimetypes
    import os
    from pathlib import Path
    from src.trust.url_safety import result_url_ok

    prompt = (prompt or "").strip()
    if not prompt:
        return {"error": "Image edit prompt is required"}
    path = Path(image_path)
    if not path.exists() or not path.is_file():
        return {"error": "Attached image file was not found"}

    try:
        from src.settings.store import load_settings
        _settings = load_settings()
    except Exception:
        _settings = {}

    _image_role = None
    if not model_spec:
        model_spec = _settings.get("image_model", "")
        from src.models.endpoints import resolve_role_route
        _image_role = resolve_role_route("image", owner=owner)
    quality = quality or _settings.get("image_quality") or "medium"
    if not model_spec:
        return {"error": "No image model selected for image editing"}

    def _call():
        try:
            return model_resolve.resolve_model(model_spec, owner=owner, model_type="image")
        except TypeError as exc:
            if "model_type" not in str(exc):
                raise
            return model_resolve.resolve_model(model_spec, owner=owner)

    if _image_role:
        url, model_id, headers = _image_role
    else:
        try:
            try:
                url, model_id, headers = await asyncio.to_thread(_call)
            except ValueError:
                url, model_id, headers = await asyncio.to_thread(model_resolve.resolve_model, model_spec, owner=owner)
        except ValueError:
            return {"error": f"No endpoint found with image model '{model_spec}'."}

    if not size or size == "auto":
        from PIL import Image
        from src.models.image_model_ids import image_edit_size
        try:
            with Image.open(path) as source:
                width, height = source.size
                if source.getexif().get(274) in {5, 6, 7, 8}:
                    width, height = height, width
            size = image_edit_size(model_id, width, height)
        except (OSError, ValueError, Image.DecompressionBombError):
            return {"error": "Could not read the attached image dimensions. Try a PNG, JPEG, or WebP image."}

    base_url = url.replace("/chat/completions", "").replace("/v1/messages", "").rstrip("/")
    edits_url = base_url + "/images/edits"
    from src.models.capability_readers.base import detect_vendor
    is_openrouter = detect_vendor(url) == "openrouter"
    mime = mimetypes.guess_type(str(path))[0] or "image/png"
    payload = {
        "model": model_id,
        "prompt": prompt,
        "n": "1",
        "size": size,
        "quality": quality if quality in ("low", "medium", "high", "auto") else "medium",
        "response_format": "b64_json",
    }
    request_id = uuid.uuid4().hex
    payload["request_id"] = request_id

    logger.info("Image edit: model=%s, size=%s, quality=%s, image=%s, prompt=%s", model_id, size, quality, path.name, prompt[:80])

    def _save_image_bytes(image_bytes: bytes, suffix: str = ".png") -> tuple[str, str]:
        nonlocal size
        from io import BytesIO
        from PIL import Image
        from src.vault import gallery as vault_gallery
        from src.gallery import image_worker
        with Image.open(BytesIO(image_bytes)) as output:
            size = f"{output.width}x{output.height}"
        image_bytes, suffix = image_worker.model_output(image_bytes, suffix)
        stored = vault_gallery.store_chat_image(
            owner, image_bytes, suffix, prompt=prompt, model=model_id, size=size,
            quality=payload.get("quality", "medium"), session_id=session_id)
        return stored["image_url"], stored["image_id"]

    async def _try_local_img2img_fallback(client: httpx.AsyncClient) -> Optional[Dict[str, Any]]:
        """Try local diffusion img2img endpoint (no multipart /images/edits)."""
        harmonize_url = base_url + "/images/harmonize"
        try:
            image_bytes = path.read_bytes()
            image_b64 = base64.b64encode(image_bytes).decode()
            fallback_payload = {
                "image": image_b64,
                "prompt": prompt,
                "strength": 0.35,
                "steps": 0,
                "max_side": 1024,
            }
            if progress_callback:
                await progress_callback({
                    "status": "running",
                    "message": "Trying image-to-image fallback",
                    "step": 0,
                    "total": 0,
                })
            fallback_resp = await client.post(harmonize_url, json=fallback_payload, headers=headers)
            if fallback_resp.status_code == 404:
                return None
            if fallback_resp.status_code != 200:
                error_text = fallback_resp.text[:500]
                try:
                    err_json = fallback_resp.json()
                    error_text = err_json.get("detail") or err_json.get("error") or error_text
                except Exception:
                    pass
                return {
                    "error": f"Image edit fallback failed ({fallback_resp.status_code}): {error_text}",
                    "untrusted_content": True,
                }
            fallback_data = fallback_resp.json()
            image_b64 = fallback_data.get("image")
            if not image_b64:
                return {"error": "Image edit fallback returned no image"}
            image_url, image_id = _save_image_bytes(base64.b64decode(image_b64))
            return {
                "results": f"Edited image for: {prompt[:100]}",
                "image_url": image_url,
                "image_id": image_id,
                "image_prompt": prompt,
                "image_model": model_id,
                "image_size": size,
                "image_quality": payload.get("quality", "medium"),
                "edit_route": "img2img",
            }
        except httpx.TimeoutException:
            return {"error": "Image edit fallback timed out. The model may still be loading or overloaded."}
        except Exception as fallback_error:
            logger.warning("Image edit fallback failed: %s", fallback_error)
            return {"error": f"Image edit fallback error: {fallback_error}"}

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=30.0, read=600.0, write=60.0, pool=30.0)) as client:
            progress_task = None
            if progress_callback and not is_openrouter:
                progress_url = base_url + f"/images/progress/{request_id}"

                async def _poll_progress():
                    last_sig = None
                    while True:
                        try:
                            pr = await client.get(progress_url, headers=headers, timeout=5.0)
                            if pr.status_code == 404:
                                return
                            if pr.status_code == 200:
                                data = pr.json()
                                sig = (data.get("status"), data.get("step"), data.get("total"), data.get("percent"))
                                if sig != last_sig:
                                    last_sig = sig
                                    await progress_callback(data)
                                if data.get("status") in {"done", "error"}:
                                    return
                        except Exception:
                            return
                        await asyncio.sleep(1)

                progress_task = asyncio.create_task(_poll_progress())
            try:
                if is_openrouter:
                    image_b64 = base64.b64encode(path.read_bytes()).decode("ascii")
                    edit_payload = {
                        "model": model_id,
                        "prompt": prompt,
                        "n": 1,
                        "size": size,
                        "quality": payload["quality"],
                        "output_format": "png",
                        "input_references": [{
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime};base64,{image_b64}"},
                        }],
                    }
                    resp = await client.post(base_url + "/images", json=edit_payload, headers=headers)
                else:
                    with path.open("rb") as f:
                        files = {"image": (path.name, f, mime)}
                        resp = await client.post(edits_url, data=payload, files=files, headers=headers)
            finally:
                if progress_task:
                    progress_task.cancel()
                    try:
                        await progress_task
                    except asyncio.CancelledError:
                        pass

            if resp.status_code != 200:
                error_text = resp.text[:500]
                try:
                    err_json = resp.json()
                    err = err_json.get("error")
                    error_text = (
                        err.get("message", error_text)
                        if isinstance(err, dict)
                        else str(err or err_json.get("detail") or error_text)
                    )
                except Exception:
                    pass
                if not is_openrouter and resp.status_code in (400, 404, 405, 422):
                    fallback = await _try_local_img2img_fallback(client)
                    if fallback:
                        return fallback
                    if resp.status_code == 404:
                        return {
                            "error": (
                                f"The configured endpoint returned 404 for image editing with '{model_id}'. "
                                "Use it without an attached image for text-to-image generation, or serve an edit/img2img "
                                "model for attached-image prompts."
                            )
                        }
                return {
                    "error": f"Image edit failed ({resp.status_code}): {error_text}",
                    "untrusted_content": True,
                }

            data = resp.json()
            images = data.get("data", [])
            if not images:
                return {"error": "No image returned from edit API"}

            img = images[0]
            image_url = None
            image_id = None

            if img.get("b64_json"):
                image_url, image_id = _save_image_bytes(base64.b64decode(img.get("b64_json")))
            elif img.get("url"):
                result_url = img["url"]
                ok, reason = result_url_ok(
                    result_url, endpoint_url=edits_url,
                    block_private=os.getenv("IMAGE_BLOCK_PRIVATE_IPS", "false").lower() == "true",
                )
                if not ok:
                    return {"error": f"Image edit API returned unsafe image URL: {reason}"}
                dl_resp = httpx.get(result_url, timeout=60)
                if dl_resp.status_code != 200:
                    return {"error": f"Could not download edited image ({dl_resp.status_code})"}
                image_url, image_id = _save_image_bytes(dl_resp.content)
            else:
                return {"error": "Image edit API returned unexpected format (no b64_json or url)"}

            return {
                "results": f"Edited image for: {prompt[:100]}",
                "image_url": image_url,
                "image_id": image_id,
                "image_prompt": prompt,
                "image_model": model_id,
                "image_size": size,
                "image_quality": payload.get("quality", "medium"),
            }
    except httpx.TimeoutException:
        return {"error": "Image edit timed out. The model may still be loading or overloaded."}
    except Exception as e:
        return {
            "error": f"Image edit error: {str(e)}",
            "untrusted_content": True,
        }


async def dispatch_ai_tool(
    tool: str, content: str, session_id: Optional[str] = None, owner: Optional[str] = None
) -> Tuple[str, Dict]:
    """Dispatch AI interaction tool. Returns (description, result_dict)."""

    if tool == "manage_memory":
        action = content.split("\n")[0].strip()[:40]
        desc = f"manage_memory: {action}"
        result = await do_manage_memory(content, session_id, owner=owner)

    elif tool == "ui_control":
        action = content.split("\n")[0].strip()[:60]
        desc = f"ui_control: {action}"
        result = await do_ui_control(content, session_id, owner=owner)

    else:
        desc = f"unknown ai tool: {tool}"
        result = {"error": f"Unknown AI interaction tool: {tool}"}

    return desc, result
