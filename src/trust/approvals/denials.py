"""Reviewer denial breaker.

Counts the reviewer's blocks and send-backs (fix) in one agent turn. After
``REVIEW_DENIAL_STREAK_LIMIT`` in a row (an allowed call resets the streak) or
``REVIEW_DENIAL_TURN_LIMIT`` in the turn, the model stops retrying: the tripping
call and every later call is not run, and the turn hands over to the user
(an attended chat: the reviewer's approval card for the tripping call, listing the
denied calls; "Allow this call" only when no denial in the streak was a hard block;
elsewhere the run finishes with a report).
One state object per run, shared by the script bridge's copies of the run context.
"""
from __future__ import annotations

import contextvars
from dataclasses import dataclass, field

from src import constants as C

DENIED_ACTIONS = ("block", "fix")
BREAKER_POLICY = "review_denial_breaker"
RESUMED_STOPPED: contextvars.ContextVar[bool] = contextvars.ContextVar("review_resumed_stopped", default=False)


@dataclass
class ReviewDenials:
    streak: int = 0
    calls: list = field(default_factory=list)
    blocked: dict = field(default_factory=dict)
    tripped: bool = False
    handed_over: bool = False

    def note_allowed(self) -> None:
        self.streak = 0

    def note_denial(self, key: tuple, action: str, reason: str, asked: str = "", *, hard: bool = False) -> None:
        """``asked``: the call in words (reviewer passes ``describe_call``'s line); else the raw input."""
        tool, content = key
        self.calls.append({"tool": str(tool or ""), "call": call_preview(asked or content),
                           "action": action, "reason": clean_reason(reason), "hard": bool(hard)})
        self.streak += 1
        if action == "block":
            self.blocked[key] = (clean_reason(reason), bool(hard))

    def full(self) -> bool:
        return (self.streak >= C.REVIEW_DENIAL_STREAK_LIMIT
                or len(self.calls) >= C.REVIEW_DENIAL_TURN_LIMIT)

    def why_words(self) -> str:
        if self.streak >= C.REVIEW_DENIAL_STREAK_LIMIT:
            return f"{self.streak} calls in a row"
        return f"{len(self.calls)} calls this turn"

    def list_text(self, limit: int = 0) -> str:
        rows = self.calls[-limit:] if limit else self.calls
        lines = [f"{i}. {r['tool']}: {r['call']} ({'blocked' if r['action'] == 'block' else 'sent back'}: "
                 f"{r['reason']})" for i, r in enumerate(rows, len(self.calls) - len(rows) + 1)]
        if len(rows) < len(self.calls):
            lines.insert(0, f"({len(self.calls) - len(rows)} earlier not shown)")
        return "\n".join(lines)

    def model_text(self, attended: bool | None = None) -> str:
        """What the model reads once tripped (None: the gate, before the loop knows who can answer)."""
        if not self.calls:
            return ("Not run: the user denied the reviewer's stop card, so tool calls are stopped this turn. "
                    "Answer the user now without tools.")
        head = (f"Stopped by the reviewer: it denied {self.why_words()}, so this call was not run and no more "
                "calls run this turn. Denied calls:\n" + self.list_text())
        if attended is None:
            return head + "\nYou are waiting for the user: do not call more tools."
        if attended:
            return head + ("\nThe user has an approval card for this call listing these denials. You are "
                           "waiting for the user: do not call more tools; end the turn.")
        return head + ("\nNobody can answer here. Do not call more tools: finish now and say in the answer "
                       "which calls were denied and what the user needs to decide.")

    def allow(self) -> bool:
        """"Allow this call" on the card: no hard block among the streak's denials."""
        streak = self.calls[-self.streak:] if self.streak else []
        return not any(r.get("hard") for r in streak)

    def card_reason(self) -> str:
        """The approval card's reason line (Why / Needs you)."""
        return (f"Auto-review stopped the agent: it denied {self.why_words()}. "
                + ("Allow this call once, or Deny to stop." if self.allow()
                   else "One of them was refused outright, so this card can only be denied."))

    def card_calls(self) -> list:
        return [dict(r) for r in self.calls[-C.REVIEW_DENIAL_CARD_SHOWN:]]

    def info(self) -> dict:
        return {"tripped": True, "why": self.why_words(), "allow": self.allow(),
                "calls": [dict(r) for r in self.calls]}


def clean_reason(reason) -> str:
    from core.log_safety import scrub_secrets
    from core.text_clip import clip
    return clip(scrub_secrets(reason), C.REVIEW_DENIAL_REASON_CHARS, flat=True)


def call_preview(text) -> str:
    """One line of the call, secrets masked."""
    from core.log_safety import scrub_secrets
    from core.text_clip import clip
    return clip(scrub_secrets(text), C.REVIEW_DENIAL_CALL_CHARS, flat=True)


def start_stopped(run_security) -> None:
    """Run resumed from Deny on a breaker card: every call stops, no second card."""
    state = state_of(run_security)
    if state is not None:
        state.tripped = state.handed_over = True


def state_of(run_security) -> ReviewDenials | None:
    state = getattr(run_security, "review_denials", None)
    return state if isinstance(state, ReviewDenials) else None

