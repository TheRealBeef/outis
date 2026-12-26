"""Filesystem confinement: one "path inside root" check.

Invariants: both sides realpath-ed; ``commonpath``, never ``startswith``;
relative joins root, never cwd; NUL / newline raise ValueError.
"""

from __future__ import annotations

import os

__all__ = [
    "PathEscape",
    "canonical_root",
    "confine",
    "is_inside",
    "is_under",
]


class PathEscape(ValueError):
    """Candidate resolves outside root. ValueError subclass."""

    def __init__(self, root: str, candidate: str, reason: str = "") -> None:
        self.root = str(root)
        self.candidate = str(candidate)
        self.reason = str(reason or "outside the allowed root")
        super().__init__(
            f"path {self.candidate!r} is {self.reason} ({self.root})"
        )


def _reject_unusable(value: str, *, label: str) -> str:
    """Path arg to ``str``; NUL / newline refused up front."""
    if value is None:
        raise ValueError(f"{label} is required")
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a path, got {type(value).__name__}")
    text = value.strip()
    if not text:
        raise ValueError(f"{label} is required")
    if "\x00" in text:
        raise ValueError(f"{label} must not contain NUL")
    if "\n" in text or "\r" in text:
        raise ValueError(f"{label} must not contain a newline")
    return text


def canonical_root(root) -> str:
    """Canonical root; reuse across checks so both sides match."""
    text = _reject_unusable(root, label="root")
    return os.path.realpath(os.path.expanduser(text))


def _canonical_candidate(root: str, candidate) -> str:
    """Canonicalize ``candidate``, relative under ``root``.
    Non-strict realpath: missing final part ok (write targets); every existing symlink followed."""
    text = _reject_unusable(candidate, label="path")
    expanded = os.path.expanduser(text)
    if not os.path.isabs(expanded):
        expanded = os.path.join(root, expanded)
    return os.path.realpath(expanded)


def is_inside(root, candidate, *, allow_root: bool = True) -> bool:
    """True when ``candidate`` resolves inside ``root``; malformed = False.
    ``allow_root=False`` excludes root itself (e.g. delete)."""
    try:
        confine(root, candidate, allow_root=allow_root)
        return True
    except (ValueError, OSError):
        return False


def is_under(root: str, path: str, *, allow_root: bool = True) -> bool:
    """Lexical twin of ``is_inside``: no realpath, no join. For paths that are not host files
    (sandbox namespace, ledger keys) or already canonical. ``root`` trailing separators ignored."""
    root, path = str(root), str(path)
    base = root.rstrip(os.sep) or os.sep
    if path == base or path == root:
        return allow_root
    return path.startswith(base if base == os.sep else base + os.sep)


def confine(root, candidate, *, allow_root: bool = True) -> str:
    """Resolve ``candidate`` inside ``root`` or raise.
    Open the returned path, not the original (symlink race).
    Raises ValueError (unusable arg), PathEscape (outside)."""
    base = canonical_root(root)
    resolved = _canonical_candidate(base, candidate)

    if resolved == base:
        if allow_root:
            return resolved
        raise PathEscape(base, candidate, "the root itself, not a path inside it")

    try:
        common = os.path.commonpath([os.path.normcase(resolved), os.path.normcase(base)])
    except ValueError:
        raise PathEscape(base, candidate) from None
    if common != os.path.normcase(base):
        raise PathEscape(base, candidate)
    return resolved
