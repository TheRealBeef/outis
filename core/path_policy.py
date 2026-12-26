"""Sensitive-path deny predicate. Not a grant or workspace scope."""
import os
from dataclasses import dataclass
from typing import Callable, Optional

_SENSITIVE_BASENAMES: set[str] = {
    ".ssh", ".gnupg", ".gitconfig",
    ".bashrc", ".bash_profile", ".bash_logout",
    ".zshrc", ".zprofile", ".zshenv",
    ".profile", ".tcshrc", ".cshrc", ".env", ".netrc",
}
_SENSITIVE_FILE_PATTERNS: tuple[str, ...] = (
    "authorized_keys", "id_rsa", "id_ed25519", "id_ecdsa",
    "known_hosts", "auth.json", "app.db", "settings.json",
)
_SENSITIVE_BASENAMES_CF = frozenset(b.casefold() for b in _SENSITIVE_BASENAMES)
_SENSITIVE_FILE_PATTERNS_CF = frozenset(p.casefold() for p in _SENSITIVE_FILE_PATTERNS)


def _is_sensitive_path(resolved: str) -> bool:
    parts = [p.casefold() for p in resolved.split(os.sep)]
    filename = parts[-1] if parts else ""
    return any(part in _SENSITIVE_BASENAMES_CF for part in parts) or filename in _SENSITIVE_FILE_PATTERNS_CF


_REL_CTRL = tuple(chr(c) for c in range(32)) + ("\x7f",)
REL_PATH_MAX_CHARS = 1024


@dataclass(frozen=True)
class RelPathRules:
    """How ``clean_rel_path`` treats one store's paths.
    absolute: "refuse" (``/x``, ``C:``) or "strip" (leading / trailing ``/`` trimmed).
    spaces: per part "refuse" edge spaces, "strip" them, or "keep".
    dot: "refuse" or "drop" ``.`` parts. ``..`` always refused, NUL / control chars too.
    part_ok: extra per-part predicate (False = refused).
    error: exception class; message / absolute_message / empty_message its texts."""
    absolute: str = "refuse"
    spaces: str = "refuse"
    dot: str = "refuse"
    allow_hidden: bool = False
    allow_empty: bool = False
    max_len: Optional[int] = REL_PATH_MAX_CHARS
    part_ok: Optional[Callable[[str], bool]] = None
    error: type = ValueError
    message: str = "bad path"
    absolute_message: Optional[str] = None
    empty_message: str = "path is required"


WORKSPACE_REL = RelPathRules()


def clean_rel_path(rel, rules: RelPathRules = WORKSPACE_REL, *, allow_empty: Optional[bool] = None) -> str:
    """Normalized ``a/b/c`` under ``rules``; ``rules.error`` if unsafe. Default = workspace paths."""
    bad = rules.error
    empty_ok = rules.allow_empty if allow_empty is None else allow_empty
    text = str(rel or "").replace("\\", "/")
    if rules.absolute == "strip":
        text = text.strip().strip("/")
    elif rules.spaces != "refuse":
        text = text.strip()
    if any(ch in text for ch in _REL_CTRL) or (rules.max_len is not None and len(text) > rules.max_len):
        raise bad(rules.message)
    if rules.absolute == "refuse" and (text.startswith("/") or (len(text) > 1 and text[1] == ":")):
        raise bad(rules.absolute_message or rules.message)
    parts = [p for p in text.split("/") if p]
    if rules.spaces == "refuse" and any(p != p.strip() for p in parts):
        raise bad(rules.message)
    if rules.spaces == "strip":
        parts = [p.strip() for p in parts if p.strip()]
    if rules.dot == "drop":
        parts = [p for p in parts if p != "."]
    if not parts:
        if empty_ok:
            return ""
        raise bad(rules.absolute_message if rules.absolute_message and not text else rules.empty_message)
    if any(p in (".", "..") or (p.startswith(".") and not rules.allow_hidden) for p in parts):
        raise bad(rules.message)
    if rules.part_ok is not None and not all(rules.part_ok(p) for p in parts):
        raise bad(rules.message)
    return "/".join(parts)
