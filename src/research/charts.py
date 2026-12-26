"""Research charts rendered server-side to static PNG."""
from __future__ import annotations

import io
import logging
import math
import os
import re
import textwrap
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence, Tuple

from src.constants import (
    RESEARCH_CHART_DPI, RESEARCH_CHART_LABEL_MAX_CHARS, RESEARCH_CHART_MAX_CATEGORIES, RESEARCH_CHART_MAX_SERIES,
    RESEARCH_CHART_PIE_MAX_PARTS, RESEARCH_CHART_ROWS_RANGE, RESEARCH_CHART_WIDTH_IN, RESEARCH_DRAFT_CHARTS_MAX,
    RESEARCH_CHART_MPL_DIR,
)

logger = logging.getLogger(__name__)

CHART_TYPES = ("bar", "hbar", "line", "grouped", "stacked", "pie", "table")
_TYPE_ALIASES = {"column": "bar", "columns": "bar", "horizontal": "hbar", "horizontal_bar": "hbar",
                 "barh": "hbar", "stacked_bar": "stacked", "grouped_bar": "grouped", "clustered": "grouped",
                 "lines": "line", "donut": "pie"}
CHART_FENCE_RE = re.compile(r"^[ \t]*```[ \t]*chart[ \t]*\n(.*?)\n[ \t]*```[ \t]*$", re.M | re.S)
_LABEL_RE = re.compile(r"\[S(\d+)\]")
_KEY_RE = re.compile(r"^\s*(type|title|measure|unit|axis|series)\s*:\s*(.*?)\s*$", re.I)
_NUM_RE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
_SCALE_WORDS = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9,
                "b": 1e9, "trillion": 1e12, "tn": 1e12}
_SCALED_RE = re.compile(r"([-+]?\d[\d,]*(?:\.\d+)?)\s*(thousand|million|billion|trillion|bn|mn|tn|k|m|b)\b", re.I)
_CELL_SCALED_RE = re.compile(r"([-+]?\d[\d,]*(?:\.\d+)?)\s*(thousand|million|billion|trillion|bn|mn|tn)\b", re.I)
_TIME_RE = re.compile(r"^(?:(?:19|20)\d\d(?:[-/ ]\d{1,2})?|(?:Q[1-4]|H[12])[ -]?(?:19|20)?\d\d|"
                      r"(?:19|20)\d\d[ -]?(?:Q[1-4]|H[12])|"
                      r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(?:19|20)?\d\d)$", re.I)

SURFACE = "#fcfcfb"
INK = "#1f2328"
INK_2 = "#52514e"
INK_3 = "#8a8986"
GRID = "#e6e5e1"
SERIES = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948")
FONT = "DejaVu Sans"


# ── parse ─────────────────────────────────────────────────────────────────
def _clean(value: Any, limit: int) -> str:
    text = re.sub(r"[\[\]{}<>`|*_#\\]", " ", " ".join(str(value or "").split()))
    return " ".join(text.split())[:limit].strip()


def _labels(text: str) -> List[str]:
    return list(dict.fromkeys(f"S{n}" for n in _LABEL_RE.findall(str(text or ""))))


def _parse_number(cell: str) -> Optional[float]:
    scaled = _CELL_SCALED_RE.search(str(cell or ""))
    if scaled:
        try:
            value = float(scaled.group(1).replace(",", "")) * _SCALE_WORDS[scaled.group(2).lower()]
            return value if math.isfinite(value) else None
        except (ValueError, KeyError):
            pass
    m = _NUM_RE.search(str(cell or ""))
    if not m:
        return None
    try:
        value = float(m.group(0).replace(",", ""))
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def parse_block(body: str) -> Dict[str, Any]:
    """Block text -> {type, title, measure, unit, axis, series, labels, rows}. Lenient rows."""
    out: Dict[str, Any] = {"type": "", "title": "", "measure": "", "unit": "", "axis": "", "series": [],
                           "labels": [], "rows": []}
    for raw in str(body or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        key = _KEY_RE.match(line)
        if key and "|" not in key.group(2):
            name, value = key.group(1).lower(), key.group(2)
            out["labels"] += [lb for lb in _labels(value) if lb not in out["labels"]]
            if name == "type":
                t = re.sub(r"[\s-]+", "_", _LABEL_RE.sub("", value).strip().lower())
                out["type"] = _TYPE_ALIASES.get(t, t)
            else:
                out[name] = _clean(_LABEL_RE.sub("", value), 90 if name == "title" else 40)
            continue
        if key and key.group(1).lower() == "series":
            out["series"] = [_clean(s, 24) for s in key.group(2).split("|") if _clean(s, 24)]
            continue
        line = re.sub(r"^[-*+]\s+", "", line).strip("|").strip()
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 2:
            continue
        cite = _labels(" ".join(cells[1:]))
        values = [_parse_number(_LABEL_RE.sub("", c)) for c in cells[1:] if _LABEL_RE.sub("", c).strip()]
        label = _clean(_LABEL_RE.sub("", cells[0]), RESEARCH_CHART_LABEL_MAX_CHARS)
        if label and values:
            out["rows"].append({"label": label, "values": values, "labels": cite})
    return out


# ── validate ──────────────────────────────────────────────────────────────
def stated_numbers(text: Any) -> List[float]:
    """Numbers finding text states; "1.2 million" also as 1.2e6."""
    text = str(text or "")
    nums: List[float] = []
    for m in _NUM_RE.finditer(text):
        try:
            nums.append(float(m.group(0).replace(",", "")))
        except ValueError:
            pass
    for m in _SCALED_RE.finditer(text):
        try:
            nums.append(float(m.group(1).replace(",", "")) * _SCALE_WORDS[m.group(2).lower()])
        except (ValueError, KeyError):
            pass
    return nums


def is_stated(value: float, findings: Sequence[Dict[str, Any]]) -> bool:
    """``value`` (sign aside) stated by one of ``findings``?"""
    for f in findings:
        for n in stated_numbers(f.get("claim")) + stated_numbers(f.get("quote")):
            if abs(abs(n) - abs(value)) <= 1e-9 * max(1.0, abs(value)):
                return True
    return False


def _findings_for(labels: Sequence[str], by_label: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    return [f for lb in labels for f in by_label.get(lb, [])]


def _is_time(labels: Sequence[str]) -> bool:
    return bool(labels) and all(_TIME_RE.match(str(lb).strip()) for lb in labels)


def _whole(rows: List[Dict[str, Any]], unit: str) -> bool:
    """Parts of one whole: one series, non-negative, sum ~100."""
    vals = [r["values"][0] for r in rows]
    return (all(len(r["values"]) == 1 for r in rows) and all(v >= 0 for v in vals)
            and ("%" in unit or "percent" in unit.lower()) and 95 <= sum(vals) <= 105)


def validate(spec: Dict[str, Any], by_label: Dict[str, List[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """Parsed block -> chart, or None (< 2 rows with stated numbers).
    Unstated rows dropped, counted in ``dropped``.
    """
    series = list(spec.get("series") or [])
    width = max(1, min(len(series) or 1, RESEARCH_CHART_MAX_SERIES))
    rows: List[Dict[str, Any]] = []
    dropped = 0
    seen: set = set()
    for row in spec.get("rows") or []:
        labels = row.get("labels") or spec.get("labels") or []
        fs = _findings_for(labels, by_label)
        values = list(row.get("values") or [])[:width]
        if (not fs or len(values) < width or row["label"].lower() in seen
                or not all(v is not None and is_stated(v, fs) for v in values)):
            dropped += 1
            continue
        seen.add(row["label"].lower())
        rows.append({"label": row["label"], "values": [float(v) for v in values], "labels": list(labels)})
    lo, _hi = RESEARCH_CHART_ROWS_RANGE
    if len(rows) < lo:
        return None
    unit = str(spec.get("unit") or "")
    kind = spec.get("type") if spec.get("type") in CHART_TYPES else ""
    multi = width > 1
    time = _is_time([r["label"] for r in rows])
    if multi and kind not in ("grouped", "stacked", "line", "table"):
        kind = "line" if time else "grouped"
    if not multi and kind in ("grouped", "stacked"):
        kind = "bar"
    if kind == "stacked" and any(v < 0 for r in rows for v in r["values"]):
        kind = "grouped"
    if not kind:
        kind = "line" if time and len(rows) >= 3 else "bar"
    note = ""
    whole = not multi and _whole(rows, unit)
    if kind == "pie" and not (whole and len(rows) <= RESEARCH_CHART_PIE_MAX_PARTS):
        kind = "bar"
    if kind in ("bar", "hbar") and not time:
        rows.sort(key=lambda r: -r["values"][0])
    limit = RESEARCH_CHART_MAX_CATEGORIES
    if kind not in ("line", "table") and len(rows) > limit:
        if whole:
            rest = rows[limit - 1:]
            rows = rows[:limit - 1] + [{"label": f"Other ({len(rest)})", "values": [sum(r["values"][0] for r in rest)],
                                        "labels": sorted({lb for r in rest for lb in r["labels"]}), "other": True}]
        else:
            note = f"{len(rows) - limit} smaller value{'' if len(rows) - limit == 1 else 's'} not shown"
            rows = rows[:limit]
    if kind == "bar" and _long_labels([r["label"] for r in rows]):
        kind = "hbar"
    return {"type": kind, "title": spec.get("title") or spec.get("measure") or "Figures from the findings",
            "measure": spec.get("measure") or "", "unit": unit, "axis": spec.get("axis") or "",
            "series": series[:width] if multi else [], "rows": rows, "dropped": dropped, "note": note,
            "time": time}


def _long_labels(labels: Sequence[str]) -> bool:
    longest = max((len(lb) for lb in labels), default=0)
    return longest > 14 or (len(labels) > 6 and longest > 9) or sum(len(lb) for lb in labels) > 70


# ── formatting ────────────────────────────────────────────────────────────
def _currency(unit: str) -> Tuple[str, str]:
    """(prefix, suffix) for unit."""
    u = unit.strip()
    if u in ("$", "USD", "US$"):
        return "$", ""
    if u in ("€", "EUR"):
        return "€", ""
    if u in ("£", "GBP"):
        return "£", ""
    if u in ("%", "percent", "per cent"):
        return "", "%"
    return "", ""


_SCALES = ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e4, "k"))


def chart_scale(values: Sequence[float]) -> Tuple[float, str]:
    """One compact scale per chart (9k next to 11k, never 9,000): (divisor, letter)."""
    top = max((abs(v) for v in values), default=0.0)
    for limit, letter in _SCALES:
        if top >= limit:
            return (1e3 if letter == "k" else limit), letter
    return 1.0, ""


def fmt_value(value: float, unit: str = "", *, scale: Optional[Tuple[float, str]] = None,
              exact: bool = False) -> str:
    """60% / $1.2B / 4.2 / 12.5k. ``scale`` from ``chart_scale``; ``exact`` keeps all digits."""
    pre, suf = _currency(unit)
    if value == 0:
        return f"{pre}0{suf}"
    div, letter = (1.0, "") if exact else (scale or chart_scale([value]))
    num = abs(value) / div
    if exact:
        text = f"{num:,.6f}".rstrip("0").rstrip(".")
    else:
        decimals = 0 if num >= 100 or float(num).is_integer() else (1 if num >= 10 or letter else 2)
        text = f"{num:,.{decimals}f}"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
    return f"{'-' if value < 0 else ''}{pre}{text}{letter}{suf}"


def value_title(chart: Dict[str, Any]) -> str:
    """Value axis name: measure + unit ("Share of homes (%)")."""
    measure, unit = chart.get("measure") or "", chart.get("unit") or ""
    if measure and unit and unit.lower() not in measure.lower():
        return f"{measure} ({unit})"
    return measure or unit


def wrap_label(label: str, width: int, lines: int = 2) -> str:
    """Wrap to ``lines`` lines of ``width``; ellipsis past."""
    parts = textwrap.wrap(str(label), width=width, break_long_words=True) or [""]
    if len(parts) > lines:
        parts = parts[:lines]
        parts[-1] = parts[-1][:max(1, width - 1)].rstrip() + "…"
    return "\n".join(parts)


def alt_text(chart: Dict[str, Any]) -> str:
    """Alt text describing data."""
    kind = {"bar": "Bar chart", "hbar": "Bar chart", "line": "Line chart", "grouped": "Grouped bar chart",
            "stacked": "Stacked bar chart", "pie": "Pie chart", "table": "Table"}[chart["type"]]
    unit = chart.get("unit") or ""
    head = f"{kind}: {chart['title']}" + (f", {value_title(chart)}" if value_title(chart) else "")
    if chart.get("series"):
        rows = "; ".join(f"{r['label']}: " + ", ".join(f"{s} {fmt_value(v, unit, exact=True)}" for s, v in
                                                       zip(chart["series"], r["values"])) for r in chart["rows"])
    else:
        rows = "; ".join(f"{r['label']} {fmt_value(r['values'][0], unit, exact=True)}" for r in chart["rows"])
    text = f"{head}. {rows}." + (f" ({chart['note']}.)" if chart.get("note") else "")
    return re.sub(r"[\[\]]", "", text)[:900]


def table_markdown(chart: Dict[str, Any]) -> str:
    """Numbers as Markdown table, rows with [S#] labels."""
    unit = chart.get("unit") or ""
    cols = chart.get("series") or [value_title(chart) or "Value"]
    lines = [f"**{chart['title']}**", "",
             "| " + " | ".join([chart.get("axis") or "Item"] + list(cols) + ["Source"]) + " |",
             "|---|" + "---:|" * len(cols) + "---|"]
    for r in chart["rows"]:
        lines.append("| " + " | ".join([r["label"]] + [fmt_value(v, unit, exact=True) for v in r["values"]]
                                       + ["".join(f"[{lb}]" for lb in r["labels"])]) + " |")
    if chart.get("note"):
        lines += ["", f"*{chart['note'].capitalize()}.*"]
    return "\n".join(lines)


# ── render ────────────────────────────────────────────────────────────────
def _mpl():
    """Lazy matplotlib Figure on Agg canvas; cache in RESEARCH_CHART_MPL_DIR."""
    if "MPLCONFIGDIR" not in os.environ:
        try:
            os.makedirs(RESEARCH_CHART_MPL_DIR, exist_ok=True)
            os.environ["MPLCONFIGDIR"] = RESEARCH_CHART_MPL_DIR
        except OSError:
            pass
    import matplotlib
    matplotlib.use("Agg", force=False)
    from matplotlib.figure import Figure
    from matplotlib.ticker import FuncFormatter, MaxNLocator
    return Figure, FuncFormatter, MaxNLocator


def _style(ax) -> None:
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(INK_3)
    ax.tick_params(colors=INK_2, labelsize=12.5, length=0, pad=6)
    ax.set_facecolor(SURFACE)


TITLE_CHARS = 44


def subtitle(chart: Dict[str, Any]) -> str:
    """Under title: measure/unit ("Share of homes (%)", "In EUR"); none for plain-% pie."""
    name = value_title(chart)
    if chart.get("measure") or not name:
        return name
    if chart["type"] == "pie" and name in ("%", "percent"):
        return ""
    return "Percent" if name == "%" else f"In {name}"


def _head(fig, chart: Dict[str, Any], top: float) -> None:
    fig.text(0.035, top, wrap_label(chart["title"], TITLE_CHARS, 2), fontsize=15.5, fontweight="bold", color=INK,
             va="top", ha="left", family=FONT, linespacing=1.15)


def render_png(chart: Dict[str, Any]) -> bytes:
    """2x PNG (``RESEARCH_CHART_WIDTH_IN`` at ``RESEARCH_CHART_DPI``)."""
    Figure, FuncFormatter, MaxNLocator = _mpl()
    from matplotlib.patches import Patch, Rectangle
    kind, rows, unit = chart["type"], chart["rows"], chart.get("unit") or ""
    n = len(rows)
    width = RESEARCH_CHART_WIDTH_IN
    title_lines = len(wrap_label(chart["title"], TITLE_CHARS, 2).split("\n"))
    sub = subtitle(chart)
    totals = ([sum(row["values"]) for row in rows] if kind == "stacked" else [])
    sc = chart_scale([v for row in rows for v in row["values"]] + totals)
    if kind == "hbar":
        height = 1.35 + 0.42 * n + 0.25 * title_lines
    elif kind == "pie":
        height = 4.4
    else:
        height = 4.3 + 0.25 * title_lines
    fig = Figure(figsize=(width, height), dpi=RESEARCH_CHART_DPI, facecolor=SURFACE)
    head_in = 0.32 + 0.3 * title_lines + (0.28 if sub else 0) + (0.3 if chart.get("series") and kind != "pie" else 0)
    top = 1 - head_in / height
    _head(fig, chart, 1 - 0.22 / height)
    if sub:
        fig.text(0.035, 1 - (0.3 + 0.3 * title_lines) / height, sub, fontsize=12, color=INK_2, va="top",
                 ha="left", family=FONT)
    fmt = FuncFormatter(lambda v, _p: fmt_value(v, unit, scale=sc))
    bottom_in = 0.45 + (0.25 if chart.get("note") else 0)
    if kind == "pie":
        ax = fig.add_axes([0.04, 0.04, 0.92, top - 0.06])
        vals = [r["values"][0] for r in rows]
        wedges, _t = ax.pie(vals, colors=[INK_3 if r.get("other") else SERIES[i % len(SERIES)]
                                          for i, r in enumerate(rows)],
                            startangle=90, counterclock=False, center=(-0.55, 0),
                            wedgeprops={"linewidth": 2, "edgecolor": SURFACE, "width": 0.42})
        ax.set_aspect("equal")
        ax.set_xlim(-1.65, 2.3)
        for i, (w, r) in enumerate(zip(wedges, rows)):
            y = 0.62 - i * (1.3 / max(1, n - 1)) if n > 1 else 0
            ax.add_patch(Rectangle((0.72, y - 0.07), 0.14, 0.14, color=w.get_facecolor()))
            ax.text(0.95, y, f"{fmt_value(r['values'][0], unit, scale=sc)}", fontsize=13, fontweight="bold", color=INK,
                    va="center", family=FONT)
            ax.text(1.45, y, wrap_label(r["label"], 22, 2), fontsize=12, color=INK_2, va="center", family=FONT,
                    linespacing=1.1)
    elif kind == "hbar":
        label_w = max(len(wrap_label(r["label"], 26, 2).split("\n")[0]) for r in rows)
        left = min(0.42, 0.06 + label_w * 0.0148)
        ax = fig.add_axes([left, bottom_in / height, 0.93 - left - 0.07, top - bottom_in / height - 0.02])
        _style(ax)
        vals = [r["values"][0] for r in rows]
        ys = list(range(n))[::-1]
        ax.barh(ys, vals, height=0.62, color=[INK_3 if r.get("other") else SERIES[0] for r in rows], zorder=2)
        ax.set_yticks(ys, [wrap_label(r["label"], 26, 2) for r in rows], fontsize=12.5, color=INK, family=FONT)
        ax.spines["bottom"].set_visible(False)
        ax.set_xticks([])
        lo_v, hi_v = min(0, min(vals)), max(0, max(vals))
        span = (hi_v - lo_v) or 1
        ax.set_xlim(lo_v - (0.12 * span if lo_v < 0 else 0), hi_v + 0.16 * span)
        ax.axvline(0, color=INK_3, linewidth=1, zorder=3)
        for y, v in zip(ys, vals):
            ax.text(v + (0.012 * span if v >= 0 else -0.012 * span), y, fmt_value(v, unit, scale=sc), va="center",
                    ha="left" if v >= 0 else "right", fontsize=12.5, color=INK, fontweight="bold", family=FONT)
        ax.set_ylim(-0.6, n - 0.4)
    else:
        low = bottom_in + 0.2 + (0.3 if chart.get("axis") else 0)
        ax = fig.add_axes([0.1, low / height, 0.86, top - low / height - 0.02])
        _style(ax)
        labels = [r["label"] for r in rows]
        xs = list(range(n))
        wrap_w = max(6, int(64 / max(1, n)))
        if kind == "line":
            step = max(1, math.ceil(n / 8))
            for si in range(max(1, len(chart.get("series") or []))):
                ys = [r["values"][si] for r in rows]
                color = SERIES[si % len(SERIES)]
                ax.plot(xs, ys, color=color, linewidth=2.6, solid_capstyle="round", solid_joinstyle="round",
                        zorder=3)
                ax.scatter(xs, ys, s=38, color=color, edgecolors=SURFACE, linewidths=2, zorder=4)
                ax.annotate(fmt_value(ys[-1], unit, scale=sc), (xs[-1], ys[-1]), xytext=(8, 0), textcoords="offset points",
                            va="center", fontsize=12.5, color=INK, fontweight="bold", family=FONT)
                peak = max(range(n), key=lambda i: ys[i])
                if len(chart.get("series") or []) <= 1 and peak != n - 1:
                    ax.annotate(fmt_value(ys[peak], unit, scale=sc), (xs[peak], ys[peak]), xytext=(0, 10),
                                textcoords="offset points", ha="center", va="bottom", fontsize=12.5, color=INK,
                                fontweight="bold", family=FONT)
            ax.set_xticks(xs[::step], [wrap_label(lb, max(8, wrap_w * step), 2) for lb in labels[::step]],
                          fontsize=12, color=INK, family=FONT)
            ax.set_xlim(-0.3, n - 1 + 0.6)
            ax.yaxis.set_major_locator(MaxNLocator(5))
            ax.yaxis.set_major_formatter(fmt)
            ax.grid(axis="y", color=GRID, linewidth=1, zorder=0)
            vals = [v for r in rows for v in r["values"]]
            lo_v, hi_v = min(vals), max(vals)
            floor = 0 if lo_v >= 0 and lo_v < 0.5 * hi_v else lo_v - 0.08 * ((hi_v - lo_v) or 1)
            ax.set_ylim(floor, hi_v + 0.14 * ((hi_v - floor) or 1))
        else:
            series = chart.get("series") or [""]
            k = len(series)
            vals = [v for r in rows for v in r["values"]]
            label_size = 0
            if kind == "stacked":
                base = [0.0] * n
                for si in range(k):
                    ys = [r["values"][si] for r in rows]
                    ax.bar(xs, ys, width=0.62, bottom=base, color=SERIES[si % len(SERIES)], zorder=2,
                           edgecolor=SURFACE, linewidth=1.5)
                    base = [b + y for b, y in zip(base, ys)]
                for x, total in zip(xs, base):
                    ax.text(x, total, fmt_value(total, unit, scale=sc), ha="center", va="bottom", fontsize=12,
                            fontweight="bold", color=INK, family=FONT)
                hi_v = max(base)
                lo_v = 0
            else:
                bw = 0.72 / k
                bar_in = 0.86 * width / n * bw * 0.9
                widest = max(len(fmt_value(v, unit, scale=sc)) for v in vals)
                label_size = next((size for size in (12.5, 11.5, 10.5)
                                   if widest * 0.62 * size / 72 <= bar_in + 0.12), 0)
                for si in range(k):
                    ys = [r["values"][si] for r in rows]
                    pos = [x - 0.36 + bw * (si + 0.5) for x in xs]
                    color = (SERIES[si % len(SERIES)] if k > 1 else None)
                    colors = [INK_3 if r.get("other") else (color or SERIES[0]) for r in rows]
                    ax.bar(pos, ys, width=bw * 0.9, color=colors, zorder=2)
                    if label_size:
                        for x, y in zip(pos, ys):
                            ax.text(x, y, fmt_value(y, unit, scale=sc), ha="center", va="bottom" if y >= 0 else "top",
                                    fontsize=label_size, fontweight="bold", color=INK, family=FONT)
                lo_v, hi_v = min(0, min(vals)), max(0, max(vals))
            span = (hi_v - lo_v) or 1
            ax.set_ylim(lo_v - (0.1 * span if lo_v < 0 else 0), hi_v + 0.12 * span)
            ax.set_xticks(xs, [wrap_label(lb, wrap_w, 2) for lb in labels], fontsize=12, color=INK, family=FONT)
            ax.axhline(0, color=INK_3, linewidth=1, zorder=3)
            labelled = kind == "stacked" or bool(label_size)
            if labelled:
                ax.set_yticks([])
                ax.spines["bottom"].set_visible(False)
            else:
                ax.yaxis.set_major_locator(MaxNLocator(5))
                ax.yaxis.set_major_formatter(fmt)
                ax.grid(axis="y", color=GRID, linewidth=1, zorder=0)
            ax.set_xlim(-0.6, n - 0.4)
        if chart.get("axis"):
            ax.set_xlabel(chart["axis"], fontsize=12, color=INK_2, family=FONT, labelpad=8)
    if chart.get("series") and kind != "pie":
        handles = [Patch(color=SERIES[i % len(SERIES)], label=s) for i, s in enumerate(chart["series"])]
        fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.03, 1 - (head_in - 0.3) / height),
                   ncol=len(handles), frameon=False, fontsize=12, handlelength=1.1, handleheight=1.1,
                   columnspacing=1.4, labelcolor=INK)
    if chart.get("note"):
        fig.text(0.035, 0.18 / height, chart["note"].capitalize(), fontsize=11, color=INK_3, va="bottom",
                 ha="left", family=FONT)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=RESEARCH_CHART_DPI, facecolor=SURFACE)
    return buf.getvalue()


# ── resolve ───────────────────────────────────────────────────────────────
Store = Callable[[bytes, Dict[str, Any]], Awaitable[Optional[str]]]


def source_line(chart: Dict[str, Any], sources_by_label: Dict[str, Dict[str, Any]]) -> str:
    """``Source: eurostat.ec.europa.eu [S3]; iea.org [S5]`` from row labels."""
    used = list(dict.fromkeys(lb for r in chart["rows"] for lb in r["labels"]))
    parts = []
    for lb in used:
        src = sources_by_label.get(lb) or {}
        host = re.match(r"^https?://(?:www\.)?([^/:?#]+)", str(src.get("url") or ""), re.I)
        name = _clean(host.group(1) if host else src.get("title") or "", 60)
        parts.append(f"{name} [{lb}]" if name else f"[{lb}]")
    return "Source: " + "; ".join(parts) if parts else ""


def image_markdown(chart: Dict[str, Any], url: str, sources_by_label: Dict[str, Dict[str, Any]]) -> str:
    return (f"![{alt_text(chart)}]({url})\n\n"
            f"*Image: {source_line(chart, sources_by_label) or 'Chart of figures stated by the sources'}*")


async def resolve_charts(sections: List[Dict[str, Any]], by_label: Dict[str, List[Dict[str, Any]]],
                         sources_by_label: Dict[str, Dict[str, Any]], *, store: Optional[Store] = None,
                         enabled: bool = True, limit: int = RESEARCH_DRAFT_CHARTS_MAX,
                         render: Callable[[Dict[str, Any]], bytes] = render_png) -> Dict[str, Any]:
    """Every ``chart`` block in ``sections`` -> image, table or nothing; edits ``sections``.
    Returns {drawn, tables, dropped_blocks, dropped_rows, charts}.
    """
    import asyncio
    report: Dict[str, Any] = {"drawn": 0, "tables": 0, "dropped_blocks": 0, "dropped_rows": 0, "charts": []}
    for sec in sections:
        text = str(sec.get("text") or "")
        if "```" not in text or not CHART_FENCE_RE.search(text):
            continue
        out: List[str] = []
        pos = 0
        for m in CHART_FENCE_RE.finditer(text):
            out.append(text[pos:m.start()])
            pos = m.end()
            chart = validate(parse_block(m.group(1)), by_label)
            if chart is None:
                report["dropped_blocks"] += 1
                continue
            report["dropped_rows"] += chart["dropped"]
            block = ""
            if enabled and store is not None and chart["type"] != "table" and report["drawn"] < limit:
                try:
                    png = await asyncio.to_thread(render, chart)
                    url = await store(png, {"title": chart["title"], "type": chart["type"],
                                            "alt": alt_text(chart)}) if png else None
                except Exception:
                    logger.warning("research chart %r not drawn; its table instead", chart["title"], exc_info=True)
                    url = None
                if url:
                    block = image_markdown(chart, url, sources_by_label)
                    report["drawn"] += 1
            if not block:
                block = table_markdown(chart)
                report["tables"] += 1
            report["charts"].append({"title": chart["title"], "type": chart["type"] if "![" in block else "table",
                                     "rows": len(chart["rows"]), "section": sec.get("heading")})
            out.append("\n\n" + block + "\n\n")
        out.append(text[pos:])
        sec["text"] = re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()
    return report


def strip_charts(text: str) -> str:
    """Text without chart blocks (rows are data, not sentences)."""
    return CHART_FENCE_RE.sub("", str(text or ""))


# ── writer guidance ───────────────────────────────────────────────────────
CHART_SYNTAX = (
    "Charts (optional): where findings state comparable figures (the same measure in the same unit for 2-12 "
    "items, or one item over time), draw them with a fenced block on its own lines:\n"
    "```chart\ntype: hbar\ntitle: Homes heated by heat pumps\nmeasure: Share of homes\nunit: %\naxis: Country\n"
    "Norway | 60 | [S3]\nSweden | 43 | [S3]\n```\n"
    "One row per item: \"label | number | [S#]\", the number exactly as its finding states it (no sums, "
    "conversions or estimates; a row that no finding states is dropped). type: bar (categories), hbar (long "
    "labels or many items), line (one or more items over time, labels in time order), grouped or stacked (add "
    "\"series: A | B\" and one number per series in each row), pie (only 2-5 shares of one whole adding up to "
    "100%), table (figures worth listing but not drawing). Never mix measures or units in one chart. Draw as "
    "many charts as the figures support, or none; mention what a chart shows in the text, not its numbers again."
)
