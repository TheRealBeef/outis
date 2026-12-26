"""Research draft -> document markup and styles.

Keep in step with static/css/17-research.css and documents/index.js export CSS.
"""
from __future__ import annotations

import html as _html
import logging
import re
from typing import Any, Dict, Iterable, Optional

from src.constants import DOC_EXPORT_RESEARCH_FIGURE_MAX_MM
from src.research.cards import CARD_CLASSES

logger = logging.getLogger(__name__)

KIND_CLASSES: Dict[str, str] = {
    "lead": "lead",
    "uncertain": "callout callout-uncertain",
    "bottom_line": "callout callout-bottom-line",
    "note": "callout callout-note",
}
DOC_CLASSES = frozenset({
    "lead", "callout", "callout-uncertain", "callout-bottom-line", "callout-note",
    "cite", "sources", "table-wrap", "mermaid", "rich-checklist", "footnote", "code",
    "richtext-image", "richtext-image-caption", "richtext-image-size-100", "richtext-image-align-center",
    "research-cover", "cover-kicker", "cover-title", "cover-subtitle", "cover-meta",
}) | CARD_CLASSES
_FILTERED_TAGS = ("div", "p", "ol", "ul", "sup", "figure", "figcaption", "blockquote", "table", "img", "a")
_CITE_RE = re.compile(r"^\[(\d{1,3})\]$")
_PLAIN_CITE_RE = re.compile(r"\s*\[(\d{1,3})\](?!\()")
_IMAGE_CREDIT_RE = re.compile(r"^\s*Image:\s*")


def _norm(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


def _filter_classes(soup) -> None:
    for el in soup.find_all(_FILTERED_TAGS):
        cls = el.get("class")
        if not cls:
            continue
        kept = [c for c in cls if c in DOC_CLASSES]
        if kept:
            el["class"] = kept
        else:
            del el["class"]


def _wrap_sections(soup, outline: Optional[Iterable[Dict[str, Any]]]) -> None:
    kinds = {}
    for sec in outline or []:
        if isinstance(sec, dict) and sec.get("kind") in KIND_CLASSES and sec.get("heading"):
            kinds.setdefault(_norm(sec["heading"]), KIND_CLASSES[sec["kind"]])
    if not kinds:
        return
    for h2 in list(soup.find_all("h2")):
        cls = kinds.get(_norm(h2.get_text()))
        if not cls or h2.parent is None or h2.parent.name != "[document]" and h2.parent.get("class"):
            continue
        box = soup.new_tag("div", attrs={"class": cls})
        h2.insert_before(box)
        node = h2
        while node is not None and not (node is not h2 and getattr(node, "name", None) in ("h1", "h2")):
            nxt = node.next_sibling
            box.append(node.extract())
            node = nxt


def _cites(soup) -> None:
    for a in list(soup.find_all("a")):
        m = _CITE_RE.match(a.get_text().strip())
        if not m or a.find_parent("sup") is not None:
            continue
        a.string = m.group(1)
        prev = a.previous_sibling
        if isinstance(prev, str) and prev.rstrip() != prev:
            prev.replace_with(prev.rstrip())
        sup = soup.new_tag("sup", attrs={"class": "cite"})
        a.wrap(sup)
    from bs4 import NavigableString
    for text in list(soup.find_all(string=_PLAIN_CITE_RE)):
        if not isinstance(text, NavigableString) or text.find_parent(["a", "code", "pre", "sup", "script", "style"]):
            continue
        parts = _PLAIN_CITE_RE.split(str(text))
        if len(parts) == 1:
            continue
        nodes = []
        for i, part in enumerate(parts):
            if i % 2:
                sup = soup.new_tag("sup", attrs={"class": "cite"})
                sup.string = part
                nodes.append(sup)
            elif part:
                nodes.append(NavigableString(part.rstrip() if i + 1 < len(parts) else part))
        for node in nodes:
            text.insert_before(node)
        text.extract()
    for sup in soup.find_all("sup"):
        a = sup.find("a")
        if a is not None and str(a.get("href") or "").startswith("#fn"):
            sup["class"] = ["cite"]


def _only_child(el, name: str):
    kids = [k for k in el.contents if not (isinstance(k, str) and not k.strip())]
    return kids[0] if len(kids) == 1 and getattr(kids[0], "name", None) == name else None


def _figures(soup) -> None:
    for p in list(soup.find_all("p")):
        img = _only_child(p, "img")
        if img is None:
            continue
        caption = None
        nxt = p.find_next_sibling()
        if nxt is not None and nxt.name == "p":
            em = _only_child(nxt, "em")
            if em is not None and _IMAGE_CREDIT_RE.match(em.get_text()):
                caption = em
        fig = soup.new_tag("figure", attrs={"class": "richtext-image"})
        img["class"] = ["richtext-image", "richtext-image-size-100", "richtext-image-align-center"]
        img["loading"] = "lazy"
        fig.append(img.extract())
        if caption is not None:
            cap = soup.new_tag("figcaption", attrs={"class": "richtext-image-caption"})
            first = caption.contents[0] if caption.contents else None
            if isinstance(first, str):
                first.replace_with(_IMAGE_CREDIT_RE.sub("", first, count=1))
            for child in list(caption.contents):
                cap.append(child.extract())
            fig.append(cap)
            nxt.decompose()
        p.replace_with(fig)


def _tables(soup) -> None:
    for table in list(soup.find_all("table")):
        parent = table.parent
        if parent is not None and parent.name == "div" and "table-wrap" in (parent.get("class") or []):
            continue
        table.wrap(soup.new_tag("div", attrs={"class": "table-wrap"}))


def _sources(soup) -> None:
    for h2 in soup.find_all("h2"):
        if not str(h2.get("id") or "").startswith("sources"):
            continue
        nxt = h2.find_next_sibling()
        if nxt is not None and nxt.name in ("ol", "ul"):
            nxt["class"] = list(dict.fromkeys((nxt.get("class") or []) + ["sources"]))
    for div in soup.find_all("div", class_="footnote"):
        for lst in div.find_all(["ol", "ul"], recursive=False):
            lst["class"] = ["sources"]


def decorate(html: str, outline: Optional[Iterable[Dict[str, Any]]] = None) -> str:
    """Draft HTML -> research document markup."""
    if not html or not html.strip():
        return html or ""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    _filter_classes(soup)
    _cites(soup)
    _figures(soup)
    _tables(soup)
    _sources(soup)
    _wrap_sections(soup, outline)
    return soup.decode(formatter="minimal")


# ── print / share styles ──────────────────────────────────────────────────

PAPER = {
    "font": "'Source Serif 4','Source Serif Pro',Georgia,'DejaVu Serif','Liberation Serif',serif",
    "head_font": "'Inter','Segoe UI','DejaVu Sans','Liberation Sans',Arial,sans-serif",
    "fg": "#1f2328", "muted": "#59636e", "accent": "#9a2b2b", "border": "#d0d7de", "soft": "#f6f8fa",
    "zebra": "#f9fafb", "lead_bg": "#f4f6f8", "lead_bar": "#9a2b2b", "warn_bg": "#fff8e6", "warn_bar": "#c27c0e",
    "ok_bg": "#eef7f0", "ok_bar": "#2f855a", "note_bg": "#eef4fb", "note_bar": "#3b6ea8",
}
DARK = {
    "font": "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif",
    "head_font": "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif",
    "fg": "#dddddd", "muted": "#9aa0a6", "accent": "#e06c75", "border": "#333333", "soft": "#202020",
    "zebra": "#1d1d1d", "lead_bg": "#1f1f1f", "lead_bar": "#e06c75", "warn_bg": "#2a2416", "warn_bar": "#d4a72c",
    "ok_bg": "#17261c", "ok_bar": "#4caf50", "note_bg": "#18212c", "note_bar": "#6aa0d8",
}


def research_css(p: Dict[str, str], scope: str = "") -> str:
    """Research stylesheet in palette p; scope prefixes selectors."""
    s = scope
    rules = [
        f"{s or 'body'}{{font-family:{p['font']};font-size:11pt;line-height:1.6;color:{p['fg']}}}" if not s else
        f"{s.strip()}{{font-family:{p['font']};line-height:1.7;color:{p['fg']}}}",
        f"{s}h1,{s}h2,{s}h3,{s}h4{{font-family:{p['head_font']};color:{p['fg']};line-height:1.25;"
        "page-break-after:avoid;break-after:avoid}",
        f"{s}h1{{font-size:1.75em;margin:0 0 .4em}}",
        f"{s}h2{{font-size:1.3em;margin:1.8em 0 .55em;padding-bottom:.25em;border-bottom:1px solid {p['border']}}}",
        f"{s}h3{{font-size:1.08em;margin:1.4em 0 .4em}}",
        f"{s}p{{margin:.55em 0 .8em}}",
        f"{s}li{{margin:.25em 0}}",
        f"{s}a{{color:{p['accent']};text-decoration:none}}",
        f"{s}strong{{font-weight:650}}",
        f"{s}sup.cite{{font-size:.7em;line-height:0;vertical-align:super;margin-left:.08em;font-family:{p['head_font']}}}",
        f"{s}sup.cite a{{color:{p['accent']};text-decoration:none}}",
        f"{s}sup.cite+sup.cite:before{{content:\",\";color:{p['muted']}}}",
        f"{s}blockquote{{margin:1.1em 0;padding:.2em 0 .2em 1em;border-left:3px solid {p['accent']};"
        f"color:{p['muted']};font-style:italic}}",
        f"{s}table{{width:100%;border-collapse:collapse;margin:1em 0;font-family:{p['head_font']};font-size:.88em;"
        "page-break-inside:avoid;break-inside:avoid}",
        f"{s}th{{background:{p['soft']};color:{p['fg']};font-weight:600;text-align:left;padding:6px 9px;"
        f"border-bottom:2px solid {p['border']}}}",
        f"{s}td{{padding:6px 9px;border-bottom:1px solid {p['border']};vertical-align:top}}",
        f"{s}tbody tr:nth-child(even) td{{background:{p['zebra']}}}",
        f"{s}figure{{margin:1.2em 0;text-align:center;page-break-inside:avoid;break-inside:avoid}}",
        f"{s}figure img,{s}img.richtext-image{{max-width:100%;height:auto;"
        f"max-height:{DOC_EXPORT_RESEARCH_FIGURE_MAX_MM}mm;object-fit:contain;border-radius:4px}}",
        f"{s}figcaption,{s}.richtext-image-caption{{margin-top:.45em;color:{p['muted']};font-size:.82em;"
        f"font-family:{p['head_font']};text-align:center}}",
        f"{s}.table-wrap{{overflow-x:auto;margin:1em 0}}",
        f"{s}.table-wrap table{{margin:0}}",
        f"{s}pre.mermaid{{display:none}}",
        f"{s}.mermaid-export{{margin:1.2em 0;text-align:center;page-break-inside:avoid;break-inside:avoid}}",
        f"{s}.mermaid-export img,{s}.mermaid-export svg{{max-width:100%;height:auto;max-height:110mm;object-fit:contain}}",
        f"{s}.lead,{s}td.lead{{background:{p['lead_bg']};border-left:4px solid {p['lead_bar']};padding:.6em 1.1em;"
        "margin:0 0 1.4em}",
        f"{s}.callout,{s}td.callout{{padding:.5em 1.1em;margin:1.2em 0;page-break-inside:avoid;break-inside:avoid}}",
        f"{s}.callout-uncertain,{s}td.callout-uncertain{{background:{p['warn_bg']};border-left:4px solid {p['warn_bar']}}}",
        f"{s}.callout-bottom-line,{s}td.callout-bottom-line{{background:{p['ok_bg']};border-left:4px solid {p['ok_bar']}}}",
        f"{s}.callout-note,{s}td.callout-note{{background:{p['note_bg']};border-left:4px solid {p['note_bar']}}}",
        f"{s}.lead h2,{s}.callout h2{{border:0;margin:.35em 0 .3em;font-size:.82em;letter-spacing:.06em;"
        "text-transform:uppercase}",
        f"{s}.lead h2{{color:{p['lead_bar']}}}",
        f"{s}.callout-uncertain h2{{color:{p['warn_bar']}}}",
        f"{s}.callout-bottom-line h2{{color:{p['ok_bar']}}}",
        f"{s}.callout-note h2{{color:{p['note_bar']}}}",
        f"{s}table.box{{border:0;margin:1.2em 0;font-family:{p['font']};font-size:1em}}",
        f"{s}table.box td{{border-bottom:0}}",
        f"{s}.sources,{s}ol.sources{{font-size:.84em;color:{p['muted']};font-family:{p['head_font']};padding-left:1.6em}}",
        f"{s}.sources li{{margin:.3em 0}}",
        f"{s}.sources a{{color:{p['fg']}}}",
        f"{s}.research-cover{{margin:0 0 1.6em;padding-bottom:.9em;border-bottom:2px solid {p['fg']}}}",
        f"{s}.cover-kicker{{margin:0;font-family:{p['head_font']};font-size:.78em;letter-spacing:.12em;"
        f"text-transform:uppercase;color:{p['accent']}}}",
        f"{s}.cover-title{{margin:.15em 0 .2em;font-size:2em;border:0}}",
        f"{s}.cover-subtitle{{margin:0 0 .5em;font-size:1.08em;color:{p['muted']};font-style:italic}}",
        f"{s}.cover-meta{{margin:0;font-family:{p['head_font']};font-size:.8em;color:{p['muted']}}}",
    ]
    return "".join(rules) + card_css(p, s)


def card_css(p: Dict[str, str], s: str = "") -> str:
    """Research card styles in palette p."""
    h = p["head_font"]
    return "".join([
        f"{s}.card,{s}td.card{{margin:1.2em 0;padding:.75em 1.1em;border:1px solid {p['border']};border-radius:6px;"
        f"background:{p['soft']};page-break-inside:avoid;break-inside:avoid}}",
        f"{s}.card p{{margin:.3em 0}}",
        f"{s}.card ul,{s}.card ol{{margin:.3em 0}}",
        f"{s}.card-title{{margin:0 0 .45em;font-family:{h};font-size:.78em;font-weight:700;letter-spacing:.06em;"
        f"text-transform:uppercase;color:{p['muted']}}}",
        f"{s}.card-cols{{display:flex;flex-wrap:wrap;gap:.8em 1.8em}}",
        f"{s}table.card-row{{margin:0;border:0;font-size:1em}}",
        f"{s}table.card-row td{{border:0;padding:.2em 1em .2em 0;background:transparent;vertical-align:top}}",
        f"{s}.stat{{flex:1 1 9em;min-width:0}}",
        f"{s}.stat-value{{margin:0;font-family:{h};font-size:2em;font-weight:700;line-height:1.1;"
        f"color:{p['fg']}}}",
        f"{s}.stat-label{{margin:.2em 0 0;font-family:{h};font-size:.86em;line-height:1.4;color:{p['muted']}}}",
        f"{s}.card-term{{margin:0 0 .25em;font-family:{h};font-size:1.05em;font-weight:700;color:{p['fg']}}}",
        f"{s}.card-quote,{s}td.card-quote{{background:transparent;border:0;border-left:3px solid {p['accent']};"
        "border-radius:0;padding:.3em 0 .3em 1.2em}",
        f"{s}.card-quote blockquote{{margin:0;padding:0;border:0;font-size:1.12em;line-height:1.5;"
        f"color:{p['fg']}}}",
        f"{s}.quote-by{{margin:.45em 0 0;font-family:{h};font-size:.84em;color:{p['muted']}}}",
        f"{s}.card-note,{s}td.card-note{{border:0;border-left:4px solid {p['muted']};border-radius:0}}",
        f"{s}.card-callout,{s}td.card-callout{{border:0;border-radius:0}}",
        f"{s}.card.callout-bottom-line,{s}td.card.callout-bottom-line{{border-left:4px solid {p['ok_bar']};"
        f"background:{p['ok_bg']}}}",
        f"{s}.card.callout-uncertain,{s}td.card.callout-uncertain{{border-left:4px solid {p['warn_bar']};"
        f"background:{p['warn_bg']}}}",
        f"{s}.callout-bottom-line .card-title{{color:{p['ok_bar']}}}",
        f"{s}.callout-uncertain .card-title{{color:{p['warn_bar']}}}",
        f"{s}.card-col{{flex:1 1 12em;min-width:0}}",
        f"{s}.card-col-title{{margin:0 0 .3em;font-family:{h};font-weight:700;color:{p['fg']}}}",
        f"{s}.card-col ul{{padding-left:1.2em}}",
        f"{s}.card-timeline ul{{list-style:none;margin:.3em 0 .1em .3em;padding:0 0 0 1em;"
        f"border-left:2px solid {p['border']}}}",
        f"{s}.card-timeline li{{position:relative;margin:.5em 0}}",
        f"{s}.card-timeline li:before{{content:'';position:absolute;left:-1.42em;top:.5em;width:.55em;"
        f"height:.55em;border-radius:50%;background:{p['accent']}}}",
        f"{s}.card-timeline li>strong:first-child{{font-family:{h};color:{p['accent']};margin-right:.35em}}",
        f"{s}.card-takeaways ul{{list-style:none;padding-left:0}}",
        f"{s}.card-takeaways li{{position:relative;padding-left:1.5em;margin:.4em 0}}",
        f"{s}.card-takeaways li:before{{content:'';position:absolute;left:.3em;top:.3em;width:.32em;height:.62em;"
        f"border:solid {p['ok_bar']};border-width:0 2px 2px 0;transform:rotate(45deg)}}",
        f"{s}.card-facts ul{{list-style:none;padding-left:0}}",
        f"{s}.card-facts li{{margin:0;padding:.35em 0;border-bottom:1px solid {p['border']}}}",
        f"{s}.card-facts li:last-child{{border-bottom:0}}",
        f"{s}.card-facts li>strong:first-child{{font-family:{h};margin-right:.25em}}",
    ])


_BOX_RE_CLASSES = ("lead", "callout", "card")


def for_print(body_html: str, cover: Optional[Dict[str, str]] = None) -> str:
    """Research HTML for LibreOffice: callouts -> tables, no flex."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(body_html or "", "html.parser")
    for wrap in soup.find_all("div", class_="table-wrap"):
        wrap.unwrap()
    for pre in soup.find_all("pre", class_="mermaid"):
        pre.decompose()
    for cols in list(soup.find_all("div", class_="card-cols")):
        row_table = soup.new_tag("table", attrs={"class": "card-row", "width": "100%"})
        tr = soup.new_tag("tr")
        for child in [k for k in cols.contents if getattr(k, "name", None)]:
            td = soup.new_tag("td", attrs={"class": " ".join(child.get("class") or [])} if child.get("class") else {})
            if child.name == "div":
                for grand in list(child.contents):
                    td.append(grand.extract())
            else:
                td.append(child.extract())
            tr.append(td)
        row_table.append(tr)
        cols.replace_with(row_table)
    for div in list(soup.find_all("div")):
        cls = div.get("class") or []
        if not any(c in _BOX_RE_CLASSES for c in cls):
            continue
        table = soup.new_tag("table", attrs={"class": "box", "width": "100%"})
        tr = soup.new_tag("tr")
        td = soup.new_tag("td", attrs={"class": " ".join(cls)})
        for child in list(div.contents):
            td.append(child.extract())
        tr.append(td)
        table.append(tr)
        div.replace_with(table)
    if cover and (cover.get("title") or "").strip():
        first = soup.find("h1")
        if first is not None:
            first.decompose()
    out = soup.decode(formatter="minimal")
    if cover and (cover.get("title") or "").strip():
        esc = _html.escape
        parts = ['<div class="research-cover"><p class="cover-kicker">Research report</p>',
                 f'<h1 class="cover-title">{esc(cover["title"])}</h1>']
        if (cover.get("subtitle") or "").strip() and _norm(cover["subtitle"]) != _norm(cover["title"]):
            parts.append(f'<p class="cover-subtitle">{esc(cover["subtitle"])}</p>')
        if (cover.get("meta") or "").strip():
            parts.append(f'<p class="cover-meta">{esc(cover["meta"])}</p>')
        parts.append("</div>")
        out = "".join(parts) + out
    return out


def print_cover(owner: Optional[str], doc: Any) -> Optional[Dict[str, str]]:
    """Export title block; None for non-research docs."""
    if not getattr(doc, "research_kind", None):
        return None
    try:
        from core.database import ResearchDraft, ResearchProject, SessionLocal
        from src.research.store import _draft_format, _format_label, _owner
        with SessionLocal() as db:
            p = (db.query(ResearchProject)
                 .filter(ResearchProject.folder_id == doc.folder_id,
                         ResearchProject.owner == _owner(owner)).first()) if getattr(doc, "folder_id", None) else None
            d = db.query(ResearchDraft).filter(ResearchDraft.doc_id == doc.id).first()
            meta = []
            if d is not None:
                meta += [f"Draft {d.number}", _format_label(_draft_format(d)).capitalize()]
            stamp = getattr(d, "created_at", None) or getattr(doc, "updated_at", None)
            if stamp is not None:
                meta.append(f"{stamp.day} {stamp:%b %Y}")
            title = (p.title if p is not None else "") or getattr(doc, "title", "") or ""
            return {"title": title, "subtitle": (p.question if p is not None else "") or "",
                    "meta": " · ".join(meta)}
    except Exception:
        logger.debug("research print cover failed", exc_info=True)
        return {"title": getattr(doc, "title", "") or "", "subtitle": "", "meta": ""}
