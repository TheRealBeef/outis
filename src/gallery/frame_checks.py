"""Cheap pixel checks on imported frames (visual-tool from_workspace).

Two notes, no text parsing: frame 0 that shows next to nothing (a scene that starts by drawing from nothing), and
lettering too small to read at 1080p (glyph-sized blobs measured on the busiest frame).
"""
from __future__ import annotations

from typing import List, Sequence

from src import constants as c


def _mask(img):
    """Ink mask at the check height: alpha when the frame has any, else pixels away from the border colour."""
    import numpy as np
    im = img.convert("RGBA")
    side = int(c.VISUAL_IMPORT_CHECK_HEIGHT)
    if im.height > side:
        im = im.resize((max(1, round(im.width * side / im.height)), side))
    a = np.asarray(im).astype(np.int16)
    if int(a[..., 3].min()) < 255:
        return a[..., 3] > 24
    edge = np.concatenate([a[0, :, :3], a[-1, :, :3], a[:, 0, :3], a[:, -1, :3]])
    bg = np.median(edge, axis=0)
    return np.abs(a[..., :3] - bg).max(axis=2) > 24


def ink(img) -> float:
    """Share of the frame that is drawn (0..1)."""
    return float(_mask(img).mean())


def _boxes(mask) -> List[tuple]:
    """Connected blobs (8-way) of a boolean mask -> [(top, left, height, width, pixels)], by run-length union-find."""
    import numpy as np
    h = mask.shape[0]
    parent: List[int] = []

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    runs = []
    prev: List[int] = []
    for y in range(h):
        row = mask[y]
        if not row.any():
            prev = []
            continue
        d = np.diff(np.concatenate(([0], row.view(np.int8), [0])))
        starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        cur = []
        j = 0
        for x0, x1 in zip(starts.tolist(), ends.tolist()):
            k = len(runs)
            runs.append((y, x0, x1))
            parent.append(k)
            cur.append(k)
            while j < len(prev) and runs[prev[j]][2] < x0:
                j += 1
            t = j
            while t < len(prev) and runs[prev[t]][1] <= x1:
                a, b = find(k), find(prev[t])
                if a != b:
                    parent[a] = b
                t += 1
        prev = cur
    box = {}
    for k, (y, x0, x1) in enumerate(runs):
        r = find(k)
        b = box.get(r)
        if b is None:
            box[r] = [y, y, x0, x1, x1 - x0]
        else:
            b[0] = min(b[0], y)
            b[1] = max(b[1], y)
            b[2] = min(b[2], x0)
            b[3] = max(b[3], x1)
            b[4] += x1 - x0
    return [(b[0], b[2], b[1] - b[0] + 1, b[3] - b[2], b[4]) for b in box.values()]


def glyph_heights(img) -> List[float]:
    """Heights (share of the frame height) of the letter-sized blobs: not lines, not filled dots, not shapes.
    Tiny blobs count only inside a text line (a similar-height neighbour beside them in the same row): grid ends
    cut by a background rectangle, frame-corner specks and lone dots are not lettering."""
    mask = _mask(img)
    fh = mask.shape[0]
    if mask.mean() > c.VISUAL_IMPORT_TEXT_MAX_INK:
        return []
    cand = []
    for y, x, h, w, px in _boxes(mask):
        share = h / fh
        if not (c.VISUAL_IMPORT_GLYPH_MIN < share <= c.VISUAL_IMPORT_GLYPH_MAX) or w < 2 or w > 2.5 * h:
            continue
        if 0.12 <= px / float(h * w) <= 0.75:
            cand.append((y, x, h, w))
    tiny_h = c.VISUAL_IMPORT_TINY_TEXT * fh
    ratio, gap = c.VISUAL_IMPORT_LINE_HEIGHT_RATIO, c.VISUAL_IMPORT_LINE_GAP

    def in_line(i):
        y, x, h, w = cand[i]
        for j, (y2, x2, h2, w2) in enumerate(cand):
            big = max(h, h2)
            if j == i or min(h, h2) < ratio * big or abs((y + h / 2) - (y2 + h2 / 2)) > big / 2:
                continue
            if max(x2 - (x + w), x - (x2 + w2)) <= gap * big:
                return True
        return False

    return [h / fh for i, (_y, _x, h, _w) in enumerate(cand) if h >= tiny_h or in_line(i)]


def notes(first, samples: Sequence, manim: bool = False) -> List[str]:
    """Notes for an import: ``first`` = frame 0 as shown, ``samples`` = later frames (images) to compare against;
    ``manim`` adds the lettering check (flat vector frames; pixel art would read as letters)."""
    out: List[str] = []
    later = [ink(s) for s in samples]
    peak = max(later) if later else 0.0
    f0 = ink(first)
    if peak > 0 and f0 < c.VISUAL_IMPORT_EMPTY_INK and f0 < c.VISUAL_IMPORT_EMPTY_RATIO * peak:
        out.append(f"frame 0 is nearly empty ({f0 / peak:.0%} of what the scene draws later; it is the poster and "
                   "the first thing seen): start with content on screen, "
                   + ("e.g. self.add(title, axes) before the first play" if manim else "drawn from the first frame")
                   + ", then render again")
    if manim and samples:
        for k in dict.fromkeys((later.index(peak), len(samples) - 1)):
            heights = glyph_heights(samples[k])
            tiny = [v for v in heights if v < c.VISUAL_IMPORT_TINY_TEXT]
            if len(tiny) >= c.VISUAL_IMPORT_TINY_MIN_GLYPHS and len(tiny) >= c.VISUAL_IMPORT_TINY_SHARE * len(heights):
                break
        else:
            return out
        px = round(sorted(tiny)[len(tiny) // 2] * 1080)
        out.append(f"some lettering is tiny (small letters ~{px} px tall at 1080p, {len(tiny)} of {len(heights)} "
                   "letter shapes; aim for 30+): Text font_size >= 32, MathTex at scale >= 1, labels next to what "
                   "they label, then render again")
    return out
