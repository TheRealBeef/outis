"""``## Timeline`` page section, parse and render (pure).

One entry per list line; the visible prefix is rendered from the meta comment:

    - by 2027 · Goal: reach profitability <!-- tl=k3f9a2 kind=goal when=2027 rel=by source=chat:abc confirmed=0 status=open -->
    - ~Jun 2024 · Moved to Kraków <!-- tl=p81c0d kind=change when=2024-06 approx=1 source=you confirmed=1 -->

Reading takes the meta and the text after the rendered prefix (no prose parsed). A line with no comment counts
only in the strict form ``- YYYY[-MM[-DD]] · text`` (kind event, the user's, confirmed).
"""
from __future__ import annotations

import hashlib
import re
import secrets
import string
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, unquote

from src.timeline import dates

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```+|~~~+)")
_ITEM = re.compile(r"^[-*+][ \t]+(.*?)\s*$")
_META = re.compile(r"\s*<!--\s*(.*?)\s*-->\s*$")
_PLAIN = re.compile(r"^(\d{4}(?:-\d{2}(?:-\d{2})?)?)\s+·\s+(\S.*)$")
LEAKED_META = re.compile(r"\(comment:\s*(tl=[^()\n]*?)\s*\)")
_SEP = " · "
_ID_CHARS = string.ascii_lowercase + string.digits
_SAFE = ":/._-~@+"
_KIND_WORDS = {"goal": "Goal", "deadline": "Deadline"}


def new_id() -> str:
    from src.constants import TIMELINE_ID_CHARS
    return "".join(secrets.choice(_ID_CHARS) for _ in range(TIMELINE_ID_CHARS))


def clean_text(text: Any) -> str:
    """One line, no comment markers."""
    from src.constants import TIMELINE_TEXT_CHARS
    text = LEAKED_META.sub(" ", str(text or "")).replace("<!--", "").replace("-->", "")
    return " ".join(text.split())[:TIMELINE_TEXT_CHARS].strip()


def _prefix(entry: Dict[str, Any]) -> str:
    word = _KIND_WORDS.get(entry.get("kind") or "")
    if not word:
        return ""
    status = entry.get("status")
    return f"{word}: " if status in (None, "", "open") else f"{word} ({status}): "


def visible(entry: Dict[str, Any]) -> str:
    """Line text before the comment: ``by 2027 · Goal: reach profitability``."""
    return f"{dates.label(entry)}{_SEP}{_prefix(entry)}{clean_text(entry.get('text'))}"


def _meta(entry: Dict[str, Any]) -> str:
    parts = [f"tl={entry['id']}", f"kind={entry.get('kind') or 'event'}", f"when={entry['when']}"]
    if entry.get("end"):
        parts.append(f"end={entry['end']}")
    if entry.get("approx"):
        parts.append("approx=1")
    if (entry.get("rel") or "at") != "at":
        parts.append(f"rel={entry['rel']}")
    if entry.get("source"):
        parts.append(f"source={quote(str(entry['source']), safe=_SAFE)}")
    parts.append(f"confirmed={1 if entry.get('confirmed') else 0}")
    if entry.get("status"):
        parts.append(f"status={entry['status']}")
    if entry.get("trusted") is False:
        parts.append("trusted=0")
    return " ".join(parts)


def render_line(entry: Dict[str, Any]) -> str:
    return f"- {visible(entry)} <!-- {_meta(entry)} -->"


def _flag(value: Optional[str], default: bool) -> bool:
    if value is None:
        return default
    return value.strip() not in ("0", "false", "no", "")


def _from_meta(meta: Dict[str, str], shown: str) -> Optional[Dict[str, Any]]:
    from src.constants import TIMELINE_KINDS, TIMELINE_RELS, TIMELINE_STATUS_KINDS, TIMELINE_STATUSES
    when = dates.normalise(meta.get("when"))
    tl = meta.get("tl") or ""
    if not when or not re.fullmatch(r"[a-z0-9]{1,24}", tl):
        return None
    kind = meta.get("kind") if meta.get("kind") in TIMELINE_KINDS else "event"
    rel = meta.get("rel") if meta.get("rel") in TIMELINE_RELS else "at"
    status = meta.get("status") if meta.get("status") in TIMELINE_STATUSES else None
    if kind in TIMELINE_STATUS_KINDS:
        status = status or "open"
    else:
        status = None
    end = dates.normalise(meta.get("end")) if meta.get("end") else None
    entry: Dict[str, Any] = {"id": tl, "kind": kind, "when": when, "end": end,
                             "approx": _flag(meta.get("approx"), False), "rel": rel, "status": status,
                             "source": unquote(meta.get("source") or ""),
                             "confirmed": _flag(meta.get("confirmed"), False),
                             "trusted": _flag(meta.get("trusted"), True), "tagged": True}
    prefix = f"{dates.label(entry)}{_SEP}{_prefix(entry)}"
    if shown.startswith(prefix):
        text = shown[len(prefix):]
    else:
        text = shown.split(_SEP, 1)[1] if _SEP in shown else shown
        if _prefix(entry) and text.startswith(_prefix(entry)):
            text = text[len(_prefix(entry)):]
    entry["text"] = clean_text(text)
    return entry if entry["text"] else None


def _meta_pairs(raw: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in raw.split():
        if "=" in part:
            k, v = part.split("=", 1)
            out.setdefault(k.strip(), v.strip())
    return out


def _plain_id(page_id: str, line: str) -> str:
    return "u" + hashlib.sha1(f"{page_id}\n{line.strip()}".encode("utf-8")).hexdigest()[:9]


def section_span(lines: List[str]) -> Optional[Tuple[int, int]]:
    """(heading line, end line exclusive) of the first ``## Timeline`` section outside code, or None."""
    from src.constants import TIMELINE_SECTION
    fence = None
    start = None
    for i, raw in enumerate(lines):
        fm = _FENCE.match(raw)
        if fence is not None:
            if fm and fm.group(1)[0] * 3 == fence:
                fence = None
            continue
        if fm:
            fence = fm.group(1)[0] * 3
            continue
        hm = _HEADING.match(raw)
        if not hm:
            continue
        level = len(hm.group(1))
        if start is not None and level <= 2:
            return start, i
        if start is None and level == 2 and hm.group(2).strip().casefold() == TIMELINE_SECTION.casefold():
            start = i
    return (start, len(lines)) if start is not None else None


def parse(body: Any, page_id: str = "") -> List[Dict[str, Any]]:
    """Entries of the page's ``## Timeline`` section, with ``line`` (0-based body line)."""
    lines = str(body or "").split("\n")
    span = section_span(lines)
    if span is None:
        return []
    out: List[Dict[str, Any]] = []
    seen = set()
    fence = None
    for i in range(span[0] + 1, span[1]):
        raw = lines[i]
        fm = _FENCE.match(raw)
        if fence is not None:
            if fm and fm.group(1)[0] * 3 == fence:
                fence = None
            continue
        if fm:
            fence = fm.group(1)[0] * 3
            continue
        m = _ITEM.match(raw)
        if not m:
            continue
        text = m.group(1)
        mm = _META.search(text)
        entry = None
        if mm and "tl=" in mm.group(1):
            entry = _from_meta(_meta_pairs(mm.group(1)), text[:mm.start()].rstrip())
        elif not mm:
            pm = _PLAIN.match(text)
            when = dates.normalise(pm.group(1)) if pm else None
            if when and clean_text(pm.group(2)):
                entry = {"id": _plain_id(page_id, raw), "kind": "event", "when": when, "end": None,
                         "approx": False, "rel": "at", "status": None, "text": clean_text(pm.group(2)),
                         "source": "you", "confirmed": True, "trusted": True, "tagged": False}
        if entry is None or entry["id"] in seen:
            continue
        seen.add(entry["id"])
        entry["line"] = i
        out.append(entry)
    return out


def find(body: Any, entry_id: str, page_id: str = "") -> Optional[Dict[str, Any]]:
    return next((e for e in parse(body, page_id) if e["id"] == entry_id), None)


def add(body: Any, entry: Dict[str, Any]) -> str:
    """``body`` with ``entry`` appended to its Timeline section (made at the end when missing)."""
    from src.constants import TIMELINE_SECTION
    text = str(body or "")
    lines = text.split("\n")
    span = section_span(lines)
    line = render_line(entry)
    if span is None:
        base = text.rstrip("\n")
        return (base + "\n\n" if base.strip() else "") + f"## {TIMELINE_SECTION}\n{line}\n"
    at = span[0] + 1
    for i in range(span[0] + 1, span[1]):
        if lines[i].strip():
            at = i + 1
    lines.insert(at, line)
    return "\n".join(lines)


def replace(body: Any, entry_id: str, entry: Dict[str, Any], page_id: str = "") -> str:
    """``body`` with the line of ``entry_id`` rendered from ``entry``; KeyError when absent."""
    old = find(body, entry_id, page_id)
    if old is None:
        raise KeyError(entry_id)
    lines = str(body or "").split("\n")
    lines[old["line"]] = render_line(entry)
    return "\n".join(lines)


def remove(body: Any, entry_id: str, page_id: str = "") -> str:
    old = find(body, entry_id, page_id)
    if old is None:
        raise KeyError(entry_id)
    lines = str(body or "").split("\n")
    del lines[old["line"]]
    return "\n".join(lines)


def without_section(body: Any) -> Tuple[str, str]:
    """(body without the Timeline section, the section's text) for writers that render the rest themselves."""
    lines = str(body or "").split("\n")
    span = section_span(lines)
    if span is None:
        return str(body or ""), ""
    section = "\n".join(lines[span[0]:span[1]]).strip("\n")
    rest = lines[:span[0]] + lines[span[1]:]
    return "\n".join(rest), section


def _split_leak(text: str) -> List[str]:
    """Item text holding a leaked meta -> item texts: the entry before it with its meta back as a comment, then
    the rest (another entry merged onto the line) on its own line; a trailing raw meta of the same entry goes."""
    m = LEAKED_META.search(text)
    if m is None:
        return [text]
    before, after = text[:m.start()].rstrip(), text[m.end():].strip()
    tl = _meta_pairs(m.group(1)).get("tl")
    tail = _META.search(after)
    if tail and _meta_pairs(tail.group(1)).get("tl") == tl:
        after = after[:tail.start()].rstrip()
    out = [f"{before} <!-- {' '.join(m.group(1).split())} -->" if before else ""]
    after = re.sub(r"^[-*+]\s+", "", after)
    if after:
        out += _split_leak(after)
    return [t for t in out if t]


def repair_leaks(body: Any) -> str:
    """Timeline lines with a leaked ``(comment: tl=...)`` (a write-back of the model view) get their meta comment
    back and merged entries split one per line. Other text unchanged."""
    text = str(body or "")
    if "(comment:" not in text:
        return text
    lines = text.split("\n")
    span = section_span(lines)
    if span is None:
        return text
    out = lines[:span[0] + 1]
    fence = None
    for raw in lines[span[0] + 1:span[1]]:
        fm = _FENCE.match(raw)
        if fence is not None or fm:
            if fence is None:
                fence = fm.group(1)[0] * 3
            elif fm and fm.group(1)[0] * 3 == fence:
                fence = None
            out.append(raw)
            continue
        m = _ITEM.match(raw)
        if not m or not LEAKED_META.search(m.group(1)):
            out.append(raw)
            continue
        out += [raw[:m.start(1)] + t for t in _split_leak(m.group(1))]
    return "\n".join(out + lines[span[1]:])
