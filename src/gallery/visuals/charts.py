"""Data charts (bar, line, pie / donut, scatter)."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from src.gallery.visuals import text as T
from src.gallery.visuals.animate import part
from src.gallery.visuals.base import RADIUS, Ctx, compact_number, nice_ticks
from src.gallery.visuals.canvas import Shape, baseline
from src.gallery.visuals.diagrams import _legend
from src.gallery.visuals.theme import SPACE, TYPE

P_IN = SPACE["l"]
TICK = TYPE["caption"]
LABEL = TYPE["small"]
MAX_SERIES = 8


def _fmt(d: Dict):
    pre, suf = d.get("prefix", ""), d.get("suffix", "")
    if suf and suf[0].isalpha() and suf not in ("k", "K", "M", "B", "x"):
        suf = " " + suf

    def f(v: float) -> str:
        return f"{pre}{compact_number(v)}{suf}"
    return f


def _panel_start(ctx: Ctx) -> Tuple[int, float]:
    return len(ctx.canvas.shapes), ctx.y


def _panel_end(ctx: Ctx, start: int, top: float, bottom: float):
    p = ctx.p
    stroke, sw = ctx.card_edge()
    ctx.canvas.shapes.insert(start, Shape("rect", dict(x=ctx.x0, y=top, w=ctx.width, h=bottom - top, fill=p.surface,
                                                       stroke=stroke, sw=sw, r=ctx.radius, corners=None, dash=None)))
    ctx.y = bottom


def _scale_of(ctx: Ctx, d: Dict, values: Sequence[float]):
    """Fitted colour scale for ``d["scale"]`` over ``values`` (None when not asked)."""
    if not d.get("scale"):
        return None
    from src.gallery.visuals import colourscale as CS
    nums = [v for v in values if v is not None]
    return CS.fit(d["scale"], [nums or [0.0]], ctx.p)


def _scale_legend(ctx: Ctx, fitted, y: float, d: Dict) -> float:
    """Colour bar under the plot; returns the new bottom."""
    if fitted is None:
        return y
    from src.gallery.visuals.colourscale import legend_canvas
    w = min(260.0, ctx.width * 0.4)
    return legend_canvas(ctx, fitted, ctx.x0 + ctx.width - P_IN - w, y + SPACE["s"], w,
                         str(d.get("suffix") or "").strip())


def _series_legend(ctx: Ctx, names: List[str], swatch: str, x: float, width: float):
    sub = Ctx(ctx.canvas, ctx.p, x, width, ctx.y, ctx.family)
    _legend(sub, [(nm, ctx.p.s(i)) for i, nm in enumerate(names)], swatch)
    ctx.y = sub.y


def _y_axis(ctx: Ctx, ticks: List[float], fmt, x_left: float, plot_x: float, plot_w: float, ymap, zero_line=True):
    c, p = ctx.canvas, ctx.p
    for t in ticks:
        y = ymap(t)
        c.line(plot_x, y, plot_x + plot_w, y, p.border if (t == 0 and zero_line) else p.grid, 1)
        c.text(plot_x - SPACE["s"], y + TICK * 0.35, fmt(t), TICK, p.muted, 400, "end")


def _x_labels(ctx: Ctx, labels: List[str], centers: List[float], band: float, top: float, max_lines=2) -> float:
    """Category labels under plot; thinned when they don't fit."""
    c, p = ctx.canvas, ctx.p
    lh = T.line_height(TICK)
    full = [ctx.wrap(l, max(band - 6, 24), TICK, 400) for l in labels]
    needs_thinning = any(len(w) > max_lines for w in full)
    wrapped = [ctx.wrap(l, max(band - 6, 24), TICK, 400, max_lines) for l in labels]
    widest = max((ctx.measure(l, TICK) for l in labels), default=0)
    step = 1
    if needs_thinning or band < 34:
        step = max(1, math.ceil((widest + 16) / max(band, 1)))
        wrapped = [[ctx.trunc(l, band * step - 8, TICK)] for l in labels]
    rows = 1
    for i, (lines, cx) in enumerate(zip(wrapped, centers)):
        if i % step:
            continue
        c.lines(cx, top, lines, TICK, p.muted, 400, "middle")
        rows = max(rows, len(lines))
    return top + rows * lh


def _y_extent(values: Sequence[float], include_zero=True) -> Tuple[float, float]:
    vals = [v for v in values if v is not None]
    lo, hi = (min(vals), max(vals)) if vals else (0.0, 1.0)
    if include_zero:
        lo, hi = min(lo, 0.0), max(hi, 0.0)
    return lo, hi


def _fold_series(d: Dict) -> Tuple[List[str], List[List[Optional[float]]], str]:
    series = d["series"]
    note = ""
    if len(series) > MAX_SERIES:
        note = f"{len(series) - MAX_SERIES + 1} smallest series folded into Other."
        totals = sorted(range(len(series)), key=lambda i: -sum(abs(v or 0) for v in series[i]["values"]))
        keep = sorted(totals[:MAX_SERIES - 1])
        rest = [i for i in range(len(series)) if i not in keep]
        n = max(len(s["values"]) for s in series)
        other = [sum((series[i]["values"][k] or 0) if k < len(series[i]["values"]) else 0 for i in rest) for k in range(n)]
        series = [series[i] for i in keep] + [{"name": "Other", "values": other}]
    return [s["name"] for s in series], [list(s["values"]) for s in series], note


def render_bar(ctx: Ctx, d: Dict) -> str:
    cats = d["categories"]
    names, vals, note = _fold_series(d)
    n = len(cats)
    vals = [list(v) + [None] * (n - len(v)) for v in vals]
    if d.get("scale") and len(vals) > 1:
        d = {**d, "scale": None}
        note = " ".join(x for x in (note, "scale colours one series; series colours kept.") if x)
    orient = d.get("orientation") or "auto"
    if orient == "auto":
        band_guess = (ctx.width - 120) / max(1, n)
        longest = max((ctx.measure(cv, TICK) for cv in cats), default=0)
        longest_word = max((ctx.measure(w, TICK) for cv in cats for w in cv.split()), default=0)
        orient = "horizontal" if (n > 10 or longest > band_guess * 2 - 8 or longest_word > band_guess - 8) \
            else "vertical"
    if orient == "horizontal":
        _bar_h(ctx, d, cats, names, vals)
    else:
        _bar_v(ctx, d, cats, names, vals)
    return note


def _stack_extent(vals, stacked):
    if not stacked:
        return [v for s in vals for v in s if v is not None]
    pos = [sum(max(0, s[k] or 0) for s in vals) for k in range(len(vals[0]))]
    neg = [sum(min(0, s[k] or 0) for s in vals) for k in range(len(vals[0]))]
    return pos + neg


def _bar_v(ctx: Ctx, d, cats, names, vals):
    c, p = ctx.canvas, ctx.p
    fmt = _fmt(d)
    stacked = bool(d.get("stacked")) and len(vals) > 1
    start, top = _panel_start(ctx)
    ctx.y = top + P_IN
    if len(names) > 1:
        _series_legend(ctx, names, "square", ctx.x0 + P_IN, ctx.width - 2 * P_IN)
        ctx.y += SPACE["m"]
    lo, hi = _y_extent(_stack_extent(vals, stacked))
    ticks = nice_ticks(lo, hi, 5)
    lo, hi = ticks[0], ticks[-1]
    sc = _scale_of(ctx, d, vals[0])
    label_w = max(ctx.measure(fmt(t), TICK) for t in ticks)
    plot_x = ctx.x0 + P_IN + label_w + SPACE["s"]
    plot_w = ctx.x0 + ctx.width - P_IN - plot_x
    plot_top = ctx.y + SPACE["s"] + (T.line_height(TICK) + SPACE["xs"] if d.get("y_label") else 0)
    plot_h = float(d.get("height") or 340)
    ymap = lambda v: plot_top + plot_h - (v - lo) / ((hi - lo) or 1) * plot_h
    _y_axis(ctx, ticks, fmt, ctx.x0 + P_IN, plot_x, plot_w, ymap)
    n = len(cats)
    band = plot_w / n
    groups = 1 if stacked else len(vals)
    bar_w = min(32 if groups == 1 else 24, (band * 0.72) / groups)
    gap = 2
    group_w = bar_w * groups + gap * (groups - 1)
    single = len(vals) == 1
    show_values = d.get("value_labels", "auto")
    show_values = (single and n <= 16) if show_values == "auto" else bool(show_values)
    centers = []
    for k in range(n):
        cx = plot_x + band * k + band / 2
        centers.append(cx)
        with part(c, "bar", k, step=k, name=cats[k], grow="y", base=ymap(0) if lo <= 0 <= hi else plot_top + plot_h):
            if stacked:
                up_acc, dn_acc = 0.0, 0.0
                segs = []
                for si, s in enumerate(vals):
                    v = s[k] or 0
                    if v >= 0:
                        y0, y1 = ymap(up_acc), ymap(up_acc + v)
                        up_acc += v
                    else:
                        y0, y1 = ymap(dn_acc + v), ymap(dn_acc)
                        dn_acc += v
                    segs.append((si, v, min(y0, y1), abs(y1 - y0)))
                last_pos = max((i for i, (si, v, y, h) in enumerate(segs) if v > 0), default=None)
                for i, (si, v, y, h) in enumerate(segs):
                    if h <= 0:
                        continue
                    hh = h - (gap if i != last_pos else 0)
                    if i == last_pos:
                        c.rect(cx - bar_w / 2, y, bar_w, max(1, hh), fill=p.s(si), r=4, corners=(True, True, False, False))
                    else:
                        c.rect(cx - bar_w / 2, y + (gap if v > 0 else 0), bar_w, max(1, h - gap), fill=p.s(si))
            else:
                for si, s in enumerate(vals):
                    v = s[k]
                    if v is None:
                        continue
                    bx = cx - group_w / 2 + si * (bar_w + gap)
                    y0, y1 = ymap(0), ymap(v)
                    col = sc.colour(v) if sc is not None else p.s(si)
                    if v >= 0:
                        c.rect(bx, y1, bar_w, max(1, y0 - y1), fill=col, r=4, corners=(True, True, False, False))
                    else:
                        c.rect(bx, y0, bar_w, max(1, y1 - y0), fill=col, r=4, corners=(False, False, True, True))
                    if show_values:
                        ty = (y1 - SPACE["xs"] - 2) if v >= 0 else (y1 + TICK + SPACE["xs"])
                        c.text(bx + bar_w / 2, ty, fmt(v), TICK, p.text2, 600, "middle")
    c.line(plot_x, ymap(0) if lo <= 0 <= hi else plot_top + plot_h, plot_x + plot_w,
           ymap(0) if lo <= 0 <= hi else plot_top + plot_h, p.border, 1)
    y = _x_labels(ctx, cats, centers, band, plot_top + plot_h + SPACE["s"])
    if d.get("y_label"):
        c.text(ctx.x0 + P_IN, plot_top - SPACE["s"] - 2, ctx.trunc(d["y_label"], ctx.width / 2, TICK), TICK, p.muted)
    y = _scale_legend(ctx, sc, y, d)
    _panel_end(ctx, start, top, y + P_IN - SPACE["xs"])


def _bar_h(ctx: Ctx, d, cats, names, vals):
    c, p = ctx.canvas, ctx.p
    fmt = _fmt(d)
    stacked = bool(d.get("stacked")) and len(vals) > 1
    start, top = _panel_start(ctx)
    ctx.y = top + P_IN
    if len(names) > 1:
        _series_legend(ctx, names, "square", ctx.x0 + P_IN, ctx.width - 2 * P_IN)
        ctx.y += SPACE["m"]
    lo, hi = _y_extent(_stack_extent(vals, stacked))
    ticks = nice_ticks(lo, hi, 5)
    lo, hi = ticks[0], ticks[-1]
    sc = _scale_of(ctx, d, vals[0])
    n = len(cats)
    groups = 1 if stacked else len(vals)
    bar_t = 20 if groups == 1 else 14
    gap = 2
    row_h = max(bar_t * groups + gap * (groups - 1) + 14, T.line_height(LABEL) * 2 + 4)
    label_w = min(ctx.width * 0.32, max(ctx.measure(cv, LABEL) for cv in cats) + SPACE["s"])
    single = len(vals) == 1
    show_values = d.get("value_labels", "auto")
    show_values = single if show_values == "auto" else bool(show_values)
    val_w = max(ctx.measure(fmt(v), TICK, 600) for v in (lo, hi)) + SPACE["s"] if show_values else SPACE["s"]
    plot_x = ctx.x0 + P_IN + label_w + SPACE["m"]
    plot_w = ctx.x0 + ctx.width - P_IN - plot_x - val_w
    plot_top = ctx.y + SPACE["xs"]
    xmap = lambda v: plot_x + (v - lo) / ((hi - lo) or 1) * plot_w
    plot_h = row_h * n
    for t in ticks:
        x = xmap(t)
        c.line(x, plot_top, x, plot_top + plot_h, p.border if t == 0 else p.grid, 1)
        c.text(x, plot_top + plot_h + SPACE["s"] + TICK, fmt(t), TICK, p.muted, 400, "middle")
    for k, cat in enumerate(cats):
        ry = plot_top + row_h * k
        lines = ctx.wrap(cat, label_w, LABEL, 400, 2)
        lh = T.line_height(LABEL)
        c.lines(plot_x - SPACE["m"], ry + row_h / 2 - lh * len(lines) / 2, lines, LABEL, p.text2, 400, "end")
        with part(c, "bar", k, step=k, name=cat, grow="x", base=xmap(0) if lo <= 0 <= hi else plot_x):
            group_h = bar_t * groups + gap * (groups - 1)
            by = ry + (row_h - group_h) / 2
            if stacked:
                up_acc = dn_acc = 0.0
                segs = []
                for si, s in enumerate(vals):
                    v = s[k] or 0
                    if v >= 0:
                        x0, x1 = xmap(up_acc), xmap(up_acc + v)
                        up_acc += v
                    else:
                        x0, x1 = xmap(dn_acc + v), xmap(dn_acc)
                        dn_acc += v
                    segs.append((si, v, x0, x1))
                last_pos = max((i for i, sg in enumerate(segs) if sg[1] > 0), default=None)
                for i, (si, v, x0, x1) in enumerate(segs):
                    if x1 - x0 <= 0:
                        continue
                    if i == last_pos:
                        c.rect(x0, by, max(1, x1 - x0), bar_t, fill=p.s(si), r=4, corners=(False, True, True, False))
                    else:
                        c.rect(x0, by, max(1, x1 - x0 - gap), bar_t, fill=p.s(si))
            else:
                for si, s in enumerate(vals):
                    v = s[k]
                    if v is None:
                        continue
                    yy = by + si * (bar_t + gap)
                    x0, x1 = xmap(0), xmap(v)
                    col = sc.colour(v) if sc is not None else p.s(si)
                    if v >= 0:
                        c.rect(x0, yy, max(1, x1 - x0), bar_t, fill=col, r=4, corners=(False, True, True, False))
                    else:
                        c.rect(x1, yy, max(1, x0 - x1), bar_t, fill=col, r=4, corners=(True, False, False, True))
                    if show_values:
                        if v >= 0:
                            c.text(x1 + SPACE["s"], yy + bar_t / 2 + TICK * 0.35, fmt(v), TICK, p.text2, 600, "start")
                        else:
                            c.text(x1 - SPACE["s"], yy + bar_t / 2 + TICK * 0.35, fmt(v), TICK, p.text2, 600, "end")
    bottom = plot_top + plot_h + SPACE["s"] + T.line_height(TICK)
    if d.get("y_label"):
        bottom += SPACE["xs"]
        c.text(plot_x + plot_w / 2, bottom + TICK, ctx.trunc(d["y_label"], plot_w, TICK), TICK, p.muted, 400, "middle")
        bottom += T.line_height(TICK)
    bottom = _scale_legend(ctx, sc, bottom, d)
    _panel_end(ctx, start, top, bottom + P_IN - SPACE["xs"])


def render_line(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    fmt = _fmt(d)
    xs = [T.clean(x) for x in d["x"]]
    names, vals, note = _fold_series(d)
    n = len(xs)
    vals = [list(v)[:n] + [None] * (n - len(v)) for v in vals]
    start, top = _panel_start(ctx)
    ctx.y = top + P_IN
    if len(names) > 1:
        _series_legend(ctx, names, "line", ctx.x0 + P_IN, ctx.width - 2 * P_IN)
        ctx.y += SPACE["m"]
    flat = [v for s in vals for v in s if v is not None]
    lo, hi = _y_extent(flat, include_zero=False)
    if lo >= 0 and lo < hi * 0.35:
        lo = 0.0
    if d.get("zero") is True:
        lo, hi = min(lo, 0.0), max(hi, 0.0)
    ticks = nice_ticks(lo, hi, 5)
    lo, hi = ticks[0], ticks[-1]
    label_w = max(ctx.measure(fmt(t), TICK) for t in ticks)
    direct = 2 <= len(names) <= 4
    if direct:
        plot_h0 = float(d.get("height") or 340)
        last_vals = sorted(next((v for v in reversed(sv) if v is not None), lo) for sv in vals)
        px = [(v - lo) / ((hi - lo) or 1) * plot_h0 for v in last_vals]
        direct = all(b - a >= T.line_height(TICK) for a, b in zip(px, px[1:]))
    end_w = (max(ctx.measure(nm, TICK, 600) for nm in names) + SPACE["m"]) if direct else SPACE["s"]
    end_w = min(end_w, ctx.width * 0.22)
    plot_x = ctx.x0 + P_IN + label_w + SPACE["s"]
    plot_w = ctx.x0 + ctx.width - P_IN - plot_x - end_w
    plot_top = ctx.y + SPACE["s"] + (T.line_height(TICK) + SPACE["xs"] if d.get("y_label") else 0)
    plot_h = float(d.get("height") or 340)
    ymap = lambda v: plot_top + plot_h - (v - lo) / ((hi - lo) or 1) * plot_h
    _y_axis(ctx, ticks, fmt, ctx.x0 + P_IN, plot_x, plot_w, ymap)
    xmap = (lambda i: plot_x + plot_w * i / (n - 1)) if n > 1 else (lambda i: plot_x + plot_w / 2)
    area = d.get("area")
    area = (len(vals) == 1) if area in (None, "auto") else bool(area)
    ends = []
    for si, s in enumerate(vals):
        color = p.s(si)
        runs, cur = [], []
        for i, v in enumerate(s):
            if v is None:
                if cur:
                    runs.append(cur)
                cur = []
            else:
                cur.append((xmap(i), ymap(v)))
        if cur:
            runs.append(cur)
        with part(c, "series", si, step=si, name=names[si] if si < len(names) else None, grow="y", base=plot_top + plot_h):
            for run in runs:
                if area and len(run) > 1:
                    base = ymap(max(lo, 0) if lo >= 0 else lo)
                    c.polygon(run + [(run[-1][0], base), (run[0][0], base)], fill=p.tint(color, 0.12))
                if len(run) > 1:
                    c.polyline(run, color, 2, cap="round")
                if n <= 24:
                    for (x, y) in run:
                        c.circle(x, y, 3, fill=color)
            last = next(((xmap(i), ymap(v), v) for i, v in reversed(list(enumerate(s))) if v is not None), None)
            if last:
                c.circle(last[0], last[1], 5, fill=color, stroke=p.surface, sw=2)
                ends.append((last[1], si, last[2], last[0]))
    if direct:
        ys = sorted(e[0] for e in ends)
        if all(b - a >= T.line_height(TICK) for a, b in zip(ys, ys[1:])):
            for y, si, v, x in ends:
                c.text(x + SPACE["s"] + 4, y + TICK * 0.35, ctx.trunc(names[si], end_w - SPACE["m"], TICK, 600),
                       TICK, p.text2, 600)
    elif len(vals) == 1 and ends:
        y, si, v, x = ends[0]
        c.text(x, y - SPACE["s"] - 2, fmt(v), TICK, p.text, 600, "end")
    band = plot_w / max(1, n - 1) if n > 1 else plot_w
    y = _x_labels(ctx, xs, [xmap(i) for i in range(n)], band, plot_top + plot_h + SPACE["s"], 1)
    if d.get("y_label"):
        c.text(ctx.x0 + P_IN, plot_top - SPACE["s"] - 2, ctx.trunc(d["y_label"], ctx.width / 2, TICK), TICK, p.muted)
    _panel_end(ctx, start, top, y + P_IN - SPACE["xs"])
    return note


def render_pie(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    fmt = _fmt(d)
    slices = [s for s in d["slices"] if s["value"] > 0]
    note = ""
    if len(slices) > MAX_SERIES:
        srt = sorted(slices, key=lambda s: -s["value"])
        keep, rest = srt[:MAX_SERIES - 1], srt[MAX_SERIES - 1:]
        keep_set = {id(s) for s in keep}
        slices = [s for s in slices if id(s) in keep_set] + [{"label": "Other", "value": sum(s["value"] for s in rest)}]
        note = f"{len(rest)} smallest slices folded into Other."
    total = sum(s["value"] for s in slices) or 1.0
    donut = d.get("donut", True)
    start, top = _panel_start(ctx)
    inner_w = ctx.width - 2 * P_IN
    size = TYPE["body"]
    lh = T.line_height(size) + SPACE["s"]
    diameter = min(360.0, inner_w * 0.42, max(240.0, lh * len(slices) + 40))
    r = diameter / 2
    size_ = TYPE["body"]
    vals_w = max(ctx.measure(fmt(s["value"]), size_) for s in slices) + SPACE["l"]
    lab_w = max(ctx.measure(s["label"], size_) for s in slices)
    legend_w = min(inner_w - diameter - SPACE["xxl"] - 2 * SPACE["m"], max(320.0, 22 + lab_w + vals_w + 48 + SPACE["m"]))
    group_w = diameter + SPACE["xxl"] + legend_w
    cx = ctx.x0 + P_IN + max(SPACE["m"], (inner_w - group_w) / 2) + r
    cy = top + P_IN + SPACE["m"] + r
    a = 0.0
    gap = 2.0 / r
    for i, s in enumerate(slices):
        sweep = s["value"] / total * 2 * math.pi
        a0, a1 = a + (gap / 2 if len(slices) > 1 else 0), a + sweep - (gap / 2 if len(slices) > 1 else 0)
        with part(c, "slice", i, step=i, name=s.get("label"), grow="radial", centre=(cx, cy)):
            c.wedge(cx, cy, r, r * 0.62 if donut else 0, a0, max(a0 + 0.002, a1), p.s(i))
        a += sweep
    if donut:
        centre = d.get("centre_label")
        tv = d.get("centre_value") or fmt(total)
        vs, vl = ctx.fit(tv, r * 1.1, 1, (TYPE["h1"], TYPE["h2"], TYPE["h3"], TYPE["body"]), 600)
        c.text(cx, cy + (vs * 0.35 if not centre else vs * 0.1), vl[0] if vl else "", vs, p.text, 600, "middle")
        if centre:
            c.text(cx, cy + vs * 0.1 + T.line_height(TICK) + 2, ctx.trunc(centre, r * 1.1, TICK), TICK, p.muted, 400,
                   "middle")
    lx = cx + r + SPACE["xxl"]
    lw = legend_w
    vals_txt = [fmt(s["value"]) for s in slices]
    pct_txt = [f"{s['value'] / total * 100:.0f}%" if s["value"] / total >= 0.01 else "<1%" for s in slices]
    vw = max(ctx.measure(v, size, 400) for v in vals_txt) + SPACE["l"]
    pw = max(ctx.measure(v, size, 600) for v in pct_txt)
    label_w = lw - 22 - vw - pw - SPACE["m"]
    rows_h = []
    wrapped = [ctx.wrap(s["label"], label_w, size, 400, 2) for s in slices]
    total_h = sum(len(w) * T.line_height(size) + SPACE["s"] for w in wrapped) - SPACE["s"]
    y = cy - total_h / 2
    for i, s in enumerate(slices):
        lines = wrapped[i]
        rh = len(lines) * T.line_height(size)
        with part(c, "label", i, step=i):
            c.rect(lx, y + T.line_height(size) / 2 - 6, 12, 12, fill=p.s(i), r=3)
            c.lines(lx + 22, y, lines, size, p.text2, 400)
            c.text(lx + lw - pw - SPACE["m"], baseline(y, T.line_height(size), size), vals_txt[i], size, p.muted,
                   400, "end")
            c.text(lx + lw, baseline(y, T.line_height(size), size), pct_txt[i], size, p.text, 600, "end")
        y += rh + SPACE["s"]
    bottom = max(cy + r + SPACE["m"], y) + P_IN
    _panel_end(ctx, start, top, bottom)
    return note


def render_scatter(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    pts = d["points"]
    fx = _fmt({"prefix": d.get("x_prefix", ""), "suffix": d.get("x_suffix", "")})
    fy = _fmt(d)
    groups: List[str] = []
    for pt in pts:
        g = pt.get("group") or ""
        if g and g not in groups:
            groups.append(g)
    note = ""
    if len(groups) > MAX_SERIES:
        keep = groups[:MAX_SERIES - 1]
        note = f"{len(groups) - len(keep)} groups shown as Other."
        for pt in pts:
            if pt.get("group") and pt["group"] not in keep:
                pt["group"] = "Other"
        groups = keep + ["Other"]
    start, top = _panel_start(ctx)
    ctx.y = top + P_IN
    if len(groups) > 1:
        _series_legend(ctx, groups, "dot", ctx.x0 + P_IN, ctx.width - 2 * P_IN)
        ctx.y += SPACE["m"]
    xs_ = [pt["x"] for pt in pts]
    ys_ = [pt["y"] for pt in pts]
    xt = nice_ticks(*_y_extent(xs_, include_zero=bool(d.get("zero"))), 6)
    yt = nice_ticks(*_y_extent(ys_, include_zero=bool(d.get("zero"))), 5)
    label_w = max(ctx.measure(fy(t), TICK) for t in yt)
    plot_x = ctx.x0 + P_IN + label_w + SPACE["s"]
    plot_w = ctx.x0 + ctx.width - P_IN - plot_x - SPACE["m"]
    plot_top = ctx.y + SPACE["s"] + (T.line_height(TICK) + SPACE["xs"] if d.get("y_label") else 0)
    plot_h = float(d.get("height") or 380)
    xmap = lambda v: plot_x + (v - xt[0]) / ((xt[-1] - xt[0]) or 1) * plot_w
    ymap = lambda v: plot_top + plot_h - (v - yt[0]) / ((yt[-1] - yt[0]) or 1) * plot_h
    _y_axis(ctx, yt, fy, ctx.x0 + P_IN, plot_x, plot_w, ymap)
    for t in xt:
        x = xmap(t)
        c.line(x, plot_top, x, plot_top + plot_h, p.border if t == 0 else p.grid, 1)
        c.text(x, plot_top + plot_h + SPACE["s"] + TICK, fx(t), TICK, p.muted, 400, "middle")
    r = 6 if len(pts) <= 200 else 4
    gi = {g: i for i, g in enumerate(groups)}
    sc = _scale_of(ctx, d, [pt.get("value", pt["y"]) for pt in pts])
    placed: List[Tuple[float, float, float, float]] = []
    buckets = max(1, min(12, len(pts)))
    bucket = lambda pt: min(buckets - 1, int((xmap(pt["x"]) - plot_x) / (plot_w or 1) * buckets))  # noqa: E731
    for pt in pts:
        x, y = xmap(pt["x"]), ymap(pt["y"])
        color = sc.colour(pt.get("value", pt["y"])) if sc is not None else p.s(gi.get(pt.get("group") or "", 0))
        with part(c, "point", bucket(pt), step=bucket(pt), grow="y", base=plot_top + plot_h):
            c.circle(x, y, r, fill=color, stroke=p.surface, sw=2)
    labelled = [pt for pt in pts if pt.get("label")][:16]
    for pt in labelled:
        with part(c, "point", bucket(pt)):
            x, y = xmap(pt["x"]), ymap(pt["y"])
            s = ctx.trunc(pt["label"], 160, TICK)
            w = ctx.measure(s, TICK)
            box = (x + r + 4, y - TICK, x + r + 4 + w, y + 4)
            if box[2] > plot_x + plot_w:
                box = (x - r - 4 - w, y - TICK, x - r - 4, y + 4)
            if any(not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]) for b in placed):
                continue
            placed.append(box)
            c.text(box[0], y + TICK * 0.35, s, TICK, p.text2, 400)
    y = plot_top + plot_h + SPACE["s"] + T.line_height(TICK)
    if d.get("x_label"):
        y += SPACE["xs"]
        c.text(plot_x + plot_w / 2, y + TICK, ctx.trunc(d["x_label"], plot_w, TICK), TICK, p.muted, 400, "middle")
        y += T.line_height(TICK)
    if d.get("y_label"):
        c.text(ctx.x0 + P_IN, plot_top - SPACE["s"] - 2, ctx.trunc(d["y_label"], ctx.width / 2, TICK), TICK, p.muted)
    y = _scale_legend(ctx, sc, y, d)
    _panel_end(ctx, start, top, y + P_IN - SPACE["xs"])
    return note
