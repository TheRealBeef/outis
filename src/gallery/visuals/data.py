"""Tabular rows -> template fields (``visual-tool`` ``data``). Pure; loading in src/gallery/visual_sources.py.
Numbers never pass through the model."""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET

from src.gallery.visuals.schema import VisualError, cell_text, to_number

DATA_TEMPLATES = frozenset({"bar", "line", "pie", "scatter", "table"})
AGGS = ("sum", "mean", "count", "min", "max")
_REF_KEYS = ("source", "document_id", "sheet", "x", "y", "series", "agg", "filter", "top", "label",
             "path", "session_id")

Table = Tuple[List[str], List[List[Any]]]


# ── parsing ───────────────────────────────────────────────────────────────

def parse_ref(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise VisualError("data must be a JSON object {source, x, y, ...}.")
    if not isinstance(raw, dict):
        raise VisualError("data must be an object {source | document_id, x, y, series?, agg?, filter?, top?}.")
    ref = {k: v for k, v in raw.items() if v not in (None, "", [])}
    if not ref.get("source") and not ref.get("document_id"):
        raise VisualError("data needs source (workspace path of a .csv / .tsv / .xlsx / .json file) or document_id.")
    unknown = [k for k in ref if k not in _REF_KEYS]
    if unknown:
        raise VisualError(f"data: unknown key(s) {', '.join(unknown)}; keys: {', '.join(_REF_KEYS[:10])}.")
    agg = str(ref.get("agg") or "").lower()
    if agg and agg not in AGGS:
        raise VisualError(f"data.agg must be one of {', '.join(AGGS)}.")
    if "top" in ref:
        try:
            ref["top"] = int(ref["top"])
        except (TypeError, ValueError):
            raise VisualError("data.top must be a whole number.")
        if ref["top"] < 1:
            raise VisualError("data.top must be >= 1.")
    return ref


def _norm_header(header: Sequence[Any]) -> List[str]:
    out, seen = [], {}
    for i, h in enumerate(header):
        name = " ".join(str(h if h is not None else "").split()) or f"column {i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        out.append(name)
    return out


def _table(rows: List[List[Any]]) -> Table:
    rows = [r for r in rows if any(str(c if c is not None else "").strip() for c in r)]
    if not rows:
        raise VisualError("The data source has no rows.")
    header = _norm_header(rows[0])
    width = len(header)
    body = [(list(r) + [""] * width)[:width] for r in rows[1:]]
    return header, body


def read_delimited(text: str, delimiter: Optional[str] = None) -> Table:
    sample = text[:20000]
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
    return _table([row for row in csv.reader(io.StringIO(text), delimiter=delimiter)])


def read_json(text: str) -> Table:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise VisualError(f"The JSON data source does not parse ({exc}).")
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), None)
    if not isinstance(data, list) or not data:
        raise VisualError("JSON data must be a list of objects (or of rows with a header row first).")
    if all(isinstance(r, dict) for r in data):
        cols: List[str] = []
        for r in data:
            cols += [k for k in r if k not in cols]
        return _table([cols] + [[r.get(c, "") for c in cols] for r in data])
    if all(isinstance(r, list) for r in data):
        return _table(data)
    raise VisualError("JSON data must be a list of objects (or of rows with a header row first).")


def markdown_tables(text: str) -> List[Table]:
    """Pipe tables of a Markdown text."""
    out, block = [], []

    def flush():
        if len(block) >= 2 and re.fullmatch(r"\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?", block[1].strip()):
            rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for i, ln in enumerate(block) if i != 1]
            out.append(_table(rows))
        block.clear()

    for line in str(text or "").splitlines():
        if line.strip().startswith("|") or (block and "|" in line):
            block.append(line)
        else:
            flush()
    flush()
    return out


def _col_index(ref: str) -> int:
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
        else:
            break
    return max(0, n - 1)


_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _xlsx_stdlib(blob: bytes, sheet: Any) -> Tuple[List[str], Table]:
    """Cached cell values of one sheet (no formulas evaluated, dates as serials)."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        book = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels}
        sheets = [(s.get("name"), targets.get(s.get(_REL))) for s in book.iterfind("m:sheets/m:sheet", _NS)]
        names = [n for n, _ in sheets]
        name, target = _pick_sheet(sheets, sheet)
        shared: List[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iterfind("m:si", _NS):
                shared.append("".join(t.text or "" for t in si.iter("{%s}t" % _NS["m"])))
        path = target.lstrip("/") if target.startswith("/") else "xl/" + target
        root = ET.fromstring(z.read(path))
    rows: List[List[Any]] = []
    for row in root.iterfind("m:sheetData/m:row", _NS):
        cells: Dict[int, Any] = {}
        for i, c in enumerate(row.iterfind("m:c", _NS)):
            col = _col_index(c.get("r") or "") if c.get("r") else i
            kind = c.get("t")
            v = c.find("m:v", _NS)
            if kind == "inlineStr":
                val = "".join(t.text or "" for t in c.iter("{%s}t" % _NS["m"]))
            elif v is None:
                continue
            elif kind == "s":
                val = shared[int(v.text)] if v.text and int(v.text) < len(shared) else ""
            elif kind == "b":
                val = v.text == "1"
            elif kind in ("str", "e"):
                val = v.text or ""
            else:
                try:
                    num = float(v.text)
                    val = int(num) if num.is_integer() else num
                except (TypeError, ValueError):
                    val = v.text or ""
            cells[col] = val
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return names, _table(rows)


def _pick_sheet(sheets: Sequence[Tuple[str, Any]], sheet: Any):
    if not sheets:
        raise VisualError("The workbook has no sheets.")
    if sheet in (None, ""):
        return sheets[0]
    for item in sheets:
        if str(item[0]).lower() == str(sheet).lower():
            return item
    if str(sheet).isdigit() and 1 <= int(sheet) <= len(sheets):
        return sheets[int(sheet) - 1]
    raise VisualError(f"No sheet {sheet!r}; sheets: {', '.join(str(s[0]) for s in sheets)}.")


def read_xlsx(blob: bytes, sheet: Any = None) -> Table:
    from src.documents.text_extract import office_too_large
    if office_too_large(io.BytesIO(blob)):
        raise VisualError("The workbook is too large once unpacked.")
    try:
        from openpyxl import load_workbook
    except ImportError:
        load_workbook = None
    if load_workbook is not None:
        book = load_workbook(io.BytesIO(blob), read_only=True, data_only=True, keep_links=False)
        try:
            _name, ws = _pick_sheet([(s.title, s) for s in book.worksheets], sheet)
            rows = [["" if c is None else c for c in row] for row in ws.iter_rows(values_only=True)]
        finally:
            book.close()
        return _table(rows)
    try:
        return _xlsx_stdlib(blob, sheet)[1]
    except (KeyError, zipfile.BadZipFile, ET.ParseError):
        raise VisualError("The .xlsx file could not be read.")


# ── columns, filters, aggregation ─────────────────────────────────────────

def _col(header: List[str], name: Any, what: str) -> int:
    if isinstance(name, int) and not isinstance(name, bool):
        if 1 <= name <= len(header):
            return name - 1
    key = str(name or "").strip().lower()
    for i, h in enumerate(header):
        if h.lower() == key:
            return i
    raise VisualError(f"data.{what}: no column {name!r}. Columns: {', '.join(header)}.")


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return to_number(s)
    except (ValueError, TypeError):
        return None


def _label(v: Any) -> str:
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M") if (v.hour or v.minute) else v.strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return " ".join(str(v if v is not None else "").split())


_OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
        "!=": lambda a, b: a != b, "=": lambda a, b: a == b, "==": lambda a, b: a == b}


def _match(cell: Any, cond: Any) -> bool:
    if isinstance(cond, list):
        return any(_match(cell, c) for c in cond)
    if isinstance(cond, dict):
        for op, want in cond.items():
            fn = _OPS.get(str(op).strip())
            if fn is None:
                raise VisualError(f"data.filter: unknown operator {op!r} (use >, >=, <, <=, =, !=).")
            a, b = _num(cell), _num(want)
            if a is None and b is not None and op.strip() in (">", ">=", "<", "<="):
                return False  # non-numeric cell never passes a numeric bound
            if a is None or b is None:
                a, b = _label(cell).lower(), _label(want).lower()
            if not fn(a, b):
                return False
        return True
    a, b = _num(cell), _num(cond)
    if a is not None and b is not None:
        return a == b
    return _label(cell).lower() == _label(cond).lower()


def apply_filter(header: List[str], rows: List[List[Any]], flt: Any) -> List[List[Any]]:
    if not flt:
        return rows
    if not isinstance(flt, dict):
        raise VisualError("data.filter must be an object {column: value | [values] | {\">\": n}}.")
    idx = [(_col(header, k, "filter"), cond) for k, cond in flt.items()]
    return [r for r in rows if all(_match(r[i], cond) for i, cond in idx)]


def _agg(values: List[float], how: str, n: int) -> Optional[float]:
    if how == "count":
        return float(n)
    if not values:
        return None
    if how == "mean":
        return sum(values) / len(values)
    if how == "min":
        return min(values)
    if how == "max":
        return max(values)
    return sum(values)


def _ys(ref: Dict[str, Any]) -> List[Any]:
    y = ref.get("y")
    if y in (None, "", []):
        return []
    return list(y) if isinstance(y, (list, tuple)) else [y]


def _sortable(labels: List[str]):
    """Sort key when every label is a number or ISO-like date, else None."""
    nums = [_num(x) for x in labels]
    if all(v is not None for v in nums):
        return lambda s: _num(s)
    if all(re.fullmatch(r"\d{4}-\d{2}(-\d{2})?([ T]\d{2}:\d{2}(:\d{2})?)?", x) for x in labels):
        return lambda s: s
    return None


def grouped(header, rows, ref, *, need_y: bool = True):
    """(x labels, [(series name, values)], skipped cells) after group-by x (and series)."""
    xi = _col(header, ref.get("x") or 1, "x")
    ycols = [_col(header, y, "y") for y in _ys(ref)]
    how = str(ref.get("agg") or ("count" if not ycols else "sum")).lower()
    if not ycols and how != "count":
        raise VisualError("data.y names the value column(s); without y use agg=count.")
    si = _col(header, ref["series"], "series") if ref.get("series") else None
    if si is not None and len(ycols) > 1:
        raise VisualError("data.series splits one y column; give a single y with series.")
    order: List[str] = []
    snames: List[str] = []
    cells: Dict[Tuple[str, str], Tuple[List[float], int]] = {}
    skipped = 0
    for r in rows:
        x = _label(r[xi])
        if not x:
            continue
        if x not in order:
            order.append(x)
        targets = [(_label(r[si]) or "(blank)", ycols[0] if ycols else None)] if si is not None else \
            [(header[c], c) for c in ycols] or [("Count", None)]
        for name, c in targets:
            if name not in snames:
                snames.append(name)
            vals, n = cells.get((x, name), ([], 0))
            if c is not None:
                v = _num(r[c])
                if v is None:
                    if str(r[c] if r[c] is not None else "").strip():
                        skipped += 1
                    if how != "count":
                        cells[(x, name)] = (vals, n)
                        continue
                else:
                    vals.append(v)
            cells[(x, name)] = (vals, n + 1)
    series = [(name, [(_agg(*cells[(x, name)][:1], how, cells[(x, name)][1]) if (x, name) in cells else None)
                      for x in order]) for name in snames]
    return order, series, skipped, how


def _top(order, series, top, fold: bool = False):
    if not top or len(order) <= top:
        return order, series
    totals = [sum(v for _n, vals in series for v in [vals[i]] if v is not None) for i in range(len(order))]
    keep = sorted(range(len(order)), key=lambda i: -totals[i])[:top]
    if not fold:
        keep = sorted(keep)
    rest = [i for i in range(len(order)) if i not in keep]
    new_order = [order[i] for i in keep]
    new_series = []
    for name, vals in series:
        kept = [vals[i] for i in keep]
        if fold and rest:
            kept.append(sum(vals[i] or 0 for i in rest))
        new_series.append((name, kept))
    if fold and rest:
        new_order.append(f"Other ({len(rest)})")
    return new_order, new_series


def to_fields(template: str, table: Table, ref: Dict[str, Any], source_name: str = "") -> Tuple[Dict[str, Any], str]:
    """(template fields, one-line summary for the tool result)."""
    header, rows = table
    rows = apply_filter(header, rows, ref.get("filter"))
    if not rows:
        raise VisualError("No rows left after data.filter.")
    out: Dict[str, Any] = {}
    top = ref.get("top")
    if template == "scatter":
        xi = _col(header, ref.get("x") or 1, "x")
        ys = _ys(ref) or [2]
        yi = _col(header, ys[0], "y")
        gi = _col(header, ref["series"], "series") if ref.get("series") else None
        li = _col(header, ref["label"], "label") if ref.get("label") else None
        points = []
        for r in rows:
            x, y = _num(r[xi]), _num(r[yi])
            if x is None or y is None:
                continue
            p: Dict[str, Any] = {"x": x, "y": y}
            if gi is not None:
                p["group"] = _label(r[gi])
            if li is not None:
                p["label"] = _label(r[li])
            points.append(p)
        if not points:
            raise VisualError(f"No numeric {header[xi]} / {header[yi]} pairs in the data.")
        out = {"points": points, "x_label": header[xi], "y_label": header[yi]}
        summary = f"{len(points)} points ({header[xi]} vs {header[yi]})"
    elif template == "table":
        if ref.get("agg") and ref.get("x"):
            order, series, _skipped, how = grouped(header, rows, ref)
            order, series = _top(order, series, top)
            cols = [header[_col(header, ref["x"], "x")]] + [f"{n} ({how})" if how != "sum" else n for n, _ in series]
            body = [[x] + [cell_text(round(vals[i], 6)) if vals[i] is not None else "" for _n, vals in series]
                    for i, x in enumerate(order)]
        else:
            idx = ([_col(header, ref["x"], "x")] if ref.get("x") else []) + [_col(header, y, "y") for y in _ys(ref)]
            idx = idx or list(range(len(header)))
            if top and _ys(ref):
                yi = _col(header, _ys(ref)[0], "y")
                rows = sorted(rows, key=lambda r: -(_num(r[yi]) or float("-inf")))[:top]
            elif top:
                rows = rows[:top]
            cols = [header[i] for i in idx]
            body = [[cell_text(r[i]) if isinstance(r[i], (int, float)) else _label(r[i]) for i in idx] for r in rows]
        out = {"columns": cols, "rows": body}
        summary = f"{len(body)} rows x {len(cols)} columns"
    else:
        order, series, skipped, how = grouped(header, rows, ref)
        if template == "pie":
            if len(series) != 1:
                raise VisualError("A pie takes one value column and no series.")
            order, series = _top(order, series, top, fold=True)
            out = {"slices": [{"label": x, "value": max(0.0, v or 0.0)} for x, v in zip(order, series[0][1])
                              if v is not None]}
        else:
            if template == "bar":
                order, series = _top(order, series, top)
            elif top:
                order, series = order[-top:], [(n, v[-top:]) for n, v in series]
            if template == "line":
                key = _sortable(order)
                if key is not None:
                    perm = sorted(range(len(order)), key=lambda i: key(order[i]))
                    order = [order[i] for i in perm]
                    series = [(n, [v[i] for i in perm]) for n, v in series]
            out = {"categories" if template == "bar" else "x": order,
                   "series": [{"name": n[:60], "values": v} for n, v in series]}
            ycols = _ys(ref)
            if len(ycols) == 1 and not ref.get("series"):
                out["y_label"] = header[_col(header, ycols[0], "y")][:60]
        summary = (f"{len(order)} {'slices' if template == 'pie' else 'categories'}"
                   + (f" x {len(series)} series" if len(series) > 1 else "") + f" ({how} of {len(rows)} rows)")
        if skipped:
            summary += f"; {skipped} non-numeric cells skipped"
    note = f"Data: {source_name}" if source_name else ""
    return {**out, **({"note": note} if note else {})}, summary
