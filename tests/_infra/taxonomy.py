"""Test taxonomy: area from the tests/<key>/ folder, sub-area from filename tokens."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

SECURITY_KEYWORDS = frozenset({
    "security", "auth", "owner", "scope",
    "ssrf", "xss", "confinement", "permission", "redaction",
})
CLI_KEYWORDS = frozenset({"cli"})
ROUTES_KEYWORDS = frozenset({"route", "routes", "api"})
SERVICES_KEYWORDS = frozenset({
    "llm", "provider", "session", "history", "email",
    "calendar", "memory", "gallery", "document", "research", "mcp",
    "scheduler", "webhook", "embedding",
})
UNIT_KEYWORDS = frozenset({
    "parse", "parser", "parsing", "nonstring", "nondict",
    "atomic", "regex", "tokenize",
})

# Priority order, first match wins; security outranks features.
KEYWORD_AREAS = (
    ("security", SECURITY_KEYWORDS),
    ("cli", CLI_KEYWORDS),
    ("routes", ROUTES_KEYWORDS),
    ("services", SERVICES_KEYWORDS),
    ("unit", UNIT_KEYWORDS),
)

JS_EXTENSIONS = frozenset({".js", ".mjs", ".ts"})

UNCATEGORIZED = "uncategorized"

FOLDER_AREAS = frozenset({
    "agent", "app", "automations", "chat", "cli", "core", "data", "documents", "drills",
    "entities", "gallery", "infra", "integrations", "items", "lookout", "machines", "mail", "mcp_host",
    "memory", "models", "notify", "organise", "plans", "projects", "research", "sandbox",
    "search", "settings", "skills", "smoke", "speech", "storyboard", "tasks", "timeline", "tools", "trust", "ui",
    "vault", "video", "webexplorer", "workspace",
})


@dataclass(frozen=True)
class TestClassification:
    """Area and sub-area for a single test file."""

    area: str
    sub_area: str


def normalize_marker_name(value: str) -> str:
    """Lowercase ``value`` and reduce it to a marker-safe ``[a-z0-9_]`` token."""
    lowered = value.lower()
    collapsed = re.sub(r"[^a-z0-9]+", "_", lowered)
    return collapsed.strip("_")


def _stem(path: str | Path) -> str:
    """Filename without its extension chain (``invariant.test.mjs`` -> ``invariant``)."""
    return Path(path).name.split(".", 1)[0]


def _extension(path: str | Path) -> str:
    """Lowercased final file extension, e.g. ``.py`` or ``.mjs``."""
    return Path(path).suffix.lower()


def _filename_tokens(path: str | Path) -> tuple[str, ...]:
    """Underscore tokens of the filename stem, with a leading ``test`` dropped."""
    tokens = tuple(t for t in normalize_marker_name(_stem(path)).split("_") if t)
    if tokens and tokens[0] == "test":
        tokens = tokens[1:]
    return tokens


def _matched_keywords(tokens: tuple[str, ...], keywords: frozenset[str]) -> tuple[str, ...]:
    """Filename tokens that appear in ``keywords``, in order, de-duplicated."""
    matched: list[str] = []
    for token in tokens:
        if token in keywords and token not in matched:
            matched.append(token)
    return tuple(matched)


def _match_area(tokens: tuple[str, ...], extension: str) -> tuple[str, tuple[str, ...]]:
    """``(area, matched_keywords)`` by priority order."""
    if extension in JS_EXTENSIONS or "js" in tokens:
        return "js", ("js",)
    if tokens and tokens[0] == "helpers":
        return "helpers", ("helpers",)
    for area, keywords in KEYWORD_AREAS:
        matched = _matched_keywords(tokens, keywords)
        if matched:
            return area, matched
    return UNCATEGORIZED, ()


def _sub_area(area: str, matched: tuple[str, ...], tokens: tuple[str, ...]) -> str:
    """Derive the sub-area: matched keywords for a known area, else the filename."""
    if area == UNCATEGORIZED:
        return "_".join(tokens)
    return "_".join(matched)


def _in_helpers_dir(path: str | Path) -> bool:
    """True if ``path`` is under adjacent ``tests/helpers/``."""
    parts = Path(path).parent.parts
    adjacent_pairs = list(zip(parts, parts[1:]))
    return ("tests", "helpers") in adjacent_pairs


def _folder_area(path: str | Path) -> str | None:
    """Area of the folder right under the last ``tests/`` (``_infra`` -> ``infra``), else None."""
    parts = Path(path).parent.parts
    if "tests" not in parts:
        return None
    index = len(parts) - 1 - parts[::-1].index("tests")
    if index + 1 >= len(parts):
        return None
    area = normalize_marker_name(parts[index + 1])
    return area if area in FOLDER_AREAS else None


def classify_test_path(path: str | Path) -> TestClassification:
    """Area from the feature folder, filename keywords as fallback; ``helpers`` dir wins."""
    if _in_helpers_dir(path):
        return TestClassification(area="helpers", sub_area="helpers")
    tokens = _filename_tokens(path)
    area, matched = _match_area(tokens, _extension(path))
    sub_area = _sub_area(area, matched, tokens) or UNCATEGORIZED
    folder = _folder_area(path)
    if folder is not None:
        return TestClassification(area=folder, sub_area=sub_area)
    return TestClassification(area=area, sub_area=sub_area)


def markers_for_path(path: str | Path) -> tuple[str, ...]:
    """Return the ``(area_*, sub_*)`` marker names for a test file path."""
    classification = classify_test_path(path)
    area_marker = normalize_marker_name(f"area_{classification.area}")
    sub_marker = normalize_marker_name(f"sub_{classification.sub_area}")
    return (area_marker, sub_marker)


def discover_markers(paths: Iterable[str | Path]) -> tuple[str, ...]:
    """Distinct sorted ``area_*`` / ``sub_*`` names for ``paths``; no I/O."""
    names: set[str] = set()
    for path in paths:
        names.update(markers_for_path(path))
    return tuple(sorted(names))
