"""Admin Custom CSS per theme.

External url(), @import, image-set(), escapes refused (CSP allows https: images).
"""
from __future__ import annotations

import json
import re
import threading

from core.atomic_io import atomic_write_json
from src.constants import THEME_CSS_FILE, THEME_CSS_MAX_CHARS

THEME_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_LOCK = threading.RLock()

_FORBIDDEN = (
    (re.compile(r"@import", re.I), "@import is not allowed"),
    (re.compile(r"image-set\s*\(", re.I), "image-set() is not allowed"),
    (re.compile(r"(?<![\w-])src\s*\(", re.I), "src() is not allowed"),
    (re.compile(r"expression\s*\(", re.I), "expression() is not allowed"),
    (re.compile(r"javascript\s*:", re.I), "javascript: is not allowed"),
    (re.compile(r"-moz-binding|behavior\s*:", re.I), "bindings are not allowed"),
    (re.compile(r"\\"), "CSS escapes (backslash) are not allowed"),
    (re.compile(r"<"), "'<' is not allowed"),
)
_URL_RE = re.compile(r"url\s*\(\s*(['\"]?)([^)'\"]*)\1\s*\)", re.I)
_URL_OPEN_RE = re.compile(r"url\s*\(", re.I)


def validate_theme_name(name: str) -> str:
    name = (name or "").strip().lower()
    if not THEME_NAME_RE.match(name):
        raise ValueError("theme name: 1-32 of a-z, 0-9, '-'")
    return name


def validate_theme_css(css: str) -> str:
    """Trimmed CSS, or ValueError naming problem."""
    if not isinstance(css, str):
        raise ValueError("css must be a string")
    css = css.strip()
    if len(css) > THEME_CSS_MAX_CHARS:
        raise ValueError(f"css is {len(css)} chars; max {THEME_CSS_MAX_CHARS}")
    for pattern, message in _FORBIDDEN:
        if pattern.search(css):
            raise ValueError(message)
    if css.count("/*") != css.count("*/"):
        raise ValueError("unterminated comment")
    if len(_URL_OPEN_RE.findall(css)) != len(_URL_RE.findall(css)):
        raise ValueError("url() could not be read")
    for _quote, target in _URL_RE.findall(css):
        target = target.strip()
        if target.lower().startswith("data:"):
            continue
        if target.startswith("/") and not target.startswith("//"):
            continue
        raise ValueError(f"url({target[:60]}) must be data: or a /path on this server")
    if not _brace_depth_ok(css):
        raise ValueError("unbalanced braces")
    return css


def _brace_depth_ok(css: str) -> bool:
    """Braces balance as CSS parser sees them.

    Else "}" in comment escapes theme scope.
    """
    depth, i, n = 0, 0, len(css)
    while i < n:
        ch = css[i]
        if css.startswith("/*", i):
            end = css.find("*/", i + 2)
            if end < 0:
                return False
            i = end + 2
            continue
        if ch in "'\"":
            end = i + 1
            while end < n and css[end] != ch and css[end] != "\n":
                end += 1
            if end >= n or css[end] != ch:
                return False
            i = end + 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def load_all() -> dict[str, str]:
    try:
        with open(THEME_CSS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}


def set_css(name: str, css: str) -> dict[str, str]:
    """Store theme CSS (empty removes); returns map."""
    name = validate_theme_name(name)
    css = validate_theme_css(css)
    with _LOCK:
        data = load_all()
        if css:
            data[name] = css
        else:
            data.pop(name, None)
        atomic_write_json(THEME_CSS_FILE, data, indent=2)
    return data
