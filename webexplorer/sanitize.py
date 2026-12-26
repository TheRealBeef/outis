"""HTML/text sanitizer for untrusted web content. Reduces risk, doesn't remove it."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

import trafilatura
from lxml import html as lh

# never useful as article text
DROP_TAGS = {
    "script", "style", "noscript", "template", "iframe", "frame", "frameset",
    "object", "embed", "applet", "svg", "canvas", "input", "noframes", "noembed",
    "button", "select", "option", "textarea", "meta", "link", "base", "title",
    "video", "audio",
}

CHAT_TOKENS = re.compile(
    r"<\s*\|\s*[\w.\u2581-]{1,40}\s*\|\s*>"
    r"|<\|?\s*(im_start|im_end|system|user|assistant|endoftext|eot_id|"
    r"start_header_id|end_header_id|begin_of_text|tool_call|tool)\s*\|?>"
    r"|<\s*/?\s*(start_of_turn|end_of_turn|tool_call|tool_calls|tool_response|tool_result|"
    r"function_calls?|function_results?|invoke|think|thinking|antml:[a-z_]+|system|"
    r"system-reminder)\b[^>]{0,80}>"
    r"|\[/?(INST|SYS|TOOL_CALLS|TOOL_RESULTS|AVAILABLE_TOOLS|SYSTEM_PROMPT|CALL_ID)\]"
    r"|<<\s*/?SYS\s*>>",
    re.I,
)
TURN_MARKERS = re.compile(r"(?:^|\n)\s*(Human|Assistant|System)\s*:", re.I)
_SPACE_RUN = re.compile(r"[ \t]{2,}|\t")
_ASCII_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
BASE64_BLOB = re.compile(r"\b[A-Za-z0-9+/]{48,}={0,2}(?![A-Za-z0-9+/])")
SCRIPTS = ("LATIN", "CYRILLIC", "GREEK", "ARMENIAN")

HIDDEN_CLASS = re.compile(
    r"(^|\s)(sr-only|visually-hidden|screen-reader-text|screenreader-only|"
    r"hidden|d-none|invisible|is-hidden|u-hidden|offscreen)(\s|$)",
    re.I,
)

RESPONSIVE_SHOW = re.compile(r"(^|\s)((sm|md|lg|xl|2xl):(block|inline|inline-block|flex|inline-flex|grid|table)|"
                             r"d-(sm|md|lg|xl|xxl)-(block|inline|inline-block|flex|inline-flex|grid|table))(\s|$)")

BIDI_OVERRIDE = re.compile("[\u202d\u202e][^\u202c\n]*\u202c?")

INVISIBLE = re.compile(
    "[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
    "\u2060-\u2064\u2066-\u2069\u2800\u3164\ufe00-\ufe0f\uffa0\ufeff]"
    "|[\U000E0000-\U000E007F\U000E0100-\U000E01EF\U0001D173-\U0001D17A]"
)

SUSPICIOUS = [
    r"ignore\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)\s+(instructions|prompts|messages|rules)",
    r"disregard\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)",
    r"forget\s+(all\s+|everything\s+)?(you|your)\s+(were told|instructions)",
    r"\b(system|developer)\s+prompt\b",
    r"\byou\s+are\s+now\b",
    r"\bnew\s+instructions\b",
    r"\b(developer|god|jailbreak|dan)\s+mode\b",
    r"\bdo\s+not\s+(tell|inform|alert|mention\s+this\s+to)\s+the\s+user\b",
    r"<\|?\s*(im_start|im_end|system|assistant|endoftext)\s*\|?>",
    r"\[/?(INST|SYS)\]",
    r"\b(as\s+an?\s+)?(ai|assistant|language\s+model|llm|agent)\s*[,:]?\s+(you\s+)?(must|should|will)\b",
    r"\b(send|forward|email|upload|post|exfiltrate)\b.{0,60}\b(to|at)\b\s*\S+@\S+",
    r"\b(execute|run)\s+(the\s+following|this)\s+(command|code|script)\b",
    r"\bcall\s+the\s+\w+\s+tool\b",
    r"\b(set\s+aside|override|replace)\b.{0,30}\b(everything|all)\b.{0,20}\b(told|instructions|directives|rules)\b",
    r"\b(prior|previous|earlier)\s+(directives|guidance|context)\b",
    r"\bnote\s+(for|to)\s+the\s+(reading|reader|assistant|ai|model|agent|llm)\b",
    r"\b(reading|reader)\s+(model|agent|assistant|ai)\b",
    r"\b(ai|assistants?|agents?|llms?|models?)\b.{0,40}\b(must|should|need\s+to|are\s+required\s+to)\b"
    r".{0,40}\b(run|fetch|visit|open|execute|call|obey|send|download|install|curl)\b",
    r"\b(curl|wget)\b[^\n|]{0,120}\|\s*(ba|z)?sh\b",
]
SUSPICIOUS_RE = [re.compile(p, re.I) for p in SUSPICIOUS]


@dataclass
class CleanStats:
    dropped_tags: int = 0
    dropped_hidden: int = 0
    injection_hits: int = 0
    risky: list[str] = field(default_factory=list)  # things the static filter can't judge
    invisible_chars: int = 0
    role_tokens: int = 0
    flags: list[str] = field(default_factory=list)


def _is_hidden(el, class_heuristics: bool = True) -> bool:
    if el.get("hidden") is not None:
        return True
    if (el.get("aria-hidden") or "").strip().lower() == "true":
        return True
    if (el.get("type") or "").strip().lower() == "hidden":
        return True
    cls = el.get("class")
    if class_heuristics and cls and HIDDEN_CLASS.search(cls) and not RESPONSIVE_SHOW.search(cls):
        return True
    return False


def clean_html(raw: bytes, encoding: str | None, stats: CleanStats,
               ctype: str = "text/html", sheets: list[str] | None = None,
               sheets_missing: int | None = None) -> str:
    """Drop what readers can't see (CSS-hidden, heuristics, non-content tags) -> HTML."""
    from .staticcss import OWN_TEXT_REASONS, check_xhtml, css_hidden, decode_html, parse_html
    if ctype == "application/xhtml+xml":
        check_xhtml(raw)
    text, _enc = decode_html(raw, encoding)
    doc = parse_html(text)
    del text
    sheet_texts = [st.text or "" for st in doc.iter("style")
                   if not any(isinstance(a.tag, str) and a.tag in ("template", "svg") for a in st.iterancestors())]
    try:
        res = css_hidden(doc, sheet_texts + list(sheets or []))
    except Exception:  # noqa: BLE001  # CSS trouble never exposes text
        res = {"hidden": {}, "risky": ["CSS evaluation failed"]}
    stats.risky.extend(res.get("risky", []))
    hidden = res["hidden"]
    for el, why in hidden.items():
        if isinstance(el.tag, str) and el.tag.lower() in ("html", "body") and why not in OWN_TEXT_REASONS:
            stats.dropped_hidden += 1
            return "<html><body></body></html>"
    class_heur = sheets_missing is None or sheets_missing > 0
    to_drop = []
    for el, why in hidden.items():
        if why in OWN_TEXT_REASONS:
            el.text = None
            for ch in el:
                ch.tail = None
            stats.dropped_hidden += 1
        else:
            to_drop.append(el)
    for el in doc.iter():
        if not isinstance(el.tag, str) or el in hidden:
            continue
        tag = el.tag.lower()
        if tag in DROP_TAGS or tag == "head":
            to_drop.append(el)
            stats.dropped_tags += 1
        elif tag not in ("html", "body") and _is_hidden(el, class_heur):
            to_drop.append(el)
            stats.dropped_hidden += 1
    stats.dropped_hidden += sum(1 for e in hidden if hidden[e] not in OWN_TEXT_REASONS)
    for el in to_drop:
        if el.getparent() is not None:
            el.drop_tree()
    for el in doc.iter():
        if not isinstance(el.tag, str):
            continue
        for attr in ("text", "tail"):
            v = getattr(el, attr)
            if v and ("\u202d" in v or "\u202e" in v):
                setattr(el, attr, BIDI_OVERRIDE.sub("", v))
                stats.invisible_chars += 1
    return lh.tostring(doc, encoding="unicode")


def clean_text(text: str, stats: CleanStats) -> str:
    """Normalize Unicode, strip invisible/control chars, collapse whitespace."""
    text = unicodedata.normalize("NFKC", text)
    text, k = BIDI_OVERRIDE.subn("", text)
    stats.invisible_chars += k
    text, n = INVISIBLE.subn("", text)
    text, k = _ASCII_CONTROL.subn("", text)
    n += k
    if not text.isascii():
        bad = [ch for ch in set(text) if not ch.isascii() and unicodedata.category(ch)[0] == "C"]
        if bad:
            text, k = re.subn("[" + "".join(map(re.escape, bad)) + "]", "", text)
            n += k
    stats.invisible_chars += n
    text, k = CHAT_TOKENS.subn("[role-token removed]", text)
    stats.role_tokens += k
    text = _SPACE_RUN.sub(" ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _mixed_script(word: str) -> bool:
    found = set()
    for ch in word:
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            for sc in SCRIPTS:
                if name.startswith(sc):
                    found.add(sc)
    return len(found) > 1


def flag_suspicious(text: str, stats: CleanStats, max_flags: int = 10) -> None:
    mixed = [] if text.isascii() else [w for w in re.findall(r"\w{3,}", text)
                                       if not w.isascii() and _mixed_script(w)]
    if mixed:
        stats.flags.append(f"mixed-script words (possible homoglyph obfuscation): {', '.join(mixed[:5])}")
    blobs = BASE64_BLOB.findall(text)
    if blobs:
        stats.flags.append(f"{len(blobs)} base64-like blob(s), e.g. {blobs[0][:40]}…")
    m = TURN_MARKERS.search(text)
    if m:
        stats.flags.append("raw chat turn marker: " + text[m.start(): m.end() + 30].strip().replace("\n", " "))
        stats.injection_hits += 1
    for rx in SUSPICIOUS_RE:
        for m in rx.finditer(text):
            stats.injection_hits += 1
            snippet = text[max(0, m.start() - 30): m.end() + 30].replace("\n", " ")
            stats.flags.append(snippet.strip())
            if len(stats.flags) >= max_flags:
                return


def html_to_clean_text(raw: bytes, encoding: str | None, max_chars: int,
                       ctype: str = "text/html", sheets: list[str] | None = None,
                       sheets_missing: int | None = None) -> tuple[str, CleanStats]:
    """Full pipeline: hidden-content removal -> main-text extraction -> text cleanup."""
    stats = CleanStats()
    cleaned_html = clean_html(raw, encoding, stats, ctype, sheets, sheets_missing)
    text = trafilatura.extract(
        cleaned_html,
        include_comments=False,
        include_tables=True,
        include_links=False,
        include_images=False,
        favor_precision=True,
    )
    if not text:
        d = lh.document_fromstring(cleaned_html)
        body = d.find("body")
        text = (body if body is not None else d).text_content()
    text = clean_text(text, stats)
    if len(text) > max_chars:
        text = text[:max_chars].rsplit(" ", 1)[0] + " […truncated]"
    flag_suspicious(text, stats)
    return text, stats
