"""Agent loop test helpers: source of ``src/agent/loop.py`` + its ``loop_*.py`` modules, and one patch for all."""

from __future__ import annotations

import importlib
import re
from pathlib import Path

from tests.helpers.paths import REPO_ROOT

_AGENT = REPO_ROOT / "src" / "agent"
AGENT_LOOP_ENTRY = _AGENT / "loop.py"


def _part_order() -> dict:
    """Part name -> position in the entry's ``install_split_facade`` list (turn phases in turn order)."""
    text = AGENT_LOOP_ENTRY.read_text(encoding="utf-8")
    listed = re.findall(r'"(loop_[a-z_]+)"', text[text.rindex("install_split_facade("):])
    return {name: i for i, name in enumerate(listed)}


def agent_loop_paths() -> list[Path]:
    """Agent loop modules, entry first, then the parts in facade order (turn phases in turn order)."""
    if not AGENT_LOOP_ENTRY.is_file():
        raise AssertionError(f"missing agent loop entry module: {AGENT_LOOP_ENTRY}")
    order = _part_order()
    parts = sorted(_AGENT.glob("loop_*.py"), key=lambda p: (order.get(p.stem, len(order)), p.name))
    return [AGENT_LOOP_ENTRY, *parts]


_TURN_STATE = re.compile(r"\bst\.(?=[A-Za-z_])")


def agent_loop_source() -> str:
    """Whole agent loop as one string (parses as Python); membership / in-module order checks only.

    Turn phases (``loop_turn_*``) read shared turn values as ``st.<name>``; this view drops the
    ``st.`` so a check names them as the plain locals they were in the one-function loop body.
    """
    return _TURN_STATE.sub("", "\n".join(p.read_text(encoding="utf-8") for p in agent_loop_paths()))


def leaves_loop(node) -> bool:
    """``node`` holds a ``break``, or a turn phase's stand-in for one (``st.flow = BREAK``)."""
    import ast
    return any(isinstance(n, ast.Break) or (
        isinstance(n, ast.Assign) and isinstance(n.value, ast.Name) and n.value.id == "BREAK")
        for n in ast.walk(node))


def agent_loop_modules() -> list:
    """Imported agent loop modules, entry first."""
    return [importlib.import_module(f"src.agent.{p.stem}") for p in agent_loop_paths()]


def patch_agent_loop(monkeypatch, name: str, value) -> None:
    """``monkeypatch.setattr(loop, name, value)``; the loop's split facade rebinds it in every part too."""
    loop = importlib.import_module("src.agent.loop")
    if not any(name in vars(module) for module in agent_loop_modules()):
        raise AttributeError(f"no agent loop module binds {name!r}")
    monkeypatch.setattr(loop, name, value)
