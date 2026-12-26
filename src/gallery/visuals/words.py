"""Shared name helpers for the visuals modules (key / name normalising, "did you mean")."""
from __future__ import annotations

import difflib
import re
from typing import Any, Iterable, List

_NON_WORD = re.compile(r"[^a-z0-9]+")


def snake(v: Any) -> str:
    """Lower-case name with runs of other characters as one ``_`` ("Fast Run" -> "fast_run")."""
    return _NON_WORD.sub("_", str(v or "").strip().lower()).strip("_")


_NUMBERED = re.compile(r"^(.*?)[_-]?(\d+)$")


def _tie_rank(option: str):
    """Among equally close options: the base name first, then the lowest number (tail before tail_1 before
    tail_3)."""
    m = _NUMBERED.match(option)
    return (1, int(m.group(2))) if m and m.group(1) else (0, 0)


def matches(word: Any, options: Iterable[Any], n: int = 1, cutoff: float = 0.6) -> List[str]:
    """Difflib.get_close_matches, but ties go to the base / lowest-numbered option and then the given order
    (difflib breaks ties by the larger string: "tial" suggested tail_3, not tail_1)."""
    opts = list(dict.fromkeys(str(o) for o in options))
    sm = difflib.SequenceMatcher()
    sm.set_seq2(str(word))
    scored = []
    for i, o in enumerate(opts):
        sm.set_seq1(o)
        if sm.real_quick_ratio() >= cutoff and sm.quick_ratio() >= cutoff:
            r = sm.ratio()
            if r >= cutoff:
                scored.append((round(r, 9), _tie_rank(o), i, o))
    scored.sort(key=lambda x: (-x[0], x[1], x[2]))
    return [o for *_k, o in scored[:max(1, int(n))]]


def close(word: Any, options: Iterable[Any], cutoff: float = 0.6) -> str:
    """"; did you mean 'x'?" for the nearest option, else ""."""
    hit = matches(word, options, 1, cutoff)
    return f"; did you mean {hit[0]!r}?" if hit else ""


class Explain(str):
    """A result note that explains the engine (the same text for every call, nothing to fix in this call):
    visual-tool shows it once per chat. Every other note is about the call and always shown."""
