"""Research visual report page.

Content sanitised (nh3 + class / id allow-list): no script, no borrowed page ids.
"""
from __future__ import annotations

import html
import json
import re
from typing import Any, Dict, List, Optional

import nh3
from bs4 import BeautifulSoup

from core.text_keys import kebab
from src.constants import FAVICON_LINK_HTML
from src.documents.latex import mathsrc
from src.research import doc_look as look

_TAGS = set(nh3.ALLOWED_TAGS) | {"section"}
_ATTRS: Dict[str, set] = {
    "*": {"class", "id"},
    "a": {"href", "title"},
    "img": {"src", "alt", "title", "width", "height"},
    "td": {"colspan", "rowspan", "align"},
    "th": {"colspan", "rowspan", "align", "scope"},
    "ol": {"start"},
    "li": {"data-checked"},
}
_EXTRA_CLASSES = frozenset({"rich-checklist", "richtext-page-break"})
_IMAGE_CLASS_RE = re.compile(r"^richtext-image-(?:size|align)-[a-z0-9]{1,12}$")
_KEPT_ID_RE = re.compile(r"^fn(?:ref)?[\w:.-]{0,40}$")
_DATA_IMAGE_RE = re.compile(r"^data:image/(?:png|jpe?g|gif|webp);base64,", re.I)
_LENGTHS = (("", "For the format"), ("short", "Short"), ("medium", "Medium"), ("long", "Long"),
            ("auto", "Let the agent decide"))


def _slug(text: str, used: set) -> str:
    base = kebab(text, "section", max_len=60)
    slug, n = f"sec-{base}", 2
    while slug in used:
        slug, n = f"sec-{base}-{n}", n + 1
    used.add(slug)
    return slug


def clean_body(content: str) -> BeautifulSoup:
    """Sanitised document HTML: allowed tags, attrs, link / image schemes."""
    cleaned = nh3.clean(content or "", tags=_TAGS, attributes=_ATTRS,
                        url_schemes={"http", "https", "mailto", "data"})
    soup = BeautifulSoup(cleaned, "html.parser")
    for el in soup.find_all(True):
        cls = [c for c in (el.get("class") or [])
               if c in look.DOC_CLASSES or c in _EXTRA_CLASSES or _IMAGE_CLASS_RE.match(c)]
        if cls:
            el["class"] = cls
        elif el.has_attr("class"):
            del el["class"]
        if el.has_attr("id") and not _KEPT_ID_RE.match(str(el["id"])):
            del el["id"]
    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        if href.lower().startswith("data:"):
            del a["href"]
        elif re.match(r"^https?://", href, re.I):
            a["target"] = "_blank"
            a["rel"] = "noopener noreferrer"
    for img in soup.find_all("img"):
        src = str(img.get("src") or "").strip()
        if src.lower().startswith("data:") and not _DATA_IMAGE_RE.match(src):
            img.decompose()
            continue
        img["loading"] = "lazy"
    return soup


def _finish(soup: BeautifulSoup) -> tuple:
    """Citation sups, figures, table scroll, heading ids.

    Returns (title, contents entries).
    """
    look._cites(soup)
    look._figures(soup)
    look._tables(soup)
    title = ""
    first = soup.find("h1")
    if first is not None and first.get_text(strip=True):
        title = first.get_text(" ", strip=True)
        first.decompose()
    used: set = set()
    toc: List[Dict[str, Any]] = []
    for h in soup.find_all(["h2", "h3"]):
        text = h.get_text(" ", strip=True)
        if not text:
            continue
        h["id"] = _slug(text, used)
        toc.append({"id": h["id"], "text": text, "level": int(h.name[1])})
    return title, toc


def _options(choices, current: str) -> str:
    return "".join(f'<option value="{html.escape(str(v))}"{" selected" if str(v) == current else ""}>'
                   f'{html.escape(label)}</option>' for v, label in choices)


def _rewrite_html(info: Dict[str, Any]) -> str:
    from src.settings.schema import CHOICES
    fmt, style = str(info.get("format") or ""), str(info.get("style") or "")
    busy = bool(info.get("busy"))
    note = ("The research is busy; wait for the current run to finish." if busy else
            "Writes a new draft from the stored findings (no new web search); open comments go with it. "
            "This draft stays in the history.")
    return (
        '<details class="rewrite" data-export-drop>'
        '<summary class="tb-btn" title="Write a new draft in another format, style or length">'
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        'stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/>'
        '<path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg><span>Rewrite as&hellip;</span></summary>'
        '<form id="rewrite-form" class="dropdown-menu rewrite-form">'
        f'<label>Format<select name="format">{_options(CHOICES["research_default_format"], fmt)}</select></label>'
        f'<label>Style<select name="style">{_options(CHOICES["research_default_style"], style)}</select></label>'
        f'<label>Length<select name="length">{_options(_LENGTHS, "")}</select></label>'
        f'<p class="rewrite-note">{html.escape(note)}</p>'
        f'<button type="submit"{" disabled" if busy else ""}>Write new draft</button>'
        '<p id="rewrite-status" class="rewrite-note" role="status"></p>'
        '</form></details>'
    )


def _css() -> str:
    paper, dark = look.PAPER, look.DARK
    return (
        ":root{color-scheme:light dark;--pg-bg:#fbfbfa;--pg-fg:" + paper["fg"] + ";--pg-muted:" + paper["muted"]
        + ";--pg-border:" + paper["border"] + ";--pg-card:#ffffff;--pg-accent:" + paper["accent"] + "}"
        "@media (prefers-color-scheme:dark){:root{--pg-bg:#141414;--pg-fg:" + dark["fg"] + ";--pg-muted:"
        + dark["muted"] + ";--pg-border:" + dark["border"] + ";--pg-card:#1b1b1b;--pg-accent:" + dark["accent"] + "}}"
        "*{box-sizing:border-box}html{scroll-behavior:smooth}"
        "body{margin:0;background:var(--pg-bg);color:var(--pg-fg);"
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif}"
        ".reading-progress{position:fixed;top:0;left:0;right:0;height:3px;z-index:20}"
        ".reading-progress-bar{height:100%;width:0;background:var(--pg-accent)}"
        ".toolbar{position:fixed;top:12px;right:16px;z-index:15;display:flex;gap:8px;align-items:flex-start}"
        ".tb-btn,.toolbar button{display:inline-flex;align-items:center;gap:6px;height:34px;padding:0 12px;"
        "border:1px solid var(--pg-border);border-radius:7px;background:var(--pg-card);color:var(--pg-fg);"
        "font-family:inherit;font-size:13px;font-weight:500;cursor:pointer;list-style:none}"
        ".tb-btn::-webkit-details-marker{display:none}.tb-btn svg,.toolbar button svg{width:15px;height:15px}"
        ".dropdown,.rewrite{position:relative}"
        ".dropdown-menu{display:none;position:absolute;right:0;top:40px;min-width:180px;padding:6px;"
        "background:var(--pg-card);border:1px solid var(--pg-border);border-radius:8px;"
        "box-shadow:0 8px 24px rgba(0,0,0,.18)}"
        ".dropdown-menu.open,details[open]>.dropdown-menu{display:flex;flex-direction:column;gap:4px}"
        ".dropdown-menu button{width:100%;justify-content:flex-start;border:0;height:30px}"
        ".rewrite-form{width:min(300px,calc(100vw - 32px));padding:12px;gap:10px!important}"
        ".rewrite-form label{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--pg-muted)}"
        ".rewrite-form select{height:32px;border:1px solid var(--pg-border);border-radius:6px;"
        "background:var(--pg-bg);color:var(--pg-fg);font:inherit;font-size:13px;padding:0 6px}"
        ".rewrite-form button[type=submit]{justify-content:center;border:1px solid var(--pg-accent);"
        "color:var(--pg-accent)}.rewrite-form button:disabled{opacity:.5;cursor:default}"
        ".rewrite-note{margin:0;font-size:12px;line-height:1.45;color:var(--pg-muted)}"
        ".rewrite-note:empty{display:none}"
        ".layout{display:grid;grid-template-columns:minmax(0,220px) minmax(0,760px);gap:48px;justify-content:center;"
        "padding:72px 16px 64px}"
        ".toc-sidebar nav{position:sticky;top:72px;max-height:calc(100vh - 96px);overflow:auto;font-size:13px}"
        ".toc-title{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--pg-muted);margin:0 0 8px}"
        ".toc-sidebar a{display:block;padding:4px 0 4px 10px;border-left:2px solid transparent;color:var(--pg-muted);"
        "text-decoration:none;line-height:1.35}.toc-sidebar a.depth-3{padding-left:22px;font-size:12px}"
        ".toc-sidebar a.active,.toc-sidebar a:hover{color:var(--pg-fg);border-left-color:var(--pg-accent)}"
        "main.content{min-width:0;overflow-wrap:anywhere}"
        "main.content h2[id],main.content h3[id]{scroll-margin-top:72px}"
        ".report-footer{max-width:760px;margin:0 auto;padding:0 16px 40px;font-size:12px;color:var(--pg-muted)}"
        "@media (max-width:900px){.layout{grid-template-columns:minmax(0,1fr);gap:0}.toc-sidebar{display:none}.toolbar{position:absolute}}"
        + look.research_css(paper, ".research-doc ")
        + "@media (prefers-color-scheme:dark){" + look.research_css(dark, ".research-doc ") + "}"
        ".research-doc pre.mermaid{display:block;background:transparent;text-align:center}"
        "@media screen{.research-doc figure img,.research-doc img.richtext-image{max-height:70vh;object-fit:contain}}"
        ".research-doc img{max-width:100%;height:auto}"
        ".research-doc .katex-display{overflow-x:auto;overflow-y:hidden}"
        ".research-doc figure.richtext-image:not(:has(img)){display:none}"
        ".research-doc img.richtext-image{display:block;margin:0 auto}"
        ".research-doc img.richtext-image-size-100{width:100%}.research-doc img.richtext-image-size-60{width:60%}"
        ".research-doc img.richtext-image-size-35{width:35%}"
        ".research-doc img.richtext-image-align-left{margin-left:0;margin-right:auto}"
        ".research-doc img.richtext-image-align-right{margin-left:auto;margin-right:0}"
        ".research-doc ul.rich-checklist{list-style:none;padding-left:1.8em}"
        ".research-doc ul.rich-checklist>li{position:relative}"
        ".research-doc ul.rich-checklist>li:before{content:'';position:absolute;left:-1.55em;top:.35em;width:.95em;"
        "height:.95em;border:1.5px solid var(--pg-muted);border-radius:3px}"
        ".research-doc ul.rich-checklist>li[data-checked=true]:before{background:var(--pg-accent);"
        "border-color:var(--pg-accent)}"
        ".research-doc ul.rich-checklist>li[data-checked=true]{color:var(--pg-muted);text-decoration:line-through}"
        ".research-doc hr.richtext-page-break{border:0;border-top:1px dashed var(--pg-border);margin:1.5em 0}"
        "@media print{"
        ":root{--pg-bg:#fff;--pg-fg:" + paper["fg"] + ";--pg-muted:" + paper["muted"] + "}"
        ".toolbar,.toc-sidebar,.reading-progress{display:none!important}"
        ".layout{display:block;padding:0}.report-footer{padding:0}"
        "hr.richtext-page-break{break-after:page;page-break-after:always;border:0;margin:0}"
        + look.research_css(paper, ".research-doc ") + "}"
    )


def render(content: str, *, info: Dict[str, Any], doc_title: str = "", rewrite_url: str = "") -> str:
    """Page for one draft document. rewrite_url "" = no "Rewrite as"."""
    soup = clean_body(content)
    h1_title, toc = _finish(soup)
    body = mathsrc.mark_pending(soup.decode(formatter="minimal"))
    title = h1_title or str(info.get("topic") or "") or doc_title or "Research report"
    subtitle = str(info.get("question") or "")
    words = len(re.findall(r"\b[\w'-]+\b", soup.get_text(" ", strip=True)))
    from src.research.store import _format_label
    meta = [f"Draft {info['draft_number']}" if info.get("draft_number") else "",
            _format_label(str(info.get("format") or "")).capitalize(),
            _date(str(info.get("date") or "")), f"{max(1, (words + 224) // 225)} min read"]
    from src.research.synth import choice_line
    choice = choice_line(info.get("agent_choice") or {})
    esc = html.escape
    cover = ['<header class="research-cover"><p class="cover-kicker">Research report</p>',
             f'<h1 class="cover-title">{mathsrc.mark_pending(esc(title))}</h1>']
    if subtitle and " ".join(subtitle.split()).casefold() != " ".join(title.split()).casefold():
        cover.append(f'<p class="cover-subtitle">{esc(subtitle)}</p>')
    cover.append(f'<p class="cover-meta">{esc(" · ".join(m for m in meta if m))}</p>')
    if choice:
        cover.append(f'<p class="cover-meta">{esc(choice)}</p>')
    cover.append("</header>")
    toc_html = "".join(f'<a href="#{esc(t["id"])}" class="depth-{t["level"]}">{mathsrc.mark_pending(esc(t["text"]))}</a>' for t in toc)
    config: Dict[str, Any] = {}
    if rewrite_url:
        config = {"rewriteUrl": rewrite_url, "fromDraftId": str(info.get("draft_id") or "")}
    plain = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))[:160]
    config_json = json.dumps(config).replace("</", "<\\/")
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="referrer" content="no-referrer">'
        + FAVICON_LINK_HTML
        + f'<title>{esc(title[:120])}</title><meta name="description" content="{esc(plain)}">'
        f'<style>{_css()}</style></head><body class="research-report">'
        '<div class="reading-progress" aria-hidden="true"><div class="reading-progress-bar"></div></div>'
        '<div class="toolbar">'
        + (_rewrite_html(info) if rewrite_url else "")
        + '<div class="dropdown export-bookmark">'
        '<button id="btn-export" type="button" title="Export" aria-haspopup="menu" aria-expanded="false">'
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        'stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg><span>Export</span></button>'
        '<div class="dropdown-menu" id="export-menu" role="menu">'
        '<button id="btn-pdf" type="button">Save as PDF</button>'
        '<button id="btn-html" type="button">Download HTML</button>'
        '<button id="btn-hide-toolbar" type="button">Hide toolbar</button></div></div></div>'
        '<div class="layout">'
        f'<aside class="toc-sidebar">{"<nav><p class=toc-title>Contents</p>" + toc_html + "</nav>" if toc_html else ""}</aside>'
        f'<main class="content research-doc">{"".join(cover)}{body}</main></div>'
        '<footer class="report-footer">Outis Research</footer>'
        f'<script type="application/json" id="report-config">{config_json}</script>'
        '<script type="module" src="/static/js/research/visualReport.js"></script>'
        '</body></html>'
    )


def _date(value: str) -> str:
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", value or "")
    if not m:
        return ""
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f"{d} {months[mo - 1]} {y}" if 1 <= mo <= 12 else ""
