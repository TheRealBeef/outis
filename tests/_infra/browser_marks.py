"""Collection-time ``browser`` marker for Chromium tests."""
from __future__ import annotations

import ast
import inspect
import re
import sys
from pathlib import Path

BROWSER_FIXTURES = frozenset({"app_server", "app_server_fresh", "app_server_pool"})
_TOKENS = (
    "sync_playwright",
    "chromium.launch",
    "_browser(p)",
    "from 'playwright'",
    'from "playwright"',
    "require('playwright')",
    'require("playwright")',
    "playwright_available()",
    "requires_browser",
    "_browser.cjs",
)

_module_cache: dict[int, tuple[object, frozenset[str]]] = {}


def _has_token(text: str) -> bool:
    return any(token in text for token in _TOKENS)


_file_cache: dict[str, dict[str, str]] = {}
_tokenless_files: set[str] = set()


def _file_segments(filename: str) -> dict[str, str]:
    """qualname -> source of every def/class in one file, parsed once."""
    cached = _file_cache.get(filename)
    if cached is not None:
        return cached
    segments: dict[str, str] = {}
    _file_cache[filename] = segments
    try:
        text = Path(filename).read_text(encoding="utf-8")
        if not _has_token(text):
            _tokenless_files.add(filename)
            return segments
        tree = ast.parse(text)
    except (OSError, SyntaxError, ValueError, UnicodeDecodeError):
        return segments
    lines = text.splitlines(keepends=True)

    def visit(body, prefix):
        for node in body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            name = prefix + node.name
            segments[name] = "".join(lines[start - 1:node.end_lineno])  # last definition wins
            inner = name + "." if isinstance(node, ast.ClassDef) else name + ".<locals>."
            visit(node.body, inner)

    visit(tree.body, "")
    return segments


def _source(obj) -> str:
    target = getattr(obj, "__wrapped__", None) or obj
    qualname = getattr(target, "__qualname__", None)
    code = getattr(target, "__code__", None)
    filename = getattr(code, "co_filename", None)
    if filename is None:
        module = sys.modules.get(getattr(target, "__module__", None) or "")
        filename = getattr(module, "__file__", None)
    if isinstance(qualname, str) and filename:
        segment = _file_segments(filename).get(qualname)
        if segment is not None:
            return segment
        if filename in _tokenless_files:
            return ""
    try:
        return inspect.getsource(target)
    except (OSError, TypeError):
        return ""


_AREA_HELPERS = re.compile(r"tests\.[a-z_0-9]+\._[a-z_0-9]+$")


def _own(value, module_name) -> bool:
    """Defined in the test module or in its area's ``_*.py`` helper module."""
    owner = getattr(value, "__module__", None)
    return owner == module_name or bool(owner and _AREA_HELPERS.match(owner))


def _browser_globals(module) -> frozenset[str]:
    """Names of module globals (functions, fixtures, strings) that start Chromium."""
    key = id(module)
    cached = _module_cache.get(key)
    if cached is not None and cached[0] is module:
        return cached[1]
    names = set()
    module_name = getattr(module, "__name__", None)
    for name, value in vars(module).items():
        if isinstance(value, str):
            if _has_token(value):
                names.add(name)
            continue
        if not _own(value, module_name):
            continue
        if callable(value) and _has_token(_source(value)):
            names.add(name)
    for name, value in vars(module).items():
        if name in names or not callable(value) or not _own(value, module_name):
            continue
        text = _source(value)
        if text and any(re.search(rf"\b{re.escape(n)}\b", text) for n in names):
            names.add(name)
    result = frozenset(names)
    _module_cache[key] = (module, result)
    return result


def is_browser_item(item) -> bool:
    path = Path(str(getattr(item, "path", None) or item.fspath))
    if path.name.endswith("_browser.py"):
        return True
    fixtures = set(getattr(item, "fixturenames", ()) or ())
    if BROWSER_FIXTURES & fixtures:
        return True
    function = getattr(item, "function", None)
    module = getattr(item, "module", None)
    text = _source(function) if function is not None else ""
    if _has_token(text):
        return True
    if module is None:
        return False
    names = _browser_globals(module)
    if not names:
        return False
    if names & fixtures:
        return True
    return any(re.search(rf"\b{re.escape(n)}\b", text) for n in names)
