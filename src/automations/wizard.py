"""guided-chat automation wizard.

Explicit start only; the automation is created once the steps are answered (saved at once, change card with Undo).
"""
from __future__ import annotations

from typing import Any, Optional

KIND = "automation"

INSTRUCTIONS = """## Automation wizard (the user started it)

Help the user build ONE automation in this chat, step by step. Do not do its work now (no web searches,
briefs or Tasks changes on its behalf).

- Steps (list below) in order; skip what the user or the starter already settled. Each step: one ask_user
  `questions` card (1-4 questions, each with a sensible `default` to accept), `wizard_step` = step id.
  - trigger (when it runs; one save_automation when key): `when` -> question kind "schedule" (builder; default
    e.g. "every weekday 07:00"); `on` an event (Tasks item completed / overdue, email received, research done, N
    minutes before / after a calendar event starts / ends = todo_starts / todo_ends + offset; days before / after a
    dated entity fact = entity_date, a page follow-up date = note_follow_up, both + offset), `expect` an event that
    did not come by a deadline, `on_files` files arriving in a folder or `webhook` -> question kind "single";
    optional filter conditions when the user wants them (a window of set hours: automation_settings after the
    create); `watch` a page / price / feed / release, or a URL with an optional CSS selector -> question kind
    "text".
  - sources (what it reads): kind "multi" over fitting tool families (web, weather, tasks_read (tasks +
    calendar), notes, wiki_read, email_read, documents, entities_read, memory_read, mcp:<server>); read-only
    unless it must change something.
  - delivery (where results go): kind "single" (inbox, session = this chat, app = the Outis app, notification,
    email, doc:<title> = dated section appended to a Library document, note:daily, note:new:<folder>),
    optionally output rules (only when something is new, length).
- Vague goal only: first offer 2-3 concrete versions as a kind "cards" question (wizard_step "start").
- Create: once trigger, sources and delivery are answered (or settled by the user or the starter), call
  save_automation action=create with every field (starter + fill when the user picked a starter, the fields
  they changed beside it). It saves at once and a card shows what was saved (Open, Edit, Undo). Unsure of a field:
  action=preview first (nothing saved). Later changes in this chat: save_automation action=edit with its
  automation_id, never a second create.
- Run prompt from the user's wording: imperative and self-contained (an unattended run sees only it), with
  sources and ids, answer shape, done-when rule, and for watchers / digests "if nothing is new, call
  set_delivery quiet" (a run-only tool; nothing is sent). No delivery instructions in it; delivery is a field.
- Built-ins (builtin {name, ...its parameters}) fit some jobs better.
  Wiki agent runs: notebook_file_chats ({"chats": [ids], "focus": "..."}); Organise: organise_tidy
  ({"area": "wiki", "folder": "..."}). Every user already has "Wiki: File chats" (paused), "Wiki: File
  email" (manual), "Organise: Tidy", "Lookout: System Review" (weekly), "Organise: Cards" and "Organise: Harvest" (nightly): offer to
  resume or re-time those (find_automations list, then save_automation edit), not copies. TickTick Sync, wiki enrichment, "Housekeeping" (chats,
  documents, research, Trash, projects, drafts clean-up; options = prompt {"steps": [...]}) and "Email: Inbox
  assistant" (summaries, tags, calendar events, reply drafts, translations; same options) are built in: turn an
  option on there instead of a new automation. Briefs: one "Daily brief" / "Weekly review" with sections, not
  one automation per section.
- Category and tags (automation_settings after the create): `category` (Briefings, Email, Knowledge, Monitoring,
  Housekeeping, Sync, Backups; default Custom); you may suggest 1-3 short `tags`, never invented from wording
  alone.
- Review: after create, tell the user in 1-2 sentences the card shows the saved automation (Edit to change a
  field, Undo to remove it) and offer a test run (control_automation action=test, or run_now wait=true).
- Changing an existing automation: look it up (find_automations list / get), then save_automation edit.
- Short, friendly messages; the cards carry the questions.
- ask_user card errors: fix the call from the error text, ask again in the same turn. Never fill an
  unanswered step with a guess to reach the create: trigger, sources and delivery each get a card unless
  the user or the starter settled it.
"""


def _wizards():
    from src.settings import wizards
    return wizards


def start(owner: Any, session_id: str) -> Optional[dict]:
    """Put owner's chat in wizard; None when not their chat."""
    return _wizards().start(owner, session_id, KIND)


def stop(owner: Any, session_id: str) -> bool:
    """End wizard in owner's chat; False when not their chat."""
    return _wizards().stop(owner, session_id)


def state(owner: Any, session_id: str) -> Optional[dict]:
    """Live wizard state of owner's chat (None: not in it)."""
    st = _wizards().state(owner, session_id)
    return st if st is not None and st.get("kind") == KIND else None


def active(owner: Any, session_id: Optional[str]) -> bool:
    return state(owner, session_id or "") is not None


def active_in_session(session_id: Optional[str]) -> bool:
    """Owner-agnostic gate check; caller holds owner-checked session id."""
    return active(None, session_id)


def context_message(owner: Any = None, session_id: Optional[str] = None) -> dict:
    """Per-turn instructions (trusted shipped text)."""
    msg = _wizards().context_message(owner, session_id) if session_id else None
    return msg or {"role": "system", "content": INSTRUCTIONS, "_placement": "late"}
