"""pure-Python diagram layouts. Flowchart, sequence, mindmap, tree / org chart, network. Widen up to
``MAX_WIDTH``, then shrink spacing.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

from src.gallery.visuals import text as T
from src.gallery.visuals.animate import part, tag
from src.gallery.visuals.base import PAD, Ctx
from src.gallery.visuals.canvas import Shape, baseline
from src.gallery.visuals.theme import SPACE, TYPE

from src.constants import VISUAL_GROW_MAX_WIDTH as MAX_WIDTH  # noqa: E402

NODE_SIZE = TYPE["body"] - 1
EDGE_SIZE = TYPE["caption"]


def _grow(ctx: Ctx, needed: float) -> None:
    """Widen page so ``needed`` px fit (capped)."""
    want = min(MAX_WIDTH, math.ceil(needed + 2 * PAD))
    if want > ctx.canvas.width:
        ctx.canvas.width = want
        ctx.width = want - 2 * PAD


def _pill(ctx: Ctx, cx, cy, s, size, fg, bg, weight=400):
    """Label on background pill (edge labels)."""
    w = ctx.measure(s, size, weight) + 12
    h = size + 8
    ctx.canvas.rect(cx - w / 2, cy - h / 2, w, h, fill=bg, r=h / 2)
    ctx.canvas.text(cx, cy + size * 0.35, s, size, fg, weight, "middle")


def _group_colors(ctx: Ctx, groups: Sequence[str]) -> Dict[str, str]:
    order: List[str] = []
    for g in groups:
        if g and g not in order:
            order.append(g)
    return {g: ctx.p.s(i) for i, g in enumerate(order[:8])}


def _node_box(ctx: Ctx, node: Dict, max_w: float):
    shape = node.get("shape") or "box"
    pad_x, pad_y = SPACE["m"], SPACE["s"] + 4
    text_w = max_w - 2 * pad_x
    if shape == "diamond":
        text_w *= 0.7
    lines = ctx.wrap(node["label"], text_w, NODE_SIZE, 600 if shape != "note" else 400, 3)
    detail = ctx.wrap(node.get("detail", ""), text_w, EDGE_SIZE, 400, 2) if node.get("detail") else []
    tw = max([ctx.measure(l, NODE_SIZE, 600) for l in lines] + [ctx.measure(l, EDGE_SIZE) for l in detail] + [40])
    th = T.block_height(len(lines), NODE_SIZE, 1.3) + T.block_height(len(detail), EDGE_SIZE, 1.3)
    w = max(112, tw + 2 * pad_x)
    h = max(44, th + 2 * pad_y)
    if shape == "diamond":
        w, h = w * 1.45, h * 1.5
    elif shape == "circle":
        w = h = max(w, h) * 1.05
    return w, h, lines, detail


def _draw_node(ctx: Ctx, cx, cy, w, h, node, lines, detail, colors):
    c, p = ctx.canvas, ctx.p
    shape = node.get("shape") or "box"
    color = colors.get(node.get("group") or "")
    if shape in ("start", "end", "round"):
        fill, stroke = p.tint(color or p.accent, 0.18), color or p.accent
    elif color:
        fill, stroke = p.tint(color, 0.16), color
    else:
        fill, stroke = p.surface, p.border
    x, y = cx - w / 2, cy - h / 2
    if shape == "diamond":
        c.polygon([(cx, y), (x + w, cy), (cx, y + h), (x, cy)], fill=fill, stroke=color or p.warn, sw=1.5)
    elif shape == "circle":
        c.circle(cx, cy, w / 2, fill=fill, stroke=stroke, sw=1.5)
    elif shape in ("start", "end", "round"):
        c.rect(x, y, w, h, fill=fill, stroke=stroke, sw=1.5, r=h / 2)
    elif shape == "note":
        c.rect(x, y, w, h, fill=p.tint(p.warn, 0.12), stroke=p.warn, sw=1, r=4, dash=(4, 3))
    else:
        c.rect(x, y, w, h, fill=fill, stroke=stroke, sw=1.5, r=8)
    lh, dlh = T.line_height(NODE_SIZE, 1.3), T.line_height(EDGE_SIZE, 1.3)
    total = lh * len(lines) + dlh * len(detail)
    ty = cy - total / 2
    ty = c.lines(cx, ty, lines, NODE_SIZE, p.text, 600 if shape != "note" else 400, "middle", lh=lh)
    if detail:
        c.lines(cx, ty, detail, EDGE_SIZE, p.text2, 400, "middle", lh=dlh)


def _layers(ids: List[str], edges: List[Tuple[str, str]]) -> Tuple[Dict[str, int], set]:
    """Longest-path layering after DFS cycle breaking. Returns (layer, reversed edge indexes)."""
    out = defaultdict(list)
    for i, (a, b) in enumerate(edges):
        out[a].append((b, i))
    state: Dict[str, int] = {}
    reversed_edges = set()

    def dfs(start: str):
        stack = [(start, iter(out[start]))]
        state[start] = 1
        while stack:
            v, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[v] = 2
                stack.pop()
                continue
            w, i = nxt
            if state.get(w) == 1:
                reversed_edges.add(i)
            elif w not in state:
                state[w] = 1
                stack.append((w, iter(out[w])))

    indeg = defaultdict(int)
    for a, b in edges:
        indeg[b] += 1
    for v in [v for v in ids if indeg[v] == 0] + ids:
        if v not in state:
            dfs(v)
    dag = [((b, a) if i in reversed_edges else (a, b)) for i, (a, b) in enumerate(edges) if a != b]
    preds = defaultdict(list)
    for a, b in dag:
        preds[b].append(a)
    layer: Dict[str, int] = {}

    def depth(v: str, seen=()) -> int:
        if v in layer:
            return layer[v]
        stack = [v]
        while stack:
            u = stack[-1]
            if u in layer:
                stack.pop()
                continue
            pending = [q for q in preds[u] if q not in layer]
            if pending:
                stack.extend(pending)
                continue
            stack.pop()
            layer[u] = max((layer[q] + 1 for q in preds[u]), default=0)
        return layer[v]

    for v in ids:
        depth(v)
    return layer, reversed_edges


def _crossings(order: List[List[str]], links: Dict[str, List[str]]) -> int:
    total = 0
    for li in range(len(order) - 1):
        pos = {v: i for i, v in enumerate(order[li + 1])}
        pairs = [(i, pos[w]) for i, v in enumerate(order[li]) for w in links.get(v, []) if w in pos]
        for a in range(len(pairs)):
            for b in range(a + 1, len(pairs)):
                if (pairs[a][0] - pairs[b][0]) * (pairs[a][1] - pairs[b][1]) < 0:
                    total += 1
    return total


def _project(want: List[float], widths: List[float], sep: float) -> List[float]:
    """Least-squares positions near ``want``, keeping order and ``sep`` gap (pool-adjacent-violators)."""
    blocks: List[List] = []
    for i, w in enumerate(want):
        blk = [i, [0.0], w, 1]
        while blocks:
            prev = blocks[-1]
            last = prev[0] + len(prev[1]) - 1
            gap = (widths[last] + widths[blk[0]]) / 2 + sep
            prev_pos = prev[2] / prev[3]
            cur_pos = blk[2] / blk[3]
            if prev_pos + prev[1][-1] + gap <= cur_pos:
                break
            shift = prev[1][-1] + gap
            blocks.pop()
            blk = [prev[0], prev[1] + [o + shift for o in blk[1]],
                   prev[2] + blk[2] - shift * blk[3], prev[3] + blk[3]]
        blocks.append(blk)
    out: List[float] = []
    for first, offsets, total, count in blocks:
        base = total / count
        out.extend(base + o for o in offsets)
    return out


def render_flowchart(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    lr = d.get("direction", "TB") == "LR"
    nodes = {n["id"]: n for n in d["nodes"]}
    ids = list(nodes)
    edges = [e for e in d["edges"] if e["from"] in nodes and e["to"] in nodes]
    pairs = [(e["from"], e["to"]) for e in edges]
    layer, rev = _layers(ids, pairs)
    colors = _group_colors(ctx, [n.get("group") or "" for n in d["nodes"]])
    max_node_w = 240 if lr else 210
    boxes = {v: _node_box(ctx, nodes[v], max_node_w) for v in ids}

    links: Dict[str, List[str]] = defaultdict(list)
    chains: List[List[str]] = []
    dummy_ix = 0
    for i, (a, b) in enumerate(pairs):
        if a == b:
            chains.append([a])
            continue
        u, v = (b, a) if i in rev else (a, b)
        chain = [u]
        for _l in range(layer[u] + 1, layer[v]):
            dummy = f"\x00d{dummy_ix}"
            dummy_ix += 1
            layer[dummy] = _l
            chain.append(dummy)
        chain.append(v)
        for x, y in zip(chain, chain[1:]):
            links[x].append(y)
        chains.append(chain)
    nlayers = max(layer.values()) + 1 if layer else 1
    order: List[List[str]] = [[] for _ in range(nlayers)]
    for v in ids + [k for k in layer if k.startswith("\x00")]:
        order[layer[v]].append(v)
    up: Dict[str, List[str]] = defaultdict(list)
    for a, bs in links.items():
        for b in bs:
            up[b].append(a)

    best = [list(l) for l in order]
    best_x = _crossings(order, links)
    for it in range(12):
        rng = range(1, nlayers) if it % 2 == 0 else range(nlayers - 2, -1, -1)
        for li in rng:
            ref = order[li - 1] if it % 2 == 0 else order[li + 1]
            pos = {v: i for i, v in enumerate(ref)}
            nb = up if it % 2 == 0 else links

            cur = {v: i for i, v in enumerate(order[li])}

            def bc(v, cur=cur):
                ps = [pos[w] for w in nb.get(v, []) if w in pos]
                return sum(ps) / len(ps) if ps else cur[v]
            order[li].sort(key=bc)
        cx_ = _crossings(order, links)
        if cx_ < best_x:
            best, best_x = [list(l) for l in order], cx_
    order = best

    def breadth(v):
        if v.startswith("\x00"):
            return 18
        w, h = boxes[v][0], boxes[v][1]
        return h if lr else w

    def depth_ext(v):
        if v.startswith("\x00"):
            return 0
        w, h = boxes[v][0], boxes[v][1]
        return w if lr else h

    sep = SPACE["xl"] if not lr else SPACE["l"]
    pos: Dict[str, float] = {}
    for l in order:
        total = sum(breadth(v) for v in l) + sep * (len(l) - 1)
        x = -total / 2
        for v in l:
            pos[v] = x + breadth(v) / 2
            x += breadth(v) + sep

    def pull(v: str, others: List[str]) -> Optional[float]:
        """Weighted neighbour mean; dummies pull less so long edges bend."""
        num = den = 0.0
        for w in others:
            wt = 1.0
            if w.startswith("\x00") and not v.startswith("\x00"):
                wt = 0.35
            elif v.startswith("\x00"):
                wt = 1.5
            num += pos[w] * wt
            den += wt
        return num / den if den else None

    for it in range(16):
        down = it % 2 == 0
        seq = range(1, nlayers) if down else range(nlayers - 2, -1, -1)
        for li in seq:
            l = order[li]
            nb = up if down else links
            want = []
            for v in l:
                w = pull(v, nb.get(v, []))
                want.append(pos[v] if w is None else w)
            for v, x in zip(l, _project(want, [breadth(v) for v in l], sep)):
                pos[v] = x
    lo = min(pos[v] - breadth(v) / 2 for v in pos)
    hi = max(pos[v] + breadth(v) / 2 for v in pos)
    has_labels = any(e.get("label") for e in edges)
    gap = (80 if has_labels else 56) if not lr else (112 if has_labels else 72)
    layer_ext = [max([depth_ext(v) for v in l] + [0]) for l in order]
    layer_pos, acc = [], 0.0
    for ext in layer_ext:
        layer_pos.append(acc + ext / 2)
        acc += ext + gap
    total_depth = acc - gap
    total_breadth = hi - lo
    if lr:
        _grow(ctx, total_depth)
        content_w, content_h = total_depth, total_breadth
    else:
        _grow(ctx, total_breadth)
        content_w, content_h = total_breadth, total_depth
    off_x = ctx.x0 + max(0.0, (ctx.width - content_w) / 2)
    off_y = ctx.y

    def xy(v) -> Tuple[float, float]:
        a = pos[v] - lo
        b = layer_pos[layer[v]]
        return (off_x + b, off_y + a) if lr else (off_x + a, off_y + b)

    def side_ports(v, others: List[str], outgoing: bool) -> Dict[str, float]:
        if not others or v.startswith("\x00"):
            return {o: 0.0 for o in others}
        span = (boxes[v][1] if lr else boxes[v][0]) * 0.6
        srt = sorted(others, key=lambda o: pos[o])
        n = len(srt)
        return {o: (span * ((i + 0.5) / n - 0.5) if n > 1 else 0.0) for i, o in enumerate(srt)}

    out_port = {v: side_ports(v, links.get(v, []), True) for v in list(pos)}
    in_port = {v: side_ports(v, up.get(v, []), False) for v in list(pos)}

    def anchor(v, other, outgoing) -> Tuple[float, float]:
        x, y = xy(v)
        if v.startswith("\x00"):
            return x, y
        w, h = boxes[v][0], boxes[v][1]
        off = (out_port if outgoing else in_port)[v].get(other, 0.0)
        shape = nodes[v].get("shape") or "box"
        if shape in ("diamond", "circle"):
            off = 0.0
        if lr:
            return (x + w / 2, y + off) if outgoing else (x - w / 2, y + off)
        return (x + off, y + h / 2) if outgoing else (x + off, y - h / 2)

    edge_layer_start = len(c.shapes)
    label_jobs = []
    for e, chain, i in zip(edges, chains, range(len(edges))):
        with part(c, "edge", i, step=layer[e["from"]] + 0.5):
            dash = (6, 5) if e.get("style") == "dashed" else None
            color = p.muted
            if len(chain) == 1:
                v = chain[0]
                x, y = xy(v)
                w, h = boxes[v][0], boxes[v][1]
                sx, sy = x + w / 2, y - h / 4
                tx, ty = x + w / 2, y + h / 4
                c.bezier((sx, sy), (sx + 46, sy - 18), (tx + 46, ty + 18), (tx + 3, ty), color, 1.6, dash)
                c.arrow_head((tx + 1, ty), (tx + 30, ty + 10), 9, color)
                if e.get("label"):
                    label_jobs.append(([(x + w / 2 + 44, y)], e["label"], i))
                continue
            pts = [anchor(chain[0], chain[1], True)]
            for k in chain[1:-1]:
                pts.append(xy(k))
            pts.append(anchor(chain[-1], chain[-2], False))
            if i in rev:
                pts = list(reversed(pts))
            tip = pts[-1]
            ax = 0 if lr else 1
            sign = 1.0 if (tip[ax] - pts[-2][ax]) >= 0 else -1.0
            end = list(tip)
            end[ax] -= sign * 7
            segs = []
            path = pts[:-1] + [tuple(end)]
            for p1, p2 in zip(path, path[1:]):
                if lr:
                    half = (p2[0] - p1[0]) / 2
                    segs.append((p1, (p1[0] + half, p1[1]), (p2[0] - half, p2[1]), p2))
                else:
                    half = (p2[1] - p1[1]) / 2
                    segs.append((p1, (p1[0], p1[1] + half), (p2[0], p2[1] - half), p2))
            c.shapes.append(Shape("bezier", dict(segs=segs, stroke=color, sw=1.6, dash=dash)))
            back = list(tip)
            back[ax] -= sign * 12
            c.arrow_head(tip, tuple(back), 10, color)
            if e.get("label"):
                mids = [((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2) for a_, b_ in zip(pts, pts[1:])]
                m = (len(mids) - 1) // 2
                order_ = sorted(range(len(mids)), key=lambda k: abs(k - m))
                label_jobs.append(([mids[k] for k in order_], e["label"], i))
    for v in ids:
        x, y = xy(v)
        w, h, lines, detail = boxes[v]
        with part(c, "node", v, step=layer[v]):
            _draw_node(ctx, x, y, w, h, nodes[v], lines, detail, colors)
    taken = []
    for v in ids:
        x, y = xy(v)
        taken.append((x - boxes[v][0] / 2, y - boxes[v][1] / 2, x + boxes[v][0] / 2, y + boxes[v][1] / 2))
    dropped = 0
    for spots, s, ei in label_jobs:
        with part(c, "edge", ei):
            s = ctx.trunc(s, 180, EDGE_SIZE)
            w2, h2 = ctx.measure(s, EDGE_SIZE) / 2 + 8, EDGE_SIZE / 2 + 6
            for x, y in spots:
                for dy in (0, -h2 * 1.6, h2 * 1.6):
                    box = (x - w2, y + dy - h2, x + w2, y + dy + h2)
                    if not any(box[0] < t[2] and box[2] > t[0] and box[1] < t[3] and box[3] > t[1] for t in taken):
                        taken.append(box)
                        _pill(ctx, x, y + dy, s, EDGE_SIZE, p.text2, p.bg)
                        break
                else:
                    continue
                break
            else:
                dropped += 1
    ctx.y = off_y + content_h
    if colors:
        ctx.y += SPACE["l"]
        _legend(ctx, list(colors.items()))
    return f"{dropped} edge label{'s' if dropped != 1 else ''} hidden to avoid overlaps." if dropped else ""


def _legend(ctx: Ctx, items: List[Tuple[str, str]], swatch: str = "square"):
    """Wrapping one-row legend: swatch + label."""
    c, p = ctx.canvas, ctx.p
    size = TYPE["small"]
    lh = T.line_height(size)
    x, y = ctx.x0, ctx.y
    for label, color in items:
        label = ctx.trunc(label, 260, size)
        w = 12 + SPACE["s"] + ctx.measure(label, size) + SPACE["l"]
        if x + w > ctx.x0 + ctx.width and x > ctx.x0:
            x, y = ctx.x0, y + lh + SPACE["xs"]
        if swatch == "line":
            c.line(x, y + lh / 2, x + 14, y + lh / 2, color, 3, cap="round")
        elif swatch == "dot":
            c.circle(x + 6, y + lh / 2, 5, fill=color)
        else:
            c.rect(x, y + lh / 2 - 6, 12, 12, fill=color, r=3)
        c.text(x + 12 + SPACE["s"] + (2 if swatch == "line" else 0), baseline(y, lh, size), label, size, p.text2)
        x += w
    ctx.y = y + lh


def render_sequence(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    parts: List[str] = list(d["participants"])
    for m in d["messages"]:
        for key in ("from", "to"):
            if m.get(key) and m[key] not in parts:
                parts.append(m[key])
        for o in m.get("over") or []:
            if o not in parts:
                parts.append(o)
    n = len(parts)
    min_col = 170
    _grow(ctx, n * min_col)
    col = ctx.width / n
    xs = {name: ctx.x0 + col * i + col / 2 for i, name in enumerate(parts)}
    box_w = min(col - SPACE["m"], 220)
    head_lines = {name: ctx.wrap(name, box_w - 2 * SPACE["s"], NODE_SIZE, 600, 2) for name in parts}
    head_h = max(len(v) for v in head_lines.values()) * T.line_height(NODE_SIZE, 1.3) + 2 * SPACE["m"] - 4
    top = ctx.y
    life_start = len(c.shapes)
    y = top + head_h + SPACE["l"]
    numbered = bool(d.get("numbered"))
    num = 0
    for mi, m in enumerate(d["messages"]):
        with part(c, "item" if m.get("note") else "message", mi, step=mi + 1):
            if m.get("note"):
                over = [o for o in (m.get("over") or [m.get("from") or parts[0]]) if o in xs]
                x1 = min(xs[o] for o in over) - col * 0.42
                x2 = max(xs[o] for o in over) + col * 0.42
                lines = ctx.wrap(m["note"], x2 - x1 - 2 * SPACE["m"], EDGE_SIZE + 1, 400, 4)
                h = len(lines) * T.line_height(EDGE_SIZE + 1) + 2 * SPACE["s"]
                c.rect(x1, y, x2 - x1, h, fill=p.tint(p.warn, 0.12), stroke=p.warn, sw=1, r=4)
                c.lines((x1 + x2) / 2, y + SPACE["s"], lines, EDGE_SIZE + 1, p.text, 400, "middle")
                y += h + SPACE["l"]
                continue
            a, b = m["from"], m["to"]
            style = m.get("style") or "sync"
            dash = (6, 5) if style == "reply" else None
            label = m.get("text", "")
            if numbered:
                num += 1
            xa, xb = xs[a], xs[b]
            size = EDGE_SIZE + 1
            span = abs(xb - xa) - 2 * SPACE["s"] if a != b else col * 0.9
            if numbered and label:
                label = f"{num}. {label}"
            lines = ctx.wrap(label, max(span, 120), size, 400, 3) if label else []
            lh = T.line_height(size)
            text_h = lh * len(lines)
            if a == b:
                c.lines(xa + 12, y, lines, size, p.text2, 400, "start")
                ly = y + text_h + 6
                c.polyline([(xa, ly), (xa + 44, ly), (xa + 44, ly + 26), (xa + 8, ly + 26)], p.muted, 1.6, dash)
                c.arrow_head((xa + 1, ly + 26), (xa + 40, ly + 26), 9, p.muted)
                y = ly + 26 + SPACE["l"]
                continue
            mid = (xa + xb) / 2
            c.lines(mid, y, lines, size, p.text2, 400, "middle")
            ay = y + text_h + 6
            direction = 1 if xb > xa else -1
            tip = (xb - direction * 2, ay)
            end = (xb - direction * 9, ay)
            c.line(xa, ay, end[0], ay, p.text2 if style != "reply" else p.muted, 1.6, dash)
            if style == "async":
                c.polyline([(tip[0] - direction * 10, ay - 6), tip, (tip[0] - direction * 10, ay + 6)],
                           p.text2, 1.6, cap="round")
            else:
                c.arrow_head(tip, (xa, ay), 10, p.text2 if style != "reply" else p.muted)
            y = ay + SPACE["l"]
    bottom = y
    under = []
    for name in parts:
        x = xs[name]
        under.append(tag(Shape("polyline", dict(points=[(x, top + head_h), (x, bottom)], stroke=p.border, sw=1.5,
                                                dash=(5, 5), cap="butt")), f"node:{name}"))
    c.shapes[life_start:life_start] = under
    for name in parts:
        x = xs[name]
        with part(c, "node", name, step=0):
            c.rect(x - box_w / 2, top, box_w, head_h, fill=p.surface, stroke=p.accent, sw=1.5, r=8)
            c.lines(x, top + SPACE["m"] - 2, head_lines[name], NODE_SIZE, p.text, 600, "middle",
                    lh=T.line_height(NODE_SIZE, 1.3))
    ctx.y = bottom
    return ""


def _count(node: Dict) -> int:
    return 1 + sum(_count(ch) for ch in node.get("children") or [])


def _leaves(node: Dict) -> int:
    kids = node.get("children") or []
    return 1 if not kids else sum(_leaves(k) for k in kids)


def render_mindmap(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    root = d["root"]
    branches = list(root.get("children") or [])
    right: List[Dict] = []
    left: List[Dict] = []
    total = sum(_leaves(b) for b in branches)
    acc = 0
    for b in branches:
        (right if acc < total / 2 or len(branches) <= 2 else left).append(b)
        acc += _leaves(b)
    if not left and len(right) > 2:
        left = right[len(right) // 2:]
        right = right[:len(right) // 2]
    colors = {id(b): p.s(i) for i, b in enumerate(branches)}
    level_w = [0, 210, 190, 170]
    size_for = {1: TYPE["body"], 2: TYPE["small"], 3: EDGE_SIZE}
    row_gap = SPACE["s"]

    def measure_tree(node, level):
        size = size_for.get(level, EDGE_SIZE)
        lines = ctx.wrap(node["label"], level_w[min(level, 3)] - 24, size, 600 if level == 1 else 400, 2)
        node["_lines"], node["_size"] = lines, size
        node["_h"] = T.block_height(len(lines), size, 1.3) + (16 if level == 1 else 8)
        kids = node.get("children") or []
        if level >= 3:
            kids = []
            node["children"] = []
        sub = sum(measure_tree(k, level + 1) for k in kids) + row_gap * max(0, len(kids) - 1)
        node["_sub"] = max(node["_h"], sub)
        return node["_sub"]

    for b in branches:
        measure_tree(b, 1)
    side_h = lambda side: sum(b["_sub"] for b in side) + SPACE["l"] * max(0, len(side) - 1)
    height = max(side_h(right), side_h(left), 80)
    root_lines = ctx.wrap(root["label"], 220, TYPE["h3"], 600, 3)
    rw = max(ctx.measure(l, TYPE["h3"], 600) for l in root_lines) + 2 * SPACE["l"]
    rh = T.block_height(len(root_lines), TYPE["h3"], 1.3) + 2 * SPACE["m"]
    def node_w(node, level):
        return max(ctx.measure(l, node["_size"], 600 if level == 1 else 400) for l in node["_lines"]) + (
            2 * SPACE["m"] if level == 1 else 10)

    def extent(node, level):
        kids = node.get("children") or []
        return 40 + node_w(node, level) + max((extent(k, level + 1) for k in kids), default=0)

    ext_r = max((extent(b, 1) for b in right), default=0)
    ext_l = max((extent(b, 1) for b in left), default=0)
    needed = ext_l + rw + ext_r
    _grow(ctx, needed)
    cx = ctx.x0 + (ctx.width - needed) / 2 + ext_l + rw / 2
    top = ctx.y
    cy = top + height / 2
    edge_start = len(c.shapes)
    node_jobs = []

    def place(node, level, x_parent, y_top, direction, color, parent_anchor):
        y_mid = y_top + node["_sub"] / 2
        gap = 40
        w = node_w(node, level)
        x_near = x_parent + direction * gap
        x_far = x_near + direction * w
        px, py = parent_anchor
        mx = (px + x_near) / 2
        with part(c, "edge", id(node), step=level - 0.5):
            c.bezier((px, py), (mx, py), (mx, y_mid), (x_near, y_mid), color, 2.4 if level == 1 else 1.6)
        node_jobs.append((node, level, min(x_near, x_far), y_mid, w, color, direction))
        kids = node.get("children") or []
        ky = y_mid - (sum(k["_sub"] for k in kids) + row_gap * max(0, len(kids) - 1)) / 2
        anchor_x = x_far
        for k in kids:
            place(k, level + 1, anchor_x, ky, direction, color, (anchor_x, y_mid))
            ky += k["_sub"] + row_gap

    for side, direction in ((right, 1), (left, -1)):
        y = cy - side_h(side) / 2
        for b in side:
            place(b, 1, cx + direction * rw / 2, y, direction, colors[id(b)], (cx + direction * rw / 2, cy))
            y += b["_sub"] + SPACE["l"]
    for node, level, x, y_mid, w, color, direction in node_jobs:
        h = node["_h"]
        with part(c, "node", id(node), step=level):
            if level == 1:
                c.rect(x, y_mid - h / 2, w, h, fill=p.tint(color, 0.18), stroke=color, sw=1.5, r=h / 2)
                c.lines(x + w / 2, y_mid - h / 2 + 8, node["_lines"], node["_size"], p.text, 600, "middle",
                        lh=T.line_height(node["_size"], 1.3))
            else:
                tx = x + (6 if direction == 1 else w - 6)
                anchor = "start" if direction == 1 else "end"
                lh = T.line_height(node["_size"], 1.3)
                c.lines(tx, y_mid - lh * len(node["_lines"]) / 2, node["_lines"], node["_size"],
                        p.text if level == 2 else p.text2, 400, anchor, lh=lh)
    with part(c, "node", "root", step=0):
        c.rect(cx - rw / 2, cy - rh / 2, rw, rh, fill=p.accent, r=rh / 2 if len(root_lines) == 1 else 14)
        c.lines(cx, cy - rh / 2 + SPACE["m"], root_lines, TYPE["h3"], p.ink_on(p.accent), 600, "middle",
                lh=T.line_height(TYPE["h3"], 1.3))
    ctx.y = top + height
    return ""


def render_tree(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    root = d["root"]
    hgap, vgap = SPACE["m"], 56
    title_size, sub_size = NODE_SIZE, EDGE_SIZE
    node_w, stack_min = 200, 4

    def prep(node, depth):
        lines = ctx.wrap(node["label"], node_w - 2 * SPACE["m"], title_size, 600, 2)
        sub = ctx.wrap(node.get("detail", ""), node_w - 2 * SPACE["m"], sub_size, 400, 2) if node.get("detail") else []
        node["_lines"], node["_sub_lines"] = lines, sub
        node["_h"] = T.block_height(len(lines), title_size, 1.3) + T.block_height(len(sub), sub_size, 1.3) + 2 * SPACE["m"] + 3
        node["_depth"] = depth
        kids = node.get("children") or []
        for k in kids:
            prep(k, depth + 1)
        node["_stack"] = len(kids) >= stack_min and all(not (k.get("children")) for k in kids)
        if node["_stack"]:
            inner = node_w - 24 - 2 * SPACE["m"]
            for k in kids:
                k["_lines"] = ctx.wrap(k["label"], inner, title_size, 600, 2)
                k["_sub_lines"] = ctx.wrap(k.get("detail", ""), inner, sub_size, 400, 2) if k.get("detail") else []
                k["_h"] = (T.block_height(len(k["_lines"]), title_size, 1.3)
                           + T.block_height(len(k["_sub_lines"]), sub_size, 1.3) + 2 * SPACE["m"] + 3)

    def width(node) -> float:
        kids = node.get("children") or []
        if not kids:
            node["_w"] = node_w
        elif node["_stack"]:
            node["_w"] = node_w
        else:
            node["_w"] = max(node_w, sum(width(k) for k in kids) + hgap * (len(kids) - 1))
        return node["_w"]

    for node_w, stack_min in ((200, 4), (180, 3), (160, 2), (140, 2), (130, 1)):
        prep(root, 0)
        total = width(root)
        if total <= MAX_WIDTH - 2 * PAD:
            break
    _grow(ctx, total)
    x0 = ctx.x0 + max(0.0, (ctx.width - total) / 2)
    top = ctx.y
    depth_h: Dict[int, float] = defaultdict(float)

    def heights(node):
        depth_h[node["_depth"]] = max(depth_h[node["_depth"]], node["_h"])
        if not node["_stack"]:
            for k in node.get("children") or []:
                heights(k)

    heights(root)
    depth_y = {}
    acc = top
    for dpt in sorted(depth_h):
        depth_y[dpt] = acc
        acc += depth_h[dpt] + vgap
    bottom = [top]
    edge_start = len(c.shapes)
    jobs = []

    def place(node, left):
        cx = left + node["_w"] / 2
        y = depth_y[node["_depth"]]
        h = depth_h[node["_depth"]]
        jobs.append((node, cx - node_w / 2, y, node_w, h))
        kids = node.get("children") or []
        if not kids:
            bottom.append(y + h)
            return
        if node["_stack"]:
            ky = y + h + SPACE["l"]
            kx = left + 24
            trunk_x = left + 12
            for k in kids:
                kh = k["_h"]
                jobs.append((k, kx, ky, node_w - 24, kh))
                with part(c, "edge", id(k), step=node["_depth"] + 0.5):
                    c.polyline([(trunk_x, y + h), (trunk_x, ky + kh / 2), (kx, ky + kh / 2)], p.border, 1.5)
                ky += kh + SPACE["s"]
            bottom.append(ky - SPACE["s"])
            return
        mid_y = y + h + vgap / 2
        kx = left
        child_centers = []
        for k in kids:
            child_centers.append(kx + k["_w"] / 2)
            place(k, kx)
            kx += k["_w"] + hgap
        with part(c, "bus", id(node), step=node["_depth"] + 0.4):
            c.line(cx, y + h, cx, mid_y, p.border, 1.5)
            if len(child_centers) > 1:
                c.line(child_centers[0], mid_y, child_centers[-1], mid_y, p.border, 1.5)
        for k, kc in zip(kids, child_centers):
            with part(c, "edge", id(k), step=node["_depth"] + 0.5):
                c.shapes.append(Shape("polyline", dict(
                    points=[(cx, y + h), (cx, mid_y), (kc, mid_y), (kc, depth_y[node["_depth"] + 1])],
                    stroke=p.border, sw=1.5, dash=None, cap="butt")))

    place(root, x0)
    for node, x, y, w, h in jobs:
        color = p.accent if node["_depth"] == 0 else p.s(min(node["_depth"] - 1, 7))
        with part(c, "node", id(node), step=node["_depth"]):
            c.rect(x, y, w, h, fill=p.surface, stroke=p.border, sw=1, r=8)
            c.rect(x, y, w, 4, fill=color, r=4, corners=(True, True, False, False))
            ty = y + SPACE["m"] + 2
            ty = c.lines(x + w / 2, ty, node["_lines"], title_size, p.text, 600, "middle",
                         lh=T.line_height(title_size, 1.3))
            if node["_sub_lines"]:
                c.lines(x + w / 2, ty, node["_sub_lines"], sub_size, p.muted, 400, "middle",
                        lh=T.line_height(sub_size, 1.3))
    ctx.y = max(bottom)
    return ""


def render_network(ctx: Ctx, d: Dict) -> str:
    c, p = ctx.canvas, ctx.p
    nodes = d["nodes"]
    ids = [n["id"] for n in nodes]
    index = {v: i for i, v in enumerate(ids)}
    edges = [(index[e["from"]], index[e["to"]], e) for e in d["edges"] if e["from"] in index and e["to"] in index]
    n = len(ids)
    deg = [0] * n
    for a, b, _e in edges:
        deg[a] += 1
        deg[b] += 1
    W = ctx.width
    H = max(360.0, min(820.0, W * (0.32 + 0.008 * n)))
    pos = [[math.cos(2 * math.pi * i / n) * W / 4, math.sin(2 * math.pi * i / n) * H / 4] for i in range(n)]
    area = W * H
    k = math.sqrt(area / max(1, n)) * 0.75
    temp = W / 8
    for it in range(400):
        disp = [[0.0, 0.0] for _ in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                dx = pos[i][0] - pos[j][0]
                dy = pos[i][1] - pos[j][1]
                dist = math.hypot(dx, dy) or 0.01
                f = k * k / dist
                disp[i][0] += dx / dist * f
                disp[i][1] += dy / dist * f
                disp[j][0] -= dx / dist * f
                disp[j][1] -= dy / dist * f
        for a, b, _e in edges:
            dx = pos[a][0] - pos[b][0]
            dy = pos[a][1] - pos[b][1]
            dist = math.hypot(dx, dy) or 0.01
            f = dist * dist / k
            disp[a][0] -= dx / dist * f
            disp[a][1] -= dy / dist * f
            disp[b][0] += dx / dist * f
            disp[b][1] += dy / dist * f
        for i in range(n):
            disp[i][0] -= pos[i][0] * 0.02 * k / 10
            disp[i][1] -= pos[i][1] * 0.02 * k / 10
            dl = math.hypot(*disp[i]) or 0.01
            step = min(dl, temp)
            pos[i][0] += disp[i][0] / dl * step
            pos[i][1] += disp[i][1] / dl * step
        temp = max(1.0, temp * 0.985)
    label_size = TYPE["small"]
    labels = [ctx.trunc(nd["label"], 200, label_size, 600) for nd in nodes]
    maxdeg = max(deg) if deg else 1
    bw = [ctx.measure(l, label_size, 600) + 2 * SPACE["m"] + 14 for l in labels]
    bh = [label_size + 2 * SPACE["s"] + 4] * n
    xs = [q[0] for q in pos]
    ys = [q[1] for q in pos]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    mx = max(bw) / 2 + 2
    my = bh[0] / 2 + 2
    sx = (W - 2 * mx) / ((maxx - minx) or 1)
    sy = (H - 2 * my) / ((maxy - miny) or 1)
    top = ctx.y
    P = [[ctx.x0 + mx + (q[0] - minx) * sx, top + my + (q[1] - miny) * sy] for q in pos]
    margin = SPACE["l"]
    for _ in range(80):
        moved = False
        for i in range(n):
            for j in range(i + 1, n):
                ox = (bw[i] + bw[j]) / 2 + margin - abs(P[i][0] - P[j][0])
                oy = (bh[i] + bh[j]) / 2 + margin - abs(P[i][1] - P[j][1])
                if ox > 0 and oy > 0:
                    moved = True
                    if ox / (bw[i] + bw[j]) < oy / (bh[i] + bh[j]):
                        sgn = 1 if P[i][0] >= P[j][0] else -1
                        P[i][0] += sgn * ox / 2
                        P[j][0] -= sgn * ox / 2
                    else:
                        sgn = 1 if P[i][1] >= P[j][1] else -1
                        P[i][1] += sgn * oy / 2
                        P[j][1] -= sgn * oy / 2
        for i in range(n):
            P[i][0] = min(max(P[i][0], ctx.x0 + bw[i] / 2), ctx.x0 + W - bw[i] / 2)
            P[i][1] = max(P[i][1], top + bh[i] / 2)
        if not moved:
            break
    H = max(H, max(P[i][1] + bh[i] / 2 for i in range(n)) - top)
    colors = _group_colors(ctx, [nd.get("group") or "" for nd in nodes])
    directed = bool(d.get("directed"))

    def clip(i, dx, dy):
        hw, hh = bw[i] / 2 + 2, bh[i] / 2 + 2
        t = min(hw / abs(dx) if dx else 1e9, hh / abs(dy) if dy else 1e9)
        return P[i][0] + dx * t, P[i][1] + dy * t

    hops = {max(range(n), key=lambda i: (deg[i], -i)): 0} if n else {}
    frontier = list(hops)
    while frontier:
        nxt = []
        for u in frontier:
            for a, b, _e in edges:
                for x_, y_ in ((a, b), (b, a)):
                    if x_ == u and y_ not in hops:
                        hops[y_] = hops[u] + 1
                        nxt.append(y_)
        frontier = nxt
    far = max(hops.values(), default=0) + 1
    hop = lambda i: hops.get(i, far)  # noqa: E731
    for ei, (a, b, e) in enumerate(edges):
        with part(c, "edge", ei, step=min(hop(a), hop(b)) + 0.5):
            dx, dy = P[b][0] - P[a][0], P[b][1] - P[a][1]
            if not dx and not dy:
                continue
            x1, y1 = clip(a, dx, dy)
            x2, y2 = clip(b, -dx, -dy)
            dl = math.hypot(x2 - x1, y2 - y1) or 1
            wgt = float(e.get("weight") or 1)
            sw = 1.4 + min(3.0, max(0.0, wgt - 1) * 0.6)
            dash = (6, 5) if e.get("style") == "dashed" else None
            if directed:
                c.line(x1, y1, x2 - (x2 - x1) / dl * 7, y2 - (y2 - y1) / dl * 7, p.muted, sw, dash)
                c.arrow_head((x2, y2), (x1, y1), 10, p.muted)
            else:
                c.line(x1, y1, x2, y2, p.muted, sw, dash)
    for ei, (a, b, e) in enumerate(edges):
        if e.get("label"):
            with part(c, "edge", ei):
                _pill(ctx, (P[a][0] + P[b][0]) / 2, (P[a][1] + P[b][1]) / 2, ctx.trunc(e["label"], 150, EDGE_SIZE),
                      EDGE_SIZE, p.text2, p.bg)
    for i, nd in enumerate(nodes):
        x, y = P[i]
        color = colors.get(nd.get("group") or "", p.accent)
        hub = maxdeg > 2 and deg[i] == maxdeg
        with part(c, "node", i, step=hop(i)):
            c.rect(x - bw[i] / 2, y - bh[i] / 2, bw[i], bh[i], fill=p.tint(color, 0.16), stroke=color,
                   sw=2.2 if hub else 1.4, r=bh[i] / 2)
            c.circle(x - bw[i] / 2 + SPACE["m"] + 3, y, 4, fill=color)
            c.text(x - bw[i] / 2 + SPACE["m"] + 14, y + label_size * 0.35, labels[i], label_size, p.text, 600)
    ctx.y = top + H
    if colors:
        ctx.y += SPACE["l"]
        _legend(ctx, list(colors.items()), "dot")
    return ""
