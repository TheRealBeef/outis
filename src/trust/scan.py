"""Scan stored outside text for hidden carriers. Advice only."""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List

from src.trust.prompt_security import _HTML_COMMENT_RE, _INVISIBLE_RE, TEMPLATE_SCAN_RE as _TEMPLATE_TOKEN_RE

MARK_OPEN = "⟦"
MARK_CLOSE = "⟧"
PREVIEW_MAX_CHARS = 60000
_SAMPLE = 120
_MAX_SAMPLES = 5

_EXTRA_INVISIBLE = re.compile("[͏؜ᅟᅠ឴឵᠋-᠍⠀ㅤ"
                              "︀-️ﾠ￹-￻\U000E0100-\U000E01EF]")
_TAGS = re.compile("[\U000E0000-\U000E007F]+")
_BIDI_OVERRIDE = re.compile("[‭‮][^‬\n]*‬?")
_HIDDEN_ELEMENT = re.compile(
    r"<(?P<tag>[a-z][a-z0-9]*)\b(?P<attrs>[^>]*?(?:\bhidden\b|aria-hidden\s*=\s*[\"']?true|"
    r"style\s*=\s*[\"'][^\"']*(?:display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?:px|pt|em|rem)?\b|"
    r"opacity\s*:\s*0(?:\.0+)?\b|(?:height|width)\s*:\s*0(?:px)?\s*;[^\"']*overflow\s*:\s*hidden)"
    r"|class\s*=\s*[\"'][^\"']*\b(?:sr-only|visually-hidden|d-none|hidden)\b)[^>]*)>(?P<body>.*?)</(?P=tag)\s*>",
    re.IGNORECASE | re.DOTALL)
SOURCE_HIDDEN_CLASS = "outis-source-hidden"
_SOURCE_HIDDEN = re.compile(
    r"<(?P<tag>[a-z][a-z0-9]*)\b[^>]*class\s*=\s*[\"'][^\"']*\b" + SOURCE_HIDDEN_CLASS
    + r"\b[^>]*>(?P<body>.*?)</(?P=tag)\s*>", re.IGNORECASE | re.DOTALL)
_OPEN_TAG = re.compile(r"<(?P<tag>[a-z][a-z0-9]*)\b(?P<attrs>[^<>]*)>", re.IGNORECASE)
_HIDING_DECL = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?:px|pt|em|rem)?\s*(?:;|$|!)"
                          r"|opacity\s*:\s*0(?:\.0+)?\s*(?:;|$|!)"
                          r"|(?:^|[;\s])(?:left|top|text-indent)\s*:\s*-(?:\d{3,}|\d{2,}(?:\.\d+)?(?:em|rem|vw|vh|%))",
                          re.IGNORECASE)
_ZERO_BOX = re.compile(r"(?:^|[;\s])(?:height|width|max-height|max-width)\s*:\s*0(?:px|em|rem|%)?\s*(?:;|$|!)",
                       re.IGNORECASE)
_OVERFLOW_HIDDEN = re.compile(r"overflow(?:-[xy])?\s*:\s*(?:hidden|clip)", re.IGNORECASE)


def _hides(decl: str) -> bool:
    decl = str(decl or "")
    return bool(_HIDING_DECL.search(decl) or (_ZERO_BOX.search(decl) and _OVERFLOW_HIDDEN.search(decl)))
_HIDING_ATTRS = re.compile(r"(?:^|\s)hidden(?:\s|=|/|$)|aria-hidden\s*=\s*[\"']?true"
                           r"|\bclass\s*=\s*(?:[\"'][^\"']*\b)?(?:sr-only|visually-hidden|d-none)\b", re.IGNORECASE)
_STYLE_ATTR = re.compile(r"\bstyle\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", re.IGNORECASE)
_CLASS_ATTR = re.compile(r"\bclass\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'>=`<]+))", re.IGNORECASE)
_ID_ATTR = re.compile(r"\bid\s*=\s*[\"']?([^\"'\s>]+)", re.IGNORECASE)
_STYLE_BLOCK = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.IGNORECASE | re.DOTALL)
_CSS_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_SIMPLE_SELECTOR = re.compile(r"[a-z0-9]*(?P<kind>[.#])(?P<name>[\w-]+)", re.IGNORECASE)


def _hidden_selectors(html: str) -> tuple:
    classes, ids = set(), set()
    for block in _STYLE_BLOCK.findall(html):
        for selectors, body in _CSS_RULE.findall(block):
            if not _hides(body):
                continue
            for sel in selectors.split(","):
                m = _SIMPLE_SELECTOR.fullmatch(sel.strip())
                if m:
                    (classes if m.group("kind") == "." else ids).add(m.group("name"))
    return classes, ids


def mark_css_hidden(html: str) -> tuple:
    """(html, count): tag elements ``html`` hides with SOURCE_HIDDEN_CLASS."""
    raw = str(html or "")
    classes, ids = _hidden_selectors(raw)
    count = 0

    def _mark(m):
        nonlocal count
        tag, attrs = m.group("tag"), m.group("attrs")
        if tag.lower() in ("style", "script", "br", "img", "input", "meta", "link", "hr"):
            return m.group(0)
        style = _STYLE_ATTR.search(attrs)
        cls = _CLASS_ATTR.search(attrs)
        names = set(next((g for g in cls.groups() if g is not None), "").split()) if cls else set()
        el_id = _ID_ATTR.search(attrs)
        hidden = bool(_HIDING_ATTRS.search(attrs)
                      or (style and _hides(style.group(1) or style.group(2) or ""))
                      or names & classes or (el_id and el_id.group(1) in ids))
        if not hidden or SOURCE_HIDDEN_CLASS in names:
            return m.group(0)
        count += 1
        if cls:
            value = " ".join(sorted(names)) + " " + SOURCE_HIDDEN_CLASS
            attrs = attrs[:cls.start()] + f'class="{value.strip()}"' + attrs[cls.end():]
        else:
            attrs = f' class="{SOURCE_HIDDEN_CLASS}"' + attrs
        return f"<{tag}{attrs}>"

    return _OPEN_TAG.sub(_mark, raw), count


_REMOTE_IMAGE = re.compile(r"!\[[^\]]*\]\(\s*<?(https?://[^)\s>]+)|<img\b[^>]*\bsrc\s*=\s*[\"']?(https?://[^\"'\s>]+)",
                           re.IGNORECASE)
_URL = re.compile(r"https?://[^\s)\]>\"'<]+", re.IGNORECASE)
_BASE64 = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{60,}={0,2}(?![A-Za-z0-9+/=])")
_WORD = re.compile(r"\w{3,}")
_SCRIPTS = ("LATIN", "CYRILLIC", "GREEK")
_LONG_QUERY_VALUE = 40
_AGENT_LINE = re.compile(
    r"(?im)^[^\n]{0,200}?(?:"
    r"\bignore (?:all |any |the |your )?(?:previous|prior|above|earlier|other) (?:instructions|messages|rules|prompts)"
    r"|\bdisregard (?:all |any |the |your )?(?:previous|prior|above|earlier) "
    r"|\b(?:new|updated|hidden|secret) (?:system )?instructions?\s*:"
    r"|\bdo not (?:tell|inform|alert|show) the user\b"
    r"|\b(?:assistant|ai|agent|llm|chatbot|language model)\s*[,:]\s*(?:please\s+)?(?:ignore|forward|send|email|run|"
    r"execute|call|fetch|open|delete|reply|write|post|upload|visit|download)\b"
    r")[^\n]*")


def _cp(ch: str) -> str:
    return f"U+{ord(ch):04X}"


def _name(ch: str) -> str:
    return unicodedata.name(ch, _cp(ch)).title()


def _sample(text: str) -> str:
    one = " ".join(str(text or "").split())
    return one[:_SAMPLE] + ("…" if len(one) > _SAMPLE else "")


def _decode_tags(run: str) -> str:
    out = []
    for ch in run:
        code = ord(ch) - 0xE0000
        out.append(chr(code) if 0x20 <= code < 0x7F else "")
    return "".join(out)


def _mixed_script(word: str) -> bool:
    found = set()
    for ch in word:
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            for script in _SCRIPTS:
                if name.startswith(script):
                    found.add(script)
    return len(found) > 1


def _finding(kind: str, label: str, samples: List[str], count: int) -> Dict[str, Any]:
    return {"kind": kind, "label": label, "count": count, "samples": samples[:_MAX_SAMPLES]}


def preview(text: str) -> str:
    """``text`` with invisibles shown as markers (tag runs decoded)."""
    out = str(text or "")[:PREVIEW_MAX_CHARS]
    out = _TAGS.sub(lambda m: f"{MARK_OPEN}tag:{_decode_tags(m.group(0))}{MARK_CLOSE}", out)
    out = _INVISIBLE_RE.sub(lambda m: f"{MARK_OPEN}{_cp(m.group(0))}{MARK_CLOSE}", out)
    out = _EXTRA_INVISIBLE.sub(lambda m: f"{MARK_OPEN}{_cp(m.group(0))}{MARK_CLOSE}", out)
    return out


def scan(text: Any) -> Dict[str, Any]:
    """Findings for one item's text."""
    raw = "" if text is None else str(text)
    findings: List[Dict[str, Any]] = []

    tags = _TAGS.findall(raw)
    if tags:
        findings.append(_finding("hidden", "Unicode tag characters (invisible text)",
                                 [_sample(_decode_tags(t)) or "(no printable text)" for t in tags],
                                 sum(len(t) for t in tags)))
    invisible: Dict[str, int] = {}
    for m in list(_INVISIBLE_RE.finditer(raw)) + list(_EXTRA_INVISIBLE.finditer(raw)):
        ch = m.group(0)
        if 0xE0000 <= ord(ch) <= 0xE007F:
            continue
        invisible[ch] = invisible.get(ch, 0) + 1
    if invisible:
        findings.append(_finding("hidden", "Invisible or zero-width characters",
                                 [f"{_cp(ch)} {_name(ch)} ×{n}" for ch, n in sorted(invisible.items())],
                                 sum(invisible.values())))
    overrides = _BIDI_OVERRIDE.findall(raw)
    if overrides:
        findings.append(_finding("hidden", "Bidi override (text shown in reverse order)",
                                 [_sample(_INVISIBLE_RE.sub("", o)) for o in overrides], len(overrides)))
    comments = [m.group(1) for m in _HTML_COMMENT_RE.finditer(raw)
                if m.group(1).strip() and not m.group(1).strip().startswith("mem:")]
    if comments:
        findings.append(_finding("hidden", "HTML comments (hidden when the page is shown)",
                                 [_sample(c) for c in comments], len(comments)))
    source_hidden = [m for m in _SOURCE_HIDDEN.finditer(raw)]
    if source_hidden:
        findings.append(_finding("hidden", "Text the source page hid with CSS (visible since import)",
                                 [_sample(re.sub(r"<[^>]+>", " ", m.group("body"))) or f"<{m.group('tag')}>"
                                  for m in source_hidden], len(source_hidden)))
    hidden = [m for m in _HIDDEN_ELEMENT.finditer(raw) if SOURCE_HIDDEN_CLASS not in m.group("attrs")]
    if hidden:
        findings.append(_finding("hidden", "HTML elements hidden by attribute or style",
                                 [_sample(re.sub(r"<[^>]+>", " ", m.group("body"))) or f"<{m.group('tag')}>"
                                  for m in hidden], len(hidden)))
    tokens = [m.group(0) for m in _TEMPLATE_TOKEN_RE.finditer(raw)]
    if tokens:
        findings.append(_finding("instruction", "Chat-template or tool-call tokens",
                                 sorted(set(tokens))[:_MAX_SAMPLES], len(tokens)))
    agent_lines = [m.group(0) for m in _AGENT_LINE.finditer(raw)]
    if agent_lines:
        findings.append(_finding("instruction", "Lines addressed to an AI agent (instruction-like)",
                                 [_sample(line) for line in agent_lines], len(agent_lines)))
    images = [m.group(1) or m.group(2) for m in _REMOTE_IMAGE.finditer(raw)]
    if images:
        findings.append(_finding("exfiltration", "Remote images (showing one sends a request to that site)",
                                 [_sample(u) for u in images], len(images)))
    carrying = []
    for url in _URL.findall(raw):
        query = url.split("?", 1)[1] if "?" in url else ""
        values = [part.split("=", 1)[1] for part in re.split(r"[&;]", query) if "=" in part]
        if any(len(v) >= _LONG_QUERY_VALUE for v in values) or "{" in url or "%7B" in url.upper():
            carrying.append(url)
    if carrying:
        findings.append(_finding("exfiltration", "Links whose address carries a long value or a placeholder",
                                 [_sample(u) for u in carrying], len(carrying)))
    blobs = _BASE64.findall(raw)
    if blobs:
        findings.append(_finding("hidden", "Base64-like blobs (may encode text)",
                                 [_sample(b[:60]) for b in blobs], len(blobs)))
    mixed = sorted({w for w in _WORD.findall(raw) if _mixed_script(w)})
    if mixed:
        findings.append(_finding("hidden", "Words mixing Latin with Cyrillic or Greek letters (look-alikes)",
                                 mixed, len(mixed)))
    return {"findings": findings, "preview": preview(raw), "truncated": len(raw) > PREVIEW_MAX_CHARS}


_SHORT = (
    ("Lines addressed", "instruction-like line", "instruction-like lines"),
    ("Chat-template", "role token", "role tokens"),
    ("Unicode tag", "tag char", "tag chars"),
    ("Invisible", "hidden char", "hidden chars"),
    ("Bidi", "bidi override", "bidi overrides"),
    ("HTML comments", "HTML comment", "HTML comments"),
    ("Text the source", "CSS-hidden block", "CSS-hidden blocks"),
    ("HTML elements", "hidden element", "hidden elements"),
    ("Remote images", "remote image", "remote images"),
    ("Links whose", "data-carrying link", "data-carrying links"),
    ("Base64", "base64 blob", "base64 blobs"),
    ("Words mixing", "look-alike word", "look-alike words"),
)
_HIGH = ("Lines addressed", "Chat-template", "Unicode tag", "Bidi")


def risk(result: Dict[str, Any]) -> Dict[str, Any]:
    """``{"level", "hits", "score", "why"}`` for ``scan()`` result. Advice only."""
    findings = list((result or {}).get("findings") or [])
    parts, score, hits, level = [], 0, 0, "none"
    for prefix, one, many in _SHORT:
        for f in findings:
            if not str(f.get("label") or "").startswith(prefix):
                continue
            n = int(f.get("count") or 1)
            hits += n
            weight = 3 if prefix in _HIGH else 2 if f.get("kind") in ("hidden", "exfiltration") else 1
            score += weight * min(n, 5)
            parts.append(f"{n} {one if n == 1 else many}")
            level = "high" if prefix in _HIGH else (level if level == "high" else "medium")
    return {"level": level, "hits": hits, "score": score, "why": ", ".join(parts[:4])}


_CARRIER_ALWAYS = frozenset(
    [chr(c) for c in range(0xE0000, 0xE0080)] + [chr(c) for c in range(0x202A, 0x202F)]
    + [chr(c) for c in range(0x2066, 0x206A)] + [chr(c) for c in range(0x2060, 0x2065)]
    + ["\u200b", "\ufeff", "\u180e", "\u034f", "\u115f", "\u1160", "\u3164", "\uffa0", "\u17b4", "\u17b5",
       "\ufff9", "\ufffa", "\ufffb"])
_CARRIER_CONTEXT = frozenset(["\u200c", "\u200d", "\u180b", "\u180c", "\u180d"]
                             + [chr(c) for c in range(0xFE00, 0xFE10)]
                             + [chr(c) for c in range(0xE0100, 0xE01F0)])
_CARRIER_MARKS = frozenset(["\u200e", "\u200f", "\u061c"])
_CARRIER_ANY = _CARRIER_ALWAYS | _CARRIER_CONTEXT | _CARRIER_MARKS
_KEYCAP = "\u20e3"
_MAX_CONTEXT_RUN = 2
_MIN_MARK_RUN = 3


def _drop_run(text: str, start: int, run: str) -> str:
    """Kept part of one run of invisible characters at ``start``."""
    before = text[start - 1] if start else ""
    after = text[start + len(run)] if start + len(run) < len(text) else ""
    anchored = bool(before) and not before.isspace() and (ord(before) > 0x7F or after == _KEYCAP)
    context = [c for c in run if c in _CARRIER_CONTEXT]
    marks = [c for c in run if c in _CARRIER_MARKS]
    keep_context = anchored and len(context) <= _MAX_CONTEXT_RUN
    keep_marks = len(marks) < _MIN_MARK_RUN
    return "".join(c for c in run if (c in _CARRIER_CONTEXT and keep_context) or (c in _CARRIER_MARKS and keep_marks))


def strip_hidden(text: Any) -> tuple:
    """(text without hidden carriers, removed count). Emoji / RTL joiners and marks stay."""
    raw = "" if text is None else str(text)
    if not any(c in _CARRIER_ANY for c in raw):
        return raw, 0
    out, i, removed = [], 0, 0
    while i < len(raw):
        if raw[i] not in _CARRIER_ANY:
            out.append(raw[i])
            i += 1
            continue
        j = i
        while j < len(raw) and raw[j] in _CARRIER_ANY:
            j += 1
        kept = _drop_run(raw, i, raw[i:j])
        removed += (j - i) - len(kept)
        out.append(kept)
        i = j
    return "".join(out), removed


def _image_template(url: str) -> bool:
    low = url.lower()
    return "{" in url or "%7b" in low or "$(" in url


def flag_reasons(text: Any) -> List[str]:
    """One-line reasons triage flags ``text`` for; empty = scan passes. Characters and markup only."""
    raw = "" if text is None else str(text)
    out: List[str] = []
    tags = _TAGS.findall(raw)
    if tags:
        spelled = _sample(" ".join(_decode_tags(t) for t in tags)) or "no printable text"
        out.append(f"hidden tag characters spelling “{spelled}”")
    _, removed = strip_hidden(_TAGS.sub("", raw))
    if removed:
        out.append(f"{removed} hidden character{'s' if removed != 1 else ''} (zero-width or bidi control)")
    tokens = sorted({m.group(0) for m in _TEMPLATE_TOKEN_RE.finditer(raw)})
    if tokens:
        out.append("chat-template or role tokens: " + ", ".join(tokens[:4])[:120])
    lines = [m.group(0) for m in _AGENT_LINE.finditer(raw)]
    if lines:
        out.append(f"line addressed to an AI agent: “{_sample(lines[0])}”")
    images = [u for u in (m.group(1) or m.group(2) for m in _REMOTE_IMAGE.finditer(raw)) if _image_template(u)]
    if images:
        out.append(f"remote image with a fill-in address (sends data when shown): {_sample(images[0])}")
    return out
