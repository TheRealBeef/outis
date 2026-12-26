"""What changed since Lookout last looked, from structured records only.

A chat review gets the assistant's steps with their recorded effects (Gallery item made or replaced,
document, plan change, held), the plan's step lines that changed, and its own earlier notes with what
the assistant did after each one (tool calls after the delivery step, stop, answer). No text parsing:
everything comes from tool events, note records and the plan store.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Optional

from src.constants import LOOKOUT_AGENT_NOTE_KINDS, LOOKOUT_EVENT_TEXT_CHARS, LOOKOUT_NOTE_FOLLOWUP_SHOWN

FOLLOWUP_HEAD = ("YOUR NOTES THE ASSISTANT GOT, AND WHAT IT DID NEXT (its recorded steps, not its words; a note "
                 "it acted on or that later steps settled needs nothing more):")
PLAN_HEAD = ("PLAN NOW (step lines new or changed since your last check; [x] = done; acceptance points "
             "are the yardstick (the user's; proposed = the agent's own drafts, its reading of the request), the "
             "agent's plan is its own claim):")
LATEST_USER_HEAD = "THE USER'S LATEST MESSAGE (shown earlier; it wins over any note):"
POST_TURN_LINE = ("TURN FINISHED: the assistant's answer above ended its turn and the chat is idle. Your notes "
                  "reach it at the START of the user's next turn, before its first step: only what will still "
                  "matter then (an open problem, a claim nothing backs, a risk in the likely next step). Nothing "
                  "like that: no note.")
_SCAN = 80


def _meta(msg) -> Dict[str, Any]:
    from src.lookout.core import _meta as meta
    return meta(msg)


def _role(msg) -> str:
    from src.lookout.core import _role as role
    return role(msg)


def _args(command: Any) -> Dict[str, Any]:
    if isinstance(command, dict):
        return command
    try:
        out = json.loads(str(command or ""))
    except (TypeError, ValueError):
        return {}
    return out if isinstance(out, dict) else {}


def effect_tag(ev: Dict[str, Any]) -> str:
    """Structured result of one tool event as a short tag ("" when it recorded none)."""
    if not isinstance(ev, dict):
        return ""
    tags = []
    if ev.get("held"):
        tags.append("held, not run")
    if ev.get("unrunnable"):
        tags.append("blocked")
    iid = str(ev.get("image_id") or "")
    if iid:
        if ev.get("replaced") is True:
            tags.append(f"replaced Gallery item {iid} in place")
        elif ev.get("replaced") is False:
            tags.append(f"new Gallery item {iid}")
        else:
            tags.append(f"Gallery item {iid}")
    if ev.get("doc_id"):
        tags.append(f"document {ev['doc_id']}")
    if ev.get("plan_change") or ev.get("plan_card"):
        tags.append("plan changed")
    if ev.get("card_turn_end"):
        tags.append("draft card for the user")
    return "; ".join(tags)


def step_name(ev: Dict[str, Any]) -> str:
    """``tool`` or ``tool action`` (the call's own ``action`` argument)."""
    tool = str(ev.get("tool") or "?")
    action = _args(ev.get("command")).get("action")
    return f"{tool} {action}" if isinstance(action, str) and action.strip() else tool


def _failed(ev: Dict[str, Any]) -> bool:
    code = ev.get("exit_code")
    return bool(ev.get("error")) or (isinstance(code, int) and not isinstance(code, bool) and code != 0)


def step_line(ev: Dict[str, Any]) -> str:
    tag = effect_tag(ev)
    rnd = ev.get("round")
    where = f"step {rnd}: " if isinstance(rnd, int) and rnd > 0 else ""
    return (where + step_name(ev) + (" failed" if _failed(ev) else "") + (f" ({tag})" if tag else ""))


def _delivery(history: List[Any], card_id: str) -> Optional[tuple]:
    """(assistant message, step it got the note at) for a delivered note, None when not saved yet."""
    msgs = history[-_SCAN:]
    for i in range(len(msgs) - 1, -1, -1):
        m = msgs[i]
        meta = _meta(m)
        if _role(m) == "assistant":
            for rec in meta.get("lookout_notes") or []:
                if isinstance(rec, dict) and str(rec.get("id") or "") == card_id:
                    rnd = rec.get("round")
                    return m, rnd if isinstance(rnd, int) and rnd > 0 else 1
        elif _role(m) == "user":
            if any(isinstance(r, dict) and str(r.get("id") or "") == card_id
                   for r in meta.get("injected_context") or []):
                nxt = next((x for x in msgs[i + 1:] if _role(x) == "assistant"), None)
                return (nxt, 1) if nxt is not None else None
    return None


def _after_steps(events: Iterable[Any], start: int) -> List[Dict[str, Any]]:
    out = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        rnd = ev.get("round")
        if not isinstance(rnd, int) or rnd >= start:
            out.append(ev)
    return out


def _reaction(events: List[Dict[str, Any]], *, stopped: bool = False, running: bool = False) -> str:
    names = [step_line({k: v for k, v in ev.items() if k != "round"}) for ev in events]
    if stopped:
        head = "the user stopped the turn"
        return head + (": after " + ", ".join(names[:5]) if names else "")
    if names:
        more = f" (+{len(names) - 5} more)" if len(names) > 5 else ""
        return "then " + ", ".join(names[:5]) + more + ("; turn still running" if running else "; then answered")
    return "no tool call after it yet (turn still running)" if running else "answered without another tool call"


def notes_followup(history: List[Any], cards: Iterable[Dict[str, Any]],
                   trail: Optional[Dict[str, Any]] = None, current: Iterable[str] = ()) -> List[str]:
    """One line per note the assistant got: when, and what it did next (newest ``LOOKOUT_NOTE_FOLLOWUP_SHOWN``).
    ``current`` = ids told during the running turn (``delivered`` records, not saved yet)."""
    current = set(current)
    from src.lookout.convo import _clip
    lines: List[str] = []
    for c in cards:
        if c.get("kind") not in LOOKOUT_AGENT_NOTE_KINDS or c.get("status") != "used" or not c.get("ref"):
            continue
        hit = _delivery(history, str(c.get("id") or ""))
        if hit is not None and hit[0] is not None:
            msg, start = hit
            meta = _meta(msg)
            what = _reaction(_after_steps(meta.get("tool_events"), start), stopped=bool(meta.get("stopped")))
            when = f"step {start}" if start > 1 else "the start of a turn"
        elif trail is not None and isinstance(c.get("round"), int) and str(c.get("id") or "") in current:
            start = int(c["round"])
            what = _reaction(_after_steps(trail.get("tool_events"), start), running=True)
            when = f"step {start} of this turn"
        else:
            continue
        lines.append(f"- {c['ref']} (told at {when}): {_clip(c.get('text'), LOOKOUT_EVENT_TEXT_CHARS)} -> {what}")
    return lines[-LOOKOUT_NOTE_FOLLOWUP_SHOWN:]


def plan_lines(owner: Any, session_id: str) -> List[str]:
    """The chat's current plan as step lines (the caller sends only new or changed ones)."""
    try:
        from src.plans import store as plans_store
        plan = plans_store.current(owner, session_id)
    except Exception:
        return []
    if not plan:
        return []
    out = []
    for i, step in enumerate(plan.get("steps") or [], 1):
        if isinstance(step, dict) and step.get("text"):
            out.append(f"- {i}. [{'x' if step.get('done') else ' '}] {str(step['text'])[:200]}")
    from src.plans import acceptance
    for it in plan.get("acceptance") or []:
        state = {"met": "met, evidence " + ", ".join(it.get("evidence") or []), "failed": "not met",
                 "waived": "waived by the user"}.get(it.get("state"), "no evidence yet")
        whose = "proposed (by the agent)" if acceptance.is_proposed(it) else "user's"
        out.append(f"- {whose} acceptance point {it.get('id')} [{state}]: {str(it.get('text') or '')[:200]}")
    status = str(plan.get("status") or "")
    title = str(plan.get("title") or "plan")[:120]
    return [f"- {title} ({status})"] + out if out else []
