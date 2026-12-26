"""Research document cards, fenced blocks -> plain semantic HTML."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.constants import RESEARCH_CARD_COLUMNS_RANGE, RESEARCH_CARD_STATS_MAX

CARD_TYPES = ("stat", "definition", "quote", "note", "timeline", "compare", "takeaways", "facts",
              "bottom_line", "uncertain")
_ALIASES = {"key_figure": "stat", "key_figures": "stat", "figure": "stat", "figures": "stat", "stats": "stat",
            "kpi": "stat", "aside": "note", "comparison": "compare", "pros_cons": "compare", "proscons": "compare",
            "checklist": "takeaways", "key_takeaways": "takeaways", "key_facts": "facts", "fact": "facts",
            "fact_box": "facts", "bottomline": "bottom_line", "conclusion": "bottom_line", "uncertainty": "uncertain",
            "open_questions": "uncertain", "dates": "timeline", "glossary": "definition", "term": "definition"}
DEFAULT_TITLES = {"takeaways": "Key takeaways", "facts": "Key facts", "bottom_line": "Bottom line",
                  "uncertain": "What remains uncertain"}
CARD_CLASSES = frozenset({
    "card", "card-stat", "card-definition", "card-quote", "card-note", "card-timeline", "card-compare",
    "card-takeaways", "card-facts", "card-callout", "card-title", "card-cols", "card-col", "card-col-title",
    "stat", "stat-value", "stat-label", "card-term", "quote-by",
})
_LABEL_CLASSES = ("card-title", "stat-value", "stat-label", "card-term", "quote-by", "card-col-title")

CARD_FENCE_RE = re.compile(r"^[ \t]*```[ \t]*card[ \t]+([A-Za-z][\w-]{0,30})[ \t]*\n(.*?)\n[ \t]*```[ \t]*$",
                           re.M | re.S)
_LABEL_RE = re.compile(r"\[S(\d+)\]")
_KEY_RE = re.compile(r"^\s*(title|term|by)\s*:\s*(.*?)\s*$", re.I)
_COL_RE = re.compile(r"^\s*#{2,4}\s+(.+?)\s*#*\s*$")
_QUOTE_MARKS_RE = re.compile(r"^[\"'“”‘’]+|[\"'“”‘’]+$")


def card_type(name: str) -> str:
    """Canonical card type, or "" (unknown)."""
    key = re.sub(r"[\s-]+", "_", str(name or "").strip().lower())
    key = _ALIASES.get(key, key)
    return key if key in CARD_TYPES else ""


def _one_line(text: str) -> str:
    return " ".join(str(text or "").replace("<", "&lt;").split())


def parse(kind: str, body: str) -> Dict[str, Any]:
    """{type, title, term, by, lines (non-key, unbulleted), body (no key lines), columns: [(title, body)]}."""
    out: Dict[str, Any] = {"type": card_type(kind), "raw_type": kind, "title": "", "term": "", "by": "",
                           "lines": [], "body": "", "columns": []}
    body_lines: List[str] = []
    col: Optional[Tuple[str, List[str]]] = None
    for raw in str(body or "").splitlines():
        key = _KEY_RE.match(raw)
        if key and not body_lines and not out["columns"] or (key and key.group(1).lower() == "by"):
            out[key.group(1).lower()] = key.group(2)
            continue
        head = _COL_RE.match(raw)
        if head and out["type"] == "compare":
            col = (head.group(1), [])
            out["columns"].append(col)
            continue
        if col is not None:
            col[1].append(raw)
            continue
        body_lines.append(raw)
        if raw.strip():
            out["lines"].append(re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", raw).strip())
    out["body"] = "\n".join(body_lines).strip()
    out["columns"] = [(t, "\n".join(lines).strip()) for t, lines in out["columns"]]
    return out


def _pair(line: str) -> Tuple[str, str]:
    """"a | b" (or "a: b") -> (a, b); ("", line) without separator."""
    if "|" in line:
        a, _sep, b = line.partition("|")
        return a.strip(), b.strip().strip("|").strip()
    m = re.match(r"^(.{1,60}?):\s+(.+)$", line)
    return (m.group(1).strip(), m.group(2).strip()) if m else ("", line)


# ── checks against the findings ───────────────────────────────────────────
def _labels(text: str) -> List[str]:
    return [f"S{n}" for n in _LABEL_RE.findall(str(text or ""))]


def _norm_words(text: str) -> str:
    return " ".join(re.findall(r"[\w%]+", _LABEL_RE.sub("", str(text or "")).lower()))


def stat_ok(value: str, label: str, by_label: Dict[str, List[Dict[str, Any]]], card_labels: Sequence[str] = ()) -> bool:
    """Stat number stated by finding behind its labels?"""
    from src.research.charts import is_stated, stated_numbers
    nums = stated_numbers(value)
    labels = _labels(label) or _labels(value) or list(card_labels)
    fs = [f for lb in labels for f in by_label.get(lb, [])]
    return bool(nums) and bool(fs) and any(is_stated(n, fs) for n in nums)


def quote_ok(text: str, by: str, by_label: Dict[str, List[Dict[str, Any]]]) -> bool:
    """Quoted words in finding (quote or claim) behind its labels?"""
    words = _norm_words(_QUOTE_MARKS_RE.sub("", text.strip()))
    if len(words.split()) < 3:
        return False
    for lb in _labels(by) or _labels(text):
        for f in by_label.get(lb, []):
            if words in _norm_words(f.get("quote")) or words in _norm_words(f.get("claim")):
                return True
    return False


def _fence(kind: str, lines: List[str]) -> str:
    return "```card " + kind + "\n" + "\n".join(lines) + "\n```"


def check_cards(text: str, by_label: Dict[str, List[Dict[str, Any]]]) -> Tuple[str, Dict[str, int]]:
    """Check stat and quote cards against findings.
    Returns (text, {"cards", "stats_dropped", "quotes_dropped"}).
    """
    report = {"cards": 0, "stats_dropped": 0, "quotes_dropped": 0}

    def repl(m: "re.Match[str]") -> str:
        card = parse(m.group(1), m.group(2))
        report["cards"] += 1
        if card["type"] == "stat":
            keep, plain = [], []
            card_labels = _labels(card["title"])
            for line in card["lines"]:
                value, label = _pair(line)
                if value and stat_ok(value, label, by_label, card_labels) and len(keep) < RESEARCH_CARD_STATS_MAX:
                    keep.append(f"{value} | {label}")
                else:
                    report["stats_dropped"] += 1
                    plain.append(f"- {value} {label}".rstrip() if value else f"- {label}")
            out = []
            if keep:
                out.append(_fence("stat", ([f"title: {card['title']}"] if card["title"] else []) + keep))
            if plain:
                out.append("\n".join(plain))
            return "\n\n".join(out)
        if card["type"] == "quote":
            if quote_ok(card["body"], card["by"], by_label):
                return m.group(0)
            report["quotes_dropped"] += 1
            words = _QUOTE_MARKS_RE.sub("", " ".join(card["body"].split()))
            return words + (f" ({card['by']})" if card["by"] else "")
        return m.group(0)

    return CARD_FENCE_RE.sub(repl, str(text or "")), report


# ── rendering ─────────────────────────────────────────────────────────────
def _div(cls: str, inner: str, *, block: bool = True) -> str:
    if block:
        return f'<div class="{cls}" markdown="1">\n\n{inner}\n\n</div>'
    return f'<div class="{cls}" markdown="1">{_one_line(inner)}</div>'


def _title(card: Dict[str, Any]) -> str:
    title = card["title"] or DEFAULT_TITLES.get(card["type"], "")
    return _div("card-title", title, block=False) + "\n" if title else ""


def plain_markdown(card: Dict[str, Any]) -> str:
    """Unknown/malformed card as plain text."""
    parts = [f"**{_one_line(card['title'])}**"] if card["title"] else []
    if card["term"]:
        parts.append(f"**{_one_line(card['term'])}**")
    if card["body"]:
        parts.append(card["body"])
    for t, body in card["columns"]:
        parts += [f"**{_one_line(t)}**", body]
    if card["by"]:
        parts.append(card["by"])
    return "\n\n".join(p for p in parts if p.strip())


def card_markdown(kind: str, body: str) -> str:
    """One card block -> md_in_html Markdown (or plain text)."""
    card = parse(kind, body)
    t = card["type"]
    if t == "stat":
        tiles = []
        for line in card["lines"][:RESEARCH_CARD_STATS_MAX]:
            value, label = _pair(line)
            if value:
                tiles.append(_div("stat", _div("stat-value", value, block=False) + "\n"
                                  + _div("stat-label", label, block=False)).replace("\n\n", "\n"))
        if not tiles:
            return plain_markdown(card)
        inner = _title(card) + '<div class="card-cols" markdown="1">\n' + "\n".join(tiles) + "\n</div>"
        return f'<div class="card card-stat" markdown="1">\n{inner}\n</div>'
    if t == "definition":
        if not card["term"] or not card["body"]:
            return plain_markdown(card)
        return _div("card card-definition", _div("card-term", card["term"], block=False) + "\n\n" + card["body"])
    if t == "quote":
        if not card["body"]:
            return plain_markdown(card)
        words = _QUOTE_MARKS_RE.sub("", card["body"].strip())
        quote = "\n".join("> " + ln for ln in words.splitlines())
        by = ("\n\n" + _div("quote-by", "— " + card["by"], block=False)) if card["by"] else ""
        return _div("card card-quote", _title(card) + "\n" + quote + by)
    if t == "timeline":
        items = []
        for line in card["lines"]:
            when, what = _pair(line)
            items.append(f"- **{_one_line(when)}** {what}" if when else f"- {what}")
        if not items:
            return plain_markdown(card)
        return _div("card card-timeline", _title(card) + "\n" + "\n".join(items))
    if t == "compare":
        lo, hi = RESEARCH_CARD_COLUMNS_RANGE
        cols = card["columns"]
        if not lo <= len(cols) <= hi:
            return plain_markdown(card)
        inner = "\n".join(_div("card-col", _div("card-col-title", name, block=False) + "\n\n" + text)
                          for name, text in cols)
        return _div("card card-compare", _title(card) + (card["body"] + "\n\n" if card["body"] else "")
                    + _div("card-cols", inner))
    if t == "facts":
        items = []
        for line in card["lines"]:
            key, value = _pair(line)
            items.append(f"- **{_one_line(key)}:** {value}" if key else f"- {value}")
        if not items:
            return plain_markdown(card)
        return _div("card card-facts", _title(card) + "\n" + "\n".join(items))
    if t == "takeaways":
        if not card["lines"]:
            return plain_markdown(card)
        return _div("card card-takeaways", _title(card) + "\n" + "\n".join(f"- {ln}" for ln in card["lines"]))
    if t in ("note", "bottom_line", "uncertain"):
        if not card["body"]:
            return plain_markdown(card)
        cls = {"note": "card card-note", "bottom_line": "card card-callout callout callout-bottom-line",
               "uncertain": "card card-callout callout callout-uncertain"}[t]
        return _div(cls, _title(card) + "\n" + card["body"])
    return plain_markdown(card)


def cards_markdown(markdown: str) -> str:
    """Every card block -> Markdown."""
    if "```" not in str(markdown or ""):
        return markdown or ""
    return CARD_FENCE_RE.sub(lambda m: "\n\n" + card_markdown(m.group(1), m.group(2)) + "\n\n", markdown)


def tidy_html(html: str) -> str:
    """``<div class="stat-value"><p>4.2</p></div>`` -> ``<p class="stat-value">4.2</p>``."""
    if 'class="' not in html or not any(c in html for c in _LABEL_CLASSES):
        return html
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    for div in soup.find_all("div", class_=list(_LABEL_CLASSES)):
        kids = [k for k in div.contents if not (isinstance(k, str) and not k.strip())]
        if len(kids) == 1 and getattr(kids[0], "name", None) == "p":
            p = kids[0].extract()
            p["class"] = div.get("class")
            div.replace_with(p)
    return soup.decode(formatter="minimal")


# ── what checks read ──────────────────────────────────────────────────────
def prose_view(text: str) -> str:
    """Text for sentence checks: chart blocks out, cards as plain lines ("a | b" -> "a: b")."""
    from src.research.charts import strip_charts
    text = strip_charts(text)
    if "```" not in text:
        return text

    def repl(m: "re.Match[str]") -> str:
        card = parse(m.group(1), m.group(2))
        lines = []
        for line in card["lines"]:
            a, b = _pair(line) if "|" in line else ("", line)
            lines.append(f"{a}: {b}" if a else b)
        for _t, body in card["columns"]:
            lines += [ln for ln in body.splitlines() if ln.strip()]
        if card["by"]:
            lines.append(card["by"])
        return "\n".join(lines)

    return CARD_FENCE_RE.sub(repl, text)


# ── writer guidance ───────────────────────────────────────────────────────
CARD_SYNTAX = (
    "Cards (optional): a fenced block ```card TYPE ... ``` on its own lines, \"title: ...\" optional first line. "
    "TYPE stat: 1-4 lines \"value | what it measures [S#]\" (the number exactly as a finding states it); "
    "definition: \"term: X\" then the definition; quote: the source's exact words, then \"by: who [S#]\"; "
    "note: an aside; timeline: \"date | event [S#]\" lines in order; compare: \"## Name\" starts each of 2-4 "
    "columns (or ## Pros / ## Cons) with bullets under it; takeaways: \"- \" lines; facts: \"key: value [S#]\" "
    "lines; bottom_line: the conclusion; uncertain: what is open or disputed. Card text follows the same "
    "citation rules as paragraphs. Use a card only where it helps the reader more than a sentence; none is fine."
)
CARD_GUIDANCE: Dict[str, str] = {
    "full_report": "Neutral cards (stat, definition, facts, timeline, compare, quote, note) where they carry "
                   "content; bottom_line / uncertain at most once each.",
    "classic": "Few cards, neutral only (facts, definition, timeline, quote, note), like boxes in a magazine "
               "feature.",
    "literature_review": "Neutral boxes only and sparingly: definition, note, timeline, quote, facts; no stat, "
                         "bottom_line or uncertain cards.",
    "brief": "A stat card of the key figures may open the brief; takeaways and bottom_line fit; keep it to a few.",
    "decision_memo": "compare for the options, facts, bottom_line for the recommendation, uncertain for risks.",
    "comparison_table": "The table does the comparing: at most a facts or note card.",
    "checklist": "Rarely: a note for a warning, a definition for a term.",
    "faq": "A definition or note card where an answer needs one.",
    "digest": "A stat card for an item whose news is a number; a timeline when items follow in time.",
    "slide_outline": "At most a stat card on a slide whose point is a figure.",
}
STYLE_CARD_GUIDANCE: Dict[str, str] = {
    "briefing": "Briefing voice: the lead may open with a stat card of the key figures; takeaways and "
                "bottom_line cards suit it.",
    "narrative": "Narrative voice: few or no cards (a quote at most); the story carries it.",
    "analytical": "Analytical voice: stat, compare and facts cards where they hold the data.",
    "argument": "Argument voice: a quote for the strongest evidence, bottom_line for the verdict.",
    "comparative": "Comparative voice: compare cards for the options, facts for each one's key data.",
    "technical": "Technical voice: definition cards for terms, facts and note cards for specifications and "
                 "caveats.",
}


def guidance(fmt: str, style: str = "") -> str:
    """Cards suiting format/style (writer decides)."""
    text = CARD_GUIDANCE.get(fmt, CARD_GUIDANCE["full_report"])
    if style in STYLE_CARD_GUIDANCE:
        text += " " + STYLE_CARD_GUIDANCE[style]
    return text
