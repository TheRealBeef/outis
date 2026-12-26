"""Python source slicing for lint-style guards: one function's source by name (AST, not regex)."""

from __future__ import annotations

import ast
from pathlib import Path

from tests.helpers.paths import REPO_ROOT


def py_function_source(source: str | Path, name: str) -> str:
    """Source of the first (async) ``def name`` in ``source`` (text, or a repo-relative / absolute path)."""
    if isinstance(source, Path) or ("\n" not in str(source) and str(source).endswith(".py")):
        path = Path(source)
        text = (path if path.is_absolute() else REPO_ROOT / path).read_text(encoding="utf-8")
    else:
        text = str(source)
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return ast.get_source_segment(text, node) or ""
    raise AssertionError(f"function {name} not found")


CHAT_ROUTE_FILES = (
    "src/chat/turn/helpers.py",
    "src/chat/turn/runtime_context.py",
    "src/chat/turn/session_route.py",
    "src/chat/routes/chat.py",
    "src/chat/turn/prepare.py",
    "src/chat/turn/relay.py",
)


def chat_route_source() -> str:
    """Source of the chat route and src/chat/turn/ (lint-style guards over the whole turn path)."""
    return "\n".join((REPO_ROOT / rel).read_text(encoding="utf-8") for rel in CHAT_ROUTE_FILES)
