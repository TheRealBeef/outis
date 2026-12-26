"""Shape checks of a library asset, measured on masks (no render).

Moved here from the builder-side ``scripts/dev/assets/items/_shape_checks.py`` at the pilot-3 review's
method pass, so ``asset_sheet.issues`` (self-check, ``recheck``) and the check sheet's "Shape check" row
carry them:

- front box: quadruped / bird front views. The silhouette fills more than ASSET_FRONT_FILL_MAX of its bounding box
  (a box / column); and when near that, a bottom band (ASSET_FRONT_LEG_BAND of the height) of the body shapes is
  solid past ASSET_FRONT_LEG_FILL_MAX (legs fused into a slab). The band leaves out markings / shade shapes, so
  paws tucked in a shade pocket (a seated rabbit) do not count as a slab.
- patch outside: living kinds, every view. A part's later shape whose fill differs from the part's first shape (a
  marking, a shade) with more than ASSET_PATCH_OUT_SHARE of it outside the union of the body shapes, and more than
  ASSET_PATCH_OUT_SIL of the silhouette, pokes past the body edge.
- gap: a style with ``detail.min_gap`` (outline widths): slots narrower than that fill with ink, notches the
  outline ring pinches shut (``gap_measure``).
- dark rim: a stroked shape whose fill is under the outline-lift threshold gets a lighter rim of its own hue on
  both themes (render outline_lift) instead of the one ink: a halo round tyres / socks / bezels. The asset's main
  material is exempt (black fur on purpose: a charcoal rim, rig_render.dark_rim).
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Tuple

from src import constants as C

LIVING = ("biped", "quadruped", "bird", "fish", "snake")
FRONT_BOX_KINDS = ("quadruped", "bird")


def _shapes(rig: Dict[str, Any], px: int) -> Tuple[List[Dict[str, Any]], Tuple[int, int]]:
    """Closed filled shapes at rest as 1-bit masks in one frame: [{pid, i, patch, m}]. ``patch``: a later shape of
    a part whose fill differs from the part's first shape (a marking or shade); on things (not creatures) a later
    stroked shape is one more body piece instead (clusters, candles, knots, multi-leaf parts)."""
    from PIL import Image, ImageDraw
    from src.gallery.visuals import rigs as R
    from src.gallery.visuals import assets as AS
    living = AS.template_of(rig) in LIVING
    T = R.pose_transforms(rig, {})
    ps: List[Dict[str, Any]] = []
    for p in rig["parts"]:
        if p["id"] not in T:
            continue
        shs = p["drawing"].get("shapes") or []
        base = shs[0].get("fill") if shs else None
        for i, sh in enumerate(shs):
            if sh.get("fill") in (None, "none", "transparent") or (sh.get("opacity") or 1) < 0.5:
                continue
            for pts, closed in R.shape_points(sh):
                if closed and len(pts) > 2:
                    ps.append({"pid": p["id"], "i": i, "patch": i > 0 and sh.get("fill") != base
                               and (living or sh.get("stroke") == "none" or sh.get("shape") == "line"),
                               "pp": [R.apply(T[p["id"]], x, y) for x, y in pts]})
    if not ps:
        return [], (0, 0)
    xs = [x for q in ps for x, _y in q["pp"]]
    ys = [y for q in ps for _x, y in q["pp"]]
    x0, y0 = min(xs), min(ys)
    k = px / max(1e-6, max(xs) - x0, max(ys) - y0)
    for q in ps:
        q["k"] = k
    size = (round((max(xs) - x0) * k) + 5, round((max(ys) - y0) * k) + 5)
    for q in ps:
        m = Image.new("1", size, 0)
        ImageDraw.Draw(m).polygon([((x - x0) * k + 2, (y - y0) * k + 2) for x, y in q.pop("pp")], fill=255)
        q["m"] = m
    return ps, size


def _area(m) -> int:
    return m.histogram()[255]


def _union(ms, size):
    from PIL import Image, ImageChops
    u = Image.new("1", size, 0)
    for m in ms:
        u = ImageChops.logical_or(u, m)
    return u


def measure(rig: Dict[str, Any], view: str, px: int = C.ASSET_SHAPE_MASK_PX) -> Dict[str, Any]:
    """One (view-prepared) rig: {flags, sil, patches, outside, box, band} (masks for the overlay)."""
    from PIL import ImageChops
    from src.gallery.visuals import assets as AS
    out: Dict[str, Any] = {"flags": [], "sil": None}
    ps, size = _shapes(rig, px)
    if not ps:
        return out
    tpl = AS.template_of(rig)
    sil = _union([q["m"] for q in ps], size)
    solid = _union([q["m"] for q in ps if not q["patch"]], size)
    patches = _union([q["m"] for q in ps if q["patch"]], size)
    sa = max(1, _area(sil))
    out.update(sil=sil, patches=patches, outside=ImageChops.logical_and(patches, ImageChops.invert(solid)))
    if view == "front" and tpl in FRONT_BOX_KINDS:
        b = sil.getbbox()
        w, h = b[2] - b[0], b[3] - b[1]
        fill = sa / max(1, w * h)
        top = b[3] - round(h * C.ASSET_FRONT_LEG_BAND)
        band = ImageChops.logical_and(solid, ImageChops.invert(patches)).crop((b[0], top, b[2], b[3]))
        bf = _area(band) / max(1, band.width * band.height)
        out.update(box=b, band=top, fill=fill, band_fill=bf)
        if fill > C.ASSET_FRONT_FILL_MAX:
            out["flags"].append(f"front: fills {fill:.2f} of its bounding box (> {C.ASSET_FRONT_FILL_MAX}): reads "
                                "as a box / column; narrow the body under the head, waist in, legs apart with a gap")
        if fill > C.ASSET_FRONT_FILL_MAX * 0.95 and bf > C.ASSET_FRONT_LEG_FILL_MAX:
            out["flags"].append(f"front: bottom {C.ASSET_FRONT_LEG_BAND:.0%} is {bf:.2f} solid as well: legs read "
                                "as slabs / a gate; separate paws, chest above them")
    g = gap_measure(rig, sil, ps[0]["k"])
    if g:
        from PIL import Image
        out["closed"] = Image.fromarray(g["closed"].astype("uint8") * 255).convert("1")
        if g["bad_core"]:
            out["flags"].append(f"gap ({view}): a gap narrower than {g['gap']:g} outline widths fills with ink "
                                "(red in the Shape check row: legs, branches, a tail by the body); move the parts "
                                "apart or join them into one shape")
        if g["bad_pinch"]:
            out["flags"].append(f"gap ({view}): the outline closes a notch into an enclosed hole (red in the "
                                "Shape check row); widen its mouth or fill it")
    if tpl in LIVING:
        for q in ps:
            if not q["patch"]:
                continue
            a = _area(q["m"])
            if a < 30:
                continue
            o = _area(ImageChops.logical_and(q["m"], ImageChops.invert(solid)))
            if o / a > C.ASSET_PATCH_OUT_SHARE and o / sa > C.ASSET_PATCH_OUT_SIL:
                out["flags"].append(f"patch {q['pid']}#{q['i']} ({view}): {o / a:.0%} of it is outside the "
                                    "silhouette (sticks out past the body edge: keep markings inside the part)")
    return out


def _grow(a, r: int):
    """A bool mask dilated r px (alternating 3x3 square / cross steps: an octagon, near a disc)."""
    a = a.copy()
    for i in range(r):
        b = a.copy()
        b[1:, :] |= a[:-1, :]
        b[:-1, :] |= a[1:, :]
        if i % 2 == 0:
            c = b.copy()
            c[:, 1:] |= b[:, :-1]
            c[:, :-1] |= b[:, 1:]
            b = c
        else:
            b[:, 1:] |= a[:, :-1]
            b[:, :-1] |= a[:, 1:]
        a = b
    return a


def _outside(bg):
    """The part of background mask ``bg`` reachable from the frame (its corner pixel is background)."""
    import numpy as np
    from PIL import Image, ImageDraw
    im = Image.fromarray(bg.astype("uint8") * 255).copy()
    ImageDraw.floodfill(im, (0, 0), 128)
    return np.asarray(im) == 128


def gap_measure(rig: Dict[str, Any], sil, k: float) -> Dict[str, Any]:
    """Gaps the outline closes. The style's ``detail.min_gap`` (outline widths): a slot of background narrower than
    that (between legs, branch and arm, ray and disc) fills with ink, or a notch pinches shut into an
    enclosed hole. Measured on the rest silhouette: background lost to an opening by a disc of min_gap / 2
    outline widths, in pieces over ASSET_GAP_CORE_AREA x that radius squared and ASSET_GAP_MIN_SIL of the
    silhouette (a concave corner's or a V notch's fill stays under it), plus specks of outside background
    the outline ring shuts in (ASSET_GAP_HOLE outline widths squared: a window stays a window). {} when the
    style sets no min_gap."""
    import numpy as np
    from src.gallery.visuals import asset_styles as ST
    from src.gallery.visuals import rig_render as RR
    sheet = ST.load(ST._style((rig.get("asset") or {}).get("style") or "")) if (rig.get("asset") or {}).get(
        "style") else None
    gap = (sheet or {}).get("detail", {}).get("min_gap")
    if not gap or sil is None:
        return {}
    _c, ow = RR.outline_of(rig, RR.options(rig), None, RR.asset_size(rig))
    if not ow:
        return {}
    owp = max(1, round(ow * k))
    r = max(1, round(gap * ow * k / 2))
    pad = r + 3
    S = np.pad(np.asarray(sil, dtype=bool), pad)
    lost = ~S & ~_grow(~_grow(S, r), r)
    sil_px = max(1, int(S.sum()))
    core = np.zeros_like(lost)
    for blob in _blobs(lost):
        a = blob.sum()
        if a > C.ASSET_GAP_CORE_AREA * r * r and a > C.ASSET_GAP_MIN_SIL * sil_px:
            core |= blob
    vis = ~_grow(S, owp)
    pinched = np.zeros_like(lost)
    for blob in _blobs(vis & ~_outside(vis) & _outside(~S)):
        if C.ASSET_GAP_HOLE[0] * owp * owp < blob.sum() <= C.ASSET_GAP_HOLE[1] * owp * owp:
            pinched |= blob
    return {"gap": gap, "r": r, "core": int(core.sum()), "pinched": int(pinched.sum()),
            "closed": (core | pinched)[pad:-pad, pad:-pad],
            "bad_core": bool(core.any()), "bad_pinch": bool(pinched.any())}


def _blobs(m):
    """The 8-connected pieces of bool mask ``m`` (flood fill per piece)."""
    import numpy as np
    from PIL import Image, ImageDraw
    left = m.copy()
    out = []
    while left.any() and len(out) < 400:
        y, x = np.unravel_index(np.argmax(left), left.shape)
        im = Image.fromarray(left.astype("uint8") * 255).copy()
        ImageDraw.floodfill(im, (int(x), int(y)), 128)
        blob = np.asarray(im) == 128
        out.append(blob)
        left &= ~blob
    return out


def views(rig: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    """[(view, view-prepared rig)], the drawn view first."""
    from src.gallery.visuals import assets as AS
    drawn = (rig.get("asset") or {}).get("drawn", "side")
    out = [(drawn, rig)]
    for view in rig.get("views") or {}:
        if view == drawn:
            continue
        try:
            out.append((view, AS.prepare(rig, {"view": view}, "view")[0]))
        except Exception:
            continue
    return out


def dark_rims(rig: Dict[str, Any]) -> List[str]:
    """Stroked shapes (every drawing, swaps included) whose fill would get the dark-fill rim instead of the ink."""
    from src.gallery.visuals import rig_render as RR
    opts = RR.options(rig)
    if not opts.get("outline_lift") or opts.get("outline") in ("none", "parts"):
        return []
    need = C.ASSET_OUTLINE_DARK_DE + C.ASSET_OUTLINE_LIFT_MARGIN
    main = str(((rig.get("asset") or {}).get("main")) or "")
    bad: Dict[str, float] = {}
    for p in rig["parts"]:
        for d in [p["drawing"]] + list((p.get("swaps") or {}).values()):
            for sh in (d or {}).get("shapes") or []:
                if sh.get("stroke") == "none" or sh.get("shape") == "line":
                    continue
                if main and str(sh.get("fill") or "").split(".")[0] == "$" + main:
                    continue
                fill = RR.resolve(rig, sh.get("fill"), None, opts)
                if isinstance(fill, str) and fill.startswith("#") and RR.dark_delta(fill) < need:
                    bad[str(sh.get("fill"))] = RR.dark_delta(fill)
    return [f"dark rim: stroked fill {f} is {de:.0f} from the dark ground (< {need:g}): it gets a grey rim of its "
            f"own instead of the ink on both themes; lighten it (e.g. #555a63 grey, #5d4037 brown) or stroke none"
            for f, de in sorted(bad.items())]


def shape_flags(rig: Dict[str, Any]) -> Tuple[List[str], List[Tuple[str, Dict[str, Any]]]]:
    """(flags, [(view, measure)]) for a validated rig."""
    got = [(v, measure(vr, v)) for v, vr in views(rig)]
    return [f for _v, m in got for f in m["flags"]] + dark_rims(rig), got


def shape_checks(raw: Dict[str, Any]) -> Tuple[List[str], List[Tuple[str, Dict[str, Any]]]]:
    """(``shape: ...`` flags, [(view, measure)]) for a raw rig; ([], []) when it does not validate."""
    from src.gallery.visuals import rigs as R
    rig, errors = R.validate_rig(copy.deepcopy(raw))
    if errors or not rig:
        return [], []
    flags, got = shape_flags(rig)
    return [f"shape: {f}" for f in flags], got


def overlay_tile(m: Dict[str, Any], view: str, h: int = 260):
    """Picture of one measure: silhouette grey, markings blue, outside red, front box + leg band."""
    from PIL import Image, ImageDraw
    sil = m.get("sil")
    if sil is None:
        return Image.new("RGBA", (h, h), (0, 0, 0, 0))
    W, H = sil.size
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    im.paste((150, 144, 134, 255), (0, 0), sil)
    im.paste((110, 150, 200, 255), (0, 0), m["patches"])
    im.paste((214, 48, 30, 255), (0, 0), m["outside"])
    if m.get("closed") is not None:
        im.paste((214, 48, 30, 255), (0, 0), m["closed"])
    d = ImageDraw.Draw(im)
    if m.get("box"):
        b = m["box"]
        bad = m["fill"] > C.ASSET_FRONT_FILL_MAX
        col = (214, 48, 30, 255) if bad else (60, 140, 70, 255)
        d.rectangle([b[0], b[1], b[2] - 1, b[3] - 1], outline=col, width=max(2, W // 160))
        d.line([(b[0], m["band"]), (b[2], m["band"])], fill=col, width=max(1, W // 250))
    k = h / max(1, H)
    return im.resize((max(1, round(W * k)), h), Image.LANCZOS)


def overlay_tiles(got: List[Tuple[str, Dict[str, Any]]]) -> List[Tuple[str, Any]]:
    """Captioned overlay tiles for the check sheet's "Shape check" row."""
    tiles = []
    for v, m in got:
        cap = v
        if m.get("box"):
            cap += f"  fill {m['fill']:.2f} / legs {m['band_fill']:.2f}"
        out_px = _area(m["outside"]) if m.get("sil") is not None else 0
        if out_px:
            cap += f"  outside {out_px / max(1, _area(m['sil'])):.1%}"
        if m.get("closed") is not None and _area(m["closed"]):
            cap += "  gap closes"
        tiles.append((cap, overlay_tile(m, v)))
    return tiles


SHAPE_ROW = ("Shape check (grey body, blue markings, red = marking outside the body or a gap the outline closes; box = "
             "front fill, line = leg band)")
