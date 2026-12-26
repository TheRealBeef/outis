"""
Joints come from (best first): the call's own ``joints`` (the agent looked at the picture: L3), a vision model's
structured reply (``vision_joints``), else the silhouette (biped: head / arms / legs from the mask's bands;
quadruped: body, head on the higher-front side, legs from the runs of the lowest band, tail). Each joint snaps into
the mask. Every mask pixel goes to its nearest bone; a child part also keeps a disc round its joint (no gap when
it turns), and with the Gallery mask model installed each part can be refined by SAM inside its box.

Rig coords (C): facing right (a left-facing picture is mirrored), y down, ground y = 0, x = 0 under the body,
scaled so the subject stands ``RIG_HEIGHT`` units tall. Parts: image {ref: atlas, crop, at, w, h}.
"""
from __future__ import annotations

import io
import json
import math
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.gallery.visuals.schema import VisualError

RIG_HEIGHT = 200.0
PARENTS: Dict[str, Dict[str, Optional[str]]] = {
    "biped": {"hips": None, "spine": "hips", "neck": "spine", "head": "neck",
              "arm_upper_l": "spine", "arm_lower_l": "arm_upper_l", "hand_l": "arm_lower_l",
              "arm_upper_r": "spine", "arm_lower_r": "arm_upper_r", "hand_r": "arm_lower_r",
              "leg_upper_l": "hips", "leg_lower_l": "leg_upper_l", "foot_l": "leg_lower_l",
              "leg_upper_r": "hips", "leg_lower_r": "leg_upper_r", "foot_r": "leg_lower_r",
              "tail_1": "hips", "ear_l": "head", "ear_r": "head", "hair": "head"},
    "quadruped": {"hips": None, "chest": "hips", "neck": "chest", "head": "neck", "jaw": "head",
                  "ear_l": "head", "ear_r": "head", "tail_1": "hips", "tail_2": "tail_1", "tail_3": "tail_2",
                  "arm_upper_l": "chest", "arm_lower_l": "arm_upper_l", "hand_l": "arm_lower_l",
                  "arm_upper_r": "chest", "arm_lower_r": "arm_upper_r", "hand_r": "arm_lower_r",
                  "leg_upper_l": "hips", "leg_lower_l": "leg_upper_l", "foot_l": "leg_lower_l",
                  "leg_upper_r": "hips", "leg_lower_r": "leg_upper_r", "foot_r": "leg_lower_r"},
    "bird": {"hips": None, "chest": "hips", "neck": "chest", "head": "neck", "wing_l": "chest",
             "wing_tip_l": "wing_l", "wing_r": "chest", "wing_tip_r": "wing_r", "tail_1": "hips",
             "leg_upper_l": "hips", "leg_lower_l": "leg_upper_l", "leg_upper_r": "hips", "leg_lower_r": "leg_upper_r"},
    "plant": {"stem_1": None, "stem_2": "stem_1", "stem_3": "stem_2", "stem_4": "stem_3", "leaf": "stem_2",
              "bloom": "stem_4"},
    "object": {"root": None},
}
_Z = {"hips": 0, "chest": 2, "spine": 2, "neck": 3, "head": 6, "jaw": 7, "hair": 7, "ear_l": 5, "ear_r": 8,
      "tail_1": -5, "tail_2": -6, "tail_3": -7, "wing_l": -8, "wing_tip_l": -7, "wing_r": 9, "wing_tip_r": 10,
      "leaf": 1, "bloom": 5, "root": 0}


def _z(name: str) -> int:
    if name in _Z:
        return _Z[name]
    if name.startswith("stem_"):
        return int(name[5:])
    far = name.endswith("_l")
    step = {"upper": 0, "lower": 1, "hand": 2, "foot": 2}
    k = next((v for key, v in step.items() if key in name), 0)
    return (-20 if far else 20) + k


# ── subject mask ──────────────────────────────────────────────────────────

def subject_mask(img) -> Tuple[Any, str]:
    """(bool mask, how): the alpha channel when the picture has a cut-out background, else everything not
    connected to the border's colour (flood from the edges)."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    rgba = img.convert("RGBA")
    a = np.asarray(rgba)[..., 3]
    if (a < 128).mean() > 0.02:
        return a >= 128, "alpha"
    rgb = rgba.convert("RGB")
    probe = rgb.copy()
    W, H = probe.size
    key = (255, 0, 255)
    border = np.concatenate([np.asarray(rgb)[0], np.asarray(rgb)[-1], np.asarray(rgb)[:, 0], np.asarray(rgb)[:, -1]])
    spread = float(np.median(np.abs(border.astype(int) - np.median(border, axis=0)).sum(axis=1)))
    thresh = int(max(28, min(90, spread * 3 + 28)))
    for x, y in ((0, 0), (W - 1, 0), (0, H - 1), (W - 1, H - 1), (W // 2, 0), (W // 2, H - 1), (0, H // 2),
                 (W - 1, H // 2)):
        if probe.getpixel((x, y)) != key:
            ImageDraw.floodfill(probe, (x, y), key, thresh=thresh)
    m = (np.asarray(probe) != np.array(key, dtype=np.uint8)).any(axis=2)
    bg = np.median(border, axis=0)
    m &= np.abs(np.asarray(rgb).astype(int) - bg).sum(axis=2) > thresh
    m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(5))) > 127
    if m.mean() < 0.01 or m.mean() > 0.97:
        raise VisualError("auto_rig: could not tell the subject from the background; give a picture on a plain "
                          "background or with a transparent background (Gallery: Remove background)")
    return m, "background colour"


def _largest(m):
    """Keep the biggest blob (rows / columns of a coarse label pass)."""
    import numpy as np
    from PIL import Image, ImageDraw
    im = Image.fromarray((m * 255).astype(np.uint8), "L")
    W, H = im.size
    best, best_n, seen = None, 0, np.zeros_like(m)
    step = max(1, min(W, H) // 64)
    for y in range(0, H, step):
        for x in range(0, W, step):
            if m[y, x] and not seen[y, x]:
                probe = im.copy()
                ImageDraw.floodfill(probe, (x, y), 128)
                blob = np.asarray(probe) == 128
                seen |= blob
                n = int(blob.sum())
                if n > best_n:
                    best, best_n = blob, n
    return best if best is not None else m


# ── joint suggestions ─────────────────────────────────────────────────────

def _runs(row) -> List[Tuple[int, int]]:
    out, start = [], None
    for i, v in enumerate(list(row) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i - 1))
            start = None
    return out


def _band_x(m, y: int) -> Tuple[float, float, float]:
    import numpy as np
    cols = np.nonzero(m[max(0, min(m.shape[0] - 1, y))])[0]
    if not len(cols):
        return 0.0, 0.0, 0.0
    return float(cols[0]), float(cols[-1]), float(cols.mean())


def facing_left(m, kind: str) -> bool:
    """Head side for animals: the end of the body whose upper band holds more of the subject."""
    import numpy as np
    if kind not in ("quadruped", "bird"):
        return False
    ys, xs = np.nonzero(m)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    top = m[y0:y0 + int((y1 - y0) * 0.35) + 1, x0:x1 + 1]
    third = max(1, top.shape[1] // 3)
    return float(top[:, :third].sum()) > float(top[:, -third:].sum()) * 1.15


def silhouette_joints(m, kind: str) -> List[Dict[str, Any]]:
    """Template joints fitted to the mask's bands (subject facing right). Picture px."""
    import numpy as np
    ys, xs = np.nonzero(m)
    x0, x1, y0, y1 = float(xs.min()), float(xs.max()), float(ys.min()), float(ys.max())
    w, h = x1 - x0, y1 - y0
    J: List[Dict[str, Any]] = []

    def add(name, x, y):
        J.append({"name": name, "x": float(x), "y": float(y)})
    if kind == "object":
        add("root", (x0 + x1) / 2, y1)
        return J
    if kind == "plant":
        cx = float(xs[ys > y0 + h * 0.85].mean()) if (ys > y0 + h * 0.85).any() else (x0 + x1) / 2
        for k in range(1, 5):
            yy = y1 - h * (k - 1) / 4
            add(f"stem_{k}", _band_x(m, int(yy - 1))[2] or cx, yy)
        return J
    if kind == "biped":
        lx, rx, cx = _band_x(m, int(y0 + h * 0.5))
        _hx0, _hx1, head_x = _band_x(m, int(y0 + h * 0.08))
        sh_y, hip_y, knee_y, ank_y = y0 + h * 0.24, y0 + h * 0.52, y0 + h * 0.75, y0 + h * 0.95
        add("hips", cx, hip_y)
        from src.constants import AUTORIG_SPINE_SHARE
        add("spine", cx, hip_y - (hip_y - (y0 + h * 0.2)) * AUTORIG_SPINE_SHARE)
        add("neck", head_x, y0 + h * 0.2)
        add("head", head_x, y0 + h * 0.17)
        arm_y = int(y0 + h * 0.4)
        row_runs = _runs(m[arm_y])
        for side in ("l", "r"):
            if len(row_runs) >= 3:  # arms hang apart from the body: the outer runs
                a, b = row_runs[0] if side == "l" else row_runs[-1]
                ax = (a + b) / 2
                top = next((yy for yy in range(int(y0 + h * 0.15), arm_y) if m[yy, int(ax)]), int(sh_y))
                sx, sy = ax, top + (b - a) * 0.5
            else:
                edge = row_runs[0][0] if side == "l" else row_runs[-1][1] if row_runs else cx
                sx, sy = edge + (w * 0.06 if side == "l" else -w * 0.06), sh_y
            add(f"arm_upper_{side}", sx, sy)
            add(f"arm_lower_{side}", sx, sy + h * 0.15)
        runs = _runs(m[int(knee_y)])
        runs = sorted(runs, key=lambda r: r[1] - r[0], reverse=True)[:2]
        runs = sorted(runs) if len(runs) == 2 else [(int(cx - w * 0.15),) * 2, (int(cx + w * 0.15),) * 2]
        for side, (a, b) in zip(("l", "r"), runs):
            kx = (a + b) / 2
            add(f"leg_upper_{side}", (kx + cx) / 2, hip_y + h * 0.03)
            add(f"leg_lower_{side}", kx, knee_y)
            add(f"foot_{side}", kx, ank_y)
        return J
    body_top = None
    for yy in range(int(y0), int(y1)):
        lx, rx, _c = _band_x(m, yy)
        if rx - lx > w * 0.45:
            body_top = yy
            break
    body_top = body_top if body_top is not None else y0 + h * 0.3
    leg_y = y0 + h * 0.8
    runs = [r for r in _runs(m[int(leg_y)]) if r[1] - r[0] >= max(2, w * 0.012)]
    body_bot = None
    for yy in range(int(leg_y), int(body_top), -1):
        lx, rx, _c = _band_x(m, yy)
        if len(_runs(m[yy])) == 1 and rx - lx > w * 0.35:
            body_bot = yy
            break
    body_bot = body_bot if body_bot is not None else y0 + h * 0.6
    mid_y = (body_top + body_bot) / 2
    if len(runs) >= 4:
        runs = sorted(sorted(runs, key=lambda r: r[1] - r[0], reverse=True)[:4])
        hind, fore = runs[:2], runs[2:]
    elif len(runs) >= 2:
        runs = sorted(runs)
        hind, fore = [runs[0], runs[0]], [runs[-1], runs[-1]]
    else:
        bx0, bx1, _ = _band_x(m, int(mid_y))
        hind = [(int(bx0 + (bx1 - bx0) * 0.25),) * 2] * 2
        fore = [(int(bx0 + (bx1 - bx0) * 0.75),) * 2] * 2
    hip_x = sum(a + b for a, b in hind) / 4
    chest_x = sum(a + b for a, b in fore) / 4
    add("hips", hip_x, mid_y)
    add("chest", chest_x, mid_y)
    front = m[int(y0):int(body_top) + 1, int(chest_x):]
    if front.any():
        fy, fx = np.nonzero(front)
        hx, hy = float(fx.mean()) + chest_x, float(fy.mean()) + y0
    else:
        hx, hy = float(xs.max()), body_top
    nx, ny = chest_x + (hx - chest_x) * 0.45, body_top + (mid_y - body_top) * 0.2
    add("neck", nx, ny)
    add("head", nx + (hx - nx) * 0.55, ny + (hy - ny) * 0.55)
    back = m[int(body_top):int(mid_y) + 1, :int(hip_x)]
    if back.any():
        bx0 = float(np.nonzero(m[int(mid_y)])[0].min())
        add("tail_1", max(bx0, hip_x - (chest_x - hip_x) * 0.35), body_top + (mid_y - body_top) * 0.4)
    if kind == "bird":
        add("wing_r", (hip_x + chest_x) / 2, body_top + (mid_y - body_top) * 0.5)
        for side, dx in (("l", -0.04), ("r", 0.04)):
            add(f"leg_upper_{side}", (hip_x + chest_x) / 2 + w * dx, body_bot)
        return J
    for prefix, pair in (("leg", hind), ("arm", fore)):
        for side, (a, b) in zip(("l", "r"), pair):
            lx = (a + b) / 2
            add(f"{prefix}_upper_{side}", lx, body_bot - (body_bot - mid_y) * 0.4)
            add(f"{prefix}_lower_{side}", lx, body_bot + (leg_y - body_bot) * 0.75)
    return J


# ── limb blobs ────────────────────────────────────────────────────────────

def _dominant(rgb, region):
    """Mean colour of the most common (coarsely binned) colour inside ``region``; None when it is too small."""
    import numpy as np
    px = rgb[region]
    if len(px) < 20:
        return None
    q = px // 24
    keys = q[:, 0] * 10000 + q[:, 1] * 100 + q[:, 2]
    vals, counts = np.unique(keys, return_counts=True)
    return px[keys == vals[counts.argmax()]].mean(axis=0)


def _shift_and(m, r: int):
    """Erosion by a (2r+1) square (numpy shifts)."""
    import numpy as np
    out = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out &= np.roll(np.roll(m, dy, 0), dx, 1)
    return out


def _shift_or(m, r: int):
    import numpy as np
    out = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out |= np.roll(np.roll(m, dy, 0), dx, 1)
    return out


def _blobs(m, min_px: int) -> List[Any]:
    """Connected blobs of ``m`` with at least ``min_px`` pixels (PIL flood fill, as ``_largest``)."""
    import numpy as np
    from PIL import Image, ImageDraw
    im = Image.fromarray((m * 255).astype(np.uint8), "L")
    seen = np.zeros_like(m)
    out = []
    ys, xs = np.nonzero(m)
    for y, x in zip(ys[::7], xs[::7]):
        if seen[y, x]:
            continue
        probe = im.copy()
        ImageDraw.floodfill(probe, (int(x), int(y)), 128)
        blob = np.asarray(probe) == 128
        seen |= blob
        if int(blob.sum()) >= min_px:
            out.append(blob)
    return out


def _axis(blob):
    """(mean, unit long axis, (min, max) along it, elongation) of a blob's pixels."""
    import numpy as np
    ys, xs = np.nonzero(blob)
    pts = np.stack([xs, ys], 1).astype(float)
    mean = pts.mean(0)
    ev, vec = np.linalg.eigh(np.cov((pts - mean).T))
    ax = vec[:, 1]
    proj = (pts - mean) @ ax
    return mean, ax, (float(proj.min()), float(proj.max())), math.sqrt(max(ev[1], 1e-6) / max(ev[0], 1e-6))


def _dilate(m, r: int):
    """Square dilation, separable (rows then columns), no wrap at the edges."""
    import numpy as np
    if r <= 0:
        return m.copy()
    out = m.copy()
    for ax in (1, 0):
        src, acc = out, out.copy()
        n = src.shape[ax]
        for d in range(1, r + 1):
            if d >= n:
                break
            if ax == 1:
                acc[:, d:] |= src[:, :-d]
                acc[:, :-d] |= src[:, d:]
            else:
                acc[d:] |= src[:-d]
                acc[:-d] |= src[d:]
        out = acc
    return out


def _close(m, r: int):
    """Morphological close (dilate, then erode) by a (2r+1) square: fills bites narrower than 2r."""
    return ~_dilate(~_dilate(m, r), r)


def _dilate_disc(m, r: int):
    """Round dilation (an even stroke width; the square one is thicker on the diagonals), no wrap at the edges."""
    import numpy as np
    if r <= 0:
        return m.copy()
    H, W = m.shape
    pad = np.zeros((H + 2 * r, W + 2 * r), bool)
    pad[r:r + H, r:r + W] = m
    out = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if (dx or dy) and dx * dx + dy * dy <= r * r + 0.5:
                out |= pad[r + dy:r + dy + H, r + dx:r + dx + W]
    return out


def _torso_mend(rgb, m, shirt, arm, tc, rows: Tuple[int, int], r: int):
    """The torso under / beside a cut-out arm: the shirt region closed (bites the arm left in the outline filled)
    painted in the shirt colour, and its outline ring (the drawing's own ink width) in the dominant ink
    colour, both only where the arm was. [(mask, rgb), ...] for atlas fills."""
    import numpy as np
    H, W = m.shape
    band = np.zeros_like(m)
    band[max(0, rows[0]):min(H, rows[1])] = True
    s = shirt & m & band & ~arm
    if not s.any() or not arm.any():
        return None
    ink = m & (rgb.mean(axis=2) <= 60)
    ic = _dominant(rgb, ink & _dilate(s, 4)) if (ink & _dilate(s, 4)).sum() >= 20 else None
    widths = []
    for y in range(max(0, rows[0]), min(H, rows[1]), 6):
        xs_ = np.nonzero(s[y])[0]
        if len(xs_) < 2:
            continue
        x = xs_[0] - 1
        k = 0
        while x - k >= 0 and ink[y, x - k] and k < 12:
            k += 1
        if k:
            widths.append(k)
    iw = int(np.median(widths)) if widths else 3
    filled = _close(s, r) & band
    ring = _dilate(filled, max(1, iw)) & ~filled & band
    where = _dilate(arm, 2)
    out = [(filled & where & ~s, tuple(int(c) for c in tc))]
    if ic is not None:
        out.append((ring & where, tuple(int(c) for c in ic)))
    return {"fills": [(fm, col) for fm, col in out if fm.any()],
            "ink": (tuple(int(c) for c in ic) if ic is not None else None, iw),
            "silhouette": filled | ring,
            "outline": ink & (_dilate(filled, iw + 2) & ~filled) & band}


def limb_arms(img, m, y0: float, h: float, cx: float) -> Tuple[List[Dict[str, Any]], Dict[str, Any], bool, Any]:
    """side-view biped arms fitted to limb blobs (pixels unlike the torso's colour in the upper body that form long
    blobs: the drawn arms, also when they lie across the shirt), not to the torso outline. (joints, {"l" |
    "r": arm pixels}, confident). Shoulder at the limb's root inside the torso top (a limb that only shows
    below the torso hangs from a shoulder hidden behind it), elbow along it. The 4th item: (mask, rgb) of
    the shirt hidden under the near arm, for the torso part (no hole when it moves)."""
    import numpy as np
    from src import constants as C
    rgb = np.asarray(img.convert("RGB")).astype(np.int16)
    H, W = m.shape
    top, bot = int(y0 + h * 0.2), int(min(H, y0 + h * 0.62))
    band = np.zeros_like(m)
    band[top:bot] = m[top:bot]
    tc = _dominant(rgb, band)
    if tc is None:
        return [], {}, False, None
    torso = band & (np.abs(rgb - tc).sum(axis=2) <= C.AUTORIG_COLOUR_SPLIT)
    rows = torso.sum(axis=1)
    t_top = int(np.argmax(rows >= max(1, rows.max() * 0.5)))
    tys, txs = np.nonzero(torso)
    tx0, tx1 = (float(txs.min()), float(txs.max())) if len(txs) else (cx - 10, cx + 10)
    other = band & ~torso & (rgb.mean(axis=2) > 60)
    other = _shift_or(_shift_and(other, 2), 2)
    blobs = _blobs(other, max(30, int(m.sum() * 0.004)))
    limbs, round_ = [], []
    for b in blobs:
        mean, ax, (lo, hi), el = _axis(b)
        if el < C.AUTORIG_LIMB_ELONGATION:
            round_.append((b, mean))
            continue
        a, z = mean + ax * lo, mean + ax * hi
        sh = np.array([(tx0 + tx1) / 2, t_top])
        root, tip = (a, z) if np.hypot(*(a - sh)) <= np.hypot(*(z - sh)) else (z, a)
        if root[1] > y0 + h * 0.55 or tip[1] < t_top:
            continue
        inside = float((b & (np.arange(W)[None, :] >= tx0) & (np.arange(W)[None, :] <= tx1)).sum()) / b.sum()
        limbs.append({"mask": b, "root": root, "tip": tip, "len": hi - lo, "inside": inside, "n": int(b.sum())})
    for b, mean in round_:
        best = min(limbs, key=lambda L: float(np.hypot(*(L["tip"] - mean))), default=None)
        if best is not None and np.hypot(*(best["tip"] - mean)) < best["len"] * 0.45:
            best["mask"] = best["mask"] | b
            best["tip"] = mean
    limbs = sorted(limbs, key=lambda L: -L["n"])[:2]
    if not limbs:
        return [], {}, False, None
    near = max(limbs, key=lambda L: (L["inside"], L["n"]))
    sides = {"r": near}
    rest = [L for L in limbs if L is not near]
    if rest:
        sides["l"] = rest[0]
    joints, masks = [], {}
    sh_y = t_top + h * 0.03
    for side, L in sides.items():
        root, tip = L["root"], L["tip"]
        if root[1] - sh_y > h * 0.12:  # only its lower part shows: it hangs from a shoulder behind the torso
            sx = sides["r"]["root"][0] if side == "l" and sides["r"]["root"][1] - sh_y <= h * 0.12 else (tx0 + tx1) / 2
            shoulder, elbow = (sx, sh_y), root + (tip - root) * 0.4
        else:
            shoulder = (root[0], max(root[1], t_top + h * 0.02))
            elbow = root + (tip - root) * 0.5
        joints += [{"name": f"arm_upper_{side}", "x": float(shoulder[0]), "y": float(shoulder[1])},
                   {"name": f"arm_lower_{side}", "x": float(elbow[0]), "y": float(elbow[1])},
                   {"name": f"hand_{side}", "x": float(root[0] + (tip[0] - root[0]) * 0.88),
                    "y": float(root[1] + (tip[1] - root[1]) * 0.88)}]
        masks[side] = L["mask"]
    shirt = np.abs(rgb - tc).sum(axis=2) <= C.AUTORIG_COLOUR_SPLIT
    grown = {k: _shift_or(v, 6) & m & ~shirt for k, v in masks.items()}
    if len(grown) == 2:
        both = grown["l"] & grown["r"]
        grown = {k: v & (~both | masks[k]) for k, v in grown.items()}
    arm = grown.get("r")
    width = float(near["n"]) / max(1.0, near["len"])
    mend = _torso_mend(rgb, m, shirt, arm, tc, (t_top, int(y0 + h * 0.75)), max(4, int(width * 0.9) + 2)) \
        if arm is not None else None
    if mend is not None:
        grown = {k: v & ~mend["outline"] for k, v in grown.items()}
    return joints, grown, len(sides) == 2, mend


_VISION_PROMPT = (
    "You place the joints of a cut-out puppet on this picture. Reply with one JSON object only: "
    '{"kind": "biped|quadruped|bird|plant|object", "facing": "left|right", "joints": [{"name": <standard name>, '
    '"x": 0-1, "y": 0-1}]}. x, y = the joint as a share of the picture width / height (0, 0 = top left). '
    "Standard names: <NAMES>. Joints are pivots: hips (pelvis), spine (waist), chest, neck (base of the neck), head "
    "(where the head turns), arm_upper (shoulder), arm_lower (elbow), hand (wrist), leg_upper (hip joint), "
    "leg_lower (knee), foot (ankle), tail_1 (tail root), ear (ear root), wing (wing root). Four-legged animals: "
    "front legs are arm_*, hind legs leg_*. _r = the side nearest the viewer, _l = the far side. Only joints you "
    "can see.")


def vision_caller(owner: Optional[str]) -> Optional[Callable]:
    """``call(png bytes, kind hint) -> raw reply`` on the vision role / model, None when none is set."""
    try:
        from src.settings.store import load_settings
        settings = load_settings() or {}
        if not settings.get("vision_enabled", True):
            return None
        configured = str(settings.get("vision_model") or "").strip()
        from src.models.endpoints import resolve_role_route
        if not configured and not resolve_role_route("vision", owner=owner):
            return None
        from src.documents.processor import _resolve_vl_model
        url, model, headers = _resolve_vl_model(configured, owner=owner)
    except Exception:  # noqa: BLE001
        return None
    if not url or not model:
        return None

    async def call(png: bytes, hint: str) -> str:
        import base64
        from src import constants as C
        from src.gallery.visuals.rigs import STD
        from src.models.llm_core import llm_call_async
        prompt = _VISION_PROMPT.replace("<NAMES>", ", ".join(STD)) + (f" It is a {hint}." if hint else "")
        msgs = [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}]}]
        out = await llm_call_async(url, model, msgs, headers=headers, temperature=0,
                                   max_tokens=C.AUTORIG_VISION_MAX_TOKENS, timeout=C.AUTORIG_VISION_TIMEOUT_SECONDS)
        return out[0] if isinstance(out, tuple) else out
    return call


def parse_vision(raw: Any, W: int, H: int) -> Tuple[Optional[str], Optional[bool], List[Dict[str, Any]], List[str]]:
    """(kind, facing_left, joints in px, notes) from a vision reply; bad rows are dropped with a note."""
    from src import constants as C
    from src.gallery.visuals.rigs import STD
    from src.models.reply_json import reply_json
    data = reply_json(raw, kind=dict) if isinstance(raw, str) else raw
    if not isinstance(data, dict):
        return None, None, [], ["the vision model's reply was not JSON; used the silhouette"]
    kind = str(data.get("kind") or "").strip().lower()
    kind = kind if kind in C.AUTORIG_KINDS else None
    facing = str(data.get("facing") or "").strip().lower()
    joints, dropped = [], []
    for j in data.get("joints") or []:
        if not isinstance(j, dict):
            continue
        name = str(j.get("name") or "").strip().lower()
        try:
            x, y = float(j.get("x")), float(j.get("y"))
        except (TypeError, ValueError):
            dropped.append(name or "?")
            continue
        if name not in STD or not (0 <= x <= 1 and 0 <= y <= 1):
            dropped.append(name or "?")
            continue
        joints.append({"name": name, "x": x * W, "y": y * H})
    notes = [f"vision model placed {len(joints)} joint(s)"]
    if dropped:
        notes.append("ignored (unknown name or off the picture): " + ", ".join(dropped[:8]))
    return kind, (facing == "left") if facing in ("left", "right") else None, joints, notes


def clean_joints(raw: Any, kind: str, W: int, H: int, path: str = "joints") -> List[Dict[str, Any]]:
    """Agent-given joints [{name, x, y}] on the picture (px, "NN%" or position words: units.py) -> checked list."""
    from src.gallery.visuals import units as U
    from src.gallery.visuals.rigs import STD
    if not isinstance(raw, list) or not raw:
        raise VisualError(f'{path}: a list like [{{"name": "hips", "x": 210, "y": "60%"}}, ...] (picture px or '
                          '"NN%" of the picture)')
    rows = []
    for i, j in enumerate(raw):
        if not isinstance(j, dict):
            raise VisualError(f"{path}[{i}]: {{name, x, y}}")
        name = str(j.get("name") or j.get("std") or "").strip().lower()
        if name not in STD:
            from src.gallery.visuals.words import matches
            near = matches(name, STD, 1, 0.6)
            raise VisualError(f"{path}[{i}].name: {name!r} is not a standard joint" +
                              (f" (did you mean {near[0]!r}?)" if near else "") + f"; names for {kind}: "
                              + ", ".join(PARENTS.get(kind, PARENTS["biped"])))
        if j.get("x") in (None, "") or j.get("y") in (None, ""):
            raise VisualError(f"{path}[{i}]: x and y on the picture: " + U.POSITION_HELP)
        try:
            x = U.position(j["x"], "x", (W, H), where=f"{path}[{i}].x")
            y = U.position(j["y"], "y", (W, H), where=f"{path}[{i}].y")
        except U.UnitError as exc:
            raise VisualError(str(exc)) from None
        if not (0 <= x <= W and 0 <= y <= H):
            raise VisualError(f"{path}[{i}]: ({x:g}, {y:g}) is off the {W}x{H} picture"
                              + (" (a number is px: write \"43%\" for a share)" if 0 < abs(x) < 1 or 0 < abs(y) < 1
                                 else ""))
        rows.append({"name": name, "x": x, "y": y, **({"parent": j["parent"]} if j.get("parent") else {})})
    return rows


# ── parts ─────────────────────────────────────────────────────────────────

def _snap(m, x: float, y: float) -> Tuple[float, float]:
    import numpy as np
    H, W = m.shape
    xi, yi = int(min(W - 1, max(0, round(x)))), int(min(H - 1, max(0, round(y))))
    if m[yi, xi]:
        return x, y
    ys, xs = np.nonzero(m)
    k = int(np.argmin((xs - x) ** 2 + (ys - y) ** 2))
    return float(xs[k]), float(ys[k])


def _tree(joints: List[Dict[str, Any]], kind: str) -> List[Dict[str, Any]]:
    """Joints with parents (standard table, else the nearest earlier joint); the first root-less one is the root."""
    table = PARENTS.get(kind, {})
    names = {j["name"] for j in joints}
    out = []
    for j in joints:
        p = j.get("parent") or table.get(j["name"])
        while p and p not in names:  # skip missing links (e.g. no chest: arms hang off hips)
            p = table.get(p)
        out.append({**j, "parent": p})
    roots = [j for j in out if not j["parent"]]
    if len(roots) > 1:
        main = next((j for j in roots if j["name"] in ("hips", "root", "stem_1")), roots[0])
        for j in roots:
            if j is not main:
                j["parent"] = main["name"]
    return out


_BRANCHES = ("arm_upper", "leg_upper", "tail_1", "ear_", "wing_l", "wing_r", "jaw", "hair", "leaf")


def _bone_ends(joints: List[Dict[str, Any]]) -> Dict[str, Tuple[float, float]]:
    """Far end of each joint's bone: its children's mean, else continued along the parent bone."""
    by = {j["name"]: j for j in joints}
    kids: Dict[str, List[Dict[str, Any]]] = {}
    for j in joints:
        if j["parent"]:
            kids.setdefault(j["parent"], []).append(j)
    ends = {}
    for j in joints:
        ch = [c for c in kids.get(j["name"], []) if not c["name"].startswith(_BRANCHES)] or \
            [c for c in kids.get(j["name"], []) if not c["name"].startswith(("ear_", "jaw", "hair"))] or \
            kids.get(j["name"], [])
        if ch:
            ends[j["name"]] = (sum(c["x"] for c in ch) / len(ch), sum(c["y"] for c in ch) / len(ch))
        elif j["parent"]:
            p = by[j["parent"]]
            dx, dy = j["x"] - p["x"], j["y"] - p["y"]
            ends[j["name"]] = (j["x"] + dx * 0.9, j["y"] + dy * 0.9)
        else:
            ends[j["name"]] = (j["x"], j["y"])
    return ends


def _seg_dist(xx, yy, a, b):
    import numpy as np
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 < 1e-9:
        return np.hypot(xx - ax, yy - ay)
    u = np.clip(((xx - ax) * dx + (yy - ay) * dy) / L2, 0, 1)
    return np.hypot(xx - (ax + u * dx), yy - (ay + u * dy))


def cut_parts(img, m, joints: List[Dict[str, Any]], *, segment: Optional[Callable] = None,
              limbs: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], List[str]]:
    """{joint name: bool mask} (every subject pixel to its nearest bone, child discs over the joints). ``limbs``:
    {"l" | "r": arm pixels}: those arms' parts take only their own limb's pixels, and limb pixels go to no
    other part. Upper limbs hand pixels coloured like the torso back to the torso (no cape / belly bump)."""
    import numpy as np
    from src import constants as C
    notes: List[str] = []
    H, W = m.shape
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ends = _bone_ends(joints)
    names = [j["name"] for j in joints]
    limbs = {k: v for k, v in (limbs or {}).items() if v is not None and v.shape == m.shape}
    limb_all = np.zeros_like(m)
    for v in limbs.values():
        limb_all |= v
    rows = []
    for j in joints:
        d = _seg_dist(xx, yy, (j["x"], j["y"]), ends[j["name"]])
        side = j["name"][-1] if j["name"].startswith(("arm_", "hand_")) else None
        if side in limbs:
            d = np.where(limbs[side], d, d + 1e5)
        elif limbs:
            d = np.where(limb_all, d + 1e5, d)
        if j["parent"]:
            ex, ey = ends[j["name"]]
            bx, by = ex - j["x"], ey - j["y"]
            behind = ((xx - j["x"]) * bx + (yy - j["y"]) * by) < 0
            d = np.where(behind, d + 1e5, d)
        if j["name"].startswith(_BRANCHES) and side not in limbs:
            ex, ey = ends[j["name"]]
            mx, my = (j["x"] + ex) / 2, (j["y"] + ey) / 2
            sx, sy = _snap(m, mx, my)
            L2 = max(1e-6, (ex - j["x"]) ** 2 + (ey - j["y"]) ** 2)
            u = ((xx - j["x"]) * (ex - j["x"]) + (yy - j["y"]) * (ey - j["y"])) / L2
            d = np.where((d > _thickness(m, sx, sy) * 1.3 + 2) & (u < 0.5), d + 1e5, d)
        rows.append(d)
    dist = np.stack(rows)
    label = np.argmin(dist, axis=0)
    parts = {n: (label == k) & m for k, n in enumerate(names)}
    for j in joints:
        if not j["parent"]:
            continue
        r = _thickness(m, j["x"], j["y"]) * C.AUTORIG_JOINT_OVERLAP * (1.6 if not j["name"].startswith(_BRANCHES)
                                                                        and "lower" not in j["name"] else 1.0)
        if "lower" in j["name"]:
            r = max(r, _thickness(m, j["x"], j["y"]) * C.AUTORIG_LIMB_JOINT_OVERLAP)
        disc = (np.hypot(xx - j["x"], yy - j["y"]) <= max(2.0, r)) & m
        side = j["name"][-1] if j["name"].startswith(("arm_", "hand_")) else None
        if side in limbs:
            disc &= limbs[side]
        parts[j["name"]] |= disc
    _torso_colour_back(img, m, joints, parts)
    if segment is not None:
        refined = 0
        for n, pm in parts.items():
            ys, xs = np.nonzero(pm)
            if len(xs) < 50:
                continue
            try:
                sm = segment(img, [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())])
            except Exception:  # noqa: BLE001
                continue
            if sm is not None and sm.shape == pm.shape and (sm & pm).sum() > 0.6 * pm.sum():
                parts[n] = pm & sm
                refined += 1
        if refined:
            notes.append(f"{refined} part(s) refined with the Gallery mask model")
    for n in list(parts):
        if parts[n].sum() < 12:
            notes.append(f"{n}: too few pixels; dropped")
            parts.pop(n)
    return parts, notes


def _torso_colour_back(img, m, joints: List[Dict[str, Any]], parts: Dict[str, Any]) -> None:
    import numpy as np
    from src import constants as C
    if img is None:
        return
    rgb = np.asarray(img.convert("RGB")).astype(np.int16)
    if rgb.shape[:2] != m.shape:
        return
    region = np.zeros_like(m)
    for n in ("spine", "chest"):
        if n in parts:
            region |= parts[n]
    if not region.any() and "hips" in parts:
        region = parts["hips"]
    tc = _dominant(rgb, region)
    if tc is None:
        return
    like = (np.abs(rgb - tc).sum(axis=2) <= C.AUTORIG_COLOUR_SPLIT) & m
    parent = {j["name"]: j["parent"] for j in joints}
    for n in list(parts):
        if not n.startswith(("leg_upper", "arm_upper")) or parent.get(n) not in parts:
            continue
        moved = parts[n] & like
        share = float(moved.sum()) / max(1, int(parts[n].sum()))
        if 0.0 < share < 0.6:
            parts[n] = parts[n] & ~moved
            parts[parent[n]] = parts[parent[n]] | moved


def _thickness(m, x: float, y: float) -> float:
    import numpy as np
    H, W = m.shape
    xi, yi = int(min(W - 1, max(0, round(x)))), int(min(H - 1, max(0, round(y))))
    best = None
    for ang in range(0, 180, 15):
        a = math.radians(ang)
        dx, dy = math.cos(a), math.sin(a)
        span = 0
        for sgn in (1, -1):
            k = 0
            while k < max(W, H):
                px, py = int(round(xi + sgn * dx * k)), int(round(yi + sgn * dy * k))
                if not (0 <= px < W and 0 <= py < H) or not m[py, px]:
                    break
                k += 1
            span += k
        best = span if best is None else min(best, span)
    return max(2.0, (best or 4) / 2.0)


def _outline_cut(img, parts: Dict[str, Any], fills: Dict[str, Any], names, ink) -> None:
    """Limb parts cut from a drawing whose limb has no outline of its own (drawn flat over the shirt) get a ring in
    the drawing's ink colour and width round their outer edge, so they match the rest of the drawing when
    they swing clear of the torso. Edges already inked are left alone."""
    import numpy as np
    have = [n for n in names if n in parts]
    if not have:
        return
    ic, iw = ink
    iw = max(1, min(6, int(iw)))
    rgb = np.asarray(img.convert("RGB")).astype(np.int16)
    dark = rgb.mean(axis=2) <= 60
    for n in have:
        pm = parts[n]
        inked = pm & dark
        if inked.sum() > 0.15 * pm.sum():
            continue
        own = _dilate_disc(pm, iw) & ~pm & ~_dilate(inked, iw + 1)
        if own.any():
            parts[n] = pm | own
            got = fills.get(n) or []
            fills[n] = (got if isinstance(got, list) else [got]) + [(own, ic)]


def _round_ends(parts: Dict[str, Any], m, tree: List[Dict[str, Any]], img=None) -> None:
    """A limb part ends in a round cap at its child's joint: its pixels past the joint (along its own bone) and
    outside a disc as wide as the limb go to the child. Was: a square end that poked out past the elbow /
    knee as a pale spike once the child bent."""
    import numpy as np
    by = {j["name"]: j for j in tree}
    H, W = m.shape
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for j in tree:
        par = by.get(j["parent"] or "")
        if par is None or j["name"] not in parts or par["name"] not in parts \
                or not par["name"].startswith(("arm_upper", "arm_lower", "leg_upper", "leg_lower")):
            continue
        gp = by.get(par["parent"] or "")
        if gp is None:
            continue
        dx, dy = j["x"] - par["x"], j["y"] - par["y"]
        L = math.hypot(dx, dy)
        if L < 1e-6:
            continue
        dx, dy = dx / L, dy / L
        r = _thickness(m, j["x"], j["y"])
        past = (((xx - j["x"]) * dx + (yy - j["y"]) * dy) > 0) & (np.hypot(xx - j["x"], yy - j["y"]) > r)
        move = parts[par["name"]] & past
        if move.any() and move.sum() < 0.5 * parts[par["name"]].sum():
            parts[par["name"]] = parts[par["name"]] & ~move
            parts[j["name"]] = parts[j["name"]] | move
    legs = [j for j in tree if j["name"].startswith("leg_upper") and j["name"] in parts and j["parent"] in parts]
    if len(legs) == 2 and legs[0]["parent"] == legs[1]["parent"]:
        hp = legs[0]["parent"]
        ends = _bone_ends(tree)
        below = yy > min(j["y"] for j in legs)
        d = np.stack([_seg_dist(xx, yy, (j["x"], j["y"]), ends[j["name"]]) for j in legs])
        near = d.min(axis=0)
        r = max(_thickness(m, (j["x"] + ends[j["name"]][0]) / 2, (j["y"] + ends[j["name"]][1]) / 2) for j in legs)
        flap = parts[hp] & below & (near <= r * 1.2) & \
            ~(np.hypot(xx - legs[0]["x"], yy - legs[0]["y"]) <= r) & ~(np.hypot(xx - legs[1]["x"], yy - legs[1]["y"]) <= r)
        if img is not None:
            from src import constants as C
            rgb = np.asarray(img.convert("RGB")).astype(np.int16)
            body = np.zeros_like(m)
            for n in ("spine", "chest"):
                if n in parts:
                    body |= parts[n]
            tc = _dominant(rgb, body) if body.any() and rgb.shape[:2] == m.shape else None
            if tc is not None:
                flap &= np.abs(rgb - tc).sum(axis=2) > C.AUTORIG_COLOUR_SPLIT
        if flap.any() and flap.sum() < 0.3 * parts[hp].sum():
            pick = d.argmin(axis=0)
            for k, j in enumerate(legs):
                sel = flap & (pick == k)
                parts[j["name"]] = parts[j["name"]] | sel
            parts[hp] = parts[hp] & ~flap


def _legs_tidy(img, parts: Dict[str, Any], tree: List[Dict[str, Any]]) -> None:
    """(1) two legs drawn in different colours (far leg darker) split by colour where they overlap at the crotch:
    pixels coloured like the other leg go to it (a near-trouser flap hung off the far leg in every stride);
    (2) the torso's outline ink a leg took (nearest bone: the shirt's hem and its side at the waist) goes
    back to the part the leg hangs from (a black wedge swung out with the leg and the hem broke); (3)
    trouser-coloured pixels the hips kept under the hip joints go to the nearer leg."""
    import numpy as np
    from src import constants as C
    if img is None:
        return
    rgb = np.asarray(img.convert("RGB")).astype(np.int16)
    by = {j["name"]: j for j in tree}
    dark = rgb.mean(axis=2) <= 60
    body = np.zeros(rgb.shape[:2], bool)
    for n in ("spine", "chest"):
        if n in parts:
            body |= parts[n]
    tc = _dominant(rgb, body & ~dark) if body.any() else None
    shirt = (np.abs(rgb - tc).sum(axis=2) <= C.AUTORIG_COLOUR_SPLIT) & ~dark if tc is not None else None
    for upper, lower in (("leg_upper", "leg_lower"),):
        a, b = f"{upper}_l", f"{upper}_r"
        if a in parts and b in parts:
            ca, cb = _dominant(rgb, parts[a] & ~dark), _dominant(rgb, parts[b] & ~dark)
            if ca is not None and cb is not None and np.abs(np.array(ca) - np.array(cb)).sum() >= 24:
                da = np.abs(rgb - np.array(ca)).sum(axis=2)
                db = np.abs(rgb - np.array(cb)).sum(axis=2)
                for own, other, do, dt in ((a, b, da, db), (b, a, db, da)):
                    move = parts[own] & ~dark & (dt + 8 < do) & _dilate(parts[other], 24)
                    if move.any() and move.sum() < 0.25 * parts[own].sum():
                        parts[own] &= ~move
                        parts[other] |= move
        for side in "lr":
            n = f"{upper}_{side}"
            par = (by.get(n) or {}).get("parent")
            if n not in parts or par not in parts or shirt is None:
                continue
            hem = parts[n] & dark & _dilate(shirt & ~parts[n], 4)
            if hem.any():
                parts[n] &= ~hem
                parts[par] |= hem
    legs = [by[n] for n in ("leg_upper_l", "leg_upper_r") if n in parts and n in by]
    if len(legs) == 2 and legs[0]["parent"] == legs[1]["parent"] and legs[0]["parent"] in parts and shirt is not None:
        hp = legs[0]["parent"]
        H, W = rgb.shape[:2]
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        ends = _bone_ends(tree)
        below = yy > min(j["y"] for j in legs)
        pants = parts[hp] & below & ~shirt & ~dark
        if pants.any() and pants.sum() < 0.3 * parts[hp].sum():
            d = np.stack([_seg_dist(xx, yy, (j["x"], j["y"]), ends[j["name"]]) for j in legs])
            pick = d.argmin(axis=0)
            for k, j in enumerate(legs):
                parts[j["name"]] |= pants & (pick == k)
            parts[hp] &= ~pants


def _joint_caps(parts: Dict[str, Any], tree: List[Dict[str, Any]]) -> None:
    """An upper arm / leg and its lower part both end round at the joint between them: each takes the disc (the
    limb's own half-width) round the joint out of the two parts' pixels. Was: the upper arm ended square (a
    corner poked out past the forearm when the elbow bent) and the forearm's round top was cut on one side."""
    import numpy as np
    by = {j["name"]: j for j in tree}
    for j in tree:
        par = by.get(j["parent"] or "")
        if par is None or j["name"] not in parts or par["name"] not in parts \
                or not par["name"].startswith(("arm_upper", "leg_upper")):
            continue
        both = parts[j["name"]] | parts[par["name"]]
        L = math.hypot(j["x"] - par["x"], j["y"] - par["y"])
        if L < 4:
            continue
        half = float(parts[par["name"]].sum()) / L / 2.0
        H, W = both.shape
        y0, y1 = int(max(0, j["y"] - half - 2)), int(min(H, j["y"] + half + 3))
        x0, x1 = int(max(0, j["x"] - half - 2)), int(min(W, j["x"] + half + 3))
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        disc = np.zeros_like(both)
        disc[y0:y1, x0:x1] = np.hypot(xx - j["x"], yy - j["y"]) <= half * 1.02
        disc &= both
        ux, uy = (j["x"] - par["x"]) / L, (j["y"] - par["y"]) / L
        ys, xs = np.nonzero(parts[j["name"]] & parts[par["name"]] & ~disc)
        back = ((xs - j["x"]) * ux + (ys - j["y"]) * uy) < 0
        parts[j["name"]][ys[back], xs[back]] = False
        parts[j["name"]] |= disc
        parts[par["name"]] |= disc


def _despeckle(parts: Dict[str, Any]) -> int:
    """Small islands of a part (a few pants pixels cut off at the crotch, a torso crumb beside a leg) go to the
    part they touch most; they showed as specks / notches once the parts turned. Returns how many islands
    moved."""
    import numpy as np
    from PIL import Image, ImageDraw
    moved = 0
    for n in list(parts):
        pm = parts[n]
        if pm.sum() < 40:
            continue
        im = Image.fromarray((pm * 255).astype(np.uint8), "L")
        seen = np.zeros_like(pm)
        blobs = []
        ys, xs = np.nonzero(pm)
        for y, x in zip(ys, xs):
            if seen[y, x]:
                continue
            probe = im.copy()
            ImageDraw.floodfill(probe, (int(x), int(y)), 128)
            blob = np.asarray(probe) == 128
            seen |= blob
            blobs.append(blob)
        if len(blobs) < 2:
            continue
        big = max(int(b.sum()) for b in blobs)
        for b in blobs:
            size = int(b.sum())
            if size >= big or size > 0.25 * big:
                continue
            ring = _dilate(b, 1) & ~b
            best, hit = None, 0
            for o, om in parts.items():
                if o != n:
                    c = int((ring & om).sum())
                    if c > hit:
                        best, hit = o, c
            if best is None:
                continue
            parts[n] = parts[n] & ~b
            parts[best] = parts[best] | b
            moved += 1
    return moved


def _seam_grow(parts: Dict[str, Any], m, tree: List[Dict[str, Any]], kind: str) -> Dict[str, Any]:
    """{part: extra px}: each part reaches AUTORIG_SEAM_GROW px under every neighbour drawn above it (its own edge
    colour carried out), so turning parts never open a pale seam."""
    from src import constants as C
    r = int(C.AUTORIG_SEAM_GROW)
    if r <= 0:
        return {}
    z = {n: _z(n) for n in parts}
    if kind == "biped" and "leg_upper_r" in z:
        z["leg_upper_r"] = -1
    out = {}
    for n, pm in parts.items():
        above = None
        for o, om in parts.items():
            if o != n and z.get(o, 0) > z.get(n, 0):
                above = om if above is None else (above | om)
        if above is None:
            continue
        extra = _dilate(pm, r) & above & ~pm
        if extra.any():
            out[n] = extra
    return out


def _carry_colour(tile, known, want, steps: int) -> None:
    """Fill ``want`` pixels of an RGBA tile from neighbouring ``known`` ones (edge colour carried outward)."""
    import numpy as np
    known = known.copy()
    for _ in range(steps):
        todo = want & ~known
        if not todo.any():
            break
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            src = np.zeros_like(known)
            col = np.zeros_like(tile)
            if dy:
                src[max(0, dy):known.shape[0] + min(0, dy)] = known[max(0, -dy):known.shape[0] - max(0, dy)]
                col[max(0, dy):known.shape[0] + min(0, dy)] = tile[max(0, -dy):known.shape[0] - max(0, dy)]
            else:
                src[:, max(0, dx):known.shape[1] + min(0, dx)] = known[:, max(0, -dx):known.shape[1] - max(0, dx)]
                col[:, max(0, dx):known.shape[1] + min(0, dx)] = tile[:, max(0, -dx):known.shape[1] - max(0, dx)]
            hit = todo & src
            tile[hit] = col[hit]
            known |= hit
            todo &= ~hit


def atlas(img, parts: Dict[str, Any], pad: int = 2, fills: Optional[Dict[str, Any]] = None,
          grow: Optional[Dict[str, Any]] = None) -> Tuple[Any, Dict[str, Tuple[int, int, int, int, int, int]]]:
    """(RGBA atlas, {name: (atlas x, y, w, h, picture x, y)}) packed in shelves. ``fills``: {part: (mask, rgb)}
    painted flat into that part's own tile (the shirt hidden under a drawn arm). ``grow``: {part: extra px}
    added under its neighbours in the part's own edge colours."""
    import numpy as np
    from PIL import Image
    rgba = np.asarray(img.convert("RGBA"))
    pieces = []
    for n, pm0 in parts.items():
        extra = grow.get(n) if grow else None
        pm = pm0 | extra if extra is not None else pm0
        ys, xs = np.nonzero(pm)
        x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
        tile = rgba[y0:y1, x0:x1].copy()
        if fills and n in fills:
            got = fills[n]
            for fm, col in (got if isinstance(got, list) else [got]):
                sub = fm[y0:y1, x0:x1]
                tile[sub, :3] = col
                tile[sub, 3] = 255
        if extra is not None:
            sub = extra[y0:y1, x0:x1]
            _carry_colour(tile, pm0[y0:y1, x0:x1] & ~sub, sub, 4)
            tile[sub, 3] = 255
        tile[..., 3] = np.where(pm[y0:y1, x0:x1], tile[..., 3], 0)
        inside = pm[y0:y1, x0:x1]
        _carry_colour(tile, inside, _dilate(inside, 2) & ~inside, 2)
        pieces.append((n, Image.fromarray(tile, "RGBA"), x0, y0))
    pieces.sort(key=lambda p: -p[1].height)
    width = max(256, int(math.ceil(math.sqrt(sum((p[1].width + pad) * (p[1].height + pad) for p in pieces)) * 1.3)))
    width = max(width, max(p[1].width for p in pieces) + pad)
    x = y = shelf = 0
    place = {}
    for n, tile, px, py in pieces:
        if x + tile.width > width:
            x, y, shelf = 0, y + shelf + pad, 0
        place[n] = (x, y, tile.width, tile.height, px, py)
        x += tile.width + pad
        shelf = max(shelf, tile.height)
    out = Image.new("RGBA", (width, y + shelf), (0, 0, 0, 0))
    for n, tile, _px, _py in pieces:
        ax, ay = place[n][:2]
        out.paste(tile, (ax, ay))
    return out, place


def build_rig(name: str, kind: str, joints: List[Dict[str, Any]], place, mask, *, ref: str = "atlas",
              far_held: bool = False) -> Dict[str, Any]:
    """C's rig dict: picture px -> rig coords (x = 0 under the body, ground y = 0, RIG_HEIGHT tall)."""
    import numpy as np
    from src import constants as C
    ys, xs = np.nonzero(mask)
    y1 = float(ys.max())
    h = max(1.0, float(ys.max() - ys.min()))
    k = RIG_HEIGHT / h
    root = next((j for j in joints if not j["parent"]), joints[0])
    ox = root["x"]

    def rc(x, y):
        return [round((x - ox) * k, 2), round((y - y1) * k, 2)]
    parts = []
    for j in joints:
        if j["name"] not in place:
            continue
        ax, ay, w, hh, px, py = place[j["name"]]
        parts.append({"id": j["name"], "std": j["name"], "parent": j["parent"] if j["parent"] in place else None,
                      "joint": rc(j["x"], j["y"]), "z": _z(j["name"]),
                      "image": {"ref": ref, "crop": [ax, ay, w, hh], "at": rc(px, py),
                                "w": round(w * k, 2), "h": round(hh * k, 2)}})
    if kind == "biped":
        by = {j["name"]: j for j in joints}
        for p in parts:
            if p["id"] == "leg_upper_r":
                p["z"] = -1
            low = by.get(p["id"].replace("upper", "lower")) if p["id"].startswith("arm_upper") else None
            far = p["id"] in ("arm_upper_l", "arm_lower_l", "hand_l")
            if far and far_held:
                p["swing"] = 0.0
                p["z"] = min(p["z"], -1)
                continue
            if far and p["id"] == "arm_upper_l" and "spine" in place and "hand_l" in by:
                tw = place["spine"][2] * k * 0.5
                j, hd = by[p["id"]], by["hand_l"]
                arm_len = max(1e-6, math.hypot(hd["x"] - j["x"], hd["y"] - j["y"]) * k)
                allowed = math.degrees(math.asin(min(1.0, 0.8 * tw / arm_len)))
                for q in parts:
                    if q["id"] in ("arm_upper_l", "arm_lower_l"):
                        q["swing"] = round(max(0.2, min(1.0, allowed / 24.0)), 2)
            if low is not None:  # arms hang down at rest (library motions swing / wave from there)
                j = by[p["id"]]
                drawn = math.degrees(math.atan2(low["y"] - j["y"], low["x"] - j["x"]))
                turn = round(((90.0 - drawn + 180.0) % 360.0) - 180.0, 1)
                if abs(turn) > 8:
                    p["rest"] = turn
                hd = by.get(p["id"].replace("arm_upper", "hand"))
                if hd is not None:
                    fore = math.degrees(math.atan2(hd["y"] - low["y"], hd["x"] - low["x"]))
                    if abs(((fore - drawn + 180.0) % 360.0) - 180.0) < 8:
                        for q in parts:
                            if q["id"] == p["id"].replace("upper", "lower"):
                                q["rest"] = -C.AUTORIG_ELBOW_BEND
    ids = {p["id"] for p in parts}
    for p in parts:  # a parent that lost its picture: hang on its own parent
        while p["parent"] and p["parent"] not in ids:
            p["parent"] = None
    order = []
    left = list(parts)
    while left:
        nxt = [p for p in left if not p["parent"] or p["parent"] in {q["id"] for q in order}]
        if not nxt:
            for p in left:
                p["parent"] = None
            nxt = left
        order += nxt
        left = [p for p in left if p not in nxt]
    return {"name": name, "kind": kind if kind != "object" else "object", "parts": order,
            "description": f"Auto-rigged from a picture ({len(order)} parts)."}


# ── one call ──────────────────────────────────────────────────────────────

def auto_rig(img, *, name: str, kind: Optional[str] = None, joints: Any = None, vision_reply: Any = None,
             segment: Optional[Callable] = None, facing: Optional[str] = None) -> Dict[str, Any]:
    """{rig (ref "atlas"), atlas (PIL), joints (worked picture px, after mirror), kind, mirrored, notes, size,
    scale (worked px / source px)}. ``joints`` are on the source picture (px, "NN%" or position words); ``facing`` left | right says
    which way the picture faces (default: found from the picture when no joints are given, else right)."""
    from PIL import Image, ImageOps
    from src import constants as C
    from src.gallery.visuals import rigs as RG
    notes: List[str] = []
    img = img.convert("RGBA")
    scale = 1.0
    if max(img.size) > C.AUTORIG_MAX_SIDE:
        scale = C.AUTORIG_MAX_SIDE / max(img.size)
        src_w, src_h = img.size
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
        if isinstance(joints, list) and joints and not all(
                isinstance(j, dict) and all(isinstance(j.get(k), (int, float)) and 0 <= j.get(k) <= 1 for k in "xy")
                for j in joints):
            joints = [{**j, "x": float(j.get("x", 0)) * scale, "y": float(j.get("y", 0)) * scale}
                      if isinstance(j, dict) else j for j in joints]
    if facing not in (None, "", "left", "right"):
        raise VisualError("facing: left or right (which way the character in the picture looks)")
    m, how = subject_mask(img)
    m = _largest(m)
    W, H = img.size
    v_kind, v_left, v_joints = None, None, []
    if vision_reply is not None and joints in (None, "", []):
        v_kind, v_left, v_joints, vn = parse_vision(vision_reply, W, H)
        notes += vn
    if kind not in (None, "") and str(kind).lower() not in C.AUTORIG_KINDS:
        raise VisualError(f"kind: one of {', '.join(C.AUTORIG_KINDS)}")
    import numpy as np
    ys, xs = np.nonzero(m)
    kind = str(kind or v_kind or ("quadruped" if (xs.max() - xs.min()) > (ys.max() - ys.min()) * 1.15
                                 else "biped")).lower()
    given = clean_joints(joints, kind, W, H) if joints not in (None, "", []) else None
    if facing in ("left", "right"):
        left = facing == "left"
    else:
        left = v_left if v_left is not None and given is None else (facing_left(m, kind) if given is None else False)
    if left:
        img = ImageOps.mirror(img)
        m = m[:, ::-1].copy()
        for j in v_joints + (given or []):
            j["x"] = W - 1 - j["x"]
        notes.append("the picture faces left: mirrored so the rig faces right (rigs face right)")
    if given:
        src_joints, source = given, "your joints"
    elif len(v_joints) >= 3:
        src_joints, source = v_joints, "the vision model's joints"
    else:
        src_joints, source = silhouette_joints(m, kind), "joints fitted to the silhouette"
    limbs: Dict[str, Any] = {}
    patch = None
    fitted = source == "joints fitted to the silhouette"
    if kind == "biped":
        yy_, xx_ = np.nonzero(m)
        hy0, hh = float(yy_.min()), float(yy_.max() - yy_.min())
        arms, limbs, sure, patch = limb_arms(img, m, hy0, hh, _band_x(m, int(hy0 + hh * 0.5))[2])
        if not fitted:
            if not sure:
                limbs, patch = {}, None
            arms, sure = [], True
        if arms:
            have = {j["name"] for j in arms}
            src_joints = [j for j in src_joints if not j["name"].startswith(("arm_", "hand_"))] + \
                [j for j in arms if j["name"] in have]
        if not sure:
            notes.append("arm joints guessed; check the picture (" + ("one arm found" if arms else "no arm found")
                         + "). Place them yourself (L3): joints [{\"name\": \"arm_upper_r\", \"x\": ..., \"y\": ...}, "
                         "{\"name\": \"arm_lower_r\", ...}, ...] in picture px")
    seen, uniq = set(), []
    for j in src_joints:
        if j["name"] not in seen:
            seen.add(j["name"])
            sx, sy = _snap(m, j["x"], j["y"])
            uniq.append({**j, "x": sx, "y": sy})
    tree = _tree(uniq, kind)
    parts, pn = cut_parts(img, m, tree, segment=segment, limbs=limbs)
    notes += pn
    tree = [j for j in tree if j["name"] in parts]
    fills = {}
    body = next((n for n in ("spine", "chest", "hips") if n in parts), None)
    if patch and body:
        for fm, _col in patch["fills"]:
            parts[body] = parts[body] | fm
            for n in parts:
                if n != body and not n.startswith(("arm_", "hand_")):
                    parts[n] = parts[n] & ~fm
        fills[body] = patch["fills"]
        arm_r = limbs.get("r")
        stray = parts[body] & arm_r & ~patch["silhouette"] if arm_r is not None else None
        near = [n for n in ("arm_upper_r", "arm_lower_r", "hand_r") if n in parts]
        if stray is not None and stray.any() and near:
            parts[body] = parts[body] & ~stray
            yy_, xx_ = np.nonzero(stray)
            jp = {j["name"]: (j["x"], j["y"]) for j in tree}
            ends = _bone_ends(tree)
            d = np.stack([_seg_dist(xx_, yy_, jp[n], ends[n]) for n in near])
            pick = d.argmin(axis=0)
            for k, n in enumerate(near):
                sel = pick == k
                parts[n][yy_[sel], xx_[sel]] = True
    far_held = False
    if kind == "biped" and limbs.get("l") is not None and limbs.get("r") is not None:
        far_held = float(limbs["l"].sum()) < C.AUTORIG_FAR_ARM_MIN_SHARE * float(limbs["r"].sum())
        if far_held:
            for n in ("arm_upper_l", "arm_lower_l", "hand_l"):
                parts.pop(n, None)
            tree = [j for j in tree if j["name"] in parts]
            notes.append("far arm barely shows in the picture (a stub behind the back): left out of the rig")
    _round_ends(parts, m, tree, img)
    _legs_tidy(img, parts, tree)
    _despeckle(parts)
    _joint_caps(parts, tree)
    if patch and patch.get("ink") and patch["ink"][0] is not None:
        _outline_cut(img, parts, fills, ("arm_upper_r", "arm_lower_r", "hand_r"), patch["ink"])
    grow = _seam_grow(parts, m, tree, kind)
    sheet, place = atlas(img, parts, fills=fills, grow=grow)
    rig = build_rig(name, kind, tree, place, m, far_held=far_held)
    clean, errors = RG.validate_rig({**rig, "parts": [dict(p, image={**p["image"]}) for p in rig["parts"]]})
    if errors:
        raise VisualError("auto_rig made a rig that does not validate: " + "; ".join(errors[:6]))
    notes.insert(0, f"{kind}, {len(rig['parts'])} parts from {source}; subject found by {how}")
    return {"rig": rig, "atlas": sheet, "joints": tree, "kind": kind, "mirrored": bool(left), "notes": notes,
            "size": [W, H], "scale": scale}


def source_joints(res: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The joints in the source picture's px (mirror and downscale undone): what an editor draws over it."""
    W = res["size"][0]
    k = res.get("scale") or 1.0
    out = []
    for j in res["joints"]:
        x = (W - 1 - j["x"]) if res["mirrored"] else j["x"]
        out.append({"name": j["name"], "x": round(x / k, 1), "y": round(j["y"] / k, 1), "parent": j["parent"]})
    return out


def joints_text(res: Dict[str, Any]) -> str:
    rows = [f"{j['name']} ({j['x']:.0f}, {j['y']:.0f})" + (f" <- {j['parent']}" if j["parent"] else "")
            for j in res["joints"]]
    return "Joints (picture px" + (", mirrored" if res["mirrored"] else "") + "): " + "; ".join(rows)


def overlay(img, res: Dict[str, Any]):
    """Check picture: parts tinted, bones and joints drawn (for the agent / the user)."""
    from PIL import Image, ImageDraw, ImageOps
    base = img.convert("RGBA")
    if res["mirrored"]:
        base = ImageOps.mirror(base)
    if max(base.size) > max(res["size"]):
        base = base.resize(tuple(res["size"]), Image.LANCZOS)
    out = Image.new("RGBA", base.size, (255, 255, 255, 255))
    out.alpha_composite(base)
    d = ImageDraw.Draw(out)
    by = {j["name"]: j for j in res["joints"]}
    for j in res["joints"]:
        if j["parent"] and j["parent"] in by:
            p = by[j["parent"]]
            d.line([(p["x"], p["y"]), (j["x"], j["y"])], fill=(20, 20, 20, 255), width=3)
    for j in res["joints"]:
        r = 5
        col = (230, 60, 60, 255) if j["name"].endswith("_r") else (60, 110, 230, 255) if j["name"].endswith("_l") \
            else (40, 160, 70, 255)
        d.ellipse([j["x"] - r, j["y"] - r, j["x"] + r, j["y"] + r], fill=col, outline=(255, 255, 255, 255))
        d.text((j["x"] + 7, j["y"] - 6), j["name"], fill=(20, 20, 20, 255))
    return out.convert("RGB")


def png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def describe() -> str:
    from src import constants as C
    return "\n".join([
        "Auto-rig from a picture (a Gallery image of one character on a plain or transparent background):",
        'L1: {"action": "auto_rig", "image_id": "<Gallery id>", "name": "Fox"} -> a saved rig (parts cut from the '
        "picture, joints with standard names) + a check picture with the bones drawn.",
        f'L2: + "kind": {" | ".join(C.AUTORIG_KINDS)} (default: guessed from the shape or by the vision model).',
        'L3: + "joints": [{"name": "hips", "x": 210, "y": 300}, {"name": "head", "x": 400, "y": 120}, ...] (picture '
        "px, \"NN%\" of the picture or position words): you place them after looking at the picture; parents follow the standard tree.",
        "L4: edit the saved rig like any rig (show_rig / save_rig: joint, z, parent, the image crop), or cut parts "
        "yourself in python and save_rig.",
        "Side views animate best (motions are side-on); a front view gets a puppet that walks side-on.\n"
        "Standard names: hips, spine, chest, neck, head, arm_upper/lower/hand _l/_r, leg_upper/lower/foot _l/_r, "
        "tail_1.., ear_l/r, wing_l/r, stem_1.. (four-legged: front legs arm_*, hind legs leg_*; _r = near side). "
        "Save first with save: false to look at the check picture, then call again.",
    ])
