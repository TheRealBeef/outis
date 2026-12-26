"""Per-turn state of the agent loop: one object the turn's phase functions share.

``_stream_agent_loop_body`` (``src/agent/loop.py``) builds a ``TurnState`` from its arguments and
runs ``loop_turn_run.run_turn``. Phases (``loop_turn_*``) read and set the turn's shared values as
attributes; a value only one phase uses stays a local there. A phase that ends its caller's
loop iteration, loop or the whole turn sets ``flow`` and returns; the caller acts on it.
"""

from __future__ import annotations

BREAK = "break"
CONTINUE = "continue"
RETURN = "return"

UNREADABLE_TOOL_CALL_RETRY = (
    "Your last reply was tool-call markup that could not be read; nothing ran. "
    "Send the call again, complete, as one block:\n```tool_name\n{JSON arguments}\n```\n"
    "or answer in plain text.")

TOOLS_CLOSED_NOTE = ("Tools are closed for the rest of this turn: tool calls will not run. "
                     "Answer the user now from what you already have.")
TOOLS_CLOSED_RESULT = "Not run: tools are closed for the rest of this turn. Answer now from what you already have."


class TurnState:
    """Turn arguments plus every value two phases share (closures included)."""

    def __init__(self, **arguments):
        self.__dict__.update(arguments)
        self.flow = None  # BREAK / CONTINUE / RETURN pending for the caller

    def take_flow(self, kind: str) -> bool:
        """True (and cleared) when the pending flow is ``kind``."""
        if self.flow == kind:
            self.flow = None
            return True
        return False
