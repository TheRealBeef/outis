"""Export HTML -> LaTeX body for the outis-*.cls themes (``resources/latex``).

Input is the same HTML the Word / PDF exports use (editor HTML, rendered Markdown, research draft HTML with the
document-look classes). Covers headings, paragraphs, inline marks, links, lists (check lists too), tables
(tabularray ``outistblr`` with booktabs rules, colspan / rowspan), code, quotes, images (data URIs written as
files), footnotes, research lead / bottom line / uncertain / note boxes and cards, citations (``sup.cite`` ->
``\\outiscite``) with the Sources list as the bibliography, and maths (passed to TeX after ``job.normalise``;
refused maths stays text). Text is escaped; nothing in the document reaches TeX as a command except checked
maths."""
from __future__ import annotations

import base64
import hashlib
import io
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.documents.latex import job, mathsrc

_ESC = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "#": r"\#", "$": r"\$", "%": r"\%", "&": r"\&",
        "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
_ESC_RE = re.compile(r"[\\{}#$%&_~^]")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WS_RE = re.compile(r"[ \t\r\n\f\v]+")
_SIZE_CLASS = re.compile(r"\brichtext-image-size-(\d{1,3})\b")
_BOX_KINDS = (("callout-bottom-line", "bottomline"), ("callout-uncertain", "uncertain"), ("callout-note", "note"))
_BLOCK = frozenset({"p", "div", "ul", "ol", "li", "table", "pre", "blockquote", "figure", "h1", "h2", "h3", "h4",
                    "h5", "h6", "hr", "section", "article", "header", "footer", "main", "aside", "nav", "details",
                    "summary", "dl", "dt", "dd", "thead", "tbody", "tfoot", "tr", "td", "th", "figcaption"})
_TEXT_WIDTH_PX = 620.0
_HEAD_CMDS = ("section", "subsection", "subsubsection", "paragraph", "paragraph", "paragraph")
_TASK_RE = re.compile(r"^\s*\[( |x|X)\]\s+")


def esc(text: str) -> str:
    """Plain text -> LaTeX text."""
    t = _CTRL_RE.sub("", str(text or ""))
    return _ESC_RE.sub(lambda m: _ESC[m.group(0)], t)


def esc_url(url: str) -> str:
    u = _CTRL_RE.sub("", str(url or "")).strip().replace(" ", "%20")
    u = u.replace("\\", "%5C").replace("{", "%7B").replace("}", "%7D").replace("^", "%5E")
    return u.replace("%", "\\%").replace("#", "\\#")


def _classes(el) -> List[str]:
    c = el.get("class") if hasattr(el, "get") else None
    return list(c) if isinstance(c, list) else (str(c).split() if c else [])


@dataclass
class Result:
    body: str
    refs: List[Tuple[str, str, str, str]] = field(default_factory=list)
    images: Dict[str, bytes] = field(default_factory=dict)
    title: str = ""
    sections: int = 0


class Converter:
    def __init__(self, *, research: bool = False, drop_title: bool = False):
        self.research = research
        self.drop_title = drop_title
        self.images: Dict[str, bytes] = {}
        self._img_names: Dict[str, str] = {}
        self.refs: List[Tuple[str, str, str, str]] = []
        self._ref_keys: Dict[str, str] = {}
        self.notes: Dict[str, Any] = {}
        self.top_level = 2
        self.sections = 0

    # ── entry ─────────────────────────────────────────────────────────────────
    def convert(self, html_text: str) -> Result:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(str(html_text or ""), "html.parser")
        mathsrc.katex_to_source(soup)
        for bad in soup.find_all(["script", "style", "template", "noscript", "svg", "math", "button", "input",
                                  "select", "textarea", "iframe", "object", "embed"]):
            if bad.name == "input":
                continue
            bad.decompose()
        self._take_notes(soup)
        self._take_sources(soup)
        title = ""
        first = soup.find(["h1", "h2", "h3", "p", "ul", "ol", "table", "pre", "div"])
        if first is not None and first.name == "h1":
            title = " ".join(first.get_text().split())
            if self.drop_title or title:
                first.decompose()
        levels = [int(h.name[1]) for h in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])]
        self.top_level = min(levels) if levels else 2
        body = self.blocks(list(soup.children))
        body = re.sub(r"\n{3,}", "\n\n", body).strip() + "\n"
        return Result(body=body, refs=self.refs, images=self.images, title=title, sections=self.sections)

    # ── pre-passes ────────────────────────────────────────────────────────────
    def _take_notes(self, soup) -> None:
        for box in list(soup.find_all("div", class_="footnote")) + list(soup.find_all("section", class_="footnotes")):
            for li in box.find_all("li"):
                if li.get("id"):
                    for back in li.find_all("a", class_=re.compile("footnote-backref|footnote-back")):
                        back.decompose()
                    for back in li.find_all("a", href=re.compile(r"^#fnref")):
                        back.decompose()
                    self.notes["#" + li["id"]] = li
            box.extract()

    def _take_sources(self, soup) -> None:
        lst = soup.find(["ol", "ul"], class_="sources")
        if lst is None:
            return
        head = lst.find_previous_sibling(["h2", "h3"])
        for n, li in enumerate(lst.find_all("li", recursive=False), 1):
            a = li.find("a", href=True)
            url = str(a.get("href") or "") if a is not None else ""
            title = " ".join((a.get_text() if a is not None else li.get_text()).split())
            if a is not None:
                a.extract()
            rest = " ".join(li.get_text().split()).strip(" ·-–—")
            key = f"s{n}"
            self.refs.append((key, title, url if re.match(r"^(https?:|mailto:)", url) else "", rest))
            self._ref_keys[str(n)] = key
        prev = lst.previous_sibling
        while prev is not None and isinstance(prev, str) and not prev.strip():
            prev = prev.previous_sibling
        lst.decompose()
        if prev is not None and prev is head:
            head.decompose()

    # ── blocks ────────────────────────────────────────────────────────────────
    def blocks(self, nodes: List[Any]) -> str:
        out: List[str] = []
        run: List[Any] = []

        def flush():
            if run:
                text = self.inlines(run).strip()
                if text:
                    out.append(text + "\n\n")
                run.clear()
        for node in nodes:
            name = getattr(node, "name", None)
            if name is None or name not in _BLOCK:
                if name == "img" and not run:
                    out.append(self.image(node, ""))
                    continue
                run.append(node)
                continue
            flush()
            out.append(self.block(node))
        flush()
        return "".join(out)

    def block(self, el) -> str:
        name = el.name
        cls = _classes(el)
        if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            return self.heading(el)
        if name == "p":
            img = self._only(el, "img")
            if img is not None:
                return self.image(img, "")
            text = self.inlines(list(el.children)).strip()
            return text + "\n\n" if text else ""
        if name in ("ul", "ol"):
            return self.listing(el)
        if name == "table":
            return self.table(el)
        if name == "pre":
            return self.code(el)
        if name == "blockquote":
            inner = self.blocks(list(el.children)).strip()
            return f"\\begin{{outisquote}}\n{inner}\n\\end{{outisquote}}\n\n" if inner else ""
        if name == "figure":
            return self.figure(el)
        if name == "hr":
            return "\\outispagebreak\n\n" if "richtext-page-break" in cls else "\\outishr\n\n"
        if name == "details":
            return self.blocks(list(el.children))
        if name == "summary":
            return "\\textbf{" + self.inlines(list(el.children)).strip() + "}\n\n"
        if name == "dl":
            return self.blocks(list(el.children))
        if name == "dt":
            return "\\textbf{" + self.inlines(list(el.children)).strip() + "}\\par\n"
        if name in ("dd", "figcaption"):
            return self.blocks(list(el.children))
        if name in ("thead", "tbody", "tfoot", "tr", "td", "th", "li"):
            return self.blocks(list(el.children))
        if name == "div" or name in ("section", "article", "header", "footer", "main", "aside", "nav"):
            return self.division(el, cls)
        return self.blocks(list(el.children))

    @staticmethod
    def _only(el, tag: str):
        kids = [c for c in el.children if not (isinstance(c, str) and not c.strip())]
        return kids[0] if len(kids) == 1 and getattr(kids[0], "name", None) == tag else None

    def heading(self, el) -> str:
        level = int(el.name[1])
        depth = max(0, min(len(_HEAD_CMDS) - 1, level - self.top_level))
        cmd = _HEAD_CMDS[depth]
        text = self.inlines(list(el.children), inline_only=True).strip()
        if not text:
            return ""
        if depth == 0:
            self.sections += 1
        plain = esc(" ".join(el.get_text().split()))
        return f"\\{cmd}[{plain}]{{{text}}}\n\n" if cmd != "paragraph" else f"\\{cmd}{{{text}}}\n\n"

    # ── boxes and cards ───────────────────────────────────────────────────────
    def division(self, el, cls: List[str]) -> str:
        if "lead" in cls:
            return self.box(el, "lead")
        if "card" in cls:
            return self.card(el, cls)
        for c, kind in _BOX_KINDS:
            if c in cls:
                return self.box(el, kind)
        return self.blocks(list(el.children))

    def _box_title(self, el, *, heading: bool = True) -> Tuple[str, str]:
        """(LaTeX title, plain title) taken out of ``el``: a leading heading or a card title."""
        t = el.find(class_="card-title")
        if t is None and heading:
            first = next((c for c in el.children if getattr(c, "name", None)), None)
            if first is not None and first.name in ("h1", "h2", "h3", "h4", "h5", "h6"):
                t = first
        if t is None:
            return "", ""
        text = self.inlines(list(t.children), inline_only=True).strip()
        plain = " ".join(t.get_text().split())
        t.decompose()
        return text, plain

    def box(self, el, kind: str) -> str:
        title, plain = self._box_title(el)
        toc = ""
        if plain and kind in ("lead", "bottomline", "uncertain"):
            toc = f"\\phantomsection\\addcontentsline{{toc}}{{section}}{{{esc(plain)}}}\n"
            self.sections += 1
        inner = self.blocks(list(el.children)).strip()
        return f"{toc}\\begin{{outisbox}}{{{kind}}}{{{title}}}\n{inner}\n\\end{{outisbox}}\n\n"

    def card(self, el, cls: List[str]) -> str:
        kind = "card"
        for c, k in _BOX_KINDS:
            if c in cls:
                kind = k
        title, _plain = self._box_title(el, heading=False)
        parts: List[str] = []
        for child in list(el.children):
            name = getattr(child, "name", None)
            ccls = _classes(child) if name else []
            if name == "div" and "card-cols" in ccls:
                parts.append(self.columns(child, stat="card-stat" in cls))
            elif name and "card-term" in ccls:
                parts.append("\\outisterm{" + self.inlines(list(child.children), inline_only=True).strip() + "}\n")
            elif name and "quote-by" in ccls:
                parts.append("\\outisquoteby{" + self.inlines(list(child.children), inline_only=True).strip()
                             + "}\n")
            elif name is None and not str(child).strip():
                continue
            else:
                parts.append(self.blocks([child]))
        inner = "".join(parts).strip()
        return f"\\begin{{outisbox}}{{{kind}}}{{{title}}}\n{inner}\n\\end{{outisbox}}\n\n"

    def columns(self, el, *, stat: bool) -> str:
        cols = [c for c in el.children if getattr(c, "name", None) == "div"]
        if not cols:
            return self.blocks(list(el.children))
        n = max(1, min(4, len(cols)))
        if stat:
            tiles = []
            for c in cols:
                v = c.find(class_="stat-value")
                lab = c.find(class_="stat-label")
                tiles.append("\\outisstat{" + (self.inlines(list(v.children), inline_only=True).strip() if v else "")
                             + "}{" + (self.inlines(list(lab.children), inline_only=True).strip() if lab else "")
                             + "}")
            return f"\\begin{{outistiles}}{{{n}}}\n" + "\n".join(tiles) + "\n\\end{outistiles}\n"
        out = []
        for c in cols:
            t = c.find(class_="card-col-title")
            title = ""
            if t is not None:
                title = self.inlines(list(t.children), inline_only=True).strip()
                t.decompose()
            out.append(f"\\begin{{outiscol}}{{{title}}}\n{self.blocks(list(c.children)).strip()}\n\\end{{outiscol}}")
        return f"\\begin{{outiscols}}{{{n}}}\n" + "\n".join(out) + "\n\\end{outiscols}\n"

    # ── lists ─────────────────────────────────────────────────────────────────
    def listing(self, el) -> str:
        items = [li for li in el.find_all("li", recursive=False)]
        if not items:
            return ""
        checklist = "rich-checklist" in _classes(el) or any(li.get("data-checked") is not None for li in items)
        env = "enumerate" if el.name == "ol" else "itemize"
        opts = ""
        if env == "enumerate":
            try:
                start = int(el.get("start") or 1)
            except ValueError:
                start = 1
            if start != 1:
                opts = f"[start={start}]"
        lines = [f"\\begin{{{env}}}{opts}"]
        for li in items:
            mark = None
            if checklist and li.get("data-checked") is not None:
                mark = 1 if str(li.get("data-checked")).lower() == "true" else 0
            else:
                first = next((c for c in li.descendants if isinstance(c, str) and c.strip()), None)
                m = _TASK_RE.match(str(first)) if first is not None else None
                if m:
                    mark = 1 if m.group(1).lower() == "x" else 0
                    first.replace_with(str(first)[m.end():])
            body = self.blocks(list(li.children)).strip()
            if mark is not None:
                lines.append(f"\\item[\\outischeckbox{{{mark}}}] {body}")
            else:
                lines.append(f"\\item {body}")
        lines.append(f"\\end{{{env}}}")
        return "\n".join(lines) + "\n\n"

    # ── tables ────────────────────────────────────────────────────────────────
    def table(self, el) -> str:
        rows = [tr for tr in el.find_all("tr") if tr.find_parent("table") is el]
        if not rows:
            return ""
        grid: List[List[Optional[Tuple[str, int, int, str]]]] = []
        occupied: Dict[Tuple[int, int], bool] = {}
        head_rows = 0
        for r, tr in enumerate(rows):
            cells = tr.find_all(["td", "th"], recursive=False)
            if r == head_rows and cells and all(c.name == "th" for c in cells) and (
                    tr.find_parent("thead") is not None or r == 0):
                head_rows += 1
            row: List[Optional[Tuple[str, int, int, str]]] = []
            c_idx = 0
            for cell in cells:
                while occupied.get((r, c_idx)):
                    row.append(None)
                    c_idx += 1
                cs = max(1, min(20, _int(cell.get("colspan"), 1)))
                rs = max(1, min(50, _int(cell.get("rowspan"), 1)))
                text = self.cell(cell)
                row.append((text, cs, rs, _align(cell)))
                for dr in range(rs):
                    for dc in range(cs):
                        if dr or dc:
                            occupied[(r + dr, c_idx + dc)] = True
                c_idx += 1
                for _ in range(cs - 1):
                    row.append(None)
                    c_idx += 1
            while occupied.get((r, c_idx)):
                row.append(None)
                c_idx += 1
            grid.append(row)
        ncols = max(len(r) for r in grid)
        if ncols == 0:
            return ""
        for row in grid:
            row.extend([None] * (ncols - len(row)))
        aligns = []
        for c in range(ncols):
            seen = [row[c][3] for row in grid[head_rows:] if row[c] is not None and row[c][3]]
            aligns.append(max(set(seen), key=seen.count) if seen else "l")
        longest = max((len(re.sub(r"\\[a-zA-Z]+|[{}]", "", row[c][0])) for row in grid for c in range(ncols)
                       if row[c] is not None), default=0)
        width = sum(max((len(row[c][0]) for row in grid if row[c] is not None), default=0) for c in range(ncols))
        wide = longest > 28 or width > 70
        spec = "".join((f"X[{a}]" if wide else f"Q[{a}]") for a in aligns)
        inner = [f"colspec={{{spec}}}"]
        if wide:
            inner.append("width=\\linewidth")
        if head_rows == 0:
            inner.append("row{1}={font=\\small,fg=outisink}")
        lines = [f"\\begin{{outistblr}}{{{','.join(inner)}}}", "\\toprule"]
        for r, row in enumerate(grid):
            cells = []
            for c in range(ncols):
                cell = row[c]
                if cell is None:
                    cells.append("")
                    continue
                text, cs, rs, al = cell
                pre = ""
                if cs > 1 or rs > 1:
                    pre = f"\\SetCell[{'c=' + str(cs) if cs > 1 else ''}{',' if cs > 1 and rs > 1 else ''}" \
                          f"{'r=' + str(rs) if rs > 1 else ''}]{{{al or 'l'}}} "
                cells.append(pre + text)
            lines.append(" & ".join(cells) + " \\\\")
            if head_rows and r == head_rows - 1 and r < len(grid) - 1:
                lines.append("\\midrule")
        lines += ["\\bottomrule", "\\end{outistblr}"]
        return "\n".join(lines) + "\n\n"

    def cell(self, el) -> str:
        parts = []
        for child in el.children:
            name = getattr(child, "name", None)
            if name in ("ul", "ol"):
                parts.append("; ".join(self.inlines(list(li.children), inline_only=True, in_table=True).strip()
                                       for li in child.find_all("li", recursive=False)))
            elif name in ("p", "div"):
                parts.append(self.inlines(list(child.children), inline_only=True, in_table=True).strip())
            else:
                parts.append(self.inlines([child], inline_only=True, in_table=True))
        text = " ".join(p for p in parts if p.strip()).strip()
        return "{" + text + "}" if text else ""

    # ── code, images ──────────────────────────────────────────────────────────
    def code(self, el) -> str:
        text = el.get_text()
        if not text.strip():
            return ""
        text = _CTRL_RE.sub("", text.replace("\t", "    ")).rstrip("\n")
        text = text.replace("\\end{outiscode}", "\\\u200bend{outiscode}")
        return f"\\begin{{outiscode}}\n{text}\n\\end{{outiscode}}\n\n"

    def figure(self, el) -> str:
        img = el.find("img")
        cap = el.find("figcaption")
        caption = self.inlines(list(cap.children), inline_only=True).strip() if cap is not None else ""
        if img is None:
            return self.blocks([c for c in el.children if c is not cap]) + (caption + "\n\n" if caption else "")
        return self.image(img, caption)

    def image_file(self, img) -> Optional[str]:
        src = str(img.get("src") or "").strip()
        m = re.match(r"^data:image/([a-z0-9.+-]+);base64,(.+)$", src, re.I | re.S)
        if not m:
            return None
        try:
            data = base64.b64decode(re.sub(r"\s+", "", m.group(2)), validate=False)
        except ValueError:
            return None
        key = hashlib.sha256(data).hexdigest()
        if key in self._img_names:
            return self._img_names[key]
        if len(self.images) >= C.LATEX_EXPORT_MAX_IMAGES:
            return None
        sub = m.group(1).lower()
        ext = {"jpeg": "jpg", "jpg": "jpg", "png": "png"}.get(sub)
        if ext is None:
            data = _to_png(data)
            ext = "png"
            if data is None:
                return None
        name = f"images/img-{len(self.images) + 1}.{ext}"
        self.images[name] = data
        self._img_names[key] = name
        return name

    def image(self, img, caption: str) -> str:
        name = self.image_file(img)
        alt = " ".join(str(img.get("alt") or "").split())
        if name is None:
            label = esc(f"[Image: {alt}]" if alt else "[Image]")
            return f"\\begin{{center}}\\small\\itshape {label}\\end{{center}}\n\n"
        frac = 0.85
        m = _SIZE_CLASS.search(" ".join(_classes(img)))
        if m:
            frac = max(0.1, min(1.0, int(m.group(1)) / 100))
        else:
            try:
                w = float(str(img.get("width") or "0").rstrip("px") or 0)
            except ValueError:
                w = 0
            if w > 0:
                frac = max(0.12, min(0.95, w / _TEXT_WIDTH_PX))
        return f"\\outisimage{{{name}}}{{{frac:.2f}}}{{{caption}}}\n\n"

    # ── inline ────────────────────────────────────────────────────────────────
    def inlines(self, nodes: List[Any], *, inline_only: bool = False, in_table: bool = False) -> str:
        out: List[str] = []
        prev_cite = False
        for node in nodes:
            piece, is_cite = self.inline(node, inline_only=inline_only, in_table=in_table)
            if is_cite and prev_cite and out and out[-1].endswith("}") and out[-1].startswith("\\outiscite{"):
                out[-1] = out[-1][:-1] + "," + piece[len("\\outiscite{"):]
            elif piece:
                if not (isinstance(node, str) and not str(node).strip() and prev_cite):
                    out.append(piece)
            prev_cite = is_cite or (prev_cite and isinstance(node, str) and not str(node).strip())
        return "".join(out)

    def text(self, s: str, *, in_table: bool = False) -> str:
        s = _WS_RE.sub(" ", s)
        out = []
        for kind, src, raw in mathsrc.split_raw(s):
            if kind == "text":
                out.append(esc(raw))
                continue
            norm = job.normalise(src, kind == "display")
            if norm is None:
                out.append(esc(raw))
            elif kind == "display" and not in_table:
                out.append(f"\n\\begin{{gather*}}\n{norm}\n\\end{{gather*}}\n")
            elif kind == "display":
                out.append(f"\\(\\displaystyle {norm}\\)")
            else:
                out.append(f"\\({norm}\\)")
        return "".join(out)

    def inline(self, node, *, inline_only: bool, in_table: bool) -> Tuple[str, bool]:
        from bs4 import Comment, NavigableString
        if isinstance(node, Comment):
            return "", False
        if isinstance(node, NavigableString):
            return self.text(str(node), in_table=in_table), False
        name = node.name
        cls = _classes(node)
        kids = list(node.children)

        def inner():
            return self.inlines(kids, inline_only=inline_only, in_table=in_table)
        if name == "br":
            return (" " if in_table else "\\newline "), False
        if name == "img":
            nm = self.image_file(node)
            if nm is None:
                alt = " ".join(str(node.get("alt") or "").split())
                return "\\emph{" + esc(f"[Image: {alt}]" if alt else "[Image]") + "}", False
            return f"\\outisinlineimage{{{nm}}}", False
        if name == "sup" and ("cite" in cls or node.find("a", href=True) is not None):
            got = self.cite(node, in_table=in_table)
            if got is not None:
                return got
        if name == "a":
            return self.link(node, inner()), False
        if name in ("strong", "b"):
            return "\\textbf{" + inner() + "}", False
        if name in ("em", "i", "cite", "dfn", "var"):
            return "\\emph{" + inner() + "}", False
        if name in ("u", "ins"):
            return "\\underline{" + inner() + "}", False
        if name in ("s", "del", "strike"):
            return "\\outisstrike{" + inner() + "}", False
        if name in ("code", "kbd", "samp", "tt"):
            return "\\outisinlinecode{" + esc(_WS_RE.sub(" ", node.get_text())) + "}", False
        if name == "sup":
            return "\\textsuperscript{" + inner() + "}", False
        if name == "sub":
            return "\\textsubscript{" + inner() + "}", False
        if name == "mark":
            return "\\outismark{" + inner() + "}", False
        if name == "small":
            return "{\\small " + inner() + "}", False
        if name == "q":
            return "``" + inner() + "''", False
        if name == "input" and str(node.get("type") or "").lower() == "checkbox":
            return f"\\outischeckbox{{{1 if node.has_attr('checked') else 0}}}", False
        if name in _BLOCK and not inline_only:
            return self.block(node), False
        if name in ("ul", "ol"):
            return "; ".join(self.inlines(list(li.children), inline_only=True, in_table=in_table).strip()
                             for li in node.find_all("li", recursive=False)), False
        return inner(), False

    def link(self, a, inner: str) -> str:
        href = str(a.get("href") or "").strip()
        if not inner.strip():
            inner = esc(href)
        if re.match(r"^(https?:|mailto:)", href, re.I):
            return "\\href{" + esc_url(href) + "}{" + inner + "}"
        return inner

    def cite(self, sup, *, in_table: bool) -> Optional[Tuple[str, bool]]:
        a = sup.find("a", href=True)
        href = str(a.get("href") or "").strip() if a is not None else ""
        if href in self.notes:
            note = self.notes[href]
            text = self.inlines(list(note.children), inline_only=True, in_table=True).strip()
            if in_table:
                return "\\textsuperscript{" + esc(" ".join(sup.get_text().split())) + "}", False
            return "\\footnote{" + text + "}", False
        if self.refs:
            n = " ".join(sup.get_text().split())
            key = self._ref_keys.get(n)
            if key:
                return "\\outiscite{" + key + "}", True
        return None


def _int(value, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _align(cell) -> str:
    style = str(cell.get("style") or "")
    m = re.search(r"text-align:\s*(left|right|center)", style)
    a = (m.group(1) if m else str(cell.get("align") or "")).lower()
    return {"right": "r", "center": "c", "left": "l"}.get(a, "")


def _to_png(data: bytes) -> Optional[bytes]:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            buf = io.BytesIO()
            im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(buf, "PNG")
            return buf.getvalue()
    except Exception:
        return None


def convert(html_text: str, *, research: bool = False, drop_title: bool = False) -> Result:
    return Converter(research=research, drop_title=drop_title).convert(html_text)
