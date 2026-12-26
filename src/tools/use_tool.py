"""use_tool(name, args): fixed tools[] entry that runs a tool by name.

Unwrapped where calls are parsed (``src/agent/loop_tool_calls.py``): the block that runs is the
inner tool's own, so turn contract (admit = grant on call, as a direct call), trust gate, reviewer,
approvals, plan mode, effects, evidence, cards, logs and tool events all see the inner tool.
use_tool is no capability; recursion and tools outside the turn are answered as errors.
"""
from __future__ import annotations

import json
import logging

from src.tools.types import ToolBlock

logger = logging.getLogger(__name__)

USE_TOOL = "use_tool"
_NAME_KEYS = ("name", "tool")
_ARGS_KEYS = ("args", "arguments")
EXAMPLE = 'e.g. {"name": "time_calc", "args": {"op": "week"}}'


def _error(message: str) -> ToolBlock:
    from src.tools.utils import invalid_args_content
    return ToolBlock(USE_TOOL, invalid_args_content(message))


def _loads(raw):
    if isinstance(raw, dict):
        return dict(raw)
    text = (raw or "").strip() if isinstance(raw, str) else raw
    if text in ("", None):
        return {}
    return json.loads(text) if isinstance(text, str) else text


def _outside_turn(name: str) -> str:
    """Why ``name`` can't run in this turn ("" = it can, or no contract)."""
    from src.tools.turn_contract import active_turn_contract, canonical_tool
    contract = active_turn_contract()
    if contract is None:
        return ""
    want = canonical_tool(name)
    if contract.permits(name):
        return ""
    if contract.selection_mode == "model" and any(canonical_tool(n) == want for n in contract.executable):
        return ""
    from src.tools import request
    from src.tools.categories import TOOL_CATEGORY
    if contract.selection_mode != "model" and want in {canonical_tool(n) for n in contract.executable}:
        return f"{name} is not offered in this turn (this run has a fixed tool list)."
    known = name in TOOL_CATEGORY or name.startswith("mcp__") or request._is_builtin(name)
    if known:
        return f"{name} can't be used in this turn: {request.refusal_reason(name)}"
    hints = request._suggest(name, contract)
    hint = f" Did you mean: {', '.join(hints)}?" if hints else ""
    return (f"unknown tool {name}.{hint} Pick a name from the TOOL CATALOG "
            "(request_tools details=[name] shows its usage).")


def unwrap(arguments) -> ToolBlock:
    """use_tool call args -> the inner tool's block, or a use_tool invalid-args block (model-ready error)."""
    try:
        outer = _loads(arguments)
    except (TypeError, ValueError) as exc:
        return _error(f"arguments are not valid JSON ({exc}); send {{name, args}}, {EXAMPLE}.")
    if not isinstance(outer, dict):
        return _error(f"arguments must be an object {{name, args}}, {EXAMPLE}.")
    name = next((str(outer[k]).strip() for k in _NAME_KEYS if isinstance(outer.get(k), str)), "")
    if not name:
        return _error(f"needs `name` (the tool to run) and `args` (its arguments), {EXAMPLE}.")
    from src.tools.turn_contract import canonical_tool
    if canonical_tool(name) == USE_TOOL:
        return _error("use_tool can't run use_tool: put the tool's own name in `name`.")
    inner = next((outer[k] for k in _ARGS_KEYS if k in outer), None)
    if inner is None:
        inner = {k: v for k, v in outer.items() if k not in _NAME_KEYS}
    try:
        inner = _loads(inner)
    except (TypeError, ValueError) as exc:
        return _error(f"`args` of {name} is not valid JSON ({exc}); send it as an object.")
    if not isinstance(inner, dict):
        return _error(f"`args` of {name} must be an object (the tool's own arguments), {EXAMPLE}.")
    from src.constants import TOOL_RETIRED
    why = TOOL_RETIRED.get(name) or _outside_turn(name)
    if why:
        return _error(why)
    from src.tools.schemas import function_call_to_tool_block
    block = function_call_to_tool_block(name, json.dumps(inner, ensure_ascii=False))
    if block is None:
        return _error(f"unknown tool {name}. Pick a name from the TOOL CATALOG.")
    if block.tool_type == USE_TOOL:
        return _error("use_tool can't run use_tool: put the tool's own name in `name`.")
    logger.info("use_tool -> %s", block.tool_type)
    return block


def unwrap_blocks(blocks) -> list:
    """Text-parsed blocks with each use_tool call replaced by its inner call (when use_tool is offered)."""
    return [unwrap(b.content) if b.tool_type == USE_TOOL and offered() else b for b in blocks]


def offered() -> bool:
    """use_tool may run in this turn (no contract = no limit)."""
    from src.tools.turn_contract import active_turn_contract
    contract = active_turn_contract()
    return contract is None or contract.permits(USE_TOOL)


def grant_hint(names) -> str:
    """One line: granted tools run directly or through use_tool (tiny example)."""
    names = [str(n) for n in names or () if n]
    if not names:
        return ""
    first = names[0]
    return (f"Call {'each' if len(names) > 1 else 'it'} directly by name, or use_tool "
            f'{{"name": "{first}", "args": {{<its arguments>}}}}.')


class UseToolTool:
    """Leftover use_tool block (bridge / no parse step): never runs the inner tool here."""

    async def execute(self, content, ctx=None):
        return "use_tool: not run", {
            "error": ("use_tool runs only as a call in a chat turn; call the tool directly by its own name "
                      "here."),
            "exit_code": 1,
        }
