"""NInfer-all's reserved ``malformed_tool_call``: an unreadable call comes back as a call to it whose arguments
say what was wrong. Not a tool: nothing runs, no error card; the round's calls are answered in the
transcript (the broken one with its own arguments) so the model resends them."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Tuple

from src.constants import NINFER_MALFORMED_RETRIES_MAX, NINFER_MALFORMED_TOOL

logger = logging.getLogger("src.agent.loop")

NOT_RUN_BESIDE = ("Not run: another call in this reply could not be read. Send this call again together "
                  "with the corrected one.")


def split(calls: Any, offered: Any = ()) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(broken, readable) native calls; a real offered tool of that name is never broken."""
    if NINFER_MALFORMED_TOOL in set(offered or ()):
        return [], list(calls or [])
    bad, good = [], []
    for c in calls or []:
        (bad if isinstance(c, dict) and c.get("name") == NINFER_MALFORMED_TOOL else good).append(c)
    return bad, good


def feedback(call: Dict[str, Any]) -> str:
    """The broken call's result: its own arguments (what went wrong)."""
    args = call.get("arguments")
    text = args if isinstance(args, str) else ("" if args is None else str(args))
    return text.strip() or "The tool call could not be read. Send it again as valid JSON arguments."


def round_messages(calls: List[Dict[str, Any]], round_num: int, text: str, reasoning: str) -> List[Dict[str, Any]]:
    """Assistant message with every call + one tool result each (broken: its arguments; others: not run)."""
    wire = [{"id": c.get("id") or f"call_{round_num}_{j}", "type": "function",
             "function": {"name": c.get("name", ""), "arguments": c.get("arguments") or "{}"}}
            for j, c in enumerate(calls)]
    msg: Dict[str, Any] = {"role": "assistant", "content": text if str(text or "").strip() else None,
                           "tool_calls": wire}
    if reasoning:
        msg["reasoning_content"] = reasoning
    out = [msg]
    for c, w in zip(calls, wire):
        broken = c.get("name") == NINFER_MALFORMED_TOOL
        out.append({"role": "tool", "tool_call_id": w["id"], "content": feedback(c) if broken else NOT_RUN_BESIDE})
    return out


def handle(st, offered: Any) -> bool:
    """Round has a broken call: transcript answered, True (caller continues to the next round).

    Past ``NINFER_MALFORMED_RETRIES_MAX`` rounds in the turn the broken calls are dropped (False: the
    round goes on with its readable calls, if any)."""
    bad, good = split(st.native_tool_calls, offered)
    if not bad:
        return False
    count = int(getattr(st, "_malformed_rounds", 0) or 0) + 1
    st._malformed_rounds = count
    if count > NINFER_MALFORMED_RETRIES_MAX:
        logger.warning("[agent] round %s: %d unreadable tool call(s) again; dropped (%d tries)",
                       st.round_num, len(bad), count - 1)
        st.native_tool_calls = good
        dropped = getattr(st, "dropped_calls", None)
        if isinstance(dropped, list):
            dropped.extend((NINFER_MALFORMED_TOOL, feedback(c)) for c in bad)
        return False
    logger.info("[agent] round %s: %d unreadable tool call(s) returned to the model (try %d)",
                st.round_num, len(bad), count)
    st.messages.extend(round_messages(st.native_tool_calls, st.round_num, st.round_response, st.round_reasoning))
    st.native_tool_calls = []
    st.round_response = ""
    return True
