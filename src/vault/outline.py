"""A page's structural outline for MOC lines.

Read from the page's structure at read / index time, never a model call, never stale: fact labels
(``- Label: value``), how-to "use when" + step titles + pitfalls count, ``##`` section headings, dated log
range. Values and prose stay out; the description is the summary's first clause (else the first prose line).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C

SEP = " · "
_HEAD = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$")
_DATE = re.compile(r"^\**\s*(\d{4}-\d{2}-\d{2})\b")
_LABEL = re.compile(r"^\**([^\W\d_][^:\[\]`*]{0,47}?)\**\s*:\**\s+\S")
_USE_WHEN = re.compile(r"^\**\s*use when\s*\**\s*:\s*\**\s*(.+)$", re.I)
_BOLD = re.compile(r"^\*\*([^*]{1,60})\*\*")
_CLAUSE = re.compile(r"[.;:,!?](?:\s|$)|\s[-–—]\s|\(")
_MD = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]|\[([^\]]+)\]\([^)]*\)|[*_`>#]")
_MD_KEEP_LINKS = re.compile(r"\[\[[^\]]+\]\]|\[([^\]]+)\]\([^)]*\)()()|[*_`>#]")
_COMMENT = re.compile(r"<!--.*?-->")
_LINK_ONLY = re.compile(r"^(?:!?\[\[[^\]]+\]\][\s,]*)+$")
_STEP_HEADS = ("steps", "procedure", "how to")
_WHEN_HEADS = ("when to use", "use when")
_PITFALL_HEADS = ("pitfalls",)
_FIRST = ("status", "next step")


def _plain(text: str, links: bool = False) -> str:
    """Markdown marks dropped; ``links``: ``[[wiki links]]`` kept as written (a summary's entity links)."""
    text = _COMMENT.sub("", text or "")
    md = _MD_KEEP_LINKS if links else _MD
    text = md.sub(lambda m: m.group(0) if links and m.group(0).startswith("[[") else (
        m.group(2) or m.group(1) or m.group(3) or ""), text)
    return " ".join(text.split())


def _clause(text: str, limit: int, links: bool = False) -> str:
    text = _plain(text, links)
    masked = re.sub(r"\[\[[^\]]*\]\]", lambda m: "x" * len(m.group(0)), text)
    m = _CLAUSE.search(masked)
    if m and m.start() > 0:
        text = text[:m.start()]
    text = text.strip(" -")
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
        if text.count("[[") > text.count("]]"):
            text = text[:text.rfind("[[")].rstrip()
        text += "…"
    return text


def _lines(body: str) -> List[str]:
    out, fence = [], False
    for line in (body or "").split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
            out.append("")
            continue
        out.append("" if fence else line)
    return out


def _sections(lines: List[str]) -> List[Tuple[int, str, List[str]]]:
    """[(heading level, heading text, lines under it)]; text before the first heading has level 0."""
    out: List[Tuple[int, str, List[str]]] = [(0, "", [])]
    for line in lines:
        m = _HEAD.match(line)
        if m:
            out.append((len(m.group(1)), _plain(m.group(2)), []))
        else:
            out[-1][2].append(line)
    return out


def _more(items: List[str], limit: int) -> str:
    shown = ", ".join(items[:limit])
    return shown + (f" +{len(items) - limit} more" if len(items) > limit else "")


def _step_title(text: str) -> str:
    m = _BOLD.match(text.strip())
    if m:
        return _plain(m.group(1)).rstrip(":.")
    words = _plain(text).split()
    title = " ".join(words[:C.VAULT_MOC_STEP_WORDS])
    return title.rstrip(":.,;") + ("…" if len(words) > C.VAULT_MOC_STEP_WORDS else "")


def parts(body: str) -> Dict[str, Any]:
    """Structure of ``body``: {labels, when, steps, pitfalls, headings, log: (first, last, count)}."""
    lines = _lines(body)
    labels: List[str] = []
    seen: set = set()
    dates: List[str] = []
    when = ""
    for line in lines:
        m = _ITEM.match(line)
        text = m.group(2).strip() if m else line.strip()
        u = _USE_WHEN.match(text)
        if u and not when:
            when = _clause(u.group(1), C.VAULT_MOC_DESC_CHARS)
            continue
        if not m or m.group(1):
            continue
        d = _DATE.match(text)
        if d:
            dates.append(d.group(1))
            continue
        lab = _LABEL.match(text)
        if lab and "http" not in lab.group(1).lower():
            name = " ".join(lab.group(1).split())
            if name.lower() not in seen:
                seen.add(name.lower())
                labels.append(name)
    labels.sort(key=lambda n: (n.lower() not in _FIRST, _FIRST.index(n.lower()) if n.lower() in _FIRST else 0))
    steps: List[str] = []
    pitfalls = 0
    headings: List[str] = []
    skip = {C.FOLD_LINKS_HEADING.lower(), C.VAULT_MOC_OTHER_HEADING.lower()}
    for level, head, under in _sections(lines):
        low = head.lower()
        items = [mm.group(2) for mm in (_ITEM.match(ln) for ln in under) if mm and not mm.group(1)]
        if level == 2 and low not in skip and low not in _WHEN_HEADS:
            headings.append(head)
        if not low:
            continue
        if low in _STEP_HEADS:
            steps.extend(t for t in (_step_title(i) for i in items) if t)
        elif low in _PITFALL_HEADS:
            pitfalls += len(items)
        elif low in _WHEN_HEADS and not when:
            first = next((ln for ln in under if ln.strip()), "")
            when = _clause(_ITEM.sub(r"\2", first), C.VAULT_MOC_DESC_CHARS) if first else ""
    log = (min(dates), max(dates), len(dates)) if dates else None
    return {"labels": labels, "when": when, "steps": steps, "pitfalls": pitfalls, "headings": headings,
            "log": log}


def outline(body: str) -> str:
    """One line: what the page holds, never its values."""
    p = parts(body)
    n = C.VAULT_MOC_OUTLINE_ITEMS
    bits: List[str] = []
    if p["when"] or p["steps"]:
        if p["when"]:
            bits.append(f"use when: {p['when']}")
        if p["steps"]:
            bits.append("steps: " + _more(p["steps"], n))
        if p["pitfalls"]:
            bits.append(f"{p['pitfalls']} pitfall{'s' if p['pitfalls'] != 1 else ''}")
    elif p["labels"]:
        bits.append("has: " + _more(p["labels"], n))
    if p["log"]:
        first, last, count = p["log"]
        span = first if first == last else f"{first} to {last}"
        bits.append(f"log: {span}, {count} entr{'ies' if count != 1 else 'y'}")
    if not bits and p["headings"]:
        bits.append("sections: " + _more(p["headings"], n))
    return SEP.join(bits)


def description(fm: Optional[Dict[str, Any]], body: str) -> str:
    """The summary's first clause, else the first prose line's."""
    summary = str((fm or {}).get("summary") or "")
    if summary.strip():
        return _clause(summary, C.VAULT_MOC_DESC_CHARS, links=True)
    skip = set(_STEP_HEADS + _PITFALL_HEADS + _WHEN_HEADS)
    for line in (ln for _lv, head, under in _sections(_lines(body)) if head.lower() not in skip for ln in under):
        text = line.strip()
        if not text or text.startswith(("|", "<", "![[", "---")):
            continue
        m = _ITEM.match(line)
        inner = m.group(2).strip() if m else text
        if _DATE.match(inner) or _LABEL.match(inner) or _USE_WHEN.match(inner) or _LINK_ONLY.match(inner):
            continue
        got = _clause(inner, C.VAULT_MOC_DESC_CHARS)
        if got:
            return got
    return ""


def updated(mtime_ns: Optional[int]) -> str:
    if not mtime_ns:
        return ""
    return datetime.fromtimestamp(int(mtime_ns) / 1e9, timezone.utc).strftime("%Y-%m-%d")


def reference(fm: Optional[Dict[str, Any]], body: str) -> str:
    """Reference card outline: kind · pages · first page-map labels (no values)."""
    fm = fm or {}
    bits = [str(fm.get("ref_kind") or C.REFERENCE_CARD_KIND)]
    try:
        pages = int(fm.get("pages") or 0)
    except (TypeError, ValueError):
        pages = 0
    if pages:
        bits.append(f"{pages} page{'s' if pages != 1 else ''}")
    labels: List[str] = []
    for _lv, head, under in _sections(_lines(body)):
        if head.lower() != "page map":
            continue
        for ln in under:
            m = _ITEM.match(ln)
            if m and not m.group(1):
                label = _plain(m.group(2).split(SEP, 1)[0])
                if label and label not in labels:
                    labels.append(label)
    if labels:
        bits.append("map: " + _more(labels, C.REFERENCE_OUTLINE_LABELS))
    return SEP.join(bits)


def line(fm: Optional[Dict[str, Any]], body: str, mtime_ns: Optional[int] = None) -> str:
    """MOC decoration of one linked page: description · outline · updated <date>."""
    from src.documents.reference import is_card
    shape = reference(fm, body) if is_card(fm) else outline(body)
    bits = [b for b in (description(fm, body), shape) if b]
    day = updated(mtime_ns)
    if day:
        bits.append(f"updated {day}")
    text = SEP.join(bits)
    from core.text_clip import clip
    text = clip(text, C.VAULT_MOC_LINE_CHARS)
    return text
