"""Table as PNG for tables Markdown can't hold. Used by "Send to wiki" (src/documents/wiki.py) and the
``table`` template. Cells: ``{"text": str, "colspan": int, "rowspan": int, "header": bool, "align":
"left"|"right"}``.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.gallery.visuals import text as T
from src.gallery.visuals.canvas import _MAX_WORK_PIXELS, Canvas
from src.gallery.visuals.theme import palette

_SIZE = 13
_PAD_X = 10
_PAD_Y = 7
_MARGIN = 16


def _paras(value: Any) -> List[str]:
    """Cell text as display lines, one per paragraph."""
    return [T.clean(part, 4000) for part in str(value or "").split("\n")][:60] or [""]


def _grid(rows: Sequence[Sequence[Dict[str, Any]]], max_cols: int) -> Tuple[List[Tuple[int, int, int, int, Dict]], int, int]:
    """Place cells on grid: [(row, col, rowspan, colspan, cell)], n_rows, n_cols."""
    taken: Dict[Tuple[int, int], bool] = {}
    placed = []
    n_cols = 0
    for r, row in enumerate(rows):
        c = 0
        for cell in row:
            while taken.get((r, c)):
                c += 1
            if c >= max_cols:
                break
            cs = max(1, min(int(cell.get("colspan") or 1), max_cols - c))
            rs = max(1, min(int(cell.get("rowspan") or 1), len(rows) - r))
            for dr in range(rs):
                for dc in range(cs):
                    taken[(r + dr, c + dc)] = True
            placed.append((r, c, rs, cs, cell))
            c += cs
            n_cols = max(n_cols, c)
    return placed, len(rows), n_cols


@dataclass
class Layout:
    placed: List[Tuple[int, int, int, int, Dict]]
    wrapped: List[List[str]]
    widths: List[float]
    heights: List[float]
    size: float
    family: str

    @property
    def width(self) -> float:
        return sum(self.widths)

    @property
    def height(self) -> float:
        return sum(self.heights)


def layout(rows: Sequence[Sequence[Dict[str, Any]]], max_width: float, *, family: str = "mono",
           size: float = _SIZE, max_cols: int = 24, stretch: bool = False) -> Optional[Layout]:
    """Column widths, wrapped cell lines, row heights; None when empty. ``stretch``: fill ``max_width``."""
    from src.constants import DOC_WIKI_TABLE_MAX_CELL_LINES
    placed, n_rows, n_cols = _grid(rows, max_cols)
    if not placed or not n_cols:
        return None
    col_cap = max(80.0, max_width / n_cols)
    widths = [60.0] * n_cols
    for _r, c, _rs, cs, cell in placed:
        if cs != 1:
            continue
        weight = 600 if cell.get("header") else 400
        longest = max((T.measure(line, size, weight, family) for line in _paras(cell.get("text"))), default=0.0)
        widths[c] = max(widths[c], min(col_cap, longest + 2 * _PAD_X))
    if stretch and sum(widths) < max_width:
        extra = (max_width - sum(widths)) / n_cols
        widths = [w + extra for w in widths]
    lh = T.line_height(size)
    wrapped = []
    heights = [lh + 2 * _PAD_Y] * n_rows
    for r, c, rs, cs, cell in placed:
        weight = 600 if cell.get("header") else 400
        w = sum(widths[c:c + cs]) - 2 * _PAD_X
        lines: List[str] = []
        for para in _paras(cell.get("text")):
            lines.extend(T.wrap(para, w, size, weight, family) or [""])
            if len(lines) >= DOC_WIKI_TABLE_MAX_CELL_LINES:
                break
        if len(lines) > DOC_WIKI_TABLE_MAX_CELL_LINES:
            lines = lines[:DOC_WIKI_TABLE_MAX_CELL_LINES - 1] + ["..."]
        wrapped.append(lines)
        need = len(lines) * lh + 2 * _PAD_Y
        have = sum(heights[r:r + rs])
        if need > have:
            heights[r + rs - 1] += need - have
    return Layout(placed, wrapped, widths, heights, size, family)


def draw(canvas: Canvas, x0: float, y0: float, lay: Layout, p, *, zebra: bool = False) -> None:
    """Draw ``lay`` with top-left at."""
    n_cols, n_rows = len(lay.widths), len(lay.heights)
    xs = [x0 + sum(lay.widths[:i]) for i in range(n_cols + 1)]
    ys = [y0 + sum(lay.heights[:i]) for i in range(n_rows + 1)]
    lh = T.line_height(lay.size)
    for (r, c, rs, cs, cell), lines in zip(lay.placed, lay.wrapped):
        x, y = xs[c], ys[r]
        w, h = xs[c + cs] - x, ys[r + rs] - y
        header = bool(cell.get("header"))
        fill = p.surface_alt if header or (zebra and r % 2 == 0) else p.surface
        canvas.rect(x, y, w, h, fill=fill, stroke=p.border, sw=1)
        weight = 600 if header else 400
        if cell.get("align") == "right":
            canvas.lines(x + w - _PAD_X, y + _PAD_Y, lines, lay.size, p.text, weight, anchor="end", lh=lh)
        else:
            canvas.lines(x + _PAD_X, y + _PAD_Y, lines, lay.size, p.text, weight, lh=lh)


def render_table(rows: Sequence[Sequence[Dict[str, Any]]], *, title: str = "", theme: str = "dark",
                 max_width: int = 1400, max_cols: int = 24, scale: float = 2.0) -> Optional[bytes]:
    """PNG bytes, or None when empty or too big (``DOC_WIKI_TABLE_MAX_ROWS`` / canvas pixels); caller keeps pipe table."""
    from src.constants import DOC_WIKI_TABLE_MAX_ROWS
    if len(rows) > DOC_WIKI_TABLE_MAX_ROWS:
        return None
    p = palette(theme)
    fam = "mono"
    lay = layout(rows, max_width - 2 * _MARGIN, family=fam, max_cols=max_cols)
    if lay is None:
        return None
    title_h = (T.line_height(16) + 8) if title else 0
    width = lay.width + 2 * _MARGIN
    height = lay.height + 2 * _MARGIN + title_h
    if width * height > _MAX_WORK_PIXELS:
        return None
    canvas = Canvas(width, height, p.bg, fam)
    canvas.title = title or "Table"
    if title:
        canvas.lines(_MARGIN, _MARGIN, [T.truncate(title, width - 2 * _MARGIN, 16, 600, fam)], 16, p.text, 600)
    draw(canvas, _MARGIN, _MARGIN + title_h, lay, p)
    return canvas.to_png(scale=scale)


def _is_number(text: str) -> bool:
    from src.gallery.visuals.schema import to_number
    try:
        to_number(text)
    except (ValueError, TypeError):
        return False
    return True


def render_table_template(ctx, d: Dict) -> str:
    """``table`` template: header row from ``columns``, numeric cells right-aligned."""
    from src.gallery.visuals.base import overflow_note
    columns: List[str] = list(d.get("columns") or [])
    body: List[List[str]] = [list(r) for r in d.get("rows") or []]
    n = max([len(columns)] + [len(r) for r in body])
    numeric = [bool(body) and all(_is_number(r[i]) for r in body if i < len(r) and str(r[i]).strip())
               and any(i < len(r) and str(r[i]).strip() for r in body) for i in range(n)]
    grid: List[List[Dict[str, Any]]] = []
    if columns:
        head = columns + [""] * (n - len(columns))
        grid.append([{"text": c, "header": True, "align": "right" if numeric[i] else "left"}
                     for i, c in enumerate(head)])
    for r in body:
        cells = r + [""] * (n - len(r))
        grid.append([{"text": v, "align": "right" if numeric[i] else "left",
                      "header": bool(d.get("first_column")) and i == 0} for i, v in enumerate(cells)])
    size = 16 if n <= 4 else (14 if n <= 7 else 13)
    lay = layout(grid, ctx.width, family=ctx.family, size=size, stretch=n <= 4)
    if lay is None:
        return ""
    draw(ctx.canvas, ctx.x0, ctx.y, lay, ctx.p, zebra=bool(d.get("zebra")))
    ctx.y += lay.height
    return overflow_note(len(body), int(d.get("_total_rows") or len(body)), "rows")
