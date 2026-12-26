"""PNG export of diagrams via ``rsvg-convert``, zipped."""
from __future__ import annotations

import io
import re
import shutil
import subprocess
import zipfile
from typing import Dict, List, Optional

FENCE_RE = re.compile(r"```[ \t]*(\w+)?[^\n`]*\n([\s\S]*?)```"
                      r"|(?:^|(?<=\n))[ \t]*~~~[ \t]*(\w+)?[^\n]*\n([\s\S]*?)\n[ \t]*~~~(?=[ \t]*(?:\r?\n|$))")


def _lang(m: re.Match) -> str:
    return ((m.group(1) if m.group(2) is not None else m.group(3)) or "").lower()


def _code(m: re.Match) -> str:
    return m.group(2) if m.group(2) is not None else (m.group(4) or "")
DIAGRAM_LANGS = ("mermaid", "svg")


class DiagramError(Exception):
    pass


def available() -> bool:
    return shutil.which("rsvg-convert") is not None


def svg_to_png(svg: str, *, zoom: Optional[float] = None) -> bytes:
    from src.constants import DIAGRAM_PNG_MAX_SVG_BYTES, DIAGRAM_PNG_TIMEOUT_SECONDS, DIAGRAM_PNG_ZOOM
    exe = shutil.which("rsvg-convert")
    if not exe:
        raise DiagramError("PNG export needs rsvg-convert (librsvg2-bin) on the server.")
    data = str(svg or "").encode("utf-8")
    if not data.strip():
        raise DiagramError("Empty SVG")
    if len(data) > DIAGRAM_PNG_MAX_SVG_BYTES:
        raise DiagramError("SVG too large")
    try:
        proc = subprocess.run([exe, "--format", "png", "--zoom", str(zoom or DIAGRAM_PNG_ZOOM)], input=data,
                              capture_output=True, timeout=DIAGRAM_PNG_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        raise DiagramError("Rasterising timed out")
    if proc.returncode != 0 or not proc.stdout.startswith(b"\x89PNG"):
        raise DiagramError("Could not rasterise the SVG: " + proc.stderr.decode("utf-8", "replace")[:200].strip())
    return proc.stdout


def diagram_fences(markdown: str) -> List[re.Match]:
    return [m for m in FENCE_RE.finditer(markdown or "") if _lang(m) in DIAGRAM_LANGS]


def markdown_zip(markdown: str, title: str, rendered: Dict[int, str]) -> bytes:
    """Zip of ``<title>.md`` (diagram fences -> PNG links) plus PNGs."""
    from src.constants import DIAGRAM_PNG_MAX_DIAGRAMS
    fences = diagram_fences(markdown)
    if len(fences) > DIAGRAM_PNG_MAX_DIAGRAMS:
        raise DiagramError(f"Too many diagrams (max {DIAGRAM_PNG_MAX_DIAGRAMS})")
    pngs: Dict[str, bytes] = {}
    out, pos = [], 0
    for i, m in enumerate(fences):
        lang = _lang(m)
        svg = rendered.get(i) or (_code(m) if lang == "svg" else "")
        out.append(markdown[pos:m.start()])
        if svg and svg.strip():
            name = f"diagrams/diagram-{i + 1}.png"
            pngs[name] = svg_to_png(svg)
            out.append(f"![Diagram {i + 1}]({name})")
        else:
            out.append(m.group(0))
        pos = m.end()
    out.append(markdown[pos:])
    stem = re.sub(r"[^\w .-]+", "", str(title or "").strip())[:80].strip() or "document"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{stem}.md", "".join(out))
        for name, data in pngs.items():
            zf.writestr(name, data)
    return buf.getvalue()
