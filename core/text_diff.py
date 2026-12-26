"""Line diff + change summary (documents, wiki history)."""
from __future__ import annotations

import difflib
import re
from typing import Any, Dict, List

_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")


def _section_at(lines: List[str], index: int) -> str:
    for i in range(min(index, len(lines) - 1), -1, -1):
        m = _HEADING.match(lines[i])
        if m:
            return m.group(1).strip()
    return ""


def text_diff(old: str, new: str, a_label: str, b_label: str) -> Dict[str, Any]:
    """{summary, diff, added, removed, hunks, sections}; unified diff, whole."""
    old_lines = (old or "").splitlines()
    new_lines = (new or "").splitlines()
    if old_lines == new_lines:
        return {"summary": "No changes.", "diff": "", "added": 0, "removed": 0, "hunks": 0, "sections": []}
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    added = removed = 0
    sections: List[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        removed += i2 - i1
        added += j2 - j1
        sec = _section_at(new_lines, j1) if new_lines else _section_at(old_lines, i1)
        if sec and sec not in sections:
            sections.append(sec)
    diff = "\n".join(difflib.unified_diff(old_lines, new_lines, fromfile=a_label, tofile=b_label,
                                          lineterm="", n=3))
    hunks = sum(1 for line in diff.splitlines() if line.startswith("@@"))
    chars = len(new or "") - len(old or "")
    summary = f"{hunks} hunk(s), +{added} -{removed} lines ({chars:+d} chars)."
    if sections:
        summary += " Sections: " + "; ".join(sections) + "."
    return {"summary": summary, "diff": diff, "added": added, "removed": removed, "hunks": hunks,
            "sections": sections}
