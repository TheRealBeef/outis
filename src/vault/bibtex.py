"""BibTeX import -> one literature page per entry in References/, deduped by citekey.

Own small parser (no dependency): ``@type{key, field = {..} | ".." | number | macro # ..}``, ``@string``
macros, ``@comment`` / ``@preamble`` skipped, ``(`` ``)`` delimiters too. Values: outer braces dropped, common
LaTeX accents and escapes turned into text. Pages are written by the vault editor under one history job
(``bibtex:<hex>``; ``POST /api/vault/undo`` removes them) as an untrusted import (outside content).
"""
from __future__ import annotations

import re
import unicodedata
import uuid
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.vault.store import VaultError

_MONTHS = {m: str(i) for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep",
                                            "oct", "nov", "dec"), 1)}
_ACCENTS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303", "=": "\u0304",
            ".": "\u0307", "u": "\u0306", "v": "\u030c", "H": "\u030b", "c": "\u0327", "k": "\u0328",
            "r": "\u030a"}
_SYMBOLS = {"ss": "ß", "o": "ø", "O": "Ø", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ", "aa": "å", "AA": "Å",
            "l": "ł", "L": "Ł", "i": "ı", "j": "ȷ", "&": "&", "%": "%", "_": "_", "#": "#", "$": "$", "{": "{",
            "}": "}", "textendash": "–", "textemdash": "—", "textquoteright": "’", "textquoteleft": "‘"}
_KEY_RE = re.compile(r"[^\s,{}()=\"#%'~]+")
_NAME_RE = re.compile(r"[A-Za-z][\w\-:.+/]*")


class BibError(VaultError):
    pass


# ── parser ────────────────────────────────────────────────────────────────

class _Reader:
    def __init__(self, text: str):
        self.s = text
        self.i = 0

    def ws(self) -> None:
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def peek(self) -> str:
        return self.s[self.i] if self.i < len(self.s) else ""

    def braced(self) -> str:
        """Text inside ``{...}`` at ``i`` (nested braces kept)."""
        depth, start = 0, self.i
        while self.i < len(self.s):
            ch = self.s[self.i]
            if ch == "\\":
                self.i += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    self.i += 1
                    return self.s[start + 1:self.i - 1]
            self.i += 1
        raise BibError("unbalanced braces")

    def quoted(self) -> str:
        self.i += 1
        depth, start = 0, self.i
        while self.i < len(self.s):
            ch = self.s[self.i]
            if ch == "\\":
                self.i += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            elif ch == '"' and depth == 0:
                self.i += 1
                return self.s[start:self.i - 1]
            self.i += 1
        raise BibError("unclosed quote")

    def skip_entry(self, close: str) -> None:
        depth = 1
        while self.i < len(self.s) and depth:
            ch = self.s[self.i]
            if ch in "{(":
                depth += 1
            elif ch in "})":
                depth -= 1
            self.i += 1


def _value(r: _Reader, macros: Dict[str, str]) -> str:
    parts: List[str] = []
    while True:
        r.ws()
        ch = r.peek()
        if ch == "{":
            parts.append(r.braced())
        elif ch == '"':
            parts.append(r.quoted())
        else:
            m = _NAME_RE.match(r.s, r.i) or re.compile(r"\d+").match(r.s, r.i)
            if not m:
                raise BibError("a field value is missing")
            word = m.group(0)
            r.i = m.end()
            parts.append(word if word.isdigit() else macros.get(word.lower(), _MONTHS.get(word.lower(), word)))
        r.ws()
        if r.peek() == "#":
            r.i += 1
            continue
        return "".join(parts)


def parse(text: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """(entries, problems). Entry = {type, key, fields{name: raw value}} in file order."""
    r = _Reader(text)
    macros: Dict[str, str] = {}
    entries: List[Dict[str, Any]] = []
    problems: List[str] = []
    while True:
        at = r.s.find("@", r.i)
        if at < 0:
            break
        r.i = at + 1
        m = _NAME_RE.match(r.s, r.i)
        if not m:
            continue
        kind = m.group(0).lower()
        r.i = m.end()
        r.ws()
        if r.peek() not in "{(":
            continue
        close = "}" if r.peek() == "{" else ")"
        r.i += 1
        if kind in ("comment", "preamble"):
            r.skip_entry(close)
            continue
        start = r.i
        try:
            if kind == "string":
                r.ws()
                name = _NAME_RE.match(r.s, r.i)
                if not name:
                    raise BibError("@string without a name")
                r.i = name.end()
                r.ws()
                if r.peek() != "=":
                    raise BibError("@string without =")
                r.i += 1
                macros[name.group(0).lower()] = _value(r, macros)
                r.ws()
                if r.peek() == close:
                    r.i += 1
                continue
            r.ws()
            km = _KEY_RE.match(r.s, r.i)
            key = km.group(0) if km else ""
            if km:
                r.i = km.end()
            r.ws()
            fields: Dict[str, str] = {}
            while True:
                r.ws()
                ch = r.peek()
                if ch == ",":
                    r.i += 1
                    continue
                if ch == close or not ch:
                    r.i += 1
                    break
                name = _NAME_RE.match(r.s, r.i)
                if not name:
                    raise BibError(f"unexpected {ch!r}")
                r.i = name.end()
                r.ws()
                if r.peek() != "=":
                    raise BibError(f"field {name.group(0)} without =")
                r.i += 1
                fields[name.group(0).lower()] = _value(r, macros)
            if not key:
                problems.append(f"@{kind} entry without a citekey (skipped)")
                continue
            entries.append({"type": kind, "key": key, "fields": fields})
        except BibError as exc:
            line = r.s.count("\n", 0, start) + 1
            problems.append(f"line {line}: {exc} (entry skipped)")
            r.i = start
            r.skip_entry(close)
        if len(entries) > C.VAULT_BIBTEX_MAX_ENTRIES:
            raise BibError(f"more than {C.VAULT_BIBTEX_MAX_ENTRIES} entries in one import")
    return entries, problems


# ── LaTeX -> text ─────────────────────────────────────────────────────────

def _accent(cmd: str, letter: str) -> str:
    mark = _ACCENTS.get(cmd)
    if not mark:
        return letter
    if letter == "\\i":
        letter = "i"
    return unicodedata.normalize("NFC", letter + mark)


def latex_text(value: str) -> str:
    s = str(value or "")
    s = re.sub(r"\\([`'^\"~=.])\s*\{?\s*(\\i|[A-Za-z])\s*\}?",
               lambda m: _accent(m.group(1), m.group(2)), s)
    s = re.sub(r"\\([uvHckr])\s*\{\s*(\\i|[A-Za-z])\s*\}", lambda m: _accent(m.group(1), m.group(2)), s)
    s = re.sub(r"\\([uvHckr]) (\\i|[A-Za-z])", lambda m: _accent(m.group(1), m.group(2)), s)
    s = re.sub(r"\\(ss|ae|AE|oe|OE|aa|AA|textendash|textemdash|textquoteright|textquoteleft|[oOlLij])(?![A-Za-z])\s?",
               lambda m: _SYMBOLS[m.group(1)], s)
    s = re.sub(r"\\([&%_#${}])", lambda m: m.group(1), s)
    s = re.sub(r"\\(?:emph|textit|textbf|textsc|texttt|mathrm|url|href)\s*\{", "{", s)
    s = re.sub(r"\\(LaTeX|TeX|BibTeX)(?![A-Za-z])", lambda m: m.group(1), s)
    s = re.sub(r"\\[A-Za-z]+\s?", "", s)
    s = s.replace("---", "—").replace("--", "–").replace("~", " ").replace("``", "“").replace("''", "”")
    s = s.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip()


def _split_and(value: str) -> List[str]:
    """Names split on `` and `` outside braces."""
    out, depth, cur, i = [], 0, [], 0
    while i < len(value):
        ch = value[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if depth == 0 and value[i:i + 5].lower() == " and " :
            out.append("".join(cur))
            cur = []
            i += 5
            continue
        cur.append(ch)
        i += 1
    out.append("".join(cur))
    return [x for x in (p.strip() for p in out) if x]


def person(name: str) -> str:
    """``Last, First`` / ``Last, Jr, First`` -> ``First Last``."""
    parts = [latex_text(p) for p in name.split(",")]
    if len(parts) == 2:
        return f"{parts[1]} {parts[0]}".strip()
    if len(parts) >= 3:
        return f"{parts[2]} {parts[0]}, {parts[1]}".strip()
    return latex_text(name)


def people(value: str) -> List[str]:
    return [person(n) for n in _split_and(value) if n.lower() != "others"] + (
        ["et al."] if any(n.lower() == "others" for n in _split_and(value)) else [])


def entry_fields(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Page properties of one entry."""
    raw = entry["fields"]
    props: Dict[str, Any] = {"type": C.VAULT_BIBTEX_PAGE_TYPE, "citekey": entry["key"], "entry_type": entry["type"]}
    for name in C.VAULT_BIBTEX_FIELDS:
        if name not in raw or name == "abstract":
            continue
        if name in ("author", "editor"):
            names = people(raw[name])
            if names:
                props["authors" if name == "author" else "editors"] = names
            continue
        text = latex_text(raw[name])
        if not text:
            continue
        if name == "year":
            m = re.search(r"\d{4}", text)
            props["year"] = int(m.group(0)) if m else text
        elif name == "keywords":
            props["keywords"] = [k.strip() for k in re.split(r"[;,]", text) if k.strip()]
        elif name == "doi":
            props["doi"] = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", "", text, flags=re.I)
        elif name == "url":
            if re.match(r"^https?://", text, re.I):
                props["url"] = text
        else:
            props[name] = text
    props["title"] = props.get("title") or entry["key"]
    props["tags"] = ["reference"]
    return props


def page_body(entry: Dict[str, Any], props: Dict[str, Any]) -> str:
    bits = []
    if props.get("authors"):
        bits.append("**Authors:** " + ", ".join(props["authors"]))
    if props.get("year"):
        bits.append(f"**Year:** {props['year']}")
    venue = props.get("journal") or props.get("booktitle") or props.get("publisher")
    if venue:
        bits.append(f"*{venue}*")
    lines = [" · ".join(bits)] if bits else []
    if props.get("doi"):
        lines.append(f"DOI: [{props['doi']}](https://doi.org/{props['doi']})")
    if props.get("url"):
        lines.append(f"Link: <{props['url']}>")
    abstract = latex_text(entry["fields"].get("abstract", ""))
    if abstract:
        lines += ["", "## Abstract", "", abstract]
    lines += ["", "## Notes", ""]
    return "\n".join(lines).lstrip("\n") + "\n"


# ── import ────────────────────────────────────────────────────────────────

def known_citekeys(owner) -> Dict[str, str]:
    """``{citekey (case-folded): page path}`` of every wiki page with a ``citekey`` property."""
    from core.database import VaultPage
    from core.jsonutil import loads_or
    from src.vault import store as vs
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage.path, VaultPage.frontmatter), VaultPage.owner, owner) \
            .filter(VaultPage.frontmatter.like('%"citekey"%')).all()
    finally:
        sess.close()
    out = {}
    for path, fm in rows:
        key = str(loads_or(fm, {}).get("citekey") or "").strip()
        if key:
            out.setdefault(key.casefold(), path)
    return out


def import_text(owner, text: str, *, folder: Optional[str] = None) -> Dict[str, Any]:
    """Pages for the entries of ``text``; known citekeys skipped. One history job (Undo removes the pages)."""
    from src.vault import editor as vault_editor
    from src.vault import history as vault_history
    from src.vault import store as vs
    if len(text.encode("utf-8", errors="replace")) > C.VAULT_BIBTEX_MAX_BYTES:
        raise BibError("The BibTeX file is too large")
    entries, problems = parse(text)
    if not entries:
        raise BibError("No BibTeX entries found" + (f" ({problems[0]})" if problems else ""))
    folder = str(folder or C.VAULT_REFERENCES_FOLDER).strip().strip("/") or C.VAULT_REFERENCES_FOLDER
    known = known_citekeys(owner)
    job = f"bibtex:{uuid.uuid4().hex[:12]}"
    created, skipped = [], []
    with vault_history.actor("system", reason="import", job=job):
        for entry in entries:
            key = entry["key"]
            if key.casefold() in known:
                skipped.append({"citekey": key, "path": known[key.casefold()], "why": "already in the wiki"})
                continue
            props = entry_fields(entry)
            title = props["title"][:120].rstrip(" .")
            page = vault_editor.create_page(owner, folder, title, page_body(entry, props), props)
            known[key.casefold()] = page["path"]
            created.append({"citekey": key, "path": page["path"], "title": page.get("title") or title})
    if created:
        vs.files_changed(owner)
    return {"job": job if created else None, "folder": folder, "created": created, "skipped": skipped,
            "problems": problems}
