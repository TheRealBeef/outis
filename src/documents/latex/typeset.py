"""Equations typeset by TeX for PDF / Word exports. ``typeset_html`` finds maths in export HTML (browser KaTeX
output, pending maths spans, or ``$...$`` / ``\\(...\\)`` source in text), typesets it in the sandbox
(``job.equations``) and puts a PNG in its place (Word and LibreOffice read raster pictures; the PDF path
goes through Word). Sizes come from TeX's own box, so an inline equation sits on the baseline at text size
(``data-depth-pt`` lowers the picture in Word). Without a sandbox, or for an equation TeX refuses, the input
stays as it was."""
from __future__ import annotations

import base64
import logging
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.documents.latex import job, mathsrc

logger = logging.getLogger(__name__)

PX_PER_PT = C.DOC_EXPORT_IMAGE_DPI / 72.0


def _in_code(node) -> bool:
    p = node.parent
    while p is not None:
        if getattr(p, "name", None) in mathsrc.CODE_TAGS:
            return True
        p = p.parent
    return False


def collect(soup) -> List[Tuple[Any, List[Tuple[str, str, str]]]]:
    """[(text node, pieces)] for text nodes holding maths."""
    from bs4 import NavigableString, Comment
    out = []
    for node in list(soup.find_all(string=True)):
        if not isinstance(node, NavigableString) or isinstance(node, Comment) or _in_code(node):
            continue
        text = str(node)
        if "$" not in text and "\\" not in text:
            continue
        pieces = mathsrc.split_raw(text)
        if any(kind != "text" for kind, _s, _r in pieces):
            out.append((node, pieces))
    return out


def img_tag(soup, info: Dict[str, Any], src: str, display: bool, png: bytes):
    w_px = info["width_pt"] * PX_PER_PT
    h_px = info["height_pt"] * PX_PER_PT
    attrs = {"src": "data:image/png;base64," + base64.b64encode(png).decode("ascii"), "alt": src,
             "class": "math-display" if display else "math-inline", "width": f"{w_px:.1f}",
             "height": f"{h_px:.1f}", "data-depth-pt": f"{0 if display else info['depth_pt']:.2f}"}
    if not display:
        attrs["style"] = f"vertical-align:-{info['depth_pt'] * PX_PER_PT:.1f}px"
    return soup.new_tag("img", attrs=attrs)


async def typeset_html(html_text: str) -> Tuple[str, Dict[str, int]]:
    """(HTML with equation pictures, {found, typeset}). Unchanged input when nothing could be typeset."""
    stats = {"found": 0, "typeset": 0}
    text = str(html_text or "")
    if "$" not in text and "\\" not in text and "katex" not in text and "ody-math-pending" not in text:
        return text, stats
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(text, "html.parser")
    mathsrc.katex_to_source(soup)
    found = collect(soup)
    items: List[Tuple[str, bool]] = []
    for _node, pieces in found:
        items += [(src, kind == "display") for kind, src, _raw in pieces if kind != "text"]
    stats["found"] = len(items)
    if not items or not job.sandbox_ready():
        return text, stats
    try:
        results = await job.equations(items)
    except job.LatexError as exc:
        logger.info("equations not typeset: %s", exc)
        return text, stats
    pngs: List[Optional[bytes]] = []
    for info in results:
        pngs.append(job.svg_png(info["svg"]) if info else None)
    if not any(pngs):
        return text, stats
    k = 0
    for node, pieces in found:
        new_nodes = []
        for kind, src, raw in pieces:
            if kind == "text":
                new_nodes.append(raw)
                continue
            info, png = (results[k], pngs[k]) if k < len(results) else (None, None)
            k += 1
            if info is None or png is None:
                new_nodes.append(raw)
                continue
            stats["typeset"] += 1
            new_nodes.append(img_tag(soup, info, src, kind == "display", png))
        _replace(node, new_nodes)
    _centre_display(soup)
    return str(soup), stats


def _replace(node, parts) -> None:
    from bs4 import NavigableString
    first = True
    anchor = node
    for part in parts:
        el = NavigableString(part) if isinstance(part, str) else part
        if first:
            anchor.replace_with(el)
            first = False
        else:
            anchor.insert_after(el)
        anchor = el


def _centre_display(soup) -> None:
    """A paragraph holding only a display equation is centred."""
    for img in soup.find_all("img", class_="math-display"):
        p = img.parent
        if p is None or p.name not in ("p", "div", "li", "td"):
            continue
        rest = [c for c in p.children if c is not img and str(c).strip()]
        if not rest and p.name == "p":
            p["style"] = "text-align:center"
