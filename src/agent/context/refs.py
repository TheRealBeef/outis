"""user-attached chat references (``/attach`` chips).

Injected as one untrusted per-turn message, never persisted; pins ride every turn.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any, Optional

from src.constants import (
    CONTEXT_REF_CARRY_TURNS, CONTEXT_REF_CHAT_MESSAGES, CONTEXT_REF_FILE_SCAN, CONTEXT_REF_KINDS,
    CONTEXT_REF_MAX, CONTEXT_REF_MAX_CHARS, CONTEXT_REF_SEARCH_LIMIT, CONTEXT_REF_TOTAL_CHARS,
)

logger = logging.getLogger(__name__)

LABEL = "attached references"
KIND_LABEL = {"note": "Wiki page", "todo": "To-do", "doc": "Document", "chat": "Chat", "studio": "Studio item",
              "file": "File", "url": "Web page", "memory": "Memory", "workspace": "Workspace files",
              "point": "Pointed-out frame", "format": "Format"}
_NO_GATE_KINDS = ("workspace", "point")


def parse_refs(raw: Any) -> list[dict]:
    """Clean ``[{kind, id, label}]`` from request; bad rows dropped, deduped."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else []
        except ValueError:
            return []
    out, seen = [], set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "").strip()
        ref_id = str(item.get("id") or "").strip()[:2000]
        if kind not in CONTEXT_REF_KINDS or not ref_id or (kind, ref_id) in seen:
            continue
        seen.add((kind, ref_id))
        label = " ".join(str(item.get("label") or ref_id).split())[:200]
        out.append({"kind": kind, "id": ref_id, "label": label})
    return out[:CONTEXT_REF_MAX]


def carried_refs(sess: Any, current: list[dict], *, owner: Any = None, session_id: str = "") -> list[dict]:
    """``current`` + chat pins + recent turns' refs; deduped, max ``CONTEXT_REF_MAX``."""
    out = list(current)
    seen = {(r["kind"], r["id"]) for r in out}

    def _take(refs):
        for ref in refs:
            if (ref["kind"], ref["id"]) not in seen:
                seen.add((ref["kind"], ref["id"]))
                out.append(ref)

    if session_id:
        try:
            _take(get_pins(owner, session_id) or [])
        except Exception as exc:  # pin errors never fail turn
            logger.info("pinned refs of %s not read: %s", session_id, exc)
    turns = 0
    for msg in reversed(list(getattr(sess, "history", None) or [])):
        if (msg.get("role") if hasattr(msg, "get") else None) != "user":
            continue
        turns += 1
        if turns > CONTEXT_REF_CARRY_TURNS:
            break
        meta = msg.get("metadata") or {}
        _take(parse_refs(meta.get("refs") if isinstance(meta, dict) else None))
    return out[:CONTEXT_REF_MAX]


# ── pins (refs kept for whole chat) ───────────────────────────────────────

def get_pins(owner: Any, session_id: str) -> Optional[list[dict]]:
    """Owner's chat pins; None if no such chat."""
    from core.database import Session, SessionLocal
    with SessionLocal() as db:
        row = _owner_filter(db.query(Session), Session, owner).filter(Session.id == session_id).first()
        return parse_refs(row.ref_pins or "[]") if row else None


def set_pins(owner: Any, session_id: str, refs: Any) -> Optional[list[dict]]:
    """Replace chat pins; None if not owner's chat."""
    from core.database import Session, SessionLocal
    clean = parse_refs(refs)
    with SessionLocal() as db:
        row = _owner_filter(db.query(Session), Session, owner).filter(Session.id == session_id).first()
        if not row:
            return None
        row.ref_pins = json.dumps(clean) if clean else None
        db.commit()
        return clean


def _owner_filter(query, model, owner):
    return query.filter(model.owner == owner) if owner else query


def _ref_caps(window: int = 0) -> tuple[int, int]:
    """(per-ref, per-turn) char limits from Context settings."""
    try:
        from src.agent.context.settings import number
        one, total = number("context_ref_max_chars"), number("context_ref_total_chars")
    except Exception:
        one, total = CONTEXT_REF_MAX_CHARS, CONTEXT_REF_TOTAL_CHARS
    if one <= 0 or total <= 0:
        from src.tools import budget as tool_budget
        from src.constants import CONTEXT_REF_WINDOW_SHARE, TOOL_BUDGET_CHARS_PER_TOKEN
        window = int(window or 0) or tool_budget.active_window()
        if window > 0:
            share = int(window * TOOL_BUDGET_CHARS_PER_TOKEN * CONTEXT_REF_WINDOW_SHARE)
            auto_one = auto_total = share
        else:
            budget = tool_budget.current()
            auto_one, auto_total = budget.result_chars, budget.step_chars
        one = one if one > 0 else auto_one
        total = total if total > 0 else auto_total
    return one, max(one, total)


def _clip(text: str, limit: int | None = None) -> str:
    if limit is None:
        limit = _ref_caps()[0]
    text = str(text or "")
    return text if len(text) <= limit else text[:limit].rstrip() + "\n[... cut: the rest was not included]"


def workspace_for(owner: Any, requested: str = "", sess: Any = None) -> str:
    """Workspace for file refs; "" if none. Admin / single-user only."""
    from src.trust.security import owner_is_admin_or_single_user
    if not owner_is_admin_or_single_user(owner):
        return ""
    from src.tools.execution import vet_workspace
    from src.workspace.paths import backend_workspace_path
    for raw in (requested, getattr(sess, "cwd", None) or "", os.environ.get("OUTIS_WORKSPACE_DEFAULT", "")):
        raw = (raw or "").strip()
        if raw:
            vetted = vet_workspace(backend_workspace_path(raw) or raw)
            if vetted:
                return vetted
    return ""


# ── search (the picker) ───────────────────────────────────────────────────

def _search_db(owner: Any, kind: str, q: str) -> list[dict]:
    from core.database import ChatMessage, Document, Session, SessionLocal, TaskItem
    low = (q or "").strip().lower()
    limit = CONTEXT_REF_SEARCH_LIMIT
    with SessionLocal() as db:
        if kind == "note":
            from src.vault import notes as vault_notes
            rows = vault_notes.list_notes(owner if owner else vault_notes.ANY, archived=False)
            rows.sort(key=lambda n: n.updated_at.timestamp() if n.updated_at else 0, reverse=True)
            hits = [n for n in rows if not low or low in (n.title or "").lower() or low in (n.content or "").lower()]
            return [{"kind": kind, "id": n.id, "label": n.title or _first_line(n.content) or "Untitled page",
                     "detail": _first_line(n.content) if n.title else ""} for n in hits[:limit]]
        if kind == "memory":
            from src.vault import memories as vault_memories
            rows = [m for m in vault_memories.load(owner if owner else vault_memories.ANY) if not m.get("archived")]
            rows.reverse()
            hits = [m for m in rows if not low or low in (m.get("text") or "").lower()]
            return [{"kind": kind, "id": m["id"], "label": _first_line(m.get("text")) or "Memory",
                     "detail": m.get("category") or ""} for m in hits[:limit]]
        if kind == "todo":
            rows = _owner_filter(db.query(TaskItem), TaskItem, owner).filter(
                TaskItem.deleted_at.is_(None), TaskItem.draft_at.is_(None))
            rows = rows.order_by(TaskItem.status.asc(), TaskItem.updated_at.desc()).limit(3000).all()
            hits = [t for t in rows if not low or low in (t.title or "").lower() or low in (t.content or "").lower()]
            return [{"kind": kind, "id": t.id, "label": t.title or "Untitled",
                     "detail": "done" if t.status else ""} for t in hits[:limit]]
        if kind == "doc":
            rows = _owner_filter(db.query(Document), Document, owner).filter(Document.is_active.isnot(False))
            if low:
                from core.database import contains
                rows = rows.filter(contains(Document.title, low) | contains(Document.current_content, low))
            rows = rows.order_by(Document.updated_at.desc()).limit(limit).all()
            return [{"kind": kind, "id": d.id, "label": d.title or "Untitled", "detail": d.language or ""}
                    for d in rows]
        if kind == "chat":
            rows = _owner_filter(db.query(Session), Session, owner)
            if low:
                from core.database import contains
                rows = rows.filter(contains(Session.name, low))
            rows = rows.order_by(Session.updated_at.desc()).limit(limit).all()
            return [{"kind": kind, "id": s.id, "label": s.name or "Untitled chat",
                     "detail": "archived" if s.archived else "", "folder": s.folder or ""} for s in rows]
    return []


def _first_line(text: Any) -> str:
    for line in str(text or "").splitlines():
        if line.strip():
            return line.strip()[:120]
    return ""


def _search_files(workspace: str, q: str) -> list[dict]:
    if not workspace:
        return []
    low = (q or "").strip().lower()
    hits, walked = [], 0
    for root, dirs, files in os.walk(workspace):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__", "venv", ".venv"))
        for name in sorted(files):
            walked += 1
            if walked > CONTEXT_REF_FILE_SCAN or len(hits) >= CONTEXT_REF_SEARCH_LIMIT:
                return hits
            if name.startswith("."):
                continue
            rel = os.path.relpath(os.path.join(root, name), workspace)
            if not low or low in rel.lower():
                hits.append({"kind": "file", "id": rel, "label": rel, "detail": ""})
    return hits


async def search(owner: Any, kind: str, q: str = "", *, workspace: str = "", session_id: str = "") -> list[dict]:
    if kind == "format":
        from src.vault import formats as vault_formats
        return await asyncio.to_thread(vault_formats.ref_search, owner, q, session_id)
    if kind == "file":
        return await asyncio.to_thread(_search_files, workspace, q)
    if kind in ("note", "todo", "doc", "chat", "memory"):
        return await asyncio.to_thread(_search_db, owner, kind, q)
    return []


# ── read one reference ────────────────────────────────────────────────────

def _due_label(t: Any, owner: Any) -> str:
    """Due in the user's zone, zone named: all-day by the task's own zone."""
    from core import timefmt
    from src.settings.user_time import owner_zone_scope, timezone_label
    from src.tasks.store import day_of
    with owner_zone_scope(owner):
        zone = timefmt.user_zone()
        if t.all_day:
            day = day_of(t.due_at, all_day=True, tz_name=t.timezone, viewer_tz=zone)
            return f"{timefmt.label_date(day)} (all day)"
        local = timefmt.to_user(t.due_at, zone=zone)
        return f"{timefmt.label_dt(local)} ({timezone_label(local)})"


def _read_db(owner: Any, ref: dict) -> Optional[str]:
    from core.database import ChatMessage, Document, Session, SessionLocal, TaskItem
    kind, ref_id = ref["kind"], ref["id"]
    with SessionLocal() as db:
        if kind == "note":
            from src.vault import notes as vault_notes
            n = vault_notes.get_note(ref_id, owner if owner else vault_notes.ANY)
            if not n:
                return None
            body = n.content or ""
            try:
                items = json.loads(n.items) if n.items else []
            except ValueError:
                items = []
            body += "".join(f"\n- [{'x' if i.get('done') else ' '}] {i.get('text', '')}"
                            for i in items if isinstance(i, dict))
            return f"Note: {n.title or 'Untitled'}\n{body}".strip()
        if kind == "memory":
            from src.vault import memories as vault_memories
            for m in vault_memories.load(owner if owner else vault_memories.ANY):
                if m["id"] == ref_id:
                    return f"Saved memory ({m.get('kind') or 'fact'}): {m.get('text') or ''}".strip()
            return None
        if kind == "todo":
            t = (_owner_filter(db.query(TaskItem), TaskItem, owner)
                 .filter(TaskItem.id == ref_id, TaskItem.deleted_at.is_(None)).first())
            if not t:
                return None
            bits = [f"To-do: {t.title or 'Untitled'}", f"Status: {'done' if t.status else 'open'}"]
            if t.due_at:
                bits.append(f"Due: {_due_label(t, owner)}")
            for text in (t.content, t.desc):
                if text:
                    bits.append(text)
            if t.checklist:
                try:
                    bits += [f"- [{'x' if c.get('status') else ' '}] {c.get('title', '')}"
                             for c in json.loads(t.checklist) if isinstance(c, dict)]
                except ValueError:
                    pass
            return "\n".join(bits)
        if kind == "doc":
            d = _owner_filter(db.query(Document), Document, owner).filter(Document.id == ref_id).first()
            return f"Document: {d.title or 'Untitled'}\n{d.current_content or ''}" if d else None
        if kind == "chat":
            s = _owner_filter(db.query(Session), Session, owner).filter(Session.id == ref_id).first()
            if not s:
                return None
            msgs = (db.query(ChatMessage).filter(ChatMessage.session_id == ref_id)
                    .order_by(ChatMessage.timestamp.desc()).limit(CONTEXT_REF_CHAT_MESSAGES).all())
            lines = [f"Chat: {s.name or 'Untitled chat'} (last {len(msgs)} messages)"]
            for m in reversed(msgs):
                if m.role in ("user", "assistant"):
                    lines.append(f"{m.role}: {_message_text(m.content)}")
            return "\n".join(lines)
    return None


def _message_text(content: Any) -> str:
    text = str(content or "")
    if text.startswith("["):
        try:
            parts = json.loads(text)
            text = " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))
        except ValueError:
            pass
    return " ".join(text.split())[:2000]


def _read_file(workspace: str, rel: str) -> Optional[str]:
    if not workspace:
        return None
    from src.tools.execution import _resolve_tool_path_in_workspace
    try:
        path = _resolve_tool_path_in_workspace(workspace, rel)
    except (ValueError, OSError):
        return None
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as fh:
        from src.constants import CONTEXT_REF_READ_MAX_BYTES
        raw = fh.read(max(_ref_caps()[0] * 4, CONTEXT_REF_READ_MAX_BYTES) + 1)
    if b"\0" in raw[:4096]:
        return f"File: {rel}\n(binary file, not shown)"
    return f"File: {rel}\n{raw.decode('utf-8', errors='replace')}"


def _workspace_paths(raw: str) -> Optional[str]:
    """Workspace window chip; paths only, never file text."""
    from src.constants import WORKSPACE_ACTION_MAX_FILES, WORKSPACE_MOUNT
    paths, more = [], ""
    for line in str(raw or "").splitlines():
        line = line.strip()
        if line.startswith("+") and line[1:].split(" ", 1)[0].isdigit():
            more = line[:40]
        elif ((line == WORKSPACE_MOUNT or line.startswith(WORKSPACE_MOUNT + "/"))
              and "/../" not in line + "/" and line.isprintable()):
            paths.append(line)
    if not paths:
        return None
    body = "\n".join(f"- {p}" for p in paths[:WORKSPACE_ACTION_MAX_FILES])
    return ("Workspace files the user added (paths in your workspace; open them with ls / read_file, "
            "folders with ls):\n" + body + (f"\n{more}" if more else ""))


def _read_url(url: str) -> Optional[str]:
    if not url.lower().startswith(("http://", "https://")):
        return None
    from src.search.content import fetch_webpage_content
    page = fetch_webpage_content(url, timeout=10) or {}
    if page.get("error") and not page.get("content"):
        return f"Web page: {url}\n(could not be fetched: {page.get('error')})"
    title = page.get("title") or url
    return f"Web page: {title}\nURL: {url}\n{page.get('content') or ''}"


def read_ref(owner: Any, ref: dict, *, workspace: str = "") -> Optional[str]:
    """Text of one ref; None if gone / not owner's."""
    try:
        if ref["kind"] == "file":
            return _read_file(workspace, ref["id"])
        if ref["kind"] == "workspace":
            return _workspace_paths(ref["id"])
        if ref["kind"] == "url":
            return _read_url(ref["id"])
        if ref["kind"] == "studio":
            from src.studio.overview import ref_text
            return ref_text(owner, ref["id"])
        if ref["kind"] == "format":
            return None
        if ref["kind"] == "point":
            from src.gallery.point_ref import text as point_text
            return point_text(ref["id"], owner)
        return _read_db(owner, ref)
    except Exception as exc:
        logger.info("reference %s/%s not read: %s", ref.get("kind"), ref.get("id"), exc)
        return None


async def build_message(owner: Any, refs: list[dict], *, workspace: str = "",
                        window: int = 0) -> Optional[dict]:
    """Per-turn "attached references" message, or None. ``window``: tokens (0 = unknown)."""
    if not refs:
        return None
    texts = await asyncio.gather(*(asyncio.to_thread(read_ref, owner, r, workspace=workspace) for r in refs))
    one_cap, budget = _ref_caps(window)
    parts = []
    for ref, text in zip(refs, texts):
        if text is None:
            text = f"{KIND_LABEL.get(ref['kind'], ref['kind'])}: {ref['label']}\n(not found or no longer available)"
        text = _clip(text, min(one_cap, budget))
        if budget <= 0:
            break
        parts.append(text)
        budget -= len(text)
    from src.trust.prompt_security import HEADER_REFS, untrusted_context_message
    paths_only = all(r.get("kind") in _NO_GATE_KINDS for r in refs[:len(parts)])
    msg = untrusted_context_message(LABEL, "\n\n---\n\n".join(parts), header=HEADER_REFS,
                                    arm_tool_gate=not paths_only)
    msg["_placement"] = "late"
    return msg
