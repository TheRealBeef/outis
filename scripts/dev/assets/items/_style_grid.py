"""Every builder renders its 3-style grid and checks each style is identifiable.

This module measures the tells that do not depend on the silhouette and flags a style pair that shares them:

- face  (living kinds): catchlight in the eyes, cheek / blush patch (slot named cheek / blush)
- shade: the shade tone's shapes (fills "$slot.shade"): soft (mostly ellipses / smooth blobs), chord (straight
         cuts), mixed, none
- ink:   the resolved $line colour (CIELAB distance between two styles)
- gloss: a "$slot.light" fill or a white streak
- line:  the style's outline weight (counts only when one is ASSET_GRID_WEIGHT_RATIO x the other)
- shape: area share of round shapes (ellipses, capsules, smooth polys), listed, not counted (shape-dependent)

Each style pair must differ in at least ASSET_GRID_MIN_TELLS of face / shade / ink / gloss / line. A builder
calls ``grid(build)`` (``build(style)`` -> Rig) after its check sheets; the CLI runs every pilot builder:

Picture: <out>/<item>-style-grid.png (rows = styles, drawn view + front where drawn, light + dark) with the tells
under each row and the pair verdicts at the foot.
"""
from __future__ import annotations

import argparse
import colorsys
import copy
import importlib.util
import os
import re
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, *[".."] * 4))
for _p in (ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from src import constants as C  # noqa: E402

LIVING = ("biped", "quadruped", "bird", "fish", "snake")
PILOT = ["red_apple", "deciduous_tree", "hot_beverage", "laptop", "automobile", "chair", "person", "fox", "dog",
         "cat", "rabbit", "bird"]
_FACE_PARTS = ("eye", "brow", "mouth", "nose")


def _hexrgb(c: Any) -> Optional[Tuple[int, int, int]]:
    if not (isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3}", c)):
        return None
    h = c[1:]
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _lab(rgb: Tuple[int, int, int]) -> Tuple[float, float, float]:
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in rgb)
    x, y, z = (r * 0.4124 + g * 0.3576 + b * 0.1805) / 0.95047, r * 0.2126 + g * 0.7152 + b * 0.0722, \
        (r * 0.0193 + g * 0.1192 + b * 0.9505) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def delta_e(a: Any, b: Any) -> float:
    ra, rb = _hexrgb(a), _hexrgb(b)
    if not ra or not rb:
        return 0.0
    la, lb = _lab(ra), _lab(rb)
    return sum((p - q) ** 2 for p, q in zip(la, lb)) ** 0.5


def _whiteish(c: Any) -> bool:
    rgb = _hexrgb(c)
    if not rgb:
        return False
    _h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in rgb))
    return l >= 0.96


def _streak(sh: Dict[str, Any]) -> bool:
    """A white shape reads as a gloss streak, not a white panel / dot: unstroked, elongated
    (ASSET_GRID_STREAK_ASPECT) and not an axis-aligned bar (a message bar, a label: its oriented box filled
    past ASSET_GRID_PANEL_FILL within ASSET_GRID_PANEL_TILT degrees of level / upright). A round white hub
    or a white message bar is not gloss."""
    import math
    from src.gallery.visuals import rigs as R
    if sh.get("stroke") not in ("none",):
        return False
    pts = [p for pp, _c in R.shape_points(sh) for p in pp]
    if len(pts) < 3:
        return False
    mx, my = sum(x for x, _y in pts) / len(pts), sum(y for _x, y in pts) / len(pts)
    sxx = sum((x - mx) ** 2 for x, _y in pts)
    syy = sum((y - my) ** 2 for _x, y in pts)
    sxy = sum((x - mx) * (y - my) for x, y in pts)
    ang = 0.5 * math.atan2(2 * sxy, sxx - syy)
    ca, sa = math.cos(ang), math.sin(ang)
    u = [(x - mx) * ca + (y - my) * sa for x, y in pts]
    v = [-(x - mx) * sa + (y - my) * ca for x, y in pts]
    lu, lv = max(u) - min(u), max(v) - min(v)
    if min(lu, lv) <= 1e-9 or max(lu, lv) / min(lu, lv) < C.ASSET_GRID_STREAK_ASPECT:
        return False
    area = abs(sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))) / 2
    tilt = abs(math.degrees(ang)) % 90
    level = min(tilt, 90 - tilt) <= C.ASSET_GRID_PANEL_TILT
    return not (level and area / (lu * lv) >= C.ASSET_GRID_PANEL_FILL)


def _shapes(rig: Dict[str, Any], px: int) -> Tuple[List[Dict[str, Any]], int]:
    """Closed filled shapes at rest: [{pid, sh, fill, area}], silhouette area (px at ``px`` longest side)."""
    from PIL import Image, ImageChops, ImageDraw
    from src.gallery.visuals import rig_render as RR
    from src.gallery.visuals import rigs as R
    T = R.pose_transforms(rig, {})
    ps: List[Dict[str, Any]] = []
    for p in rig["parts"]:
        if p["id"] not in T:
            continue
        for sh in p["drawing"].get("shapes") or []:
            if sh.get("fill") in (None, "none", "transparent"):
                continue
            pp = [[R.apply(T[p["id"]], x, y) for x, y in pts] for pts, closed in R.shape_points(sh)
                  if closed and len(pts) > 2]
            if pp:
                ps.append({"pid": str(p.get("std") or p["id"]), "sh": sh, "pp": pp,
                           "fill": RR.resolve(rig, sh.get("fill"))})
    if not ps:
        return [], 0
    xs = [x for q in ps for pts in q["pp"] for x, _y in pts]
    ys = [y for q in ps for pts in q["pp"] for _x, y in pts]
    x0, y0 = min(xs), min(ys)
    k = px / max(1e-6, max(xs) - x0, max(ys) - y0)
    size = (round((max(xs) - x0) * k) + 5, round((max(ys) - y0) * k) + 5)
    sil = Image.new("1", size, 0)
    for q in ps:
        m = Image.new("1", size, 0)
        for pts in q.pop("pp"):
            ImageDraw.Draw(m).polygon([((x - x0) * k + 2, (y - y0) * k + 2) for x, y in pts], fill=255)
        q["area"] = m.histogram()[255]
        sil = ImageChops.logical_or(sil, m)
    return ps, sil.histogram()[255]


def tells(raw: Dict[str, Any], px: int = C.ASSET_SHAPE_MASK_PX) -> Dict[str, Any]:
    """The style tells of one raw rig (drawn view at rest)."""
    from src.gallery.visuals import asset_styles as ST
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rig_render as RR
    from src.gallery.visuals import rigs as R
    rig, errors = R.validate_rig(copy.deepcopy(raw))
    if errors or not rig:
        return {"error": "; ".join(errors[:2]) or "does not validate"}
    living = AS.template_of(rig) in LIVING
    ps, sa = _shapes(rig, px)
    sa = max(1, sa)
    shade = [q for q in ps if re.match(r"^\$\w+\.shade$", str(q["sh"].get("fill") or ""))]
    light = [q for q in ps if re.match(r"^\$\w+\.light$", str(q["sh"].get("fill") or ""))]
    tiny = C.ASSET_GRID_CATCH_MAX * sa
    catch = [q for q in ps if living and _whiteish(q["fill"]) and 0 < q["area"] <= tiny]
    cheek = [q for q in ps if re.search(r"cheek|blush", str(q["sh"].get("fill") or ""))]
    streak = [q for q in ps if not living and _whiteish(q["fill"]) and 0 < q["area"] <= C.ASSET_GRID_STREAK_MAX * sa
              and _streak(q["sh"])]
    body = [q for q in ps if q not in shade + light + catch + cheek and not q["pid"].startswith(_FACE_PARTS)
            and q["area"] >= 0.004 * sa]
    ba = max(1, sum(q["area"] for q in body))
    rnd = sum(q["area"] for q in body if ST._round_shape(q["sh"])) / ba
    sh_a = sum(q["area"] for q in shade)
    if sh_a < 0.005 * sa:
        model = "none"
    else:
        soft = sum(q["area"] for q in shade if ST._round_shape(q["sh"])) / sh_a
        model = "soft" if soft >= 0.6 else "chord" if soft <= 0.3 else "mixed"
    opts = RR.options(rig)
    ink = RR.resolve(rig, (rig.get("line") or {}).get("colour") or opts.get("outline_colour"))
    return {"living": living, "catch": len(catch), "cheek": len(cheek), "shade": model,
            "gloss": bool(light or streak), "ink": ink if isinstance(ink, str) else "",
            "weight": float(opts.get("outline_weight") or 0), "round": round(rnd, 2)}


def compare(a: Dict[str, Any], b: Dict[str, Any]) -> List[str]:
    """Shape-independent tells that differ between two styles' measures."""
    out = []
    if a.get("living") and (bool(a["catch"]) != bool(b["catch"]) or bool(a["cheek"]) != bool(b["cheek"])):
        out.append("face")
    if a["shade"] != b["shade"] and "mixed" not in (a["shade"], b["shade"]):
        out.append("shade")
    if delta_e(a["ink"], b["ink"]) >= C.ASSET_GRID_INK_DE:
        out.append("ink")
    if a["gloss"] != b["gloss"]:
        out.append("gloss")
    wa, wb = sorted((a["weight"] or 1e-6, b["weight"] or 1e-6))
    if wb / wa >= C.ASSET_GRID_WEIGHT_RATIO:
        out.append("line")
    return out


def verdicts(by_style: Dict[str, Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    """(pair lines, flags): every style pair needs ASSET_GRID_MIN_TELLS differing tells."""
    lines, flags = [], []
    sts = [s for s in C.ASSET_STYLES if s in by_style and "error" not in by_style[s]]
    for i, s in enumerate(sts):
        for t in sts[i + 1:]:
            d = compare(by_style[s], by_style[t])
            dr = abs(by_style[s]["round"] - by_style[t]["round"])
            ok = len(d) >= C.ASSET_GRID_MIN_TELLS
            lines.append(f"{s} / {t}: {', '.join(d) or 'nothing'}"
                         f"{' + shape' if dr >= C.ASSET_GRID_ROUND_GAP else ''} -> {'ok' if ok else 'TOO CLOSE'}")
            if not ok:
                flags.append(f"style: {s} and {t} differ only in {', '.join(d) or 'nothing'}"
                             f"{' + shape' if dr >= C.ASSET_GRID_ROUND_GAP else ''} (need "
                             f"{C.ASSET_GRID_MIN_TELLS} of face / shade / ink / gloss / line): give the face kit, "
                             "shade model or ink its style's tell")
    for s in sts:
        m = by_style[s]
        if s == "simple" and m["living"] and (m["catch"] or m["cheek"]):
            flags.append("style: simple face kit is dot eyes only (no catchlight, no cheek)")
        if s == "simple" and m["shade"] == "soft":
            flags.append("style: simple shade is soft; use a straight chord / straight-edged shade")
        if s == "simple" and m["round"] > C.ASSET_GRID_SIMPLE_ROUND_MAX:
            flags.append(f"style: simple body {m['round']:.0%} round shapes (> {C.ASSET_GRID_SIMPLE_ROUND_MAX:.0%}):"
                         " facet round things (few flat sides)")
    for s, m in by_style.items():
        if "error" in m:
            flags.append(f"style: {s} does not build ({m['error']})")
    return lines, flags


def _line(s: str, m: Dict[str, Any]) -> str:
    if "error" in m:
        return f"{s}: {m['error']}"
    face = (f"face {'catchlight' if m['catch'] else 'dot'}{' + cheek' if m['cheek'] else ''}, "
            if m["living"] else "")
    return (f"{s}: {face}shade {m['shade']}, ink {m['ink']}, line {m['weight']:g}, "
            f"{'gloss, ' if m['gloss'] else ''}round {m['round']:.0%}")


def grid(build: Callable[[str], Any], item: str = "", out: str = "", render: bool = True
         ) -> Tuple[Any, List[str], Dict[str, Dict[str, Any]]]:
    """Build every style, measure the tells, render the grid (when ``render``); (image or None, flags, tells)."""
    raws, by = {}, {}
    for st in C.ASSET_STYLES:
        try:
            raws[st] = build(st).data
            by[st] = tells(raws[st])
        except Exception as e:  # a style the builder lacks / breaks
            by[st] = {"error": f"{type(e).__name__}: {e}"[:120]}
    lines, flags = verdicts(by)
    im = _picture(raws, by, lines, flags, item) if render else None
    if im is not None and out:
        if out.lower().endswith((".png", ".jpg", ".webp")):
            os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
            im.save(out)
        else:
            os.makedirs(out, exist_ok=True)
            im.save(os.path.join(out, f"{item or 'item'}-style-grid.png"))
    return im, flags, by


def _picture(raws, by, lines, flags, item):
    from PIL import Image, ImageDraw
    from src.gallery.visuals import asset_sheet as SH
    bgs = {"light": C.ASSET_SHEET_LIGHT, "dark": C.ASSET_SHEET_DARK}
    rows = []
    for st in C.ASSET_STYLES:
        raw = raws.get(st)
        tiles, failed = [], []
        if raw is not None:
            views = [None] + (["front"] if "front" in (raw.get("views") or {}) else [])
            for theme in ("light", "dark"):
                for v in views:
                    ex = {"view": v} if v else None
                    try:
                        tiles.append((theme, SH._shot(raw, extra=ex, theme=theme)[0]))
                    except Exception as e:  # noqa: BLE001  # shown on the row and in the foot, never dropped
                        failed.append(f"{st} {v or 'drawn'} {theme}: {type(e).__name__}: {e}"[:200])
        lines = lines + [f"not drawn: {f}" for f in failed]
        for f in failed:
            print(f"style grid {item}: not drawn: {f}", file=sys.stderr)
        h, gap = 180, 10
        fr = []
        for theme, im in tiles:
            k = min(1.0, h / max(1, im.height))
            fr.append((theme, im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))))))
        w = max(900, sum(f.width + gap for _t, f in fr) + gap + 120)
        row = Image.new("RGB", (w, h + 40), C.ASSET_SHEET_LIGHT)
        d = ImageDraw.Draw(row)
        x = 120
        for theme, f in fr:
            cell = Image.new("RGB", (f.width + gap, h + 12), bgs[theme])
            cell.paste(f, (gap // 2, 6 + h - f.height), f)
            row.paste(cell, (x, 0))
            x += cell.width
        d.text((10, h // 2), st, fill="#1e1a16", font=SH._font(15))
        d.text((10, h + 18), _line(st, by[st]), fill="#3a342c", font=SH._font(13))
        rows.append(row)
    foot = [f"Style grid {item}: " + ("all styles identifiable" if not flags else f"{len(flags)} to look at")]
    foot += ["  " + ln for ln in lines] + ["- " + f for f in flags]
    W = max(r.width for r in rows)
    fh = 18 * len(foot) + 16
    out = Image.new("RGB", (W, sum(r.height for r in rows) + fh), C.ASSET_SHEET_LIGHT)
    y = 0
    for r in rows:
        out.paste(r, (0, y))
        y += r.height
    ImageDraw.Draw(out).multiline_text((10, y + 8), "\n".join(foot), font=SH._font(14), spacing=4,
                                       fill="#1e1a16" if not flags else "#7a2a10")
    return out


def load_builder(item: str):
    """A builder module loaded by its file path under a private name, so an item named like a standard module
    (calendar, queue, token, string ...) never shadows it or is shadowed by it."""
    path = os.path.join(HERE, f"{item}.py")
    if not os.path.isfile(path):
        raise SystemExit(f"no builder {path}")
    spec = importlib.util.spec_from_file_location(f"_asset_item_{item}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="3-style grid + style-tell check of the pilot builders")
    ap.add_argument("--item", action="append", help="only these items (builder module names)")
    ap.add_argument("--out", "-o", default=os.path.join(ROOT, "_scratch", "assets", "U23c",
                                                         "style_grid"),
                    help="folder for <item>-style-grid.png, or a .png file name (one item)")
    ap.add_argument("--no-render", action="store_true", help="measure only")
    a = ap.parse_args(argv)
    n = 0
    for it in a.item or PILOT:
        B = load_builder(it)
        _im, flags, by = grid(B.build, it, a.out, render=not a.no_render)
        print(f"{it}: " + ("identifiable" if not flags else f"{len(flags)} flags"))
        for st in C.ASSET_STYLES:
            print("   ", _line(st, by[st]))
        for f in flags:
            print("  -", f)
        n += len(flags)
    print("style grid:", n, "flags")
    return 0


if __name__ == "__main__":
    sys.exit(main())
