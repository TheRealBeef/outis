"""Settings > Lookout keys and validation."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from core.json_store import JsonStore
from src.constants import (
    LOOKOUT_BUDGETS, LOOKOUT_EVERY_CHOICES, LOOKOUT_FIRST_ANSWER_DEFAULT, LOOKOUT_FIRST_ANSWER_MODES, LOOKOUT_EVERY_OFF, LOOKOUT_INSTRUCTIONS_HISTORY_FILE,
    LOOKOUT_INTERRUPT_DEFAULT, LOOKOUT_INTERRUPT_MODES, LOOKOUT_INTERRUPTS_PER_TURN, LOOKOUT_INTERRUPTS_PER_TURN_MAX,
    LOOKOUT_INSTRUCTIONS_HISTORY_KEEP, LOOKOUT_INSTRUCTIONS_MAX, LOOKOUT_KINDS, LOOKOUT_LABEL_MAX,
    LOOKOUT_PANE_KINDS, LOOKOUT_PROMPT_MODES,
)

logger = logging.getLogger(__name__)
_LOCK = threading.RLock()

# ── feedback types ────────────────────────────────────────────────────────

KINDS: Dict[str, Tuple[str, str, str]] = {
    "hint": ("chat", "Tip for the agent", "A note for the agent: a page or memory it missed, a better path, the next step."),
    "check": ("chat", "Worth checking", "A claim nothing verified, or tool output that does not back it."),
    "memory": ("chat", "Memory", "A lasting line worth saving on any subject: the user, their things, places, projects, topics, tools, how you work together, or Outis itself."),
    "task": ("chat", "Task", "A task you committed to and have not saved."),
    "skill": ("chat", "Skill", "A skill that would help here."),
    "persona": ("chat", "Persona", "A better-suited persona for where the chat went."),
    "file_chat": ("chat", "Wiki", "Filing the chat into the wiki."),
    "lesson": ("chat", "Lesson", "One lasting improvement: a fix after a mistake, or a pattern, approach, preference or shortcut worth keeping: a memory, an entity fact, a wiki or skill edit."),
    "tip": ("pane", "Tip", "Advice about the window in words."),
    "pointer": ("pane", "You can", "Where in the app, or which tool, does something."),
    "action": ("pane", "Suggested action", "One change for you to confirm (allowed actions below)."),
}
assert set(KINDS) == set(LOOKOUT_KINDS) | set(LOOKOUT_PANE_KINDS)

_URGENT = (' "urgent": true only when it matters before the next step (wrong path, missed user instruction, '
           'unsafe step, much better tool).')
NOTE_TIMING = ('NOTES FOR THE ASSISTANT (hint, check): a note reaches the assistant rounds or a turn after you '
               'looked, often after it has moved on, so write it to stay valid when read late. Forward-looking and '
               'conditional: what the assistant is likely to do NEXT and what to check before it ("before the next '
               'render / save / send, check X"; "if not already done, ..."; "if the user still wants Y, ..."). A '
               'flag about what is missing, wrong or contradicted and what it rests on, never a command to apply, '
               'revert, overwrite, redo or undo something: the user\'s latest message and the live state win over '
               'any note, and a deliberate change by the user is never something to undo. "based_on" = what you saw, '
               'short: the step or tool call, the user message, or the state as read (e.g. "2nd send_email call, '
               'draft to Ana", "user\'s message picking the full list", "page Weekly as read this turn").'
               '\nOnly what is still open: weigh what the assistant did since you last looked (its steps and results, '
               'plan changes, your earlier notes and what it did next, the user\'s latest message). Raise only what is '
               'still open, new, or at risk in its next step; something done since, acted on, or overruled by the user '
               'gets no note (withdraw your open card about it). Nothing qualifies: no note. Each note names the next '
               'action it concerns and the check to do before it, in "before" (a tool name like send_email, or '
               '"answer"); several small points about the same next action go in ONE note; keep it short, a sentence '
               'or two.')
from src.lookout.claims import CLAIM_LINE as _CLAIM  # noqa: E402
from src.lookout.lessons import KIND_LINE as _LESSON  # noqa: E402
from src.settings.read import setting
CHAT_KIND_LINES = {
    "hint": '- hint: constructive help for the assistant\'s next steps: a wiki page or memory it hasn\'t used (give the [[Page]] or the fact), context from an earlier chat, a skill or approach that fits, a better tool or path, a simpler alternative, "propose a plan before this", a forgotten constraint or user choice. "text" = the note as the assistant should read it, written as a forward flag (rules under NOTES FOR THE ASSISTANT).' + _URGENT,
    "memory": '- memory: one durable line worth having later, on any subject: the user, their people, home, things, devices, places, projects, work, topics researched or decided, tools, services, how things are done, Outis itself (setup: why/how, not what settings show; a lesson from a failure). "text" = the exact memory, one line; payload {"kind": fact|pref|rule|target, "subject"?: the page it belongs on, none for the user themself} (pref = how the user likes things done, one directive line, "Use metric units", always on as a default; rule = only an explicit standing order the user gave, must hold; target = an aim to keep in mind, lands in ## Goals; its to-do list -> tasks; facts and targets stay phrased as facts). a multi-step procedure, or a step inside an existing skill\'s procedure -> that skill. Multi-line topic knowledge -> wiki, people/orgs -> entities, what this chat\'s work taught (pattern, approach, preference, shortcut, fix) -> lesson when offered. Skip what KNOWN MEMORIES has, temporary details, or what is only true in this chat.',
    "skill": '- skill: a skill from SKILLS that would help. payload {"skill": "<exact name>"}.',
    "persona": '- persona: a better-suited persona from PERSONAS, only when the chat clearly moved into its area. payload {"persona": "<id>"}.',
    "file_chat": '- file_chat: the chat holds knowledge worth filing into the wiki (setups, decisions, research). payload {}.',
    "task": '- task: a concrete to-do the user committed to and has not saved (search with find_tasks first; one exists -> no card). payload {"title": "...", "due": "<date words or empty>", "notes": "...", "list": "<exact name from TASK LISTS that fits, or empty for the Inbox>"}.',
    "check": '- check: the assistant claimed something the tool output does not support, or an important claim nothing verified. "text" = what to check and before which step (e.g. "before saying the email was sent, check the send result has a message id"; "before saying the tests pass, run them").' + _CLAIM + _URGENT,
    "lesson": _LESSON,
}
PANE_KIND_LINES = {
    "tip": '- tip: advice in words about named items here (title, date, sender) or tied to a memory or [[Page]]. "text" = the tip.',
    "pointer": '- pointer: "you can run X": a feature, setting or tool from MANUAL that fits what this window holds and the user likely doesn\'t use; never the control plainly on screen. "text" = the pointer; for a setting, "setting" = its key (adds an Open in Settings button).',
    "action": '- action: a change you propose; it runs only if the user clicks Confirm on its card. One allowed call does it -> action, not tip. "text" = what it does, plainly. "run" = tool name; "with" = its arguments under the tool\'s real names and ids from WINDOW DATA, e.g. {"action": "<action>", ...}. Allowed here: {actions}.',
}


def feedback() -> Dict[str, Dict[str, Any]]:
    """Every kind: ``{"on", "label", "default_label", "mode", "about"}``."""
    raw = setting("lookout_feedback")
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for kind, (mode, label, about) in KINDS.items():
        own = raw.get(kind) if isinstance(raw.get(kind), dict) else {}
        custom = " ".join(str(own.get("label") or "").split())[:LOOKOUT_LABEL_MAX]
        out[kind] = {"on": own.get("off") is not True, "label": custom or label, "default_label": label,
                     "mode": mode, "about": about}
    return out


def kind_on(kind: str) -> bool:
    entry = feedback().get(kind)
    return True if entry is None else bool(entry["on"])


def enabled_kinds(mode: str) -> List[str]:
    """Enabled kinds of ``mode`` ("chat" / "pane"), in order."""
    return [k for k, v in feedback().items() if v["mode"] == mode and v["on"]]


def labels() -> Dict[str, str]:
    """Card label per kind (user's, else built-in)."""
    return {k: v["label"] for k, v in feedback().items()}


# ── pane actions ──────────────────────────────────────────────────────────


def action_id(area: str, tool: str, action: Optional[str]) -> str:
    return f"{area}:{tool}" + (f":{action}" if action else "")


def all_action_ids() -> List[str]:
    from src.lookout.pane import ACTION_TOOLS
    out = []
    for area, tools in ACTION_TOOLS.items():
        for tool, actions in tools.items():
            if actions is None:
                out.append(action_id(area, tool, None))
            else:
                out.extend(action_id(area, tool, a) for a in sorted(actions))
    return out


def actions_off() -> set:
    raw = setting("lookout_actions_off")
    return {str(x) for x in raw} if isinstance(raw, list) else set()


def allowed_actions(area: str) -> Dict[str, Optional[frozenset]]:
    """``ACTION_TOOLS[area]`` minus user's off list (never more)."""
    from src.lookout.pane import ACTION_TOOLS
    if not kind_on("action"):
        return {}
    off = actions_off()
    out: Dict[str, Optional[frozenset]] = {}
    for tool, actions in ACTION_TOOLS.get(area, {}).items():
        if actions is None:
            if action_id(area, tool, None) not in off:
                out[tool] = None
            continue
        kept = frozenset(a for a in actions if action_id(area, tool, a) not in off)
        if kept:
            out[tool] = kept
    return out


# ── triggers and budgets ──────────────────────────────────────────────────


def pane_auto() -> List[str]:
    raw = setting("lookout_pane_auto")
    return [str(a) for a in raw] if isinstance(raw, list) else []


def interrupt_mode() -> str:
    """Which hint/check notes enter running turn."""
    value = str(setting("lookout_interrupt") or "").strip().lower()
    return value if value in LOOKOUT_INTERRUPT_MODES else LOOKOUT_INTERRUPT_DEFAULT


def first_answer_mode() -> str:
    """first-answer pass mode (off | quick; bad = default)."""
    value = str(setting("lookout_first_answer") or "").strip().lower()
    return value if value in LOOKOUT_FIRST_ANSWER_MODES else LOOKOUT_FIRST_ANSWER_DEFAULT


def interrupts_per_turn() -> int:
    """Live notes per running turn (1..max; bad = default)."""
    value = setting("lookout_interrupts_per_turn")
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= LOOKOUT_INTERRUPTS_PER_TURN_MAX:
        return LOOKOUT_INTERRUPTS_PER_TURN
    return value


def mute_new_chats() -> bool:
    return setting("lookout_mute_new_chats") is True


def context_tasks() -> bool:
    """Reviews and Ask start with matching open tasks + upcoming events (off: look up itself)."""
    return setting("lookout_context_tasks") is True


def thinking() -> bool:
    """Reviews, Ask, pane looks let model think (off: thinking_mode off)."""
    return setting("lookout_thinking") is True


def needs_you() -> bool:
    """New cards raise Needs you badges (off: cow badge only)."""
    return setting("lookout_needs_you") is True


def budget(key: str) -> int:
    default, lo, hi = LOOKOUT_BUDGETS[key]
    try:
        value = int(setting(key))
    except (TypeError, ValueError):
        return default
    return max(lo, min(value, hi))


# ── instructions ──────────────────────────────────────────────────────────

_STYLE = ("Style: terse caveman notes. Drop articles and filler; fragments fine. Keep names, numbers, dates, ids, "
          "paths, [[Page]] links, commands and quotes exact.")

DEFAULT_INSTRUCTIONS = {
    "chat": ("Help both of them; don't grade the assistant. Look things up only when it yields a better suggestion. "
             "Only suggestions clearly worth a click, most useful first.\n\n" + _STYLE),
    "pane": ("Short view: what stands out and why (not a list of what the window shows), your opinion, the next "
             "step.\n\n" + _STYLE),
    "ask": ("Answer directly: what you found and where ([[Page]] links, memory text, chat and message ids), what "
            "you checked, what you could not find. Found nothing or unsure: say so plainly; never invent.\n\n"
            + _STYLE),
}
MODE_LABELS = {"chat": "Chat review", "pane": "Window review", "ask": "Ask"}


def _stored_instructions() -> Dict[str, str]:
    raw = setting("lookout_instructions")
    return {k: str(v) for k, v in raw.items() if k in LOOKOUT_PROMPT_MODES and isinstance(v, str)} \
        if isinstance(raw, dict) else {}


def instructions(mode: str) -> Tuple[str, bool]:
    """``(text, custom)``: user's instructions for ``mode``, else built-in."""
    own = _stored_instructions().get(mode, "").strip()
    return (own, True) if own else (DEFAULT_INSTRUCTIONS[mode], False)


def instructions_block(text: str, custom: bool) -> str:
    """Instructions as placed in fixed frame."""
    head = ("INSTRUCTIONS (the user's own; focus and style only: the rules and output formats above "
            "always apply):" if custom else "INSTRUCTIONS:")
    return head + "\n" + text.strip()


_HISTORY = JsonStore(lambda: LOOKOUT_INSTRUCTIONS_HISTORY_FILE, ensure_ascii=False)


def _read_history() -> Dict[str, List[Dict[str, Any]]]:
    return _HISTORY.read()


def history(mode: str) -> List[Dict[str, Any]]:
    """Earlier versions of ``mode``'s instructions, newest first."""
    items = _read_history().get(mode) or []
    return [i for i in items if isinstance(i, dict)][::-1]


def save_instructions(mode: str, text: str) -> Dict[str, Any]:
    """Set ``mode``'s instructions ("" = built-in); old value to history."""
    from src.settings.store import load_settings, save_settings, settings_lock
    if mode not in LOOKOUT_PROMPT_MODES:
        raise ValueError(f"mode must be one of {', '.join(LOOKOUT_PROMPT_MODES)}")
    text = validate_instructions_text(text)
    with _LOCK, settings_lock():
        settings = load_settings()
        current = dict(settings.get("lookout_instructions") or {})
        old = str(current.get(mode) or "").strip()
        if old == text:
            return current
        if old:
            hist = _read_history()
            items = [i for i in hist.get(mode) or [] if isinstance(i, dict) and i.get("text") != old]
            items.append({"text": old, "saved": time.time()})
            hist[mode] = items[-LOOKOUT_INSTRUCTIONS_HISTORY_KEEP:]
            try:
                _HISTORY.write(hist)
            except OSError:
                logger.warning("Lookout instructions history not saved", exc_info=True)
        if text:
            current[mode] = text
        else:
            current.pop(mode, None)
        settings["lookout_instructions"] = current
        save_settings(settings)
        return current


def validate_instructions_text(text: Any) -> str:
    if text is None:
        return ""
    if not isinstance(text, str):
        raise ValueError("Instructions must be text")
    text = text.replace("\r\n", "\n").strip()
    if len(text) > LOOKOUT_INSTRUCTIONS_MAX:
        raise ValueError(f"Instructions are limited to {LOOKOUT_INSTRUCTIONS_MAX} characters")
    if any(ord(c) < 32 and c not in "\n\t" for c in text):
        raise ValueError("Instructions may not hold control characters")
    return text


# ── validation for POST /api/auth/settings ────────────────────────────────


def validate_setting(key: str, val: Any) -> Any:
    """Checked value of ``lookout_*`` key, or ValueError."""
    from src.lookout.pane import AREA_LABELS
    if key in ("lookout_mode", "lookout_tell_agent"):
        if val not in ("off", "on"):
            raise ValueError(f"{key} must be off or on")
        return val
    if key == "lookout_every":
        allowed = (LOOKOUT_EVERY_OFF,) + tuple(LOOKOUT_EVERY_CHOICES)
        if isinstance(val, bool) or val not in allowed:
            raise ValueError(f"{key} must be one of {', '.join(map(str, allowed))} (0 = off)")
        return val
    if key == "lookout_interrupt":
        if val not in LOOKOUT_INTERRUPT_MODES:
            raise ValueError(f"{key} must be one of {', '.join(LOOKOUT_INTERRUPT_MODES)}")
        return val
    if key == "lookout_lessons":
        from src.constants import LOOKOUT_LESSON_MODES
        if val not in LOOKOUT_LESSON_MODES:
            raise ValueError(f"{key} must be one of {', '.join(LOOKOUT_LESSON_MODES)}")
        return val
    if key == "lookout_first_answer":
        if val not in LOOKOUT_FIRST_ANSWER_MODES:
            raise ValueError(f"{key} must be one of {', '.join(LOOKOUT_FIRST_ANSWER_MODES)}")
        return val
    if key == "lookout_interrupts_per_turn":
        if isinstance(val, bool) or not isinstance(val, int) or not 1 <= val <= LOOKOUT_INTERRUPTS_PER_TURN_MAX:
            raise ValueError(f"{key} must be a whole number from 1 to {LOOKOUT_INTERRUPTS_PER_TURN_MAX}")
        return val
    if key in ("lookout_mute_new_chats", "lookout_needs_you", "lookout_context_tasks", "lookout_thinking",
               "lookout_effects_compact"):
        if not isinstance(val, bool):
            raise ValueError(f"{key} must be true or false")
        return val
    if key in LOOKOUT_BUDGETS:
        _default, lo, hi = LOOKOUT_BUDGETS[key]
        if isinstance(val, bool) or not isinstance(val, int) or not lo <= val <= hi:
            raise ValueError(f"{key} must be a whole number from {lo} to {hi}")
        return val
    if key == "lookout_feedback":
        if not isinstance(val, dict):
            raise ValueError(f"{key} must map feedback types to {{off, label}}")
        out = {}
        for kind, entry in val.items():
            if kind not in KINDS or not isinstance(entry, dict) or set(entry) - {"off", "label"}:
                raise ValueError(f"{key}: unknown feedback type or field ({kind})")
            row: Dict[str, Any] = {}
            if entry.get("off") is True:
                row["off"] = True
            elif "off" in entry and entry["off"] is not False:
                raise ValueError(f"{key}: off must be true or false ({kind})")
            label = entry.get("label")
            if label not in (None, ""):
                if not isinstance(label, str):
                    raise ValueError(f"{key}: label must be text ({kind})")
                label = " ".join(label.split())
                if len(label) > LOOKOUT_LABEL_MAX or any(c in label for c in "<>"):
                    raise ValueError(f"{key}: label of at most {LOOKOUT_LABEL_MAX} characters, no < or > ({kind})")
                if label and label != KINDS[kind][1]:
                    row["label"] = label
            if row:
                out[kind] = row
        return out
    if key == "lookout_actions_off":
        known = set(all_action_ids())
        if not isinstance(val, list) or any(not isinstance(v, str) or v not in known for v in val):
            raise ValueError(f"{key} must list known window actions (area:tool:action)")
        return sorted(set(val))
    if key == "lookout_review_personas":
        from src.organise.config import clean_persona_ids
        try:
            return clean_persona_ids(val)
        except ValueError as exc:
            raise ValueError(f"{key} {exc}") from None
    if key == "lookout_review_tokens":
        from src.constants import ORGANISE_RUN_TOKENS_RANGE
        lo, hi = ORGANISE_RUN_TOKENS_RANGE
        if isinstance(val, bool) or not isinstance(val, int) or not lo <= val <= hi:
            raise ValueError(f"{key} must be a whole number from {lo} to {hi}")
        return val
    if key == "lookout_pane_auto":
        areas = set(AREA_LABELS) - {"other", "review"}
        if not isinstance(val, list) or any(not isinstance(v, str) or v not in areas for v in val):
            raise ValueError(f"{key} must list window areas ({', '.join(sorted(areas))})")
        return sorted(set(val))
    if key == "lookout_instructions":
        if not isinstance(val, dict) or any(k not in LOOKOUT_PROMPT_MODES for k in val):
            raise ValueError(f"{key} must map {', '.join(LOOKOUT_PROMPT_MODES)} to text")
        out = {}
        for mode, text in val.items():
            text = validate_instructions_text(text)
            if text:
                out[mode] = text
        return out
    return val


# ── what the page shows ───────────────────────────────────────────────────


def frames() -> Dict[str, str]:
    """Each mode's fixed frame, ``[INSTRUCTIONS]`` marking editable part: the one system prompt,
    then what a check of that mode adds."""
    from src.lookout import convo as lookout_convo, core as lookout, pane as lookout_pane
    marker = "[INSTRUCTIONS]"
    out = {}
    for mode, _head in lookout_convo.MODE_HEADS:
        blocks = []
        for m, head in lookout_convo.MODE_HEADS:
            text, custom = instructions(m)
            blocks.append(head + ", " + (marker if m == mode else instructions_block(text, custom)))
        out[mode] = lookout_convo.system_prompt(instructions="\n\n".join(blocks))
    sample = {"area": "calendar", "label": "Calendar"}
    adds = "\n\n----- Each check then adds (new turns, card events, context) and -----\n\n"
    out["chat"] += adds + lookout.REVIEW_REQUEST
    out["pane"] += adds + lookout_pane.request_text(**sample)
    out["ask"] += adds + lookout.ASK_REQUEST + "\n\n----- Asking about a window -----\n\n" \
        + lookout_pane.request_text(question="<question>", **sample)
    return out


def meta() -> Dict[str, Any]:
    """Settings page data besides plain settings."""
    from src.lookout.pane import ACTION_TOOLS, AREA_LABELS
    from src.tools.describe import tool_title
    areas = []
    for area, tools in ACTION_TOOLS.items():
        rows = []
        for tool, actions in sorted(tools.items()):
            for act in ([None] if actions is None else sorted(actions)):
                rows.append({"id": action_id(area, tool, act), "tool": tool, "title": tool_title(tool),
                             "action": act or ""})
        if rows:
            areas.append({"id": area, "label": AREA_LABELS.get(area, area), "actions": rows})
    stored = _stored_instructions()
    return {
        "kinds": [{"id": k, **v} for k, v in feedback().items()],
        "action_areas": areas,
        "pane_areas": [{"id": a, "label": AREA_LABELS[a]} for a in AREA_LABELS if a not in ("other", "review")],
        "every_choices": [LOOKOUT_EVERY_OFF] + list(LOOKOUT_EVERY_CHOICES),
        "interrupt_modes": list(LOOKOUT_INTERRUPT_MODES),
        "interrupts_per_turn": {"default": LOOKOUT_INTERRUPTS_PER_TURN, "min": 1,
                                "max": LOOKOUT_INTERRUPTS_PER_TURN_MAX},
        "budgets": {k: {"default": d, "min": lo, "max": hi} for k, (d, lo, hi) in LOOKOUT_BUDGETS.items()},
        "modes": [{"id": m, "label": MODE_LABELS[m], "default": DEFAULT_INSTRUCTIONS[m],
                   "current": stored.get(m, ""), "history": history(m)} for m in LOOKOUT_PROMPT_MODES],
        "frames": frames(),
        "instructions_max": LOOKOUT_INSTRUCTIONS_MAX,
        "label_max": LOOKOUT_LABEL_MAX,
    }
