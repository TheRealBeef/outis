"""Slugs, safe file names, title match keys: one module.

Most outputs are persisted (dir / file names on disk, tool family keys, report anchors), so each
caller passes its own rule; changing a rule renames stored data.
"""
from __future__ import annotations

import re

_KEBAB_RUN = re.compile(r"[^a-z0-9]+")
_SPACE_RUN = re.compile(r"\s+")
_WORD = re.compile(r"[a-z0-9]+")
# Vault: Obsidian-unsafe and link-syntax chars
VAULT_BAD_NAME_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f\[\]#^]')


def kebab(text, fallback: str, *, max_len: int | None = None, casefold: bool = False) -> str:
    """ASCII kebab-case: runs of non ``[a-z0-9]`` -> ``-``, trimmed, cut to ``max_len``; empty -> fallback.
    ``casefold``: ``ß`` -> ``ss`` instead of a dash."""
    s = str(text or "")
    s = _KEBAB_RUN.sub("-", s.casefold() if casefold else s.lower()).strip("-")
    return (s[:max_len] if max_len is not None else s) or fallback


def safe_name(text, fallback: str, *, allowed: str = r"\w\-. ", repl: str = "_", strip: str = " ._",
              collapse_space: bool = False, max_len: int | None = None) -> str:
    """File-name-safe text: chars outside ``[allowed]`` -> ``repl`` (runs), optional whitespace collapse,
    ``strip`` chars trimmed, cut to ``max_len``; empty -> fallback."""
    s = re.sub(f"[^{allowed}]+", repl, str(text or ""))
    if collapse_space:
        s = " ".join(s.split())
    s = s.strip(strip)
    if max_len is not None:
        s = s[:max_len]
    return s or fallback


def vault_filename(title) -> str:
    """Vault note title -> file stem (no extension): link-syntax chars dropped, dots / spaces trimmed, 120 max."""
    name = VAULT_BAD_NAME_CHARS.sub("", str(title or "")).strip().strip(".").strip()
    name = _SPACE_RUN.sub(" ", name)[:120].strip()
    return name or "Untitled"


def form_filename(name) -> str:
    """PDF form title -> ``A-Za-z0-9._-`` stem, ``.pdf`` dropped, spaces -> ``_``. Idempotent."""
    s = re.sub(r"\.pdf$", "", str(name or "").strip(), flags=re.IGNORECASE)
    s = _SPACE_RUN.sub("_", s)
    s = re.sub(r"[^A-Za-z0-9._-]", "", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or "form"


def title_key(text, *, punctuation: bool = True) -> str:
    """Title match key: trimmed, whitespace collapsed, lower-case.
    ``punctuation=False``: ASCII ``[a-z0-9]`` words only (loose duplicate detection)."""
    s = str(text or "").strip().lower()
    if not punctuation:
        return " ".join(_WORD.findall(s))
    return _SPACE_RUN.sub(" ", s)
