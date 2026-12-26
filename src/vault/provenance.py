"""Provenance markers on wiki lines (knowledge.md 1.9 Fold, "Provenance").

A folded line carries ``<!-- from:m:<id> -->`` (the atom it came from); a resolved line also carries
``was:m:<id>`` for each older atom whose value its ``was ... until`` note keeps. Delete / Forget find lines by
these tokens, so rewrites keep them: :func:`keep` puts dropped ones back on the rewritten line,
:func:`dropped` names what a change still loses.
"""
from __future__ import annotations

import difflib
import re
from typing import Iterable, List, Set, Tuple

TOKEN = re.compile(r"(?<![\w:])(?:from|was):m:[A-Za-z0-9_-]+(?![\w-])")
_IDS = re.compile(r"(?<![\w:])(?:from|was):m:([A-Za-z0-9_-]+)(?![\w-])")
_COMMENT = re.compile(r"<!--(.*?)-->", re.S)


def tokens(text: str) -> List[str]:
    """Marker tokens inside comments of ``text``, in order, once each."""
    out: List[str] = []
    for c in _COMMENT.findall(str(text or "")):
        out.extend(TOKEN.findall(c))
    return list(dict.fromkeys(out))


def ids(text: str) -> List[str]:
    """Atom ids any marker in ``text`` names (``from:`` and ``was:``), in order, once each."""
    out: List[str] = []
    for c in _COMMENT.findall(str(text or "")):
        out.extend(_IDS.findall(c))
    return list(dict.fromkeys(out))


def any_rx(memory_id: str) -> "re.Pattern":
    """A one-line comment naming ``memory_id`` as ``from:m:`` or ``was:m:``."""
    return re.compile(r"<!--[^\n]*?(?<![\w:])(?:from|was):m:" + re.escape(str(memory_id)) + r"(?![\w-])[^\n]*?-->")


def was_rx(memory_id: str) -> "re.Pattern":
    return re.compile(r"(?<![\w:])was:m:" + re.escape(str(memory_id)) + r"(?![\w-])")


def comment(toks: Iterable[str]) -> str:
    toks = [t for t in toks if t]
    return f"<!-- {' '.join(toks)} -->" if toks else ""


def dropped(before: str, after: str) -> Set[str]:
    """Marker tokens ``before`` has and ``after`` lacks."""
    return set(tokens(before)) - set(tokens(after))


def keep(before: str, after: str) -> Tuple[str, List[str]]:
    """``after`` with dropped markers put back: each changed block's lost tokens go, as one comment, on the
    last line of what replaced it. -> (text, tokens of blocks deleted outright: still lost)."""
    if not dropped(before, after):
        return after, []
    old, new = before.split("\n"), after.split("\n")
    out = list(new)
    lost: List[str] = []
    sm = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        gone = [t for t in tokens("\n".join(old[i1:i2])) if t not in set(tokens("\n".join(new[j1:j2])))]
        if not gone:
            continue
        if j2 <= j1:
            lost.extend(gone)
            continue
        at = j2 - 1
        while at > j1 and not out[at].strip():
            at -= 1
        out[at] = out[at].rstrip() + " " + comment(gone)
    text = "\n".join(out)
    return text, [t for t in lost if t not in set(tokens(text))]
