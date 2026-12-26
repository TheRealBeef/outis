"""Maths source in document text. Same delimiters as the web renderer (static/js/ui/widgets/markdown.js):
display ``\\[...\\]`` and ``$$...$$``, inline ``\\(...\\)`` and ``$...$`` (Pandoc rule: no space inside the
dollars, no digit after the closing one, so "$5 to $10" stays text).

- ``split(text)``: text -> [("text" | "inline" | "display", str)].
- ``protect_markdown(md)``: maths out of Python-Markdown's way (``a_1 * b_2`` must not become emphasis); the
  restore puts the original source text back, so the HTML reads as before.
- ``katex_to_source(soup)``: KaTeX output from the browser (``span.katex`` with its TeX annotation) back to
  delimited source.
- ``mark_pending(html)``: maths source in rendered HTML -> spans the web page typesets with KaTeX."""
from __future__ import annotations

import html
import re
from typing import Callable, List, Tuple

_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("display", re.compile(r"\\\[([\s\S]*?)\\\]")),
    ("inline", re.compile(r"\\\(([^\n]*?)\\\)")),
    ("display", re.compile(r"\$\$([\s\S]*?)\$\$")),
    ("inline", re.compile(r"(?<![\$\d\\])\$(?!\$)(?=\S)([^\$\n]+?)(?<=\S)(?<!\\)\$(?!\$|\d)")),
)
_TOKEN = "\x00M{}\x00"
_TOKEN_RE = re.compile(r"\x00M(\d+)\x00")
CODE_TAGS = frozenset({"pre", "code", "kbd", "samp", "script", "style", "textarea", "title", "svg", "math"})
_CODE_RE = re.compile(r"(?ms)^[ \t]*(```|~~~)[^\n]*\n.*?^[ \t]*\1[ \t]*$|(`+)(?!`).+?(?<!`)\2(?!`)")


def split(text: str) -> List[Tuple[str, str]]:
    """Text and maths pieces in order; maths pieces carry the source without delimiters."""
    return [(kind, src) for kind, src, _raw in split_raw(text)]


def split_raw(text: str) -> List[Tuple[str, str, str]]:
    """As ``split`` with each piece's original text (delimiters included) third."""
    s = str(text or "")
    if "$" not in s and "\\" not in s:
        return [("text", s, s)] if s else []
    found: List[Tuple[str, str, str]] = []

    def take(kind: str):
        def sub(m: re.Match) -> str:
            found.append((kind, m.group(1).strip(), _untoken(m.group(0), found)))
            return _TOKEN.format(len(found) - 1)
        return sub
    for kind, pat in _PATTERNS:
        s = pat.sub(take(kind), s)
    out: List[Tuple[str, str, str]] = []
    pos = 0
    for m in _TOKEN_RE.finditer(s):
        if m.start() > pos:
            t = _untoken(s[pos:m.start()], found)
            out.append(("text", t, t))
        kind, src, raw = found[int(m.group(1))]
        if src:
            out.append((kind, _untoken(src, found), raw))
        else:
            out.append(("text", raw, raw))
        pos = m.end()
    if pos < len(s):
        t = _untoken(s[pos:], found)
        out.append(("text", t, t))
    return [p for p in out if p[2]]


def _untoken(s: str, found) -> str:
    return _TOKEN_RE.sub(lambda m: found[int(m.group(1))][2], s)


def has_math(text: str) -> bool:
    return any(kind != "text" for kind, _ in split(text))


def delimited(kind: str, src: str) -> str:
    return f"$${src}$$" if kind == "display" else f"\\({src}\\)"


def protect_markdown(md: str) -> Tuple[str, Callable[[str], str]]:
    """(markdown with maths swapped for plain placeholders, restore(html) -> html with the source back)."""
    text = str(md or "")
    if "$" not in text and "\\" not in text:
        return text, lambda h: h
    saved: List[str] = []
    out: List[str] = []
    pos = 0
    for m in _CODE_RE.finditer(text):
        out.append(_protect_part(text[pos:m.start()], saved))
        out.append(m.group(0))
        pos = m.end()
    out.append(_protect_part(text[pos:], saved))
    if not saved:
        return text, lambda h: h

    def restore(rendered: str) -> str:
        return re.sub(r"OUTISMATHX(\d+)X", lambda m: html.escape(saved[int(m.group(1))], quote=False), rendered)
    return "".join(out), restore


def mark_pending(html_text: str) -> str:
    """Maths source in rendered (sanitised) HTML text -> ``span.ody-math-pending`` that markdown.js ``renderMath``
    typesets; code and preformatted text untouched."""
    from bs4 import BeautifulSoup, Comment
    if "$" not in html_text and "\\" not in html_text:
        return html_text
    soup = BeautifulSoup(html_text, "html.parser")
    changed = False
    for node in list(soup.find_all(string=True)):
        if isinstance(node, Comment) or any(p.name in CODE_TAGS for p in node.parents):
            continue
        pieces = split_raw(str(node))
        if all(kind == "text" for kind, _src, _raw in pieces):
            continue
        changed = True
        new = []
        for kind, src, raw in pieces:
            if kind == "text":
                new.append(raw)
                continue
            span = soup.new_tag("span", attrs={"class": "ody-math-pending",
                                               "data-display": "true" if kind == "display" else "false"})
            span.string = src
            new.append(span)
        node.replace_with(*new)
    return soup.decode(formatter="minimal") if changed else html_text


def _protect_part(part: str, saved: List[str]) -> str:
    if not part:
        return part
    pieces = []
    for kind, _src, raw in split_raw(part):
        if kind == "text":
            pieces.append(raw)
        else:
            saved.append(raw)
            pieces.append(f"OUTISMATHX{len(saved) - 1}X")
    return "".join(pieces)


def katex_to_source(soup) -> int:
    """Replace KaTeX / pending-maths spans in ``soup`` with delimited source text. Returns how many."""
    n = 0
    for el in list(soup.select("span.katex-display, span.katex, span.ody-math-pending")):
        if not _attached(el, soup):
            continue
        classes = el.get("class") or []
        if "ody-math-pending" in classes:
            src = el.get_text()
            display = str(el.get("data-display") or "") == "true"
        else:
            ann = el.find("annotation", attrs={"encoding": "application/x-tex"})
            if ann is None:
                continue
            src = ann.get_text()
            display = "katex-display" in classes
        el.replace_with(delimited("display" if display else "inline", src.strip()))
        n += 1
    return n


def _attached(el, root) -> bool:
    node = el
    while node is not None:
        if node is root:
            return True
        node = node.parent
    return False
