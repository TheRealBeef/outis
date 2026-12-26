"""Research report diagrams via visuals renderer."""
from __future__ import annotations

import html
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

MAX_NODES = 8


def _nodes(spec: Dict[str, Any]) -> List[Dict[str, str]]:
    out = []
    for raw in (spec.get("nodes") or [])[:MAX_NODES]:
        if isinstance(raw, dict):
            label = str(raw.get("label") or "").strip()[:80]
            detail = str(raw.get("detail") or "").strip()[:140]
        else:
            label, detail = str(raw or "").strip()[:80], ""
        if label:
            out.append({"label": label, "detail": detail})
    return out


def _edges(spec: Dict[str, Any], n: int) -> List[Dict[str, Any]]:
    out = []
    for edge in (spec.get("edges") or [])[:12]:
        if not isinstance(edge, dict):
            continue
        try:
            a, b = int(edge.get("from")), int(edge.get("to"))
        except (TypeError, ValueError):
            continue
        if 0 <= a < n and 0 <= b < n and a != b:
            out.append({"from": f"n{a}", "to": f"n{b}", "label": str(edge.get("label") or "").strip()[:50]})
    return out


def template_for(spec: Any):
    """(template, fields) for report diagram spec, or None."""
    if not isinstance(spec, dict):
        return None
    nodes = _nodes(spec)
    if len(nodes) < 2:
        return None
    layout = str(spec.get("layout") or "flow").strip().lower()
    edges = _edges(spec, len(nodes))
    if layout == "timeline":
        return "timeline", {"events": [{"date": f"{i + 1}", "title": n["label"], "detail": n["detail"]}
                                       for i, n in enumerate(nodes)]}
    if layout == "layers":
        return "steps", {"steps": [{"title": n["label"], "detail": n["detail"]} for n in nodes],
                         "variant": "column"}
    if edges or layout == "cycle":
        if not edges:
            edges = [{"from": f"n{i}", "to": f"n{(i + 1) % len(nodes)}"} for i in range(len(nodes))]
        return "flowchart", {"nodes": [{"id": f"n{i}", "label": n["label"], "detail": n["detail"]}
                                       for i, n in enumerate(nodes)],
                             "edges": edges, "direction": "LR" if len(nodes) <= 4 else "TB"}
    return "steps", {"steps": [{"title": n["label"], "detail": n["detail"]} for n in nodes]}


def report_diagram_html(spec: Any, index: int = 0) -> Optional[str]:
    """``<figure>`` with light + dark SVGs, or None if spec doesn't fit."""
    from src.gallery.visuals import render
    picked = template_for(spec)
    if picked is None:
        return None
    template, fields = picked
    fields = {**fields, "width": 960}
    try:
        light = render(template, dict(fields), theme="light", fmt="svg", embed_fonts=False)
        dark = render(template, dict(fields), theme="dark", fmt="svg", embed_fonts=False)
    except Exception:
        logger.warning("report diagram %d: visuals renderer failed, falling back", index, exc_info=True)
        return None
    title = str(spec.get("title") or "Visual explanation").strip()[:120]
    style = ("<style>.vx-fig .vx-dark{display:none}"
             "@media (prefers-color-scheme: dark){.vx-fig .vx-light{display:none}.vx-fig .vx-dark{display:block}}"
             ".vx-fig svg{width:100%;height:auto}</style>") if index == 0 else ""
    return (f'{style}<figure class="visual-diagram vx-fig" role="group">'
            f'<figcaption>{html.escape(title)}</figcaption>'
            f'<div class="visual-diagram-canvas"><div class="vx-light">{light.svg}</div>'
            f'<div class="vx-dark">{dark.svg}</div></div></figure>')
