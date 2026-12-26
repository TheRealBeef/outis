"""Every chat plan mirrored to a vault note.

Plan store (src/plans/store.py) authoritative; person edits read back.
Agent writes to plan pages refused: agent uses the plan tools so outside-content gate holds.
"""
from __future__ import annotations

import logging
import re
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

PAGE_TYPE = "plan"
REASON_PREFIX = "plan:"
_GOAL_RE = re.compile(r"^\*\*Goal:\*\*\s*(.*)$")
_H1_RE = re.compile(r"^#\s+(.+?)\s*#*\s*$")
_H2_RE = re.compile(r"^##\s+(.+?)\s*#*\s*$")
_ADDED_RE = re.compile(r"^[-*]\s+\[(\w+)(\s*,\s*done)?\]\s+(.*?)(?:\s+\(step (\d+)\))?"
                       r"(\s+\(after outside content\))?\s*$", re.I)
WORKERS_READ_ONLY_LINE = "*Generated from the workers; edits here are not kept.*"
READ_ONLY_MESSAGE = ("This page is a chat plan; change it with update_steps (tick steps, change steps) or "
                     "log_plan_item (add an item), not with a page write.")


def is_plan_page(fm: Optional[Dict[str, Any]]) -> bool:
    """Frontmatter-only plan test; wiki views use ``vault_store.is_plan_page``."""
    from src.vault import store as vault_store
    return vault_store.is_plan_page(None, fm or {})


def _vault_on() -> bool:
    try:
        from src.vault import store as vault_store
        return bool(vault_store.enabled())
    except Exception:
        return False


# ── the page ──────────────────────────────────────────────────────────────

def page_props(plan: dict) -> Dict[str, Any]:
    props = {"type": PAGE_TYPE, "plan": plan["id"], "status": plan.get("status") or "proposed",
             "kind": plan.get("kind") or "plan", "tags": ["plan"]}
    if plan.get("session_id"):
        props["chat"] = plan["session_id"]
    return props


_RESULT_RE = re.compile(r"^\s+>\s?(.*)$")
_BULLET_RE = re.compile(r"^[-*]\s+(.*)$")


def _step_block(step: dict) -> str:
    """Step checkbox line, then result lines each behind ``  > `` ."""
    from src.plans.store import step_line
    lines = [step_line(step)]
    lines += [f"  > {line}" if line else "  >" for line in str(step.get("result") or "").split("\n")
              if step.get("result")]
    return "\n".join(lines)


def _lead_lines(plan: dict) -> List[str]:
    """Lead plan's workers per step (``## Workers``, not parsed back); [] for other plans."""
    steps = plan.get("steps") or []
    if not plan.get("session_id") or not any(s.get("check") for s in steps):
        return []
    try:
        from src.agent import lead
        return lead.page_lines(plan)
    except Exception:
        return []


def _note_block(text: str) -> str:
    """``- first line``, rest indented two spaces (blank lines too)."""
    first, *rest = str(text).split("\n") or [""]
    return "\n".join([f"- {first}"] + [f"  {line}" if line else "  " for line in rest])


def page_body(plan: dict) -> str:
    from src.plans.store import is_plan_note, notes_lines
    parts = [f"# {plan.get('title') or 'Plan'}"]
    if plan.get("goal"):
        parts.append(f"**Goal:** {plan['goal']}")
    parts.append("## Steps\n\n" + "\n".join(_step_block(s) for s in plan.get("steps") or []))
    lead = _lead_lines(plan)
    if lead:
        parts.append("## Workers\n\n" + WORKERS_READ_ONLY_LINE + "\n\n" + "\n".join(lead))
    if plan.get("risks"):
        parts.append("## Risks\n\n" + "\n".join(f"- {r}" for r in plan["risks"]))
    notes = plan.get("notes") or []
    plan_notes = [n for n in notes if is_plan_note(n)]
    added = [n for n in notes if not is_plan_note(n)]
    if plan_notes:
        parts.append("## Notes\n\n" + "\n".join(_note_block(n["text"]) for n in plan_notes))
    if added:
        parts.append("## Added along the way\n\n" + "\n".join(notes_lines(added)))
    return "\n\n".join(parts) + "\n"


def parse_body(body: str) -> Dict[str, Any]:
    """{title, goal, steps, notes, risks, added} from plan page body (None = part missing).

    The note owns every section but ``## Workers``. ``added`` = parsed ``- [kind, done] text (step n)``
    lines; other lines there become plan notes.
    """
    from src.plans.store import parse_steps
    from src.constants import PLAN_NOTE_KINDS
    title = goal = None
    section = None
    steps: List[dict] = []
    notes: Optional[List[str]] = None
    risks: Optional[List[str]] = None
    added: Optional[List[dict]] = None
    held: List[str] = []
    for line in str(body or "").split("\n"):
        h1 = _H1_RE.match(line)
        if h1 and title is None and section is None:
            title = h1.group(1).strip()
            continue
        h2 = _H2_RE.match(line)
        if h2:
            section = h2.group(1).strip().lower()
            if section == "notes" and notes is None:
                notes = []
            elif section == "risks" and risks is None:
                risks = []
            elif section == "added along the way" and added is None:
                added = []
            held = []
            continue
        if section is None:
            g = _GOAL_RE.match(line.strip())
            if g and goal is None:
                goal = g.group(1).strip()
        elif section == "steps":
            parsed = parse_steps(line)
            if parsed:
                steps.append({**parsed[0], "result": ""})
                continue
            r = _RESULT_RE.match(line)
            if r and steps:
                step = steps[-1]
                step.setdefault("_lines", []).append(r.group(1).rstrip())
                step["result"] = "\n".join(step["_lines"]).strip("\n")
        elif section == "risks":
            b = _BULLET_RE.match(line)
            if b and b.group(1).strip():
                risks.append(b.group(1).strip())
        elif section == "added along the way":
            a = _ADDED_RE.match(line.strip())
            if a and a.group(1).lower() in PLAN_NOTE_KINDS and a.group(1).lower() != "note":
                added.append({"kind": a.group(1).lower(), "done": bool(a.group(2)), "text": a.group(3).strip(),
                              "step": int(a.group(4)) if a.group(4) else None, "outside": bool(a.group(5)),
                              "line": line.strip()})
            elif line.strip():
                b = _BULLET_RE.match(line.strip())
                text = (b.group(1) if b else line).strip()
                text = re.sub(r"^\[note(?:\s*,\s*done)?\]\s*", "", text, flags=re.I)
                if text:
                    notes = (notes or []) + [text]
        elif section == "notes":
            b = _BULLET_RE.match(line)
            if b:
                notes.append(b.group(1).strip())
                held = []
            elif line[:1].isspace() and notes:
                if not line.strip():
                    held.append("")
                    continue
                more = line[2:] if line.startswith("  ") else line.lstrip()
                notes[-1] = "\n".join([notes[-1], *held, more.rstrip()])
                held = []
            elif not line.strip() and notes:
                held.append("")
    from src.constants import PLAN_MAX_STEPS
    for step in steps:
        step.pop("_lines", None)
    return {"title": title, "goal": goal, "steps": steps[:PLAN_MAX_STEPS], "notes": notes, "risks": risks,
            "added": added}


def _same(plan: dict, parsed: Dict[str, Any]) -> bool:
    from src.plans.store import _clean_block, is_plan_note, notes_lines
    from src.constants import PLAN_NOTE_TEXT_MAX, PLAN_STEP_RESULT_MAX

    def key(steps):
        return [(s["text"].strip(), bool(s.get("done")), tuple(s.get("tools") or ()),
                 _clean_block(s.get("result") or "", PLAN_STEP_RESULT_MAX)) for s in steps]
    if parsed["title"] is not None and parsed["title"] != (plan.get("title") or ""):
        return False
    if parsed["goal"] is not None and parsed["goal"] != (plan.get("goal") or ""):
        return False
    have = [n["text"] for n in plan.get("notes") or [] if is_plan_note(n)]
    if [_clean_block(t, PLAN_NOTE_TEXT_MAX) for t in (parsed.get("notes") or [])] != have:
        return False
    if (parsed.get("risks") or []) != list(plan.get("risks") or []):
        return False
    added = [n for n in plan.get("notes") or [] if not is_plan_note(n)]
    if [a["line"] for a in parsed.get("added") or []] != notes_lines(added):
        return False
    return key(parsed["steps"]) == key(plan.get("steps") or [])


# ── plan -> page ──────────────────────────────────────────────────────────

def _trust(plan: dict) -> str:
    from src.vault import trust as vault_trust
    if plan.get("untrusted"):
        return vault_trust.AGENT_TAINTED
    return vault_trust.USER if plan.get("edited_by") == "user" else vault_trust.AGENT


def _page_row(owner, page_id: Optional[str]):
    if not page_id:
        return None
    from core.database import SessionLocal, VaultPage
    with SessionLocal() as db:
        row = db.get(VaultPage, page_id)
        if row is None or (row.owner or None) != (owner or None):
            return None
        db.expunge(row)
        return row


def page_of(owner, plan: dict) -> Optional[dict]:
    """{id, path} of plan note, or None."""
    row = _page_row(owner, _note_id(plan))
    return {"id": row.id, "path": row.path} if row is not None else None


def _note_id(plan: dict) -> Optional[str]:
    return (plan.get("note") or {}).get("id") or plan.get("note_id")


def sync(owner, plan_id: str) -> Optional[dict]:
    """Write plan note (create on first use). Never raises."""
    if not _vault_on() or not plan_id:
        return None
    try:
        return _sync(owner, plan_id)
    except Exception:
        logger.warning("plan note of %s not written", plan_id, exc_info=True)
        return None


def _sync(owner, plan_id: str) -> Optional[dict]:
    from src.plans import store as plans_store
    from src.vault import editor as vault_editor, history as vault_history, store as vs
    from src.constants import VAULT_PLANS_FOLDER
    plan = plans_store.get(owner, plan_id)
    if plan is None:
        return None
    props, body = page_props(plan), page_body(plan)
    vault_owner = owner or None
    with vault_history.actor("system", session=plan.get("session_id"), reason=REASON_PREFIX + plan["id"],
                             trust=_trust(plan)):
        row = _page_row(vault_owner, plans_store.note_id_of(owner, plan["id"]))
        if row is not None:
            root = vs.owner_root(vault_owner)
            path = vs.confine(root, row.path)
            if path.is_file():
                data = path.read_bytes()
                if vs._hash(data) != row.hash:
                    return {"id": row.id, "path": row.path}
                fm_text, disk_body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
                fm = vs.parse_frontmatter(fm_text)
                if disk_body == body and all(fm.get(k) == v for k, v in props.items()):
                    return {"id": row.id, "path": row.path}
                page = vault_editor.save_page(vault_owner, row.path, body=body, base_hash=vs._hash(data),
                                              set_props=props)
                return {"id": page.get("id"), "path": page["path"]}
        stem = f"{plan.get('title') or 'Plan'} {(plan.get('session_id') or plan['id'])[:8]}"
        page = vault_editor.create_page(vault_owner, VAULT_PLANS_FOLDER, stem, body, props)
    plans_store.set_note_id(owner, plan["id"], page.get("id"))
    return {"id": page.get("id"), "path": page["path"]}


# ── page -> plan ──────────────────────────────────────────────────────────

def _from_plan_store() -> bool:
    from src.vault import history as vault_history
    return str(vault_history.current().get("reason") or "").startswith(REASON_PREFIX)


_LINK_FOLLOW: ContextVar[bool] = ContextVar("plan_link_follow", default=False)


@contextmanager
def link_follow():
    """Links-only rewrite (a merged page's links follow, as a move's do): plan pages may change in block."""
    token = _LINK_FOLLOW.set(True)
    try:
        yield
    finally:
        _LINK_FOLLOW.reset(token)


def guard(fm: Optional[Dict[str, Any]]) -> None:
    """Refuse agent write to plan page."""
    if not is_plan_page(fm) or _from_plan_store() or _LINK_FOLLOW.get():
        return
    from src.vault import history as vault_history
    if vault_history.current().get("author") == "agent":
        from src.vault.store import VaultError
        raise VaultError(READ_ONLY_MESSAGE)


_PENDING: List[tuple] = []
_PENDING_LOCK = threading.Lock()
_TIMER = True


def flush() -> int:
    """Apply queued page edits, oldest first; returns count."""
    with _PENDING_LOCK:
        todo = list(_PENDING)
        _PENDING.clear()
    for args in todo:
        apply_edit(*args)
    return len(todo)


def on_indexed(owner, page_id: str, fm: Dict[str, Any], body: str) -> None:
    """Index hook: person's plan page write = plan edit."""
    if _from_plan_store():
        return
    from src.vault import history as vault_history
    if vault_history.current().get("author") not in ("user", "external"):
        return
    plan_id = str(fm.get("plan") or "").strip()
    if not plan_id:
        return
    with _PENDING_LOCK:
        _PENDING.append((owner, plan_id, page_id, body))
    if _TIMER:
        t = threading.Timer(0.05, flush)
        t.daemon = True
        t.start()


def apply_edit(owner, plan_id: str, page_id: str, body: str) -> Optional[dict]:
    """Read user page edit into plan (plan card, or None)."""
    from src.plans import store as plans_store
    try:
        plan = plans_store.get(owner or None, plan_id)
        if plan is None or not plans_store.owned_by(plan_id, owner or None):
            return None
        note_id = plans_store.note_id_of(owner or None, plan_id)
        if note_id and note_id != page_id:
            return None
        if plan.get("status") == "dropped":
            return None
        parsed = parse_body(body)
        if not parsed["steps"]:
            sync(owner, plan_id)
            return None
        if _same(plan, parsed):
            return None
        out = plans_store.edit_from_note(owner or None, plan_id, title=parsed["title"], goal=parsed["goal"],
                                        steps=parsed["steps"], notes=parsed["notes"] or [],
                                        risks=parsed["risks"] or [], added=parsed["added"] or [])
        return out
    except Exception:
        logger.warning("plan note edit of %s not read in", plan_id, exc_info=True)
        return None
