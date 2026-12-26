"""Asset style sheets (``ASSET_STYLES_DIR/<style>.json``) and the asset prompt.

A style sheet is data: how every asset of that style looks (palette rules and swatches, outline, shading tones,
proportions per kind template, corner rounding, detail budget, texture) plus ``render``: the rig render options
(rig_render.SPEC) the style switches on. A rig whose ``asset.style`` names a sheet draws with the sheet's
``render`` under its own (``rig_render.options``), so a style change reaches every asset of that style.

``check(rig)`` = the style's measurable rules (colour count, main colour range, head share, detail budget, smallest
feature, sharp corners); ``prompt(item, style)`` fills the asset prompt (the ``## Prompt`` block of the guide
``Manual/Agent/Guides/Making assets``) with the item, its kind template, the style sheet and examples. Pure apart
from reading the sheets and the guide (mtime-cached).

Papercraft, line_icon, pixel cut by the user; ``render`` sets the one ``ground_shadow`` kind; ``corners``
may cap the corner radius and the share of round shapes; ``prompt(item, styles)`` fills the prompt for one
style or for all (one agent, one shared structure, every style).
"""
from __future__ import annotations

import colorsys
import json
import os
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.gallery.visuals.words import close as _close, snake as _snake

STYLES = C.ASSET_STYLES
TEXT_KEYS = ("look", "palette", "outline", "shading", "proportions", "corners", "detail", "texture")
SIGNATURE_KEYS = ("shape", "outline", "shading", "proportions")
CONSTRUCTION_KEYS = ("rule", "living", "objects")
NEUTRAL_SLOTS = re.compile(r"^(line|ink|outline|eye|eyes|pupil|dark|white|paper|shine|nose|mouth|inner|"
                           r"accent\w*|\w+_shade|\w+_light|\w+_far)$")
TEMPLATE_NOTES = {
    "biped": "Side view facing right, ground y 0. hips (root) -> spine/chest -> neck -> head; arm_upper -> arm_lower "
             "-> hand on the chest; leg_upper -> leg_lower -> foot on the hips. _r = near side (z > 0, drawn over "
             "the body), _l = far side (z < 0, shade tone). Front view: swaps that face the viewer.",
    "quadruped": "Side view facing right, ground y 0. hips (root, hind body) -> chest (front body) -> neck -> head; "
                 "front legs arm_upper -> arm_lower -> hand on the chest, hind legs leg_upper -> leg_lower -> foot on "
                 "the hips; tail_1.. on the hips; ears ear_l / ear_r and eye_r on the head. _r = near side (z > 0), "
                 "_l = far side (z < 0, shade tone, offset a little back and up).",
    "bird": "Side view facing right. hips (root, body) -> neck -> head; wing_l (far, behind) / wing_r (near) on the "
            "body, wing_tip_* on them; legs leg_upper -> leg_lower -> foot; tail_1 on the hips.",
    "fish": "Side view facing right. hips (root, body) -> head; tail_1 -> tail_2 -> tail_3 (swims by bending the "
            "chain); fin_top, fin_l (far), fin_r (near).",
    "snake": "Side view facing right. hips (root) -> tail_1 .. tail_6 (back), neck -> head (front); segments overlap "
             "at joints so bends have no gaps.",
    "plant": "stem_1 (root, at the ground) -> stem_2 .. stem_6 up the plant; leaf / bloom on the stems (they sway).",
    "object_rigid": "body (root) standing on y 0; optional screen / prop parts. One piece unless something moves. "
                    "The drawn view shows the face it is known by: \"side\" = its long face; a flat face-on thing "
                    "(clipboard, newspaper, card, monitor, keyboard, pizza, coin) shows that face (its items row may "
                    "say drawn front). Long thin things (pencil, pen, key, wrench, hammer, magnifying glass) lean "
                    "about 40 deg like the emoji, working end (tip, head, jaws, lens) up and right, then r.ground() "
                    "stands the lowest point on y 0 and centres x; size_cm h = drawn height, w = drawn width. The lean is "
                    "for one thing on its own (a knife, a spoon); a crossed pair (fork and knife) leans one each way "
                    "in an X, one working end up-left; a place setting keeps its cutlery upright beside the plate. "
                    "Clothing and accessories (shirt, coat, dress, tie, hat, crown, glasses, backpack) are drawn "
                    "face-on as worn: drawn front (r.asset(drawn=\"front\")), and r.wear(...) says how a person "
                    "wears or holds it.",
    "object_hinged": "body (root) on y 0; the moving piece (lid, door, screen, handle) is its own part with its joint "
                     "ON the hinge; states name the poses (open / closed, on / off). Fold kinds: back hinge (laptop, "
                     "toolbox, briefcase: three-quarter lid folds with scale_y about the hinge, closed drawing = "
                     "hinge_fold(points, hinge_y, k)); front / bottom hinge (mailbox door, oven: the same about its "
                     "lower edge); lift only (padlock shackle: state y); flaps (a box: one part + hinge each). A "
                     "squash is the part's own drawing: children (a handle on the lid) set the same scale per state. "
                     "The main (rest) drawing is the emoji's look (closed for a box, open for scissors) and one "
                     "state equals it.",
    "vehicle_wheeled": "Side view facing right. body (root) with wheel_1 (rear) .. wheel_4 parts, each joint at its "
                       "axle centre and drawn round it (so it can spin); door / lid as hinged parts.",
}
_LOCK = threading.Lock()
_CACHE: Dict[str, Tuple[Any, Any]] = {}


_FACE_KIT_STD = ("mouth", "brow_r", "brow_l")

def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _style(v: Any) -> str:
    from src.gallery.visuals.assets import _style as as_style
    return as_style(v)


# ── loading and validation ────────────────────────────────────────────────

def validate(raw: Any) -> Tuple[Dict[str, Any], List[str]]:
    """(sheet, errors "path: fix") for a style sheet object."""
    from src.gallery.visuals import rig_render as RR
    errs: List[str] = []
    if not isinstance(raw, dict):
        return {}, ['a style sheet object {"key", "label", "summary", "look", "palette", ..., "render"}']
    sheet = dict(raw)
    key = _snake(sheet.get("key"))
    if key not in STYLES:
        errs.append(f"key: one of {', '.join(STYLES)}" + _close(key, STYLES))
    for k in ("label", "summary", "look"):
        if not isinstance(sheet.get(k), str) or not sheet[k].strip():
            errs.append(f"{k}: a sentence")
    for k in TEXT_KEYS[1:]:
        sec = sheet.get(k)
        if not isinstance(sec, dict) or not str(sec.get("rule") or "").strip():
            errs.append(f"{k}: an object with a rule sentence")
    sig = sheet.get("signature")
    if not (isinstance(sig, dict) and str(sig.get("rule") or "").strip()
            and all(str(sig.get(k) or "").strip() for k in SIGNATURE_KEYS)):
        errs.append('signature: {"rule": "how to tell this style without a label", '
                    + ", ".join(f'"{k}": "..."' for k in SIGNATURE_KEYS) + "}")
    con = sheet.get("construction")
    if not (isinstance(con, dict) and all(str(con.get(k) or "").strip() for k in CONSTRUCTION_KEYS)
            and isinstance(con.get("reference"), list) and con["reference"]
            and all(isinstance(x, str) and x.strip() for x in con["reference"])):
        errs.append('construction: {"rule": "...", "living": "how bodies, heads, limbs, tails are built", '
                    '"objects": "how solids are built", "reference": ["pack item ids that show the look"]}')
    pal = sheet.get("palette") or {}
    mc = _num(pal.get("max_colours"))
    if mc is None or not 2 <= mc <= 32:
        errs.append("palette.max_colours: 2-32")
    for k in ("saturation", "lightness"):
        r = pal.get(k)
        if not (isinstance(r, list) and len(r) == 2 and all(_num(x) is not None and 0 <= x <= 1 for x in r)
                and r[0] <= r[1]):
            errs.append(f"palette.{k}: [low, high] in 0-1")
    sw = pal.get("swatches")
    if not isinstance(sw, dict) or not sw or not all(re.match(r"^#[0-9a-fA-F]{6}$", str(c)) for c in sw.values()):
        errs.append("palette.swatches: {name: \"#rrggbb\"}")
    shd = sheet.get("shading") or {}
    if _num(shd.get("tones")) not in (0, 1, 2, 3):
        errs.append("shading.tones: 0-3")
    pro = sheet.get("proportions") or {}
    hs = pro.get("head_share")
    if not isinstance(hs, dict) or not hs:
        errs.append('proportions.head_share: {"biped": [low, high], ...} (head height / asset height)')
    else:
        for tpl, r in hs.items():
            if not (isinstance(r, list) and len(r) == 2 and all(_num(x) is not None and 0 < x < 1 for x in r)):
                errs.append(f"proportions.head_share.{tpl}: [low, high] between 0 and 1")
    for age, r in (pro.get("head_share_age") or {}).items():
        if age not in C.ASSET_AGES or not (isinstance(r, list) and len(r) == 2
                                           and all(_num(x) is not None and 0 < x < 1 for x in r)):
            errs.append(f"proportions.head_share_age.{age}: {{age ({', '.join(C.ASSET_AGES)}): [low, high]}} "
                        "(biped head height / asset height)")
    for k in ("eyes", "limbs"):
        if not str(pro.get(k) or "").strip():
            errs.append(f"proportions.{k}: a sentence")
    if not isinstance((sheet.get("corners") or {}).get("sharp_polys"), bool):
        errs.append("corners.sharp_polys: true | false")
    det = sheet.get("detail") or {}
    for k, lo, hi in (("max_parts", 1, 200), ("max_shapes", 1, 600), ("min_feature", 0.0, 0.2)):
        v = _num(det.get(k))
        if v is None or not lo <= v <= hi:
            errs.append(f"detail.{k}: {lo:g}-{hi:g}")
    if "size_tolerance" in det and not (_num(det["size_tolerance"]) is not None and 0 < _num(det["size_tolerance"]) <= 0.5):
        errs.append("detail.size_tolerance: 0-0.5 (drawn w / h vs size_cm; default C.ASSET_SIZE_RATIO_TOLERANCE)")
    if "min_gap" in det and not (_num(det["min_gap"]) is not None and 0 <= _num(det["min_gap"]) <= 10):
        errs.append("detail.min_gap: 0-10 (outline widths)")
    opts, rerrs = RR.clean(sheet.get("render"), "render")
    errs += rerrs
    sheet["render"] = opts
    if not rerrs and "ground_shadow" not in opts:
        errs.append(f"render.ground_shadow: {' | '.join(C.ASSET_GROUND_SHADOWS)} (the one ground shadow the style casts)")
    cor = sheet.get("corners") or {}
    for k in ("max_radius", "max_round_share"):
        if k in cor and not (_num(cor[k]) is not None and 0 <= _num(cor[k]) <= 1):
            errs.append(f"corners.{k}: 0-1")
    kinds = sheet.get("kinds")
    if kinds is not None:
        if not isinstance(kinds, dict):
            errs.append('kinds: {"living": {"kinds": ["character", ...], "rule": "...", ...}}')
            kinds = {}
        clean_kinds = {}
        for name, row in kinds.items():
            where = f"kinds.{name}"
            if not isinstance(row, dict) or not str(row.get("rule") or "").strip():
                errs.append(f"{where}: an object with a rule sentence")
                continue
            ks = row.get("kinds")
            if not (isinstance(ks, list) and ks and all(k in C.ASSET_KINDS for k in ks)):
                errs.append(f"{where}.kinds: asset kinds from {', '.join(C.ASSET_KINDS)}")
            for k, lo, hi in (("tones", 0, 3), ("max_shapes", 1, 600), ("max_parts", 1, 200), ("max_lines", 0, 200)):
                if k in row and not (_num(row[k]) is not None and lo <= _num(row[k]) <= hi):
                    errs.append(f"{where}.{k}: {lo}-{hi}")
            for tpl, band in (row.get("head_share") or {}).items():
                if not (isinstance(band, list) and len(band) == 2 and all(_num(x) is not None and 0 < x < 1 for x in band)):
                    errs.append(f"{where}.head_share.{tpl}: [low, high] between 0 and 1")
            ropts, rerr = RR.clean(row.get("render"), f"{where}.render")
            errs += rerr
            clean_kinds[name] = {**row, "render": ropts}
        sheet["kinds"] = clean_kinds
    for k in ("do", "avoid"):
        if not (isinstance(sheet.get(k), list) and all(isinstance(x, str) for x in sheet[k])):
            errs.append(f"{k}: a list of short phrases")
    return sheet, errs


def _path(style: str) -> str:
    return os.path.join(C.ASSET_STYLES_DIR, f"{style}.json")


def load(style: Any) -> Optional[Dict[str, Any]]:
    """The style sheet (validated, cached by mtime), None for an unknown style or a broken file."""
    key = _style(style)
    if key not in STYLES:
        return None
    path = _path(key)
    try:
        mt = os.stat(path).st_mtime_ns
    except OSError:
        return None
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and hit[0] == mt:
            return hit[1]
    try:
        with open(path, encoding="utf-8") as fh:
            sheet, errs = validate(json.load(fh))
    except (OSError, ValueError):
        sheet, errs = {}, ["unreadable"]
    out = None if errs else sheet
    with _LOCK:
        _CACHE[key] = (mt, out)
    return out


def sheets() -> Dict[str, Dict[str, Any]]:
    return {s: sh for s in STYLES for sh in [load(s)] if sh}


def kind_rule(sheet: Optional[Dict[str, Any]], kind: Any) -> Dict[str, Any]:
    """The sheet's ``kinds`` row for an asset kind ({} when none)."""
    for row in ((sheet or {}).get("kinds") or {}).values():
        if kind and kind in (row.get("kinds") or ()):
            return row
    return {}


def render_defaults(style: Any, kind: Any = None) -> Dict[str, Any]:
    """Render options of a style (under the rig's own ``render``), with the sheet's rule for ``kind`` over them."""
    sh = load(style) if style else None
    if not sh:
        return {}
    return {**sh["render"], **(kind_rule(sh, kind).get("render") or {})}


# ── measurable style rules ────────────────────────────────────────────────

def _hls(c: str) -> Optional[Tuple[float, float, float]]:
    if not (isinstance(c, str) and re.match(r"^#[0-9a-fA-F]{6}$", c)):
        return None
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(r, g, b)


def _shape_extent(sh: Dict[str, Any]) -> Optional[float]:
    t = sh.get("shape")
    if t == "circle":
        return 2 * (_num(sh.get("r")) or 0)
    if t == "ellipse":
        return 2 * min(_num(sh.get("rx")) or 0, _num(sh.get("ry")) or 0)
    if t == "capsule":
        return 2 * min(_num(sh.get("r")) or 0, _num(sh.get("r2", sh.get("r"))) or 0)
    if t == "line":
        return 2 * (_num(sh.get("width")) or 0)
    if t == "poly":
        pts = sh.get("points") or []
        if len(pts) < 3:
            return None
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(max(xs) - min(xs), max(ys) - min(ys))
    return None


def _drawings(p: Dict[str, Any]):
    yield p.get("drawing") or {"shapes": p.get("shapes") or []}
    for d in (p.get("swaps") or {}).values():
        yield d


def _in_poly(x: float, y: float, poly: Any) -> bool:
    inside, j = False, len(poly) - 1
    for i in range(len(poly)):
        (xi, yi), (xj, yj) = poly[i], poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            inside = not inside
        j = i
    return inside


def visible_shapes(drawing: Dict[str, Any]) -> int:
    """The shapes a drawing shows: filled shapes of one fill and stroke that overlap merge into one outline (a
    puffy coat's bumps, a cloud's lobes) and count once; lines and other shapes count each."""
    from src.gallery.visuals import rigs as R
    shapes = drawing.get("shapes") or []
    groups: List[Tuple[Any, List[List[Tuple[float, float]]]]] = []
    n = 0
    for sh in shapes:
        polys = [pts for pts, closed in R.shape_points(sh) if closed and len(pts) > 2]
        if sh.get("shape") == "line" or not polys or not isinstance(sh.get("fill"), str):
            n += 1
            continue
        look = (sh["fill"], sh.get("stroke"), sh.get("opacity"))
        hit = [g for g in groups if g[0] == look and any(
            any(_in_poly(x, y, q) for poly in polys for x, y in poly) or
            any(_in_poly(x, y, poly) for poly in polys for x, y in q) for q in g[1])]
        merged = (look, polys + [q for g in hit for q in g[1]])
        groups = [g for g in groups if not any(g is h for h in hit)] + [merged]
    return n + len(groups)


def _filleted(points: Any, most: float = C.ASSET_FILLET_MAX_TURN) -> bool:
    """A plain poly whose every corner turns by at most ``most`` degrees (a ``fillet`` / ``ellipse_points`` hull:
    many small turns) has no sharp corner, smooth or not."""
    import math
    pts = [p for i, p in enumerate(points or []) if i == 0 or p != points[i - 1]]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 6:
        return False
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % len(pts)]
        t0 = math.atan2(p[1] - a[1], p[0] - a[0])
        t1 = math.atan2(b[1] - p[1], b[0] - p[0])
        if abs((math.degrees(t1 - t0) + 180) % 360 - 180) > most:
            return False
    return True


def check(rig: Dict[str, Any], style: Any = None) -> List[str]:
    """The style sheet's measurable rules on a validated rig: what breaks them (empty = fine)."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import rigs as R
    meta = rig.get("asset") or {}
    key = _style(style or meta.get("style") or "")
    sheet = load(key) if key else None
    if not sheet:
        return [f"style: one of {', '.join(STYLES)} (asset.style) so the style sheet applies"] if not key else \
            [f"style {key!r}: no style sheet" + _close(key, STYLES)]
    out: List[str] = []
    cols = {k: v for k, v in (rig.get("colours") or {}).items() if isinstance(v, str)}
    distinct = {v.lower() for v in cols.values() if v.startswith("#")}
    mc = int(sheet["palette"]["max_colours"])
    if len(distinct) > mc:
        out.append(f"palette: {len(distinct)} colours, {key} allows {mc} (merge near tones)")
    main = meta.get("main") or next((k for k in cols if not NEUTRAL_SLOTS.match(k)), "")
    hls = _hls(cols.get(main, ""))
    if hls and _is_neutral(hls, sheet):
        hls = None
    if hls:
        _h, lt, sat = hls
        s0, s1 = sheet["palette"]["saturation"]
        l0, l1 = sheet["palette"]["lightness"]
        if not s0 - 0.02 <= sat <= s1 + 0.02:
            out.append(f"palette: main colour {main} {cols[main]} saturation {sat:.2f}, {key} wants {s0:g}-{s1:g}")
        if not l0 - 0.02 <= lt <= l1 + 0.02:
            out.append(f"palette: main colour {main} {cols[main]} lightness {lt:.2f}, {key} wants {l0:g}-{l1:g}")
    parts = rig.get("parts") or []
    krule = kind_rule(sheet, meta.get("kind"))
    det = {**sheet["detail"], **{k: krule[k] for k in ("max_shapes", "max_parts") if k in krule}}
    n_shapes = sum(visible_shapes(p.get("drawing") or {}) for p in parts)
    counted = [p for p in parts if (p.get("std") or p.get("id")) not in _FACE_KIT_STD and not _empty_part(p)]
    if len(counted) > det["max_parts"]:
        out.append(f"detail: {len(counted)} parts (face mouth / brows and empty pivots not counted), {key} budget "
                   f"{int(det['max_parts'])}")
    if n_shapes > det["max_shapes"]:
        out.append(f"detail: {n_shapes} shapes, {key} budget {int(det['max_shapes'])}")
    x0, y0, x1, y1 = R.bounds(rig)
    size = max(1.0, x1 - x0, y1 - y0)
    tiny = []
    sharp = []
    for p in parts:
        for sh in (p.get("drawing") or {}).get("shapes") or []:
            e = _shape_extent(sh)
            if e is not None and 0 < e < det["min_feature"] * size:
                tiny.append(p["id"])
            if sh.get("shape") == "poly" and not sh.get("smooth") and len(sh.get("points") or []) > 2 \
                    and sh.get("stroke") != "none" and not _filleted(sh["points"]):
                sharp.append(p["id"])
    if tiny:
        out.append(f"detail: shapes under {det['min_feature']:g} of the size ({det['min_feature'] * size:.1f} px) "
                   f"in {', '.join(sorted(set(tiny))[:6])} (they vanish or turn to dots)")
    if sharp and not sheet["corners"]["sharp_polys"]:
        out.append(f"corners: sharp polys in {', '.join(sorted(set(sharp))[:6])} ({key}: smooth: true)")
    out += _kind_checks(rig, sheet, krule, key, size)
    tpl = AS.template_of(rig)
    band = ((krule.get("head_share") or {}).get(tpl) or (sheet["proportions"].get("head_share") or {}).get(tpl))
    age = (rig.get("asset") or {}).get("age")
    who = key
    if tpl == "biped" and age and (sheet["proportions"].get("head_share_age") or {}).get(age):
        band = sheet["proportions"]["head_share_age"][age]
        who = f"{key} {age}"
    heads = [p for p in parts if p.get("std") == "head" or p["id"] == "head"]
    if band and heads and y1 - y0 > 0:
        def geo(sh):
            return json.dumps({k: v for k, v in sh.items() if k not in ("fill", "stroke", "opacity", "stroke_width")},
                              sort_keys=True)

        def bare(d):
            shs = d.get("shapes") or []
            hg = {geo(sh) for sh in shs if _horn(sh)}
            return [pt for sh in shs if not _horn(sh) and geo(sh) not in hg for pp, _c in R.shape_points(sh)
                    for pt in pp]
        pts = bare(heads[0]["drawing"])
        tall = y1 - y0
        if any(_horn(sh) for q in parts for sh in (q.get("drawing") or {}).get("shapes") or []):
            ys = [y for q in parts for _x, y in bare(q.get("drawing") or {})]
            tall = (max(ys) - min(ys)) if ys else tall
        if AS.plan_of(rig) == "insect":
            pts = []
        if pts and tall > 0:
            share = (max(y for _x, y in pts) - min(y for _x, y in pts)) / tall
            if not band[0] - 0.02 <= share <= band[1] + 0.02:
                out.append(f"proportions: head is {share:.2f} of the height, {who} wants {band[0]:g}-{band[1]:g} "
                           f"({sheet['proportions']['rule'].split('.')[0].lower()})")
    out += _palette_rules(rig, sheet, key, cols, main)
    own = rig.get("render") or {}
    style_render = render_defaults(key, meta.get("kind"))
    copied = [k for k, v in own.items() if style_render.get(k) == v]
    if copied:
        out.append(f"render: {', '.join(copied)} repeat the style sheet; leave them out so style changes reach "
                   "this asset")
    shadow = [k for k in own if k in ("ground_shadow", "long_shadow") and k not in copied]
    if shadow:
        out.append(f"render: {', '.join(shadow)} on the asset; the style casts one ground shadow "
                   f"({style_render.get('ground_shadow', 'ellipse')}) for every asset: leave it out")
    return out


def _horn(sh: Dict[str, Any]) -> bool:
    """A horn / antler shape (its fill slot), left out of the head share."""
    fill = str(sh.get("fill") or "")
    slot = fill[1:].split(".")[0] if fill.startswith("$") else ""
    return any(slot == k or slot.startswith(k + "_") for k in C.ASSET_HEAD_SKIP_SLOTS)


def _round_shape(sh: Dict[str, Any]) -> bool:
    t = sh.get("shape")
    return t in ("ellipse", "circle", "capsule") or (t == "poly" and bool(sh.get("smooth"))) or (
        t == "path" and bool(re.search(r"[Aa]\s*[\d.]", str(sh.get("d") or ""))) and _arc_share(sh) > 0.3)


def _arc_share(sh: Dict[str, Any]) -> float:
    """Largest arc radius of a path / its short side (a rounded rect's corner radius share)."""
    from src.gallery.visuals import rigs as R
    radii = [float(a) for a in re.findall(r"[Aa]\s*([\d.]+)[ ,]", str(sh.get("d") or ""))]
    pts = [pt for pp, _c in R.shape_points(sh) for pt in pp]
    if not radii or not pts:
        return 0.0
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    short = max(1e-6, min(max(xs) - min(xs), max(ys) - min(ys)))
    return max(radii) / short


def _kind_checks(rig: Dict[str, Any], sheet: Dict[str, Any], krule: Dict[str, Any], key: str, size: float
                 ) -> List[str]:
    """Corner radius / round-shape share (``corners``), and the kind rule's tones and detail-line budget."""
    out: List[str] = []
    cor = sheet.get("corners") or {}
    big = []
    for p in rig.get("parts") or []:
        if str(p.get("std") or p["id"]).startswith(("eye", "brow", "mouth", "nose")):
            continue
        for sh in (p.get("drawing") or {}).get("shapes") or []:
            e = _shape_extent(sh)
            if sh.get("shape") != "line" and (e is None or e >= 0.06 * size):
                big.append((p["id"], sh))
    mr = _num(cor.get("max_radius"))
    if mr is not None:
        wide = sorted({pid for pid, sh in big if sh.get("shape") == "path" and _arc_share(sh) > mr + 0.01})
        if wide:
            out.append(f"corners: corner radius over {mr:g} of the short side in {', '.join(wide[:6])} ({key}: "
                       "crisper, smaller radius)")
    share = _num(cor.get("max_round_share"))
    if share is not None and len(big) >= 4:
        rnd = [pid for pid, sh in big if _round_shape(sh)]
        if len(rnd) / len(big) > share + 0.01:
            out.append(f"corners: {len(rnd)} of {len(big)} body shapes are ellipses / capsules / smooth blobs "
                       f"(share {len(rnd) / len(big):.2f}, {key} allows {share:g}): straighter sides, small corners")
    tones = _num(krule.get("tones"))
    if tones is not None:
        used = set()
        for p in rig.get("parts") or []:
            for sh in (p.get("drawing") or {}).get("shapes") or []:
                for k in ("fill", "stroke"):
                    m = re.match(r"^\$\w+\.(shade|light)$", str(sh.get(k) or ""))
                    if m:
                        used.add(m.group(1))
        if len(used) > tones or (tones < 2 and "light" in used):
            out.append(f"shading: {', '.join(sorted(used))} tones used; {key} {rig['asset'].get('kind')} assets use "
                       f"{int(tones)} tone{'s' if tones != 1 else ''} ({krule['rule'].split('.')[0].lower()})")
    ml = _num(krule.get("max_lines"))
    if ml is not None:
        n = sum(1 for p in rig.get("parts") or [] for sh in (p.get("drawing") or {}).get("shapes") or []
                if sh.get("shape") == "line" and not str(p.get("std") or p["id"]).startswith(("eye", "mouth")))
        if n > ml:
            out.append(f"detail: {n} detail lines; {key} {rig['asset'].get('kind')} assets have at most {int(ml)}")
    return out


NATURAL_KINDS = ("creature", "plant", "food")


def _rgb_dist(a: str, b: str) -> float:
    ca, cb = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (a, b))
    return sum((x - y) ** 2 for x, y in zip(ca, cb)) ** 0.5


def _palette_rules(rig: Dict[str, Any], sheet: Dict[str, Any], key: str, cols: Dict[str, str], main: str
                   ) -> List[str]:
    pal = sheet["palette"]
    meta = rig.get("asset") or {}
    out: List[str] = []
    mc = cols.get(main, "")
    if not _hls(mc):
        return out
    free = [n for n in pal.get("free_colour") or [] if n in (pal.get("swatches") or {})]
    if free and meta.get("kind") not in NATURAL_KINDS:
        sw = pal["swatches"]
        near = [n for n, c in sw.items() if _rgb_dist(mc.lower(), c.lower()) <= 24]
        if not near:
            out.append(f"palette: main colour {main} {mc} is not a {key} free colour ({', '.join(f'{n} {sw[n]}' for n in free)}); "
                       "things with no natural colour use one of them")
    ns = _num(pal.get("natural_saturation"))
    if ns is not None and meta.get("kind") in NATURAL_KINDS:
        over = [f"{k} {v} ({_hls(v)[2]:.2f})" for k, v in cols.items()
                if _hls(v) and _hls(v)[2] > ns + 0.02 and not k.startswith("eye")]
        if over:
            out.append(f"palette: natural colours over saturation {ns:g}: {', '.join(over[:5])} (desaturate)")
    return out


def _is_neutral(hls: Tuple[float, float, float], sheet: Dict[str, Any]) -> bool:
    """A neutral colour by the sheet's ``neutral_main``: low saturation, or near white / near black (HLS saturation
    says little there: a cream mug reads white)."""
    neutral = _num(sheet["palette"].get("neutral_main"))
    if neutral is None:
        return False
    return hls[2] <= neutral or hls[1] >= 0.88 or hls[1] <= 0.15


def swatch_issues(sheet: Dict[str, Any]) -> List[str]:
    """Swatches that could be a main colour but sit outside the sheet's own main-colour band (saturation /
    lightness); detail swatches (ink, skin ...) and neutrals the sheet allows are skipped."""
    pal = sheet["palette"]
    s0, s1 = pal["saturation"]
    l0, l1 = pal["lightness"]
    out = []
    for n, c in (pal.get("swatches") or {}).items():
        h = _hls(c)
        if not h or NEUTRAL_SLOTS.match(n) or n == "skin" or _is_neutral(h, sheet):
            continue
        if h and not (s0 - 0.02 <= h[2] <= s1 + 0.02 and l0 - 0.02 <= h[1] <= l1 + 0.02):
            out.append(f"swatch {n} {c}: lightness {h[1]:.2f}, saturation {h[2]:.2f} (band {l0:g}-{l1:g}, {s0:g}-{s1:g})")
    return out


def edge_contrast(rig: Dict[str, Any], im: Any, style: Any = None) -> List[str]:
    """Colours on the silhouette edge of a rendered still (RGBA, no ground shadow) outside the sheet's
    ``palette.edge_lightness``: too light vanishes on the light page, too dark on the dark theme. [] when the
    sheet sets no band."""
    meta = rig.get("asset") or {}
    sheet = load(_style(style or meta.get("style") or ""))
    band = ((sheet or {}).get("palette") or {}).get("edge_lightness")
    if not (isinstance(band, list) and len(band) == 2):
        return []
    import numpy as np
    a = np.asarray(im.getchannel("A"), dtype=np.uint8)
    rgb = np.asarray(im.convert("RGB"), dtype=np.float32)
    solid = a >= 250
    empty = a < 64
    near = np.zeros_like(empty)
    for dy in (-3, -2, -1, 0, 1, 2, 3):
        for dx in (-3, -2, -1, 0, 1, 2, 3):
            near |= np.roll(np.roll(empty, dy, 0), dx, 1)
    edge = solid & near
    n = int(edge.sum())
    if n < 20:
        return []
    px = rgb[edge] / 255.0
    lt = (px.max(1) + px.min(1)) / 2
    slots = {k: v for k, v in (rig.get("colours") or {}).items() if _hls(v)}
    out = []
    for which, mask, why in (("light", lt > band[1] + 0.01, "melts into the light page"),
                             ("dark", lt < band[0] - 0.01, "melts into the dark theme")):
        share = float(mask.sum()) / n
        if share < 0.04:
            continue
        mean = px[mask].mean(0) * 255
        hexc = "#%02x%02x%02x" % tuple(int(round(x)) for x in mean)
        slot = min(slots, key=lambda k: _rgb_dist(slots[k].lower(), hexc)) if slots else "?"
        out.append(f"contrast: {share:.0%} of the silhouette edge is too {which} (about {hexc}, slot {slot}): {why}; "
                   f"keep edge colours at lightness {band[0]:g}-{band[1]:g}")
    return out


def dark_contrast(rig: Dict[str, Any], im: Any, style: Any = None) -> List[str]:
    """Share of the silhouette that does not stand out from the dark theme's ground in a still rendered on the dark
    theme (RGBA, no ground shadow): a boundary pixel passes when the outline or the fill within a few px of
    it differs from the ground by at least the sheet's ``palette.dark_contrast`` (lightness). [] when the
    sheet sets no value."""
    meta = rig.get("asset") or {}
    sheet = load(_style(style or meta.get("style") or ""))
    need = _num(((sheet or {}).get("palette") or {}).get("dark_contrast"))
    if need is None:
        return []
    import numpy as np
    a = np.asarray(im.getchannel("A"), dtype=np.float32) / 255.0
    rgb = np.asarray(im.convert("RGB"), dtype=np.float32) / 255.0
    bg = np.array([int(C.ASSET_SHEET_DARK[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32) / 255.0
    comp = rgb * a[..., None] + bg * (1 - a[..., None])
    lt = (comp.max(2) + comp.min(2)) / 2
    gap = np.abs(lt - (bg.max() + bg.min()) / 2)
    solid, empty = a >= 0.8, a < 0.25
    edge = solid & (np.roll(empty, 1, 0) | np.roll(empty, -1, 0) | np.roll(empty, 1, 1) | np.roll(empty, -1, 1))
    n = int(edge.sum())
    if n < 20:
        return []
    d = max(3, int(round(C.ASSET_DARK_CONTRAST_DEPTH * max(im.size))))
    best = np.where(solid, gap, 0.0)
    for axis in (0, 1):
        acc = best.copy()
        for k in range(1, d + 1):
            acc = np.maximum(acc, np.maximum(np.roll(best, k, axis), np.roll(best, -k, axis)))
        best = acc
    weak = edge & (best < need)
    share = float(weak.sum()) / n
    if share < C.ASSET_DARK_CONTRAST_SHARE:
        return []
    ys, xs = np.nonzero(weak)
    where = ("top" if ys.mean() < im.size[1] / 3 else "bottom" if ys.mean() > 2 * im.size[1] / 3 else "middle")
    return [f"dark theme: {share:.0%} of the silhouette (mostly the {where}) differs from the dark ground by less "
            f"than {need:g} lightness: lighter fills there, or an outline that lightens on dark fills "
            "(render outline_colour auto)"]


def pose_gain(style: Any, rig: Dict[str, Any], clip: str) -> Dict[str, Tuple[float, float]]:
    """The style sheet's ``pose_gain`` {template: {clip | clip@view: {joint: [gain, degrees]}}} for one clip on one
    asset: built-in poses scaled for the style's proportions (a big head needs the waving arm lower and
    further forward, or the hand covers the face). {} when the sheet sets none."""
    sh = load(style) if style else None
    if not sh or not isinstance(sh.get("pose_gain"), dict):
        return {}
    from src.gallery.visuals.assets import template_of
    table = sh["pose_gain"].get(template_of(rig)) or {}
    view = rig.get("_view") or ""  # "<clip>@<view>" rows win in that view ({} = no gain:
    key = f"{_snake(clip)}_{view}"
    rows = table[key] if view and isinstance(table.get(key), dict) else (table.get(_snake(clip)) or {})
    out = {}
    for j, v in rows.items() if isinstance(rows, dict) else ():
        if isinstance(v, list) and len(v) == 2 and all(_num(x) is not None for x in v):
            out[_snake(j)] = (float(v[0]), float(v[1]))
    return out


# ── text: about=, the prompt ──────────────────────────────────────────────

def sheet_text(sheet: Dict[str, Any], kind: Any = None, signature: bool = True) -> str:
    """The style sheet as prompt text (compact, every rule); with ``kind`` only that kind's ``kinds`` rule (and the
    people rule only for characters); ``signature`` False when the style table already lists it."""
    p, pr, det = sheet["palette"], sheet["proportions"], sheet["detail"]
    heads = ", ".join(f"{k} {v[0]:g}-{v[1]:g}" for k, v in pr["head_share"].items())
    if pr.get("head_share_age"):
        heads += "; people by asset.age: " + ", ".join(f"{k} {v[0]:g}-{v[1]:g}" for k, v in pr["head_share_age"].items())
    sw = ", ".join(f"{k} {v}" for k, v in p["swatches"].items())
    cor = sheet["corners"]
    rows = [kind_rule(sheet, kind)] if kind else list((sheet.get("kinds") or {}).values())
    kinds = [f"- For {' / '.join(r['kinds'])}: {r['rule']}" for r in rows if r]
    sig = sheet.get("signature") or {}
    return "\n".join([
        f"Style {sheet['key']} ({sheet['label']}): {sheet['look']}",
        *([f"- Signature: {sig.get('rule', '')} Shape: {sig.get('shape', '')}. Outline: {sig.get('outline', '')}. "
           f"Shading: {sig.get('shading', '')}. Proportions: {sig.get('proportions', '')}."]
          if signature else [f"- Signature: {sig.get('rule', '')}"]),
        *_construction_lines(sheet, kind),
        f"- Palette: {p['rule']} At most {int(p['max_colours'])} colours; main colour saturation "
        f"{p['saturation'][0]:g}-{p['saturation'][1]:g}, lightness {p['lightness'][0]:g}-{p['lightness'][1]:g}. "
        f"Swatches: {sw}."
        + (f" A neutral main colour (grey, black, white, silver: saturation up to {p['neutral_main']:g}) is fine at "
           "any lightness." if _num(p.get("neutral_main")) is not None else "")
        + (f" Things with no natural colour (objects, vehicles) use {' / '.join(p['free_colour'])}."
           if p.get("free_colour") else "")
        + (f" Natural colours (animals, plants, food) at most saturation {p['natural_saturation']:g}."
           if _num(p.get("natural_saturation")) is not None else "")
        + (f" Colours on the silhouette edge stay at lightness {p['edge_lightness'][0]:g}-{p['edge_lightness'][1]:g}"
           " (they must read on the light page and on the dark theme)." if p.get("edge_lightness") else ""),
        f"- Outline: {sheet['outline']['rule']}",
        f"- Shading ({int(sheet['shading']['tones'])} tone{'' if int(sheet['shading']['tones']) == 1 else 's'}): {sheet['shading']['rule']}",
        f"- Proportions: {pr['rule']} Head height / asset height: {heads}. Eyes: {pr['eyes']}. Limbs: {pr['limbs']}."
        + (f" People: {pr['people']}" if pr.get("people") and kind in (None, "", "character") else ""),
        f"- Corners: {cor['rule']}"
        + (f" Corner radius at most {cor['max_radius']:g} of the short side." if _num(cor.get("max_radius")) is not None
           else "")
        + (f" At most {cor['max_round_share']:g} of the body shapes round (ellipses, capsules, smooth blobs)."
           if _num(cor.get("max_round_share")) is not None else ""),
        f"- Detail: {det['rule']} Budget {int(det['max_parts'])} parts (the face's mouth / brow parts and empty pivots not counted), "
        f"{int(det['max_shapes'])} shapes (overlapping shapes of one fill in a part, a coat's bumps, count once); nothing "
        f"smaller than {det['min_feature']:g} of the asset's size."
        + (f" Gaps between parts (legs, branches, rays, a tail by the body) at least {det['min_gap']:g} outline "
           "widths wide, or join them into one shape: narrower ones fill with ink (self-check \"gap\")."
           if _num(det.get("min_gap")) else ""),
        f"- Texture: {sheet['texture']['rule']}",
        *kinds,
        f"- Ground shadow: {sheet['render'].get('ground_shadow', 'ellipse')} (the style draws it; never draw one)",
        "- Render (applied by the style; do not copy into the rig): "
        + json.dumps({**sheet["render"], **(kind_rule(sheet, kind).get("render") or {})} if kind else sheet["render"],
                     separators=(", ", ": ")),
        f"- Do: {'; '.join(sheet['do'])}. Avoid: {'; '.join(sheet['avoid'])}.",
    ])


def _construction_lines(sheet: Dict[str, Any], kind: Any = None) -> List[str]:
    """The style's own body construction and its reference pack items (the look to match; only their structure is
    shared with the other styles)."""
    con = sheet.get("construction") or {}
    if not con:
        return []
    living = kind in (None, "", "character", "creature")
    objects = kind in (None, "") or not living
    parts = [con.get("rule", "")]
    if living:
        parts.append(f"Living: {con.get('living', '')}.")
    if objects:
        parts.append(f"Objects: {con.get('objects', '')}.")
    refs = ", ".join(f"{sheet['key']}/{x}" for x in con.get("reference") or ())
    return [f"- Construction ({sheet['key']}'s own; never another style's outline restyled): " + " ".join(parts),
            f"- Reference look ({sheet['key']}: match these; find_visual action=show kind=rig name=..., in the repository "
            f"scripts/dev/assets/asset_tool.py sheet <name>): {refs}"]


def style_table(styles: List[str], kind: Any = None, tpl: str = "") -> str:
    """What changes per style for one item, one line per style (the prompt's proportions-per-style table): head
    share for the template, eyes, outline, tones, corners, budget"""
    out = []
    sigs = []
    for st in styles:
        sh = load(st)
        if not sh:
            continue
        kr = kind_rule(sh, kind)
        band = (kr.get("head_share") or {}).get(tpl) or sh["proportions"]["head_share"].get(tpl)
        ren = render_defaults(st, kind)
        tones = int(_num(kr.get("tones")) if kr.get("tones") is not None else sh["shading"]["tones"])
        det = {**sh["detail"], **{k: kr[k] for k in ("max_parts", "max_shapes") if k in kr}}
        living = tpl in ("biped", "quadruped", "bird", "fish", "snake")
        out.append(" | ".join([
            f"- {st}",
            *([f"head {band[0]:g}-{band[1]:g}" if band else "head -",
               f"eyes: {sh['proportions']['eyes'].split(';')[0].split(',')[0]}"] if living else []),
            f"outline {ren.get('outline', 'silhouette')}"
            + (f" {ren['outline_weight']:g}" if ren.get("outline_weight") else "")
            + (" auto colour" if ren.get("outline_colour") == "auto" else
               " one ink ($line)" if ren.get("outline_colour") == "$line" else "")
            + (" + colour edges" if ren.get("inner_edges") == "colour" and ren.get("inner_lines") else ""),
            f"{tones} shade tone{'s' if tones != 1 else ''}",
            "corners " + ("crisp" if _num(sh["corners"].get("max_radius")) is not None else
                          "sharp ok" if sh["corners"]["sharp_polys"] else "rounded"),
            f"budget {int(det['max_parts'])} parts / {int(det['max_shapes'])} shapes"
            + (f" / {int(kr['max_lines'])} lines" if kr.get("max_lines") is not None else ""),
        ]))
        sig = sh.get("signature") or {}
        sigs.append(f"- {st} signature: shape {sig.get('shape', '-')}; outline {sig.get('outline', '-')}; shading "
                    f"{sig.get('shading', '-')}; proportions {sig.get('proportions', '-')}")
    if len(sigs) > 1:
        out += ["Tell the styles apart without labels (each must keep its own signature):"] + sigs
    return "\n".join(out)


TOPIC_WORDS = ("asset_styles", "styles_assets", "style_sheets", "asset_style", "art_styles")
ALL_WORDS = ("all", "every", "all_styles", "styles")


def _styles_of(style: Any) -> List[str]:
    """One style, a list, or every style ("all")."""
    if isinstance(style, (list, tuple)):
        return [_style(x) for x in style]
    key = _snake(style)
    if not key or key in ALL_WORDS:
        return list(STYLES)
    return [_style(key)]


def describe(topic: Any) -> Optional[str]:
    """about=asset_styles (list) / about=style_<key> (one sheet) / about=prompt_<style | all>_<item>; None for
    other topics."""
    key = _snake(topic)
    if key in TOPIC_WORDS:
        out = ["Asset styles (style sheets; a rig with asset.style draws with its render options): animate_puppets "
               "about=style_<key> for the whole sheet; the asset prompt for every style: about=prompt_all_<item>; "
               "step by step: about=guide_assets."]
        for s, sh in sheets().items():
            out.append(f"- {s}: {sh['summary']}")
        return "\n".join(out)
    if key.startswith(("prompt_", "asset_prompt_")):
        rest = key.split("prompt_", 1)[1]
        st = next((x for x in sorted(STYLES + ("all",), key=len, reverse=True) if rest.startswith(x + "_")), "")
        if not st:
            return (f"about=prompt_<style>_<item> (styles: {', '.join(STYLES)}, or all), e.g. "
                    "about=prompt_simple_rabbit or about=prompt_all_rabbit")
        try:
            return prompt(rest[len(st) + 1:], st)
        except ValueError as exc:
            return f"No asset prompt: {exc}."
    if key.startswith(("style_", "asset_style_")):
        st = _style(key.split("style_", 1)[1])
        sh = load(st)
        if sh is None:
            return f"No asset style {st!r}; styles: {', '.join(STYLES)}" + _close(st, STYLES) + "."
        return sheet_text(sh)
    return None


def template_text(tpl: str, item: Any = None) -> str:
    from src.gallery.visuals import assets as AS
    t = AS.TEMPLATES[tpl]
    one = "; ".join("one of " + " / ".join(g) for g in t.get("one_of", ()))
    drawn, views = AS.required_views(item or "", tpl)
    return (f"Kind template {tpl} (rig kind {t['rig_kind']}): required joints {', '.join(t['required'])}"
            + (f"; {one}" if one else "") + f"; optional {', '.join(t['optional'])}; drawn {drawn}; views "
            f"{', '.join(views)} (the same in every style)"
            + (f"; usual colour slots {', '.join(t['slots'])}" if t["slots"] else "")
            + ("; needs states" if t.get("states") else "") + f". {TEMPLATE_NOTES.get(tpl, '')}"
            + plan_text(tpl, item))


def _empty_part(p: Dict[str, Any]) -> bool:
    d = p.get("drawing") or {}
    if d.get("shapes") or d.get("image") or d.get("sprite"):
        return False
    return not any((sw or {}).get("shapes") or (sw or {}).get("image") or (sw or {}).get("sprite")
                   for sw in (p.get("swaps") or {}).values())


def plan_text(tpl: str, item: Any = None) -> str:
    """The item's body plan (asset plan=...) and the standard joints every style keeps."""
    from src.gallery.visuals import assets as AS
    plans = AS.plans_of(tpl)
    if not plans:
        return ""
    probe = {"kind": AS.TEMPLATES[tpl]["rig_kind"], "asset": {"id": str(item or ""), "template": tpl}}
    plan = AS.plan_of(probe)
    std = [j for j in AS.standard_joints(probe) if j not in AS.TEMPLATES[tpl]["required"]]
    return (f" Body plan: {plan} ({C.ASSET_PLAN_LABELS.get(plan, '')}); state it as r.asset(plan=\"{plan}\") "
            f"(plans of {tpl}: " + "; ".join(f"{p} = {C.ASSET_PLAN_LABELS.get(p, '')}" for p in plans)
            + "). Built-in gaits follow the plan (walk on a hoofed item = the four-beat hoofed walk). Keep every "
            f"standard joint too: {', '.join(std)} (a tiny or empty drawing where the part is hardly seen: an "
            "empty neck at the head's joint, a far ear behind the near one), so every clip finds the same skeleton.")


def examples(style: Any, tpl: str, limit: int = 3, item: str = "") -> List[str]:
    """Finished pack items to copy from: the asked styles first , the same template first within them. Never the
    item being drawn (a rebuild copied its own old pack); the worked example (the rabbit) leads among
    same-template items."""
    from src.gallery.visuals import assets as AS
    want = _styles_of(style)
    rows = [r for r in AS.rows() if not item or r["id"] != item]
    ranked = sorted(rows, key=lambda r: (r["style"] not in want, r["template"] != tpl,
                                         r["id"] != C.ASSET_WORKED_EXAMPLE, r["id"],
                                         STYLES.index(r["style"]) if r["style"] in STYLES else 9))
    out = []
    for r in ranked[:limit]:
        out.append(f'find_visual action=show kind=rig name="{r["style"]}/{r["id"]}" ({r["template"] or "?"} in '
                   f"{r['style']}; file {os.path.relpath(r['path'], C.ASSET_PACKS_DIR)})")
    return out


def item_text(row: Dict[str, Any], tpl: str) -> str:
    """The items-table row as prompt text (hue families, parts' colours), or how to add one ."""
    from src.gallery.visuals import assets as AS
    it = AS.item_row(row["id"])
    if not it:
        return (f"no row yet: before drawing, add one to resources/assets/items.json (\"{row['id']}\": {{\"hues\": "
                "[<the colour words / neutral the real thing comes in>], \"colours\": <its parts' colours in words, "
                "general>}) so every style draws from the same families")
    hues = AS.item_hues(row["id"])
    return (f"main colour from one of the hue families {' / '.join(hues) or '-'} (checked); each style picks its own "
            f"tone inside the family (its palette rule). Parts: {it.get('colours') or '-'}")


def size_rule(row: Dict[str, Any]) -> str:
    """The size_cm rule for the item's subgroup (stage scale for sky / landscape items, ASSET_NOMINAL_SIZES), else
    the real size."""
    from src.gallery.visuals.words import snake
    sub = snake(row.get("subgroup") or "")
    for k, txt in C.ASSET_NOMINAL_SIZES.items():
        if snake(k) == sub:
            return f"{row.get('subgroup')}: {txt}"
    return "the real size of the thing"


def budget_text(n_styles: int) -> str:
    return (f"about {C.ASSET_BUDGET_TOKENS_PER_STYLE // 1000}k tokens per style ({n_styles} style"
            f"{'s' if n_styles != 1 else ''}: about {C.ASSET_BUDGET_TOKENS_PER_STYLE * n_styles // 1000}k for this "
            f"item), at most {C.ASSET_BUDGET_SHEET_ROUNDS} check-sheet rounds per style; build every style from the "
            "shared skeleton before polishing one; stop a style when a round finds nothing new")


def prompt_template() -> str:
    """The ``## Prompt`` block of the asset guide (placeholders {item}, {emoji_name}, {styles}, {kind_template},
    {item_defaults}, {style_table}, {style_sheets}, {examples}, {budget}, {id}, {group}, {template})."""
    path = os.path.join(C.MANUAL_SOURCE_DIR, C.MANUAL_AGENT_FOLDER, C.MANUAL_AGENT_GUIDES_FOLDER,
                        C.ASSET_GUIDE_PAGE + ".md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"^## Prompt\s*\n.*?^```text\n(.*?)^```", text, re.S | re.M)
    if not m:
        raise ValueError(f"{C.ASSET_GUIDE_PAGE}: no ## Prompt section with a ```text block")
    return m.group(1)


def prompt(item: Any, style: Any = "all") -> str:
    """The asset prompt filled for one catalogue item in one style, a list of styles or every style ("all";
    ValueError on an unknown item / style). One text either way: the agent builds every listed style from
    one shared skeleton."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import emoji_catalogue as EC
    row = EC.find(item) if isinstance(item, str) else item
    if not row and isinstance(item, str):
        pack = AS.find(item)
        row = EC.find(pack["id"]) if pack else None
    if not row and isinstance(item, str):
        row = _items_row(item)
    if not row:
        near = EC.suggest(item)
        raise ValueError(f"no catalogue item {item!r}" + (f"; did you mean {', '.join(near)}?" if near else "")
                         + " (scripts/dev/emoji_catalogue.py lists them)")
    styles = _styles_of(style)
    for st in styles:
        if load(st) is None:
            raise ValueError(f"style: one of {', '.join(STYLES)} or all" + _close(st, STYLES))
    allowed = AS.allowed_styles(row["id"])
    note = ""
    if allowed:
        keep = [st for st in styles if st in allowed]
        if not keep:
            keep = [allowed[0]]
            note = (f"Note: {row['id']} is drawn in {' / '.join(allowed)} only (items.json styles); asked for "
                    f"{', '.join(styles)}, so this prompt is for {allowed[0]}.\n\n")
        elif len(keep) < len(styles) and _snake(style) not in ALL_WORDS:
            note = f"Note: {row['id']} is drawn in {' / '.join(allowed)} only; skipped the other styles.\n\n"
        styles = keep
    kind = row.get("kind") or ""
    tpl = row.get("template") or AS.KIND_TEMPLATE.get(kind, "object_rigid")
    params = row.get("params") or {}
    item_line = (f"{row['id']} (kind {kind}, group {row.get('group')}, subgroup {row.get('subgroup')}, "
                 f"emoji {row.get('emoji')}, tier {row.get('tier')}"
                 + (", params " + "; ".join(f"{k}: {', '.join(v)}" for k, v in params.items()) if params else "")
                 + ")")
    ex = examples(styles, tpl, item=row["id"]) or ["(none yet: this is the first asset of its kind; follow the steps exactly)"]
    sheets_txt = "\n".join(sheet_text(load(st), kind, signature=len(styles) == 1) for st in styles)
    fill = {"item": item_line, "emoji_name": row.get("name") or row["id"], "kind_template": template_text(tpl, row["id"]),
            "styles": ", ".join(styles), "style_table": style_table(styles, kind, tpl), "style_sheets": sheets_txt,
            "style_sheet": sheets_txt, "item_defaults": item_text(row, tpl),
            "examples": "\n".join(f"- {e}" for e in ex), "budget": budget_text(len(styles)),
            "style": styles[0] if len(styles) == 1 else "<style>", "id": row["id"], "group": row.get("group") or "",
            "template": tpl, "size_rule": size_rule(row)}
    return note + re.sub(r"\{(\w+)\}", lambda m: str(fill.get(m.group(1), m.group(0))), prompt_template())


def _items_row(item: str) -> Optional[Dict[str, Any]]:
    """A prompt row from an items.json row that is not in the emoji catalogue (a mascot, a house prop): kind /
    group / subgroup / name / tier from the row, else from a saved pack of it. ValueError when neither says
    what kind of thing it is."""
    from src.gallery.visuals import assets as AS
    iid = _snake(item)
    it = AS.item_row(iid)
    if not it:
        pack = AS.find(item)
        if pack is None:
            return None
        iid, it = pack["id"], AS.item_row(pack["id"])
        if not it:
            return None
    pack = AS.find(iid) or {}
    kind = it.get("kind") or pack.get("kind") or ""
    group = it.get("group") or pack.get("group") or ""
    if not kind or not group:
        raise ValueError(f"items.json row {iid!r} is not in the emoji catalogue: give it \"kind\" ("
                         f"{', '.join(C.ASSET_KINDS)}) and \"group\" (a catalogue group, e.g. animals_nature)")
    return {"id": iid, "name": it.get("name") or pack.get("cldr") or iid.replace("_", " "), "kind": kind,
            "group": group, "subgroup": it.get("subgroup") or pack.get("subgroup") or "",
            "emoji": it.get("emoji") or "-", "tier": it.get("tier") or "-",
            "template": it.get("template") or pack.get("template") or "", "params": it.get("params") or {}}
