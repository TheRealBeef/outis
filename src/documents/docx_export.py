"""Export HTML -> styled native DOCX."""
from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

TWIPS_PER_MM = 1440 / 25.4
EMU_PER_TWIP = 635
EMU_PER_MM = 36000
EMU_PER_INCH = 914400

PLAIN = {
    "fg": "#000000", "muted": "#6b7280", "accent": "#1d4ed8", "border": "#c9ced6", "soft": "#f1f3f5",
    "code_bg": "#f5f6f8", "quote_fg": "#4b5563", "quote_bar": "#c9ced6", "zebra": "",
}


def _palette(research: bool) -> Dict[str, str]:
    from src.research.doc_look import PAPER
    base = {k: v for k, v in PAPER.items() if k not in ("font", "head_font")}
    if research:
        return {**base, "code_bg": PAPER["soft"], "quote_fg": PAPER["muted"], "quote_bar": PAPER["accent"]}
    return {**base, **PLAIN}


# ── class -> look tables ──────────────────────────────────────────────────

@dataclass(frozen=True)
class BoxLook:
    """Shaded box: palette keys. ``frame``: "bar", "frame" or "rule"."""
    bg: Optional[str]
    bar: str
    label: str
    frame: str = "bar"


# first class match wins (most specific first)
BOX_LOOKS: Tuple[Tuple[str, BoxLook], ...] = (
    ("callout-uncertain", BoxLook("warn_bg", "warn_bar", "warn_bar")),
    ("callout-bottom-line", BoxLook("ok_bg", "ok_bar", "ok_bar")),
    ("callout-note", BoxLook("note_bg", "note_bar", "note_bar")),
    ("lead", BoxLook("lead_bg", "lead_bar", "lead_bar")),
    ("card-quote", BoxLook(None, "accent", "muted", "rule")),
    ("card-note", BoxLook("soft", "muted", "muted")),
    ("card-callout", BoxLook("soft", "lead_bar", "muted")),
    ("callout", BoxLook("note_bg", "note_bar", "note_bar")),
    ("card", BoxLook("soft", "border", "muted", "frame")),
)


@dataclass(frozen=True)
class ListLook:
    """Boxed ``<ul>``: glyph bullet, first ``<strong>`` coloured, rule per item."""
    glyph: str = ""
    glyph_color: str = "fg"
    first_strong: str = ""
    rule: bool = False
    table: bool = False


LIST_LOOKS: Dict[str, ListLook] = {
    "card-timeline": ListLook("●", "accent", first_strong="accent", table=True),
    "card-takeaways": ListLook("✓", "ok_bar"),
    "card-facts": ListLook("", rule=True),
}
PARA_STYLES: Dict[str, str] = {
    "card-title": "Box Label", "stat-value": "Stat Value", "stat-label": "Stat Label",
    "card-term": "Card Term", "quote-by": "Quote By", "card-col-title": "Card Column Title",
    "richtext-image-caption": "Caption", "cover-kicker": "Cover Kicker", "cover-title": "Title",
    "cover-subtitle": "Subtitle", "cover-meta": "Cover Meta",
}
COLUMN_CLASSES = frozenset({"card-cols"})
TILE_BOXES = frozenset({"card-stat"})
FIGURE_CLASSES = frozenset({"mermaid-export"})

_BLOCK = frozenset({
    "address", "article", "aside", "blockquote", "caption", "dd", "details", "div", "dl", "dt", "figcaption",
    "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p",
    "pre", "section", "summary", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul",
})
_WS_RE = re.compile(r"[ \t\r\n\f\v]+")
_ALIGN_CLASS_RE = re.compile(r"\brichtext-image-align-(left|center|right)\b")
_DIGITS_RE = re.compile(r"(\d{1,4})")

_PPR = ("pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers pBdr shd "
        "tabs suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi "
        "adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection "
        "textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange").split()
_RPR = ("rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof "
        "snapToGrid vanish webHidden color spacing w kern position sz szCs highlight u effect bdr shd fitText "
        "vertAlign rtl cs em lang eastAsianLayout specVanish oMath").split()
_TCPR = ("cnfStyle tcW gridSpan hMerge vMerge tcBorders shd noWrap tcMar textDirection tcFitText vAlign "
         "hideMark").split()
_TBLPR = ("tblStyle tblpPr tblOverlap bidiVisual tblStyleRowBandSize tblStyleColBandSize tblW jc "
          "tblCellSpacing tblInd tblBorders shd tblLayout tblCellMar tblLook").split()
_TRPR = "cnfStyle divId gridBefore gridAfter wBefore wAfter cantSplit trHeight tblHeader tblCellSpacing jc hidden".split()


def _qn(tag: str) -> str:
    from docx.oxml.ns import qn
    return qn(tag)


def _el(tag: str, attrs: Optional[Dict[str, Any]] = None):
    from docx.oxml import OxmlElement
    e = OxmlElement(tag)
    for k, v in (attrs or {}).items():
        e.set(_qn(k), str(v))
    return e


def _put(parent, child, order: List[str]):
    """Insert ``child`` at schema position (same tag replaced)."""
    local = child.tag.rsplit("}", 1)[-1]
    for old in parent.findall(child.tag):
        parent.remove(old)
    rank = order.index(local) if local in order else len(order)
    for i, sib in enumerate(parent):
        sl = sib.tag.rsplit("}", 1)[-1]
        if sl in order and order.index(sl) > rank:
            parent.insert(i, child)
            return child
    parent.append(child)
    return child


def _hex(color: Optional[str]) -> str:
    return str(color or "").lstrip("#").upper() or "auto"


def _border(side: str, color: str, sz: int = 4, val: str = "single", space: int = 0):
    return _el(f"w:{side}", {"w:val": val, "w:sz": sz, "w:space": space, "w:color": _hex(color)})


def _p_border(ppr, sides: Dict[str, Tuple[str, int, int]]):
    """sides: {"bottom": (color, eighths-of-pt, space-pt)}."""
    bdr = _el("w:pBdr")
    for side in ("top", "left", "bottom", "right"):
        if side in sides:
            color, sz, space = sides[side]
            bdr.append(_border(side, color, sz, space=space))
    _put(ppr, bdr, _PPR)


def _shd(fill: str):
    return _el("w:shd", {"w:val": "clear", "w:color": "auto", "w:fill": _hex(fill)})


def _rgb(color: str):
    from docx.shared import RGBColor
    return RGBColor.from_string(_hex(color))


# ── inline formatting ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class Fmt:
    b: bool = False
    i: bool = False
    u: bool = False
    strike: bool = False
    sup: bool = False
    sub: bool = False
    mono: bool = False
    color: str = ""
    shade: str = ""
    highlight: bool = False
    size: float = 0.0
    style: str = ""
    pre: bool = False
    link: Any = None


_COLOR_RE = re.compile(r"^#([0-9a-f]{3}|[0-9a-f]{6})$|^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", re.I)


def _css_color(value: str) -> str:
    m = _COLOR_RE.match(value.strip())
    if not m:
        return ""
    if m.group(1):
        h = m.group(1)
        return "#" + ("".join(c * 2 for c in h) if len(h) == 3 else h)
    return "#" + "".join(f"{min(255, int(x)):02x}" for x in m.group(2, 3, 4))


def _style_props(el) -> Dict[str, str]:
    out = {}
    for part in str(el.get("style") or "").split(";"):
        k, _, v = part.partition(":")
        if v.strip():
            out[k.strip().lower()] = v.strip().lower()
    return out


def _css_size(value: str, base: float) -> float:
    m = re.match(r"^([\d.]+)\s*(pt|px|em|rem|%)$", value)
    if not m:
        return 0.0
    n = float(m.group(1))
    return {"pt": n, "px": n * 0.75, "em": n * base, "rem": n * base, "%": n * base / 100}[m.group(2)]


def _span_fmt(el, fmt: Fmt, base_pt: float) -> Fmt:
    css = _style_props(el)
    if not css:
        return fmt
    changes: Dict[str, Any] = {}
    if css.get("color") and _css_color(css["color"]):
        changes["color"] = _css_color(css["color"])
    bg = css.get("background-color") or ""
    if bg and _css_color(bg) and _css_color(bg) not in ("#ffffff",):
        changes["shade"] = _css_color(bg)
    weight = css.get("font-weight", "")
    if weight in ("bold", "bolder") or (weight.isdigit() and int(weight) >= 600):
        changes["b"] = True
    if css.get("font-style") in ("italic", "oblique"):
        changes["i"] = True
    deco = css.get("text-decoration", "")
    if "underline" in deco:
        changes["u"] = True
    if "line-through" in deco:
        changes["strike"] = True
    if css.get("font-size"):
        size = _css_size(css["font-size"], fmt.size or base_pt)
        if 4 <= size <= 72:
            changes["size"] = size
    return replace(fmt, **changes) if changes else fmt


def _align_of(el) -> Optional[str]:
    css = _style_props(el)
    value = (css.get("text-align") or str(el.get("align") or "")).lower()
    return value if value in ("left", "center", "right", "justify") else None


def _classes(el) -> List[str]:
    cls = el.get("class") if hasattr(el, "get") else None
    if isinstance(cls, str):
        return cls.split()
    return list(cls or [])


# ── context ───────────────────────────────────────────────────────────────

@dataclass
class _Flow:
    """Block target: document body or one table cell."""
    target: Any
    width: int
    body: bool = False
    fresh: Any = None


@dataclass(frozen=True)
class _Ctx:
    pstyle: str = "Normal"
    fmt: Fmt = Fmt()
    box: Optional[BoxLook] = None
    box_classes: frozenset = frozenset()
    in_table: bool = False
    quote: bool = False
    footnotes: bool = False
    indent: int = 0


class _Para:
    """Paragraph being filled with runs (HTML whitespace collapsed)."""

    def __init__(self, writer: "_Writer", p):
        self.w = writer
        self.p = p
        self.ws = True

    def text(self, s: str, fmt: Fmt) -> None:
        if not s:
            return
        if fmt.pre:
            lines = s.split("\n")
            for n, line in enumerate(lines):
                if n:
                    self._run("", fmt).add_break()
                if line:
                    self._run(line, fmt)
            self.ws = False
            return
        s = _WS_RE.sub(" ", s)
        if self.ws:
            s = s.lstrip(" ")
        if not s:
            return
        self.ws = s.endswith(" ")
        self._run(s, fmt)

    def _run(self, s: str, fmt: Fmt):
        run = self.p.add_run(s)
        self.w.apply_fmt(run, fmt)
        if fmt.link is not None:
            fmt.link.append(run._r)
        return run

    def finish(self) -> None:
        ts = self.p._p.findall(".//" + _qn("w:t"))
        for t in reversed(ts):
            if t.text and t.text.strip():
                t.text = t.text.rstrip(" ")
                return
            if t.text:
                t.text = ""


# ── the writer ────────────────────────────────────────────────────────────

class _Writer:
    def __init__(self, *, title: str, page_size: str, margin_mm: int, orientation: str,
                 cover: Optional[Dict[str, str]]):
        from docx import Document
        from src.constants import DOC_DOCX_BODY_PT, DOC_DOCX_FONTS, DOC_PDF_PAGE_SIZES
        self.research = cover is not None
        self.cover = cover or {}
        self.title = title or "document"
        self.pal = _palette(self.research)
        self.fonts = DOC_DOCX_FONTS["research" if self.research else "plain"]
        self.base_pt = float(DOC_DOCX_BODY_PT)
        self.doc = Document()
        w_mm, h_mm = DOC_PDF_PAGE_SIZES.get(page_size) or DOC_PDF_PAGE_SIZES["A4"]
        if orientation == "landscape":
            w_mm, h_mm = h_mm, w_mm
        self.page = (w_mm, h_mm, int(margin_mm), orientation)
        self.text_width = int((w_mm - 2 * int(margin_mm)) * EMU_PER_MM)
        self.text_height = int((h_mm - 2 * int(margin_mm)) * EMU_PER_MM)
        self.pending_break = False
        self.bookmark_id = 0
        self.sources = 0
        self.notes = 0
        self._numbering()
        self._styles()
        self._section()

    # ── document setup ────────────────────────────────────────────────────────
    def _section(self) -> None:
        from docx.enum.section import WD_ORIENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Mm
        w_mm, h_mm, m, orientation = self.page
        sec = self.doc.sections[0]
        sec.orientation = WD_ORIENT.LANDSCAPE if orientation == "landscape" else WD_ORIENT.PORTRAIT
        sec.page_width, sec.page_height = Mm(w_mm), Mm(h_mm)
        sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Mm(m)
        sec.header_distance = sec.footer_distance = Mm(max(3.0, m * 0.45))
        sec.gutter = Mm(0)
        sec.different_first_page_header_footer = True
        hp = sec.header.paragraphs[0]
        hp.style = self.doc.styles["Header"]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hp.add_run(" ".join(self.title.split()))
        sec.first_page_header.is_linked_to_previous = False
        for footer in (sec.footer, sec.first_page_footer):
            footer.is_linked_to_previous = False
            fp = footer.paragraphs[0]
            fp.style = self.doc.styles["Footer"]
            fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            fp.add_run("Page ")
            self._field(fp, "PAGE", "1")
            fp.add_run(" of ")
            self._field(fp, "NUMPAGES", "1")
        props = self.doc.core_properties
        props.title = self.title
        props.subject = (self.cover.get("subtitle") or "")[:255]
        props.author = props.last_modified_by = props.comments = props.keywords = props.category = ""
        props.revision = 1
        props.created = props.modified = datetime.now(timezone.utc).replace(tzinfo=None)

    @staticmethod
    def _field(p, instr: str, shown: str) -> None:
        fld = _el("w:fldSimple", {"w:instr": f" {instr} "})
        r = _el("w:r")
        t = _el("w:t")
        t.text = shown
        r.append(t)
        fld.append(r)
        p._p.append(fld)

    def _numbering(self) -> None:
        from src.constants import DOC_DOCX_LIST_INDENT_TWIPS as step
        numbering = self.doc.part.numbering_part.element
        ids = [int(x) for x in numbering.xpath("./w:abstractNum/@w:abstractNumId")] or [0]
        self._numbering_el = numbering
        self._next_num = max([int(x) for x in numbering.xpath("./w:num/@w:numId")] or [0]) + 1
        bullets = ("•", "◦", "▪")
        fmts = (("decimal", "%{n}."), ("lowerLetter", "%{n}."), ("lowerRoman", "%{n}."))
        self._abstract = {}
        for kind in ("bullet", "decimal"):
            aid = max(ids) + 1
            ids.append(aid)
            a = _el("w:abstractNum", {"w:abstractNumId": aid})
            a.append(_el("w:multiLevelType", {"w:val": "hybridMultilevel"}))
            for lvl in range(9):
                lv = _el("w:lvl", {"w:ilvl": lvl})
                lv.append(_el("w:start", {"w:val": 1}))
                if kind == "bullet":
                    lv.append(_el("w:numFmt", {"w:val": "bullet"}))
                    lv.append(_el("w:lvlText", {"w:val": bullets[lvl % 3]}))
                else:
                    name, text = fmts[lvl % 3]
                    lv.append(_el("w:numFmt", {"w:val": name}))
                    lv.append(_el("w:lvlText", {"w:val": text.format(n=lvl + 1)}))
                lv.append(_el("w:lvlJc", {"w:val": "left"}))
                ppr = _el("w:pPr")
                ppr.append(_el("w:ind", {"w:left": step * (lvl + 1), "w:hanging": 283}))
                lv.append(ppr)
                a.append(lv)
            first_num = numbering.find(_qn("w:num"))
            if first_num is not None:
                first_num.addprevious(a)
            else:
                numbering.append(a)
            self._abstract[kind] = aid
        self.bullet_num = self.new_num("bullet")

    def new_num(self, kind: str) -> int:
        nid = self._next_num
        self._next_num += 1
        num = _el("w:num", {"w:numId": nid})
        num.append(_el("w:abstractNumId", {"w:val": self._abstract[kind]}))
        if kind == "decimal":
            for lvl in range(9):
                o = _el("w:lvlOverride", {"w:ilvl": lvl})
                o.append(_el("w:startOverride", {"w:val": 1}))
                num.append(o)
        self._numbering_el.append(num)
        return nid

    def _style(self, name: str, *, kind: str = "p", base: Optional[str] = "Normal", font: str = "",
               size: float = 0, bold: Optional[bool] = None, italic: Optional[bool] = None, color: str = "",
               before: float = -1, after: float = -1, line: float = 0, align: str = "", keep_next: bool = False,
               caps: bool = False, spacing_pt: float = 0, outline: int = -1, left_twips: int = 0,
               shade: str = "", superscript: bool = False, underline: Optional[bool] = None,
               next_style: str = ""):
        from docx.enum.style import WD_STYLE_TYPE
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt, Twips
        styles = self.doc.styles
        wd = WD_STYLE_TYPE.CHARACTER if kind == "c" else WD_STYLE_TYPE.PARAGRAPH
        try:
            st = styles[name]
        except KeyError:
            st = styles.add_style(name, wd)
        for tag in ("w:pPr", "w:rPr"):
            for old in st.element.findall(_qn(tag)):
                st.element.remove(old)
        if base:
            st.base_style = styles[base]
        st.hidden = False
        st.quick_style = True
        f = st.font
        if font:
            f.name = font
            rfonts = st.element.get_or_add_rPr().find(_qn("w:rFonts"))
            if rfonts is not None:
                rfonts.set(_qn("w:cs"), font)
        if size:
            f.size = Pt(size)
        if bold is not None:
            f.bold = bold
        if italic is not None:
            f.italic = italic
        if color:
            f.color.rgb = _rgb(color)
        if caps:
            f.all_caps = True
        if superscript:
            f.superscript = True
        if underline is not None:
            f.underline = underline
        rpr = st.element.get_or_add_rPr()
        if spacing_pt:
            _put(rpr, _el("w:spacing", {"w:val": int(spacing_pt * 20)}), _RPR)
        if shade:
            _put(rpr, _shd(shade), _RPR)
        if kind == "c":
            return st
        pf = st.paragraph_format
        if before >= 0:
            pf.space_before = Pt(before)
        if after >= 0:
            pf.space_after = Pt(after)
        if line:
            pf.line_spacing = line
        if align:
            pf.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT,
                            "left": WD_ALIGN_PARAGRAPH.LEFT}[align]
        if keep_next:
            pf.keep_with_next = True
        if left_twips:
            pf.left_indent = Twips(left_twips)
        if outline >= 0:
            _put(st.element.get_or_add_pPr(), _el("w:outlineLvl", {"w:val": outline}), _PPR)
        if next_style:
            st.next_paragraph_style = styles[next_style]
        return st

    def _styles(self) -> None:
        p, F = self.pal, self.fonts
        r = self.research
        base = self.base_pt
        body, head, mono = F["body"], F["head"], F["mono"]
        styles = self.doc.styles
        defaults = styles.element.find(_qn("w:docDefaults"))
        if defaults is not None:
            for rf in defaults.iter(_qn("w:rFonts")):
                for attr in list(rf.attrib):
                    rf.attrib.pop(attr)
                for a in ("w:ascii", "w:hAnsi", "w:cs"):
                    rf.set(_qn(a), body)
        self._style("Normal", base=None, font=body, size=base, color=p["fg"], before=0,
                    after=7 if r else 6, line=1.3 if r else 1.2)
        sizes = (20, 14.5, 12, 11) if r else (20, 16, 13, 11.5)
        befores = (0, 18, 14, 10) if r else (12, 14, 12, 10)
        for n in range(1, 5):
            st = self._style(f"Heading {n}", font=head, size=sizes[n - 1], bold=True, italic=False,
                             color=p["fg"], before=befores[n - 1], after=6 if n < 3 else 4, line=1.1,
                             keep_next=True, outline=n - 1, next_style="Normal")
            if r and n == 2:
                _p_border(st.element.get_or_add_pPr(), {"bottom": (p["border"], 6, 3)})
        self._style("Title", font=head, size=26 if r else 24, bold=True, color=p["fg"], before=2, after=4,
                    line=1.05, keep_next=True, next_style="Normal")
        self._style("Subtitle", font=body, size=13, italic=True, color=p["muted"], after=6, line=1.2,
                    keep_next=True, next_style="Normal")
        self._style("Cover Kicker", font=head, size=8.5, bold=True, color=p["accent"], caps=True,
                    spacing_pt=1.5, after=2, keep_next=True)
        self._style("Cover Meta", font=head, size=9, color=p["muted"], after=2, keep_next=True)
        self._style("Quote", font=body, italic=True, color=p["quote_fg"], left_twips=280, before=4, after=6)
        _p_border(styles["Quote"].element.get_or_add_pPr(), {"left": (p["quote_bar"], 18, 10)})
        self._style("Pull Quote", font=body, size=base + 1.5, italic=True, color=p["fg"], after=4, line=1.25)
        self._style("Caption", font=head, size=8.5 if r else 9, italic=False, bold=False, color=p["muted"],
                    before=3, after=10, align="center")
        self._style("Picture", before=6, after=2, line=1.0, keep_next=True)
        self._style("Code", font=mono, size=9, color=p["fg"], before=4, after=8, line=1.05, shade=p["code_bg"])
        ppr = styles["Code"].element.get_or_add_pPr()
        _put(ppr, _shd(p["code_bg"]), _PPR)
        _p_border(ppr, {s: (p["code_bg"], 4, 4) for s in ("top", "left", "bottom", "right")})
        self._style("List Paragraph", after=3 if r else 2)
        self._style("Source", font=head, size=8.5, color=p["muted"], after=2, line=1.15)
        self._style("Footnote Text", font=head if r else body, size=8.5, color=p["muted"], after=2, line=1.15)
        self._style("Table Text", font=head if r else body, size=9.5 if r else 10, before=0, after=0, line=1.15)
        self._style("Table Gap", size=4, before=0, after=4, line=1.0)
        self._style("Box Label", font=head, size=8.5, bold=True, color=p["muted"], caps=True, spacing_pt=0.8,
                    before=2, after=3, keep_next=True)
        self._style("Stat Value", font=head, size=20, bold=True, color=p["fg"], after=0, line=1.0)
        self._style("Stat Label", font=head, size=9, color=p["muted"], after=2, line=1.2)
        self._style("Card Term", font=head, size=base + 0.5, bold=True, color=p["fg"], after=2, keep_next=True)
        self._style("Quote By", font=head, size=9, color=p["muted"], before=3, after=0)
        self._style("Card Column Title", font=head, bold=True, color=p["fg"], after=2, keep_next=True)
        self._style("Rule", size=4, before=6, after=6, line=1.0)
        _p_border(styles["Rule"].element.get_or_add_pPr(), {"bottom": (p["border"], 6, 1)})
        self._style("Header", font=head, size=8, color=p["muted"], after=0)
        self._style("Footer", font=head, size=8, color=p["muted"], after=0)
        self._style("Hyperlink", kind="c", base="Default Paragraph Font", color=p["accent"], underline=not r)
        self._style("Citation", kind="c", base="Default Paragraph Font", font=head, color=p["accent"],
                    superscript=True)
        self._style("Inline Code", kind="c", base="Default Paragraph Font", font=mono, size=base * 0.9,
                    shade=p["code_bg"])

    # ── runs ──────────────────────────────────────────────────────────────────
    def apply_fmt(self, run, fmt: Fmt) -> None:
        from docx.enum.text import WD_COLOR_INDEX
        from docx.shared import Pt
        if fmt.style:
            run.style = self.doc.styles[fmt.style]
        f = run.font
        if fmt.b:
            f.bold = True
        if fmt.i:
            f.italic = True
        if fmt.u:
            f.underline = True
        if fmt.strike:
            f.strike = True
        if fmt.sup:
            f.superscript = True
        elif fmt.sub:
            f.subscript = True
        if fmt.mono and fmt.style != "Inline Code":
            f.name = self.fonts["mono"]
        if fmt.color:
            f.color.rgb = _rgb(fmt.color)
        if fmt.size:
            f.size = Pt(fmt.size)
        if fmt.highlight:
            f.highlight_color = WD_COLOR_INDEX.YELLOW
        if fmt.shade:
            _put(run._r.get_or_add_rPr(), _shd(fmt.shade), _RPR)

    def hyperlink(self, p, *, href: str = "", anchor: str = ""):
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        h = _el("w:hyperlink")
        if anchor:
            h.set(_qn("w:anchor"), anchor)
        else:
            h.set(_qn("r:id"), p.part.relate_to(href, RT.HYPERLINK, is_external=True))
        h.set(_qn("w:history"), "1")
        p._p.append(h)
        return h

    def bookmark(self, p, name: str) -> None:
        self.bookmark_id += 1
        start = _el("w:bookmarkStart", {"w:id": self.bookmark_id, "w:name": name})
        end = _el("w:bookmarkEnd", {"w:id": self.bookmark_id})
        ppr = p._p.find(_qn("w:pPr"))
        if ppr is not None:
            ppr.addnext(start)
        else:
            p._p.insert(0, start)
        start.addnext(end)

    # ── flows ─────────────────────────────────────────────────────────────────
    def paragraph(self, flow: _Flow, style: str = "Normal"):
        if flow.fresh is not None:
            p, flow.fresh = flow.fresh, None
            p.style = self.doc.styles[style]
        else:
            p = flow.target.add_paragraph(style=self.doc.styles[style])
        if flow.body and self.pending_break:
            p.paragraph_format.page_break_before = True
            self.pending_break = False
        return p

    def table(self, flow: _Flow, rows: int, cols: int):
        from docx.shared import Emu
        if flow.fresh is not None:
            el = flow.fresh._p
            el.getparent().remove(el)
            flow.fresh = None
        if flow.body and self.pending_break:
            from docx.enum.text import WD_BREAK
            self.paragraph(flow, "Table Gap").add_run().add_break(WD_BREAK.PAGE)
        if flow.body:
            t = flow.target.add_table(rows, cols)
            self.doc.add_paragraph(style=self.doc.styles["Table Gap"])
        else:
            t = flow.target.add_table(rows, cols)
            flow.target.paragraphs[-1].style = self.doc.styles["Table Gap"]
        t.autofit = False
        tblpr = t._tbl.tblPr
        _put(tblpr, _el("w:tblW", {"w:w": int(flow.width / EMU_PER_TWIP), "w:type": "dxa"}), _TBLPR)
        _put(tblpr, _el("w:tblInd", {"w:w": 0, "w:type": "dxa"}), _TBLPR)
        for col in t.columns:
            col.width = Emu(flow.width // cols)
        return t

    # ── blocks ────────────────────────────────────────────────────────────────
    def blocks(self, flow: _Flow, node, ctx: _Ctx) -> None:
        pending: List[Any] = []
        for child in list(getattr(node, "children", [])):
            if _skip(child):
                continue
            if _is_inline(child):
                pending.append(child)
                continue
            self._flush(flow, pending, ctx)
            pending = []
            self.block(flow, child, ctx)
        self._flush(flow, pending, ctx)

    def _flush(self, flow: _Flow, nodes: List[Any], ctx: _Ctx) -> None:
        if not nodes or all(isinstance(n, str) and not n.strip() for n in nodes):
            return
        if len([n for n in nodes if not (isinstance(n, str) and not n.strip())]) == 1 and \
                getattr(_meaningful(nodes)[0], "name", None) == "img":
            self.picture_paragraph(flow, _meaningful(nodes)[0], ctx)
            return
        para = self._new_para(flow, ctx.pstyle, ctx)
        for n in nodes:
            self.inline(para, n, ctx.fmt, flow)
        para.finish()

    def _new_para(self, flow: _Flow, style: str, ctx: _Ctx) -> _Para:
        from docx.shared import Twips
        p = self.paragraph(flow, style)
        if ctx.indent:
            p.paragraph_format.left_indent = Twips(ctx.indent)
        return _Para(self, p)

    def block(self, flow: _Flow, el, ctx: _Ctx) -> None:
        name = el.name
        classes = _classes(el)
        look = _box_look(classes)
        if look is not None and name in ("div", "p", "section", "aside", "td") and not ctx.in_table:
            self.box(flow, el, look, classes, ctx)
            return
        if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = min(4, int(name[1]))
            if ctx.box is not None or ctx.in_table:
                para = self._new_para(flow, "Box Label", ctx)
                _put(para.p._p.get_or_add_pPr(), _el("w:outlineLvl", {"w:val": level - 1}), _PPR)
                fmt = replace(ctx.fmt, color=self.pal.get(ctx.box.label, "") if ctx.box else "")
            else:
                para = self._new_para(flow, f"Heading {level}", ctx)
                fmt = ctx.fmt
            self._align(para.p, el)
            self.inline_children(para, el, fmt, flow)
            para.finish()
        elif name == "p":
            self.para_block(flow, el, ctx)
        elif name in ("ul", "ol"):
            self.list_block(flow, el, ctx, 0)
        elif name == "li":
            self.blocks(flow, el, ctx)
        elif name == "table":
            if "box" in classes or "card-row" in classes:
                self.print_table(flow, el, classes, ctx)
            else:
                self.data_table(flow, el, ctx)
        elif name == "blockquote":
            style = "Pull Quote" if ctx.box is not None and "card-quote" in ctx.box_classes else "Quote"
            if ctx.quote:
                self.blocks(flow, el, ctx)
            else:
                self.blocks(flow, el, replace(ctx, pstyle=style, quote=True))
        elif name == "pre":
            self.pre_block(flow, el, classes, ctx)
        elif name == "figure" or (name == "div" and FIGURE_CLASSES & set(classes)):
            self.figure(flow, el, ctx)
        elif name in ("figcaption", "caption"):
            para = self._new_para(flow, "Caption", ctx)
            self.inline_children(para, el, ctx.fmt, flow)
            para.finish()
        elif name == "hr":
            if "richtext-page-break" in classes and flow.body:
                self.pending_break = True
            else:
                self.paragraph(flow, "Rule")
        elif name == "dl":
            self.blocks(flow, el, ctx)
        elif name == "dt":
            para = self._new_para(flow, ctx.pstyle, ctx)
            self.inline_children(para, el, replace(ctx.fmt, b=True), flow)
            para.finish()
            para.p.paragraph_format.keep_with_next = True
        elif name == "dd":
            self.blocks(flow, el, replace(ctx, indent=ctx.indent + 425))
        elif name == "img":
            self.picture_paragraph(flow, el, ctx)
        elif name == "div" and COLUMN_CLASSES & set(classes):
            self.columns(flow, [k for k in el.children if getattr(k, "name", None)], ctx)
        elif name == "div" and "footnote" in classes:
            self.blocks(flow, el, replace(ctx, footnotes=True))
        else:
            style = next((PARA_STYLES[c] for c in classes if c in PARA_STYLES), None)
            self.blocks(flow, el, replace(ctx, pstyle=style) if style else ctx)

    def _align(self, p, el) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        a = _align_of(el)
        if a:
            p.alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
                           "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}[a]

    def para_block(self, flow: _Flow, el, ctx: _Ctx) -> None:
        kids = _meaningful(list(el.children))
        if len(kids) == 1 and getattr(kids[0], "name", None) == "img":
            self.picture_paragraph(flow, kids[0], ctx, align=_align_of(el))
            return
        if any(not _is_inline(k) for k in kids):
            self.blocks(flow, el, ctx)
            return
        classes = _classes(el)
        style = next((PARA_STYLES[c] for c in classes if c in PARA_STYLES), ctx.pstyle)
        para = self._new_para(flow, style, ctx)
        fmt = ctx.fmt
        if style == "Box Label" and ctx.box is not None:
            fmt = replace(fmt, color=self.pal.get(ctx.box.label, ""))
        self._align(para.p, el)
        self.inline_children(para, el, fmt, flow)
        para.finish()

    def pre_block(self, flow: _Flow, el, classes: List[str], ctx: _Ctx) -> None:
        if "mermaid" in classes:
            return
        text = el.get_text()
        if text.startswith("\n"):
            text = text[1:]
        text = text.rstrip("\n")
        if "plain" in classes:
            for line in text.split("\n"):
                para = self._new_para(flow, ctx.pstyle, ctx)
                para.text(line, replace(ctx.fmt, pre=True))
            return
        para = self._new_para(flow, "Code", ctx)
        para.text(text, replace(ctx.fmt, pre=True))

    # ── boxes / columns ───────────────────────────────────────────────────────
    def _cell_flow(self, cell, width: int) -> _Flow:
        return _Flow(cell, width, fresh=cell.paragraphs[0] if cell.paragraphs else None)

    def box(self, flow: _Flow, el, look: BoxLook, classes: List[str], ctx: _Ctx) -> None:
        from docx.shared import Emu
        if TILE_BOXES & set(classes) and el.name != "p":
            sub = replace(ctx, box=look, box_classes=frozenset(classes))
            for child in _meaningful(list(el.children)):
                if getattr(child, "name", None) == "div" and COLUMN_CLASSES & set(_classes(child)):
                    self.columns(flow, [k for k in child.children if getattr(k, "name", None)], sub, tile=look)
                elif getattr(child, "name", None) is None or _is_inline(child):
                    self._flush(flow, [child], sub)
                else:
                    self.block(flow, child, sub)
            return
        t = self.table(flow, 1, 1)
        cell = t.cell(0, 0)
        cell.width = Emu(flow.width)
        tcpr = cell._tc.get_or_add_tcPr()
        bar = self.pal.get(look.bar, look.bar)
        none = {s: _el(f"w:{s}", {"w:val": "nil"}) for s in ("top", "left", "bottom", "right")}
        borders = _el("w:tcBorders")
        for side in ("top", "left", "bottom", "right"):
            if look.frame == "frame":
                borders.append(_border(side, bar, 6))
            elif side == "left":
                borders.append(_border("left", bar, 24 if look.frame == "bar" else 18))
            else:
                borders.append(none[side])
        _put(tcpr, borders, _TCPR)
        if look.bg:
            _put(tcpr, _shd(self.pal.get(look.bg, look.bg)), _TCPR)
        pad_lr, pad_tb = 200, 100
        mar = _el("w:tcMar")
        for side, v in (("top", pad_tb), ("left", pad_lr), ("bottom", pad_tb), ("right", pad_lr)):
            mar.append(_el(f"w:{side}", {"w:w": v, "w:type": "dxa"}))
        _put(tcpr, mar, _TCPR)
        trpr = t.rows[0]._tr.get_or_add_trPr()
        _put(trpr, _el("w:cantSplit"), _TRPR)
        inner = self._cell_flow(cell, flow.width - 2 * pad_lr * EMU_PER_TWIP)
        sub = replace(ctx, box=look, box_classes=frozenset(classes), indent=0,
                      pstyle="Normal" if not ctx.quote else ctx.pstyle)
        if el.name == "p":
            self.para_block(inner, el, sub)
        else:
            self.blocks(inner, el, sub)
        self._trim_cell(cell)

    @staticmethod
    def _trim_cell(cell) -> None:
        """No trailing gap paragraph after last cell table."""
        ps = cell._tc.findall(_qn("w:p"))
        if not ps:
            cell._tc.append(_el("w:p"))

    def columns(self, flow: _Flow, children: List[Any], ctx: _Ctx, tile: Optional[BoxLook] = None) -> None:
        """Side-by-side columns; ``tile`` = own shaded cell each."""
        from docx.shared import Emu
        children = [c for c in children if not _skip(c)] or []
        if not children:
            return
        t = self.table(flow, 1, len(children))
        width = flow.width // len(children)
        if tile is not None:
            bd = _el("w:tblBorders")
            for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                bd.append(_border(side, "#FFFFFF", 36))
            _put(t._tbl.tblPr, bd, _TBLPR)
        for n, child in enumerate(children):
            cell = t.cell(0, n)
            cell.width = Emu(width)
            tcpr = cell._tc.get_or_add_tcPr()
            pad = (("top", 100), ("left", 160), ("bottom", 100), ("right", 160)) if tile is not None else \
                (("top", 40), ("left", 0 if n == 0 else 120), ("bottom", 40), ("right", 120))
            if tile is not None:
                _put(tcpr, _shd(self.pal.get(tile.bg or "soft", "#f6f8fa")), _TCPR)
            mar = _el("w:tcMar")
            for side, v in pad:
                mar.append(_el(f"w:{side}", {"w:w": v, "w:type": "dxa"}))
            _put(tcpr, mar, _TCPR)
            inner = self._cell_flow(cell, width - (320 if tile is not None else 240) * EMU_PER_TWIP)
            if getattr(child, "name", None) in ("div", "td", "section"):
                cls = _classes(child)
                style = next((PARA_STYLES[c] for c in cls if c in PARA_STYLES), None)
                self.blocks(inner, child, replace(ctx, pstyle=style) if style else ctx)
            else:
                self.blocks(inner, _Wrap([child]), ctx)
            self._trim_cell(cell)

    def print_table(self, flow: _Flow, el, classes: List[str], ctx: _Ctx) -> None:
        """research_doc_look.for_print boxes (table.box) and columns (table.card-row)."""
        cells = el.find_all("td")
        if "card-row" in classes:
            self.columns(flow, cells, ctx)
            return
        for td in cells:
            cls = _classes(td)
            look = _box_look(cls)
            if look is not None:
                self.box(flow, td, look, cls, ctx)
            else:
                self.blocks(flow, td, ctx)

    # ── tables ────────────────────────────────────────────────────────────────
    def data_table(self, flow: _Flow, el, ctx: _Ctx) -> None:
        from docx.shared import Emu
        rows = [tr for tr in el.find_all("tr") if tr.find_parent("table") is el]
        caption = el.find("caption", recursive=False)
        if caption is not None:
            para = self._new_para(flow, "Caption", ctx)
            self.inline_children(para, caption, ctx.fmt, flow)
            para.finish()
            para.p.paragraph_format.keep_with_next = True
        if not rows:
            self.blocks(flow, el, ctx)
            return
        placed: List[Tuple[int, int, int, int, Any]] = []
        taken = set()
        ncols = 0
        for r, tr in enumerate(rows):
            c = 0
            for td in tr.find_all(["td", "th"], recursive=False):
                while (r, c) in taken:
                    c += 1
                cs = max(1, min(50, _int(td.get("colspan"), 1)))
                rs = max(1, min(len(rows) - r, _int(td.get("rowspan"), 1)))
                for dr in range(rs):
                    for dc in range(cs):
                        taken.add((r + dr, c + dc))
                placed.append((r, c, rs, cs, td))
                c += cs
            ncols = max(ncols, c, max((cc + 1 for rr, cc in taken if rr == r), default=0))
        if ncols == 0:
            self.blocks(flow, el, ctx)
            return
        ncols = min(ncols, 63)
        placed = [x for x in placed if x[1] < ncols]
        header_rows = 0
        for r, tr in enumerate(rows):
            cells = tr.find_all(["td", "th"], recursive=False)
            if (tr.parent is not None and tr.parent.name == "thead") or (cells and all(c.name == "th" for c in cells)):
                if r == header_rows:
                    header_rows += 1
            else:
                break
        if header_rows == len(rows):
            header_rows = min(header_rows, 1) if len(rows) > 1 else 0
        t = self.table(flow, len(rows), ncols)
        weights = [3.0 ** 0.8] * ncols
        for r, c, rs, cs, td in placed:
            if cs == 1:
                chars = max(3.0, min(48.0, float(len(td.get_text(" ", strip=True)))))
                weights[c] = max(weights[c], chars ** 0.8)
        total = sum(weights)
        widths = [max(int(flow.width * w / total), int(flow.width * 0.06)) for w in weights]
        scale = flow.width / sum(widths)
        widths = [int(w * scale) for w in widths]
        grid = t._tbl.tblGrid
        for gc, w in zip(grid.findall(_qn("w:gridCol")), widths):
            gc.set(_qn("w:w"), str(int(w / EMU_PER_TWIP)))
        for row in t.rows:
            for n, cell in enumerate(row.cells):
                cell.width = Emu(widths[n])
        p = self.pal
        tblpr = t._tbl.tblPr
        bd = _el("w:tblBorders")
        if self.research:
            for side in ("top", "left", "insideV", "right"):
                bd.append(_el(f"w:{side}", {"w:val": "nil"}))
            bd.append(_border("bottom", p["border"], 4))
            bd.append(_border("insideH", p["border"], 4))
            order = {"top": 0, "left": 1, "bottom": 2, "right": 3, "insideH": 4, "insideV": 5}
            for e in sorted(list(bd), key=lambda e: order[e.tag.rsplit("}", 1)[-1]]):
                bd.append(e)
        else:
            for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                bd.append(_border(side, p["border"], 4))
        _put(tblpr, bd, _TBLPR)
        mar = _el("w:tblCellMar")
        for side, v in (("top", 60), ("left", 110), ("bottom", 60), ("right", 110)):
            mar.append(_el(f"w:{side}", {"w:w": v, "w:type": "dxa"}))
        _put(tblpr, mar, _TBLPR)
        for r in range(len(rows)):
            trpr = t.rows[r]._tr.get_or_add_trPr()
            _put(trpr, _el("w:cantSplit"), _TRPR)
            if r < header_rows:
                _put(trpr, _el("w:tblHeader"), _TRPR)
        cellctx = replace(ctx, pstyle="Table Text", in_table=True, indent=0, box=None)
        for r, c, rs, cs, td in placed:
            cell = t.cell(r, c)
            if rs > 1 or cs > 1:
                cell = cell.merge(t.cell(min(len(rows), r + rs) - 1, min(ncols, c + cs) - 1))
            head = r < header_rows or td.name == "th"
            tcpr = cell._tc.get_or_add_tcPr()
            if r < header_rows:
                _put(tcpr, _shd(p["soft"]), _TCPR)
                if self.research:
                    tb = _el("w:tcBorders")
                    tb.append(_border("bottom", p["border"], 12))
                    _put(tcpr, tb, _TCPR)
            elif self.research and p.get("zebra") and (r - header_rows) % 2 == 1:
                _put(tcpr, _shd(p["zebra"]), _TCPR)
            inner = self._cell_flow(cell, sum(widths[c:c + cs]) - 220 * EMU_PER_TWIP)
            sub = replace(cellctx, fmt=replace(ctx.fmt, b=True) if head else ctx.fmt)
            self.blocks(inner, td, sub)
            align = _align_of(td)
            if align:
                for para in cell.paragraphs:
                    self._align(para, td)
            self._trim_cell(cell)

    # ── lists ─────────────────────────────────────────────────────────────────
    def list_block(self, flow: _Flow, el, ctx: _Ctx, depth: int) -> None:
        from src.constants import DOC_DOCX_LIST_INDENT_TWIPS as step
        classes = _classes(el)
        ordered = el.name == "ol"
        sources = "sources" in classes
        checklist = "rich-checklist" in classes or any(li.has_attr("data-checked")
                                                       for li in el.find_all("li", recursive=False))
        look = None
        if not ordered and ctx.box_classes:
            look = next((LIST_LOOKS[c] for c in ctx.box_classes if c in LIST_LOOKS), None)
        if ctx.footnotes:
            style = "Footnote Text"
        elif sources:
            style = "Source"
        else:
            style = "Table Text" if ctx.in_table else "List Paragraph"
        if look is not None and look.table:
            self.timeline(flow, el, look, ctx)
            return
        num = self.new_num("decimal") if ordered else self.bullet_num
        glyph_mode = checklist or look is not None
        idx = 0
        for child in list(el.children):
            if _skip(child) or (isinstance(child, str) and not child.strip()):
                continue
            if getattr(child, "name", None) != "li":
                if getattr(child, "name", None) in ("ul", "ol"):
                    self.list_block(flow, child, ctx, depth + 1)
                else:
                    self.blocks(flow, _Wrap([child]), replace(ctx, indent=step * (depth + 1)))
                continue
            idx += 1
            self.list_item(flow, child, ctx, depth, style, None if glyph_mode else num,
                           look, checklist, idx, sources)

    def timeline(self, flow: _Flow, el, look: ListLook, ctx: _Ctx) -> None:
        """Timeline list as two columns (leading <strong> date, event), rules between."""
        from docx.shared import Emu
        items = el.find_all("li", recursive=False)
        if not items:
            return
        t = self.table(flow, len(items), 2)
        widths = (int(flow.width * 0.24), flow.width - int(flow.width * 0.24))
        for gc, w in zip(t._tbl.tblGrid.findall(_qn("w:gridCol")), widths):
            gc.set(_qn("w:w"), str(int(w / EMU_PER_TWIP)))
        bd = _el("w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideV"):
            bd.append(_el(f"w:{side}", {"w:val": "nil"}))
        bd.append(_border("insideH", self.pal["border"], 4))
        order = {"top": 0, "left": 1, "bottom": 2, "right": 3, "insideH": 4, "insideV": 5}
        for e in sorted(list(bd), key=lambda e: order[e.tag.rsplit("}", 1)[-1]]):
            bd.append(e)
        _put(t._tbl.tblPr, bd, _TBLPR)
        sub = replace(ctx, pstyle="Table Text", in_table=True, box=None, indent=0)
        accent = self.pal.get(look.first_strong or "accent", "")
        for r, li in enumerate(items):
            kids = _meaningful(list(li.children))
            date = kids[0] if kids and getattr(kids[0], "name", None) in ("strong", "b") else None
            rest = kids[1:] if date is not None else kids
            for n in range(2):
                t.cell(r, n).width = Emu(widths[n])
            _put(t.rows[r]._tr.get_or_add_trPr(), _el("w:cantSplit"), _TRPR)
            left = self._cell_flow(t.cell(r, 0), widths[0])
            if date is not None:
                para = self._new_para(left, "Table Text", sub)
                self.inline_children(para, date, replace(ctx.fmt, b=True, color=accent), left)
                para.finish()
            right = self._cell_flow(t.cell(r, 1), widths[1])
            self.blocks(right, _Wrap(rest), sub)
            for n in range(2):
                self._trim_cell(t.cell(r, n))

    def list_item(self, flow: _Flow, li, ctx: _Ctx, depth: int, style: str, num: Optional[int],
                  look: Optional[ListLook], checklist: bool, idx: int, sources: bool) -> None:
        from docx.shared import Pt, Twips
        from src.constants import DOC_DOCX_LIST_INDENT_TWIPS as step
        level = min(depth, 8)
        text_left = step * (level + 1) + ctx.indent
        fmt = ctx.fmt
        checked = str(li.get("data-checked") or "").lower() == "true"

        def item_para() -> _Para:
            p = self.paragraph(flow, style)
            ppr = p._p.get_or_add_pPr()
            if num is not None:
                numpr = _el("w:numPr")
                numpr.append(_el("w:ilvl", {"w:val": level}))
                numpr.append(_el("w:numId", {"w:val": num}))
                _put(ppr, numpr, _PPR)
                if ctx.indent:
                    p.paragraph_format.left_indent = Twips(text_left)
                    p.paragraph_format.first_line_indent = Twips(-283)
            else:
                p.paragraph_format.left_indent = Twips(text_left)
                p.paragraph_format.first_line_indent = Twips(-283)
            if look is not None and look.rule:
                _p_border(ppr, {"bottom": (self.pal["border"], 4, 3)})
                p.paragraph_format.space_after = Pt(3)
            para = _Para(self, p)
            if checklist:
                glyph = "☑" if checked else "☐"
                para.text(glyph + " ", replace(fmt, color=self.pal["muted"] if checked else ""))
                para.ws = True
            elif look is not None and look.glyph:
                para.text(look.glyph + " ", replace(fmt, color=self.pal.get(look.glyph_color, "")))
                para.ws = True
            if ctx.footnotes or sources:
                self.bookmark(p, f"{'fn' if ctx.footnotes else 'source'}_{idx}")
            return para

        def cont_para() -> _Para:
            p = self.paragraph(flow, style)
            p.paragraph_format.left_indent = Twips(text_left)
            return _Para(self, p)

        item_fmt = replace(fmt, color=self.pal["muted"], strike=True) if checked else fmt
        cur: Optional[_Para] = item_para()
        used = False
        first_strong = look.first_strong if look is not None else ""
        pending: List[Any] = []

        def flush() -> None:
            nonlocal cur, used
            if not pending or all(isinstance(n, str) and not n.strip() for n in pending):
                pending.clear()
                return
            if cur is None:
                cur = cont_para()
            for n in pending:
                if first_strong and not used and getattr(n, "name", None) in ("strong", "b"):
                    self.inline(cur, n, replace(item_fmt, color=self.pal.get(first_strong, "")), flow)
                else:
                    self.inline(cur, n, item_fmt, flow)
                if not (isinstance(n, str) and not n.strip()):
                    used = True
            pending.clear()

        for child in list(li.children):
            if _skip(child):
                continue
            if _is_inline(child):
                pending.append(child)
                continue
            flush()
            name = child.name
            if name in ("ul", "ol"):
                if cur is not None:
                    cur.finish()
                cur = None
                self.list_block(flow, child, ctx, depth + 1)
            elif name == "p" and not any(not _is_inline(k) for k in _meaningful(list(child.children))):
                if cur is None or used:
                    if cur is not None:
                        cur.finish()
                    cur = cont_para()
                self.inline_children(cur, child, item_fmt, flow)
                used = True
            else:
                if cur is not None:
                    cur.finish()
                cur = None
                self.block(flow, child, replace(ctx, indent=text_left))
        flush()
        if cur is not None:
            cur.finish()

    # ── figures / pictures ────────────────────────────────────────────────────
    def figure(self, flow: _Flow, el, ctx: _Ctx) -> None:
        fig_align = _ALIGN_CLASS_RE.search(" ".join(_classes(el)))
        default = fig_align.group(1) if fig_align else ("center" if self.research or "mermaid-export" in _classes(el) else None)
        kids = _meaningful(list(el.children))
        last_pic = None
        for child in kids:
            name = getattr(child, "name", None)
            cls = _classes(child) if name else []
            if name == "img":
                last_pic = self.picture_paragraph(flow, child, ctx, align=default)
            elif name == "figcaption" or "richtext-image-caption" in cls:
                if last_pic is not None:
                    last_pic.paragraph_format.keep_with_next = True
                para = self._new_para(flow, "Caption", ctx)
                self.inline_children(para, child, ctx.fmt, flow)
                para.finish()
            elif name == "p" and _only_img(child) is not None:
                last_pic = self.picture_paragraph(flow, _only_img(child), ctx, align=default)
            elif name is None or _is_inline(child):
                self._flush(flow, [child], ctx)
            else:
                self.block(flow, child, ctx)

    def picture_paragraph(self, flow: _Flow, img, ctx: _Ctx, align: Optional[str] = None):
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Twips
        p = self.paragraph(flow, "Picture")
        if ctx.indent:
            p.paragraph_format.left_indent = Twips(ctx.indent)
        m = _ALIGN_CLASS_RE.search(" ".join(_classes(img)))
        a = (m.group(1) if m else None) or align or ("center" if self.research and not ctx.in_table else None)
        if a:
            p.alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
                           "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.LEFT}[a]
        para = _Para(self, p)
        self.picture(para, img, flow.width - ctx.indent * EMU_PER_TWIP)
        return p

    def picture(self, para: _Para, img, max_w: int) -> None:
        """Inline picture at export width, ratio kept."""
        from docx.shared import Emu
        from src.constants import DOC_EXPORT_IMAGE_DPI
        from src.documents.extras import _data_uri_bytes
        src = str(img.get("src") or "").strip()
        alt = " ".join(str(img.get("alt") or img.get("title") or "").split())
        data = _data_uri_bytes(src) if src[:5].lower() == "data:" else None
        size = _pixel_size(data) if data else None
        if not data or not size:
            para.text(f"[Image: {alt}]" if alt else "[Image]", Fmt(i=True, color=self.pal["muted"]))
            return
        px_w, px_h = size
        try:
            css_w = float(img.get("width") or 0)
        except ValueError:
            css_w = 0.0
        cx = int((css_w if css_w > 0 else px_w) * EMU_PER_INCH / DOC_EXPORT_IMAGE_DPI)
        cx = max(1, min(cx, max(1, max_w)))
        cy = max(1, round(cx * px_h / max(1, px_w)))
        cap = int(self.text_height * 0.85)
        if cy > cap:
            cx, cy = max(1, round(cx * cap / cy)), cap
        run = para.p.add_run()
        try:
            run.add_picture(io.BytesIO(data), width=Emu(cx), height=Emu(cy))
        except Exception:
            png = _as_png(data)
            if png is None:
                run._r.getparent().remove(run._r)
                para.text(f"[Image: {alt}]" if alt else "[Image]", Fmt(i=True, color=self.pal["muted"]))
                return
            run.add_picture(io.BytesIO(png), width=Emu(cx), height=Emu(cy))
        for dp in run._r.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}docPr"):
            dp.set("descr", alt)
        low = re.search(r"vertical-align:\s*-([\d.]+)px", str(img.get("style") or ""))
        if low and "math-inline" in _classes(img):
            from src.constants import DOC_EXPORT_IMAGE_DPI
            half_pts = round(float(low.group(1)) * 72 / DOC_EXPORT_IMAGE_DPI * 2)
            if half_pts:
                _put(run._r.get_or_add_rPr(), _el("w:position", {"w:val": str(-half_pts)}), _RPR)
        para.ws = False

    # ── inline ────────────────────────────────────────────────────────────────
    def inline_children(self, para: _Para, el, fmt: Fmt, flow: _Flow) -> None:
        for child in list(el.children):
            self.inline(para, child, fmt, flow)

    def inline(self, para: _Para, node, fmt: Fmt, flow: _Flow) -> None:
        from bs4 import NavigableString
        if _skip(node):
            return
        if isinstance(node, NavigableString):
            para.text(str(node), fmt)
            return
        name = node.name
        classes = _classes(node)
        if name == "br":
            para.p.add_run().add_break()
            para.ws = True
            return
        if name == "img":
            self.picture(para, node, flow.width)
            return
        if name == "sup" and "cite" in classes:
            self.citation(para, node, fmt, flow)
            return
        if name == "a":
            self.link(para, node, fmt, flow)
            return
        f = fmt
        if name in ("strong", "b"):
            f = replace(f, b=True)
        elif name in ("em", "i", "cite", "dfn", "var"):
            f = replace(f, i=True)
        elif name in ("u", "ins"):
            f = replace(f, u=True)
        elif name in ("s", "del", "strike"):
            f = replace(f, strike=True)
        elif name == "sup":
            f = replace(f, sup=True)
        elif name == "sub":
            f = replace(f, sub=True)
        elif name in ("code", "kbd", "samp", "tt"):
            f = replace(f, mono=True, style=f.style or "Inline Code")
        elif name == "mark":
            f = replace(f, highlight=True)
        elif name == "small":
            f = replace(f, size=(f.size or self.base_pt) * 0.85)
        elif name == "span" and "export-image-missing" in classes:
            f = replace(f, i=True, color=self.pal["muted"])
        elif name == "q":
            para.text("“", f)
        if name in ("span", "font", "mark", "strong", "em", "b", "i", "u", "s", "small", "sup", "sub"):
            f = _span_fmt(node, f, self.base_pt)
        self.inline_children(para, node, f, flow)
        if name == "q":
            para.text("”", f)

    def _anchor(self, href: str, text: str) -> str:
        """Bookmark in-document link targets ("" for none)."""
        m = _DIGITS_RE.search(href) or _DIGITS_RE.search(text)
        if not m:
            return ""
        n = int(m.group(1))
        if href.startswith("#fn") and 1 <= n <= self.notes:
            return f"fn_{n}"
        if 1 <= n <= self.sources:
            return f"source_{n}"
        return ""

    def link(self, para: _Para, a, fmt: Fmt, flow: _Flow) -> None:
        href = str(a.get("href") or "").strip()
        if href.startswith("#fnref"):
            return
        if fmt.link is not None:
            self.inline_children(para, a, fmt, flow)
            return
        h = None
        if re.match(r"^(https?:|mailto:)", href, re.I):
            h = self.hyperlink(para.p, href=href)
        elif href.startswith("#"):
            anchor = self._anchor(href, a.get_text())
            if anchor:
                h = self.hyperlink(para.p, anchor=anchor)
        f = replace(fmt, link=h, style=fmt.style or ("Hyperlink" if h is not None else "")) if h is not None else fmt
        self.inline_children(para, a, f, flow)

    def citation(self, para: _Para, sup, fmt: Fmt, flow: _Flow) -> None:
        prev = sup.previous_sibling
        while isinstance(prev, str) and not prev.strip():
            prev = prev.previous_sibling
        if getattr(prev, "name", None) == "sup" and "cite" in _classes(prev):
            para.text(",", replace(fmt, sup=True, color=self.pal["muted"]))
        text = " ".join(sup.get_text().split())
        a = sup.find("a")
        href = str(a.get("href") or "").strip() if a is not None else ""
        anchor = self._anchor(href if href.startswith("#") else "", text)
        h = None
        if anchor and fmt.link is None:
            h = self.hyperlink(para.p, anchor=anchor)
        elif href and re.match(r"^(https?:|mailto:)", href, re.I) and fmt.link is None:
            h = self.hyperlink(para.p, href=href)
        para.ws = False
        para.text(text, replace(fmt, style="Citation", link=h if h is not None else fmt.link))

    # ── document ──────────────────────────────────────────────────────────────
    def write_cover(self) -> None:
        c = self.cover
        title = " ".join(str(c.get("title") or "").split())
        if not title:
            return
        flow = _Flow(self.doc, self.text_width, body=True)
        parts = [("Cover Kicker", "Research report"), ("Title", title)]
        sub = " ".join(str(c.get("subtitle") or "").split())
        if sub and sub.casefold() != title.casefold():
            parts.append(("Subtitle", sub))
        for key in ("meta", "choice"):
            line = " ".join(str(c.get(key) or "").split())
            if line:
                parts.append(("Cover Meta", line))
        last = None
        for style, text in parts:
            last = self.paragraph(flow, style)
            _Para(self, last).text(text, Fmt())
        from docx.shared import Pt
        _p_border(last._p.get_or_add_pPr(), {"bottom": (self.pal["fg"], 12, 6)})
        last.paragraph_format.space_after = Pt(18)

    def write(self, body_html: str) -> bytes:
        from bs4 import BeautifulSoup
        from src.documents.extras import sanitize_for_pdf
        soup = BeautifulSoup(sanitize_for_pdf(body_html or ""), "html.parser")
        if self.research and (self.cover.get("title") or "").strip():
            first = soup.find("h1")
            if first is not None:
                first.decompose()
        notes = [d for d in soup.find_all("div") if "footnote" in _classes(d)]
        self.notes = sum(len(lst.find_all("li", recursive=False)) for d in notes
                         for lst in d.find_all(["ol", "ul"], recursive=False))
        src_list = next((lst for lst in soup.find_all(["ol", "ul"])
                         if "sources" in _classes(lst) and not any(lst.find_parent("div") is d for d in notes)), None)
        self.sources = len(src_list.find_all("li", recursive=False)) if src_list is not None else 0
        if self.research:
            self.write_cover()
        flow = _Flow(self.doc, self.text_width, body=True)
        self.blocks(flow, soup, _Ctx())
        self.pending_break = False
        out = io.BytesIO()
        self.doc.save(out)
        return out.getvalue()


class _Wrap:
    """Pseudo element holding loose nodes (for ``blocks``)."""

    def __init__(self, children: List[Any]):
        self.children = children
        self.name = "div"


def _skip(node) -> bool:
    from bs4 import Comment, Declaration, Doctype, ProcessingInstruction
    return isinstance(node, (Comment, Declaration, Doctype, ProcessingInstruction))


def _is_inline(node) -> bool:
    name = getattr(node, "name", None)
    return name is None or name not in _BLOCK


def _meaningful(nodes: List[Any]) -> List[Any]:
    return [n for n in nodes if not _skip(n) and not (isinstance(n, str) and not n.strip())]


def _only_img(el):
    kids = _meaningful(list(el.children))
    return kids[0] if len(kids) == 1 and getattr(kids[0], "name", None) == "img" else None


def _box_look(classes: List[str]) -> Optional[BoxLook]:
    for cls, look in BOX_LOOKS:
        if cls in classes:
            return look
    return None


def _int(value, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _pixel_size(data: bytes) -> Optional[Tuple[int, int]]:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            return im.size
    except Exception:
        return None


def _as_png(data: bytes) -> Optional[bytes]:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            buf = io.BytesIO()
            im.convert("RGBA").save(buf, "PNG")
            return buf.getvalue()
    except Exception:
        return None


# ── public API ────────────────────────────────────────────────────────────

def build_docx(title: str, body_html: str, *, page_size: str = "A4", margin_mm: int = 20,
               orientation: str = "portrait", cover: Optional[Dict[str, str]] = None) -> bytes:
    """Export HTML body as DOCX. ``cover`` given = research look."""
    w = _Writer(title=title, page_size=page_size, margin_mm=margin_mm, orientation=orientation, cover=cover)
    return w.write(body_html)


def research_cover(owner: Optional[str], doc: Any) -> Optional[Dict[str, str]]:
    """Research cover + draft's "Agent chose ..." line; None for non-research docs."""
    from src.research.doc_look import print_cover
    cover = print_cover(owner, doc)
    if cover is None:
        return None
    cover = dict(cover)
    try:
        import json
        from core.database import ResearchDraft, SessionLocal
        from src.research.synth import choice_line
        with SessionLocal() as db:
            d = db.query(ResearchDraft).filter(ResearchDraft.doc_id == doc.id).first()
            data = loads_or(d.spec_json, {}) if d is not None else {}
        cover["choice"] = choice_line((data or {}).get("agent_choice") or {}) if isinstance(data, dict) else ""
    except Exception:
        logger.debug("research cover agent choice failed", exc_info=True)
    return cover


async def html_to_docx(title: str, body_html: str, *, page_size: str, margin_mm: int, orientation: str,
                       cover: Optional[Dict[str, str]] = None) -> bytes:
    import asyncio
    return await asyncio.to_thread(build_docx, title, body_html, page_size=page_size, margin_mm=margin_mm,
                                   orientation=orientation, cover=cover)


async def docx_to_pdf(docx: bytes) -> bytes:
    """DOCX to PDF via LibreOffice (raises ``office_convert.OfficeConvertError``)."""
    from src.documents import office_convert
    return await office_convert.convert_bytes(docx, ".docx", "pdf:writer_pdf_Export", stem="document")
